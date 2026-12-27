"""
app/voice_agent_service.py — KhetMitra (खेतमित्र) Autonomous Agronomic Agent.

Hybrid Multi-Step ReAct / Function-Calling Architecture:
  1. Hydrates authenticated Farmer Profile, Saved Plots, Sowing Stage & Soil Cards + Multi-Turn Memory
  2. Primary Brain: Groq `openai/gpt-oss-120b` Native Tool-Calling Loop (up to 5 chained steps)
  3. Failover Brain: Gemini `gemini-3.5-flash-lite` Function-Calling Loop
  4. Sovereign Offline Fallback: Local Pure-NumPy ML #1/#2/#3 NLU dispatching identical `khetmitra_tools`
  5. Multi-Language Regional Translation + Spoken Pronunciation Normalizer + Edge Neural TTS + Live UI Sync
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from app.contracts import (
    FarmerProfile,
    TranslateRequest,
    VoiceBriefingResponse,
    VoiceChatRequest,
    VoiceChatResponse,
    VoiceContextSnapshot,
    VoiceThinkingStep,
    VoiceToolCitation,
    VoiceUIAction,
)
from app.db import DatabaseManager, DatabaseUnavailable, resolve_db_target
from app.district_soil_model import DistrictSoilModel
from app.farmer_auth_service import DEFAULT_FARMER_DB_PATH, FarmerAuthStore
from app.fpo_records_service import FPORecordsStore
from app.khetmitra_tools import (
    KHETMITRA_TOOLS_SPEC,
    SUPPORTED_LANG_CODES,
    build_khetmitra_briefing,
    execute_khetmitra_tool,
    hydrate_farmer_context,
    normalize_supported_lang,
)
from app.land_area import area_message, validate_hectares
from app.ml_residual import ResidualMLModel
from app.translation_service import TranslationCacheStore, translate_batch
from app.tts_service import synthesize_neural_speech
from app.voice_nlu_service import VoiceNLUService
from app.yield_model import YieldModel

logger = logging.getLogger(__name__)

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_AGENT_MODEL = "openai/gpt-oss-120b"
GEMINI_AGENT_MODEL = os.getenv("GEMINI_AGENT_MODEL", "gemini-flash-lite-latest")
GEMINI_CHAT_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_AGENT_MODEL}:generateContent"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class VoiceInteractionStore:
    """Dual SQLite / PostgreSQL persistent conversation memory, audit log, and feedback store."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        target = resolve_db_target(db_path, "KHETSATHI_FARMER_DB", DEFAULT_FARMER_DB_PATH)
        self.db = DatabaseManager(target)
        self._init_schema()

    def _init_schema(self) -> None:
        sqlite_ddl = """
            CREATE TABLE IF NOT EXISTS voice_interactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                farmer_id INTEGER,
                session_id TEXT NOT NULL DEFAULT 'default',
                raw_transcript TEXT NOT NULL,
                cleaned_transcript TEXT NOT NULL,
                asr_provider TEXT NOT NULL,
                intent TEXT NOT NULL,
                intent_confidence REAL NOT NULL,
                slots_json TEXT NOT NULL,
                reply_text TEXT NOT NULL,
                language TEXT NOT NULL,
                kvk_escalated INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS voice_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                interaction_id INTEGER,
                farmer_id INTEGER,
                transcript TEXT NOT NULL,
                corrected_text TEXT NOT NULL,
                helpful INTEGER NOT NULL DEFAULT 1,
                notes TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_voice_interactions_session ON voice_interactions(session_id, id DESC);
            CREATE INDEX IF NOT EXISTS idx_voice_interactions_farmer ON voice_interactions(farmer_id, id DESC);
        """
        postgres_ddl = sqlite_ddl.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY").replace(
            "farmer_id INTEGER", "farmer_id BIGINT"
        )
        with self.db.connect() as conn:
            conn.executescript(sqlite_ddl, postgres_ddl)
            if conn.backend == "sqlite":
                cols = {r["name"] for r in conn.fetchall("PRAGMA table_info(voice_interactions)")}
                if "session_id" not in cols:
                    conn.execute("ALTER TABLE voice_interactions ADD COLUMN session_id TEXT NOT NULL DEFAULT 'default'")
            else:
                conn.execute(
                    "ALTER TABLE voice_interactions ADD COLUMN IF NOT EXISTS session_id TEXT NOT NULL DEFAULT 'default'"
                )

    def get_session_history(
        self,
        session_id: str,
        farmer_id: int | None = None,
        limit: int = 5,
    ) -> list[dict[str, str]]:
        """Fetch only this signed-in farmer's own conversation turns; guest is stateless."""
        if farmer_id is None:
            return []
        clean_sid = (session_id or "default")[:64]
        with self.db.connect() as conn:
            rows = conn.fetchall(
                """
                SELECT cleaned_transcript, reply_text
                FROM voice_interactions
                WHERE session_id = ? AND farmer_id = ? AND COALESCE(intent, '') != 'off_topic_blocked'
                ORDER BY id DESC LIMIT ?
                """,
                (clean_sid, farmer_id, limit),
            )
        history: list[dict[str, str]] = []
        for row in reversed(rows):
            u = str(row.get("cleaned_transcript") or "").strip()
            a = str(row.get("reply_text") or "").strip()
            if u:
                history.append({"role": "user", "content": u})
            if a:
                history.append({"role": "assistant", "content": a})
        return history

    def has_active_session_turns(self, session_id: str, farmer_id: int | None = None) -> bool:
        """Only previous turns belonging to the signed-in farmer can loosen follow-up guardrails."""
        if farmer_id is None:
            return False
        clean_sid = (session_id or "default")[:64]
        with self.db.connect() as conn:
            row = conn.fetchone(
                """
                SELECT COUNT(*) AS cnt
                FROM voice_interactions
                WHERE session_id = ? AND farmer_id = ? AND COALESCE(intent, '') != 'off_topic_blocked'
                """,
                (clean_sid, farmer_id),
            )
        return int((row or {}).get("cnt") or 0) > 0

    def save_interaction(
        self,
        farmer_id: int | None,
        session_id: str,
        raw_transcript: str,
        cleaned_transcript: str,
        asr_provider: str,
        intent: str,
        intent_confidence: float,
        slots: dict[str, Any],
        reply_text: str,
        language: str,
        kvk_escalated: bool,
    ) -> int | None:
        if farmer_id is None:
            return None
        with self.db.connect() as conn:
            return conn.insert_returning_id(
                """
                INSERT INTO voice_interactions (
                    farmer_id, session_id, raw_transcript, cleaned_transcript, asr_provider, intent,
                    intent_confidence, slots_json, reply_text, language, kvk_escalated, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    farmer_id,
                    (session_id or "default")[:64],
                    raw_transcript[:1000],
                    cleaned_transcript[:1000],
                    asr_provider[:60],
                    intent[:64],
                    float(intent_confidence),
                    json.dumps(slots, ensure_ascii=False, default=str)[:1000],
                    reply_text[:2000],
                    language[:10],
                    1 if kvk_escalated else 0,
                    _utc_now_iso(),
                ),
            )

    def save_feedback(
        self,
        interaction_id: int | None,
        farmer_id: int | None,
        transcript: str,
        corrected_text: str,
        helpful: bool,
        notes: str,
    ) -> int:
        with self.db.connect() as conn:
            if interaction_id is not None:
                if farmer_id is None:
                    raise LookupError("Voice interaction not found.")
                owned = conn.fetchone(
                    "SELECT id FROM voice_interactions WHERE id = ? AND farmer_id = ?", (interaction_id, farmer_id)
                )
                if owned is None:
                    raise LookupError("Voice interaction not found.")
            return conn.insert_returning_id(
                """
                INSERT INTO voice_feedback (
                    interaction_id, farmer_id, transcript, corrected_text, helpful, notes, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    interaction_id,
                    farmer_id,
                    transcript[:1000],
                    corrected_text[:1000],
                    1 if helpful else 0,
                    notes[:600],
                    _utc_now_iso(),
                ),
            )


def _build_khetmitra_system_prompt(ctx: dict[str, Any], lang: str, repairs_note: str) -> str:
    soil_obj = ctx.get("soil")
    soil_dump = soil_obj.model_dump(exclude_none=True) if hasattr(soil_obj, "model_dump") else soil_obj
    active_plot = ctx.get("active_plot")
    active_plot_info = (
        {
            "id": active_plot.id,
            "name": active_plot.plot_name,
            "crop": active_plot.crop,
            "area_ha": active_plot.area_ha,
            "district": active_plot.district,
            "sowing_date": active_plot.sowing_date,
        }
        if active_plot
        else None
    )
    snapshot = {
        "authenticated": ctx["authenticated"],
        "farmer_name": ctx["farmer_name"],
        "role": ctx["role"],
        "preferred_language": ctx.get("preferred_language"),
        "active_plot": active_plot_info,
        "all_plots": ctx["plots"],
        "coordinator_clusters": ctx.get("coordinator_clusters", []),
        "season_summary": ctx["season_summary"],
        "pending_tasks": ctx["pending_actions"][:4],
        "saved_advisories": ctx["saved_advisories"],
        "current_screen_context": {
            "crop": ctx["crop"],
            "area_ha": ctx["area_ha"],
            "district": ctx["district"],
            "zone": ctx["zone"],
            "soil": soil_dump,
        },
        "phonetic_repairs_hint": repairs_note,
    }
    lang_label = _LANG_DISPLAY_NAMES.get(lang, lang)
    lang_rule = (
        "Respond in natural, crisp English. Write out units in full spoken words (hectares, quintals, kilograms, degrees Celsius — avoid abbreviations like 'ha', 'qtl', or '°C') so voice TTS sounds natural."
        if lang == "en"
        else f"Respond in natural, polite conversational Hindi (or user's preferred {lang_label} language if translated) using Devanagari script and full spoken unit words (e.g. यूरिया, डीएपी, पोटाश, हेक्टेयर, सिंचाई, क्विंटल, किलोग्राम — 'ha' या '/' संक्षेप न लिखें) so voice TTS sounds crystal-clear."
    )
    return (
        "You are KhetMitra (खेतमित्र), the farmer's dedicated, proactive Indian agricultural AI copilot.\n"
        "You have full access to the farmer's live profile, saved plots, Soil Health Cards, weather NWP, ICAR/ML dose calculators, mandi/FPO prices, FPO coordinator clusters, and dashboard controls.\n\n"
        f"LIVE CONTEXT SNAPSHOT:\n{json.dumps(snapshot, ensure_ascii=False, default=str)}\n\n"
        "STRICT RULES:\n"
        "1. NEVER hallucinate or guess fertilizer bags, prices, weather, yields, or plot details. ALWAYS call the relevant tool(s) before answering numeric/agronomic questions.\n"
        "2. Personalize using the farmer's real name and active plot data automatically. Handle multi-part queries by calling multiple tools in parallel or sequence (e.g., switch plot + calculate & save advisory + log action + execute UI command).\n"
        "3. When the user says 'save advisory', pass `save_to_account=true` to `calculate_fertilizer_and_advisory`. When they mention completing irrigation/sowing/urea/spray, call `log_field_action`. When they ask to open Soil Lab, FPO, FPO Operations Console, Organic Hub, or print slip, call `execute_ui_command` (`open_fpo_console` opens /fpo). When they ask to switch language, call `execute_ui_command(command='set_language', language='<en|hi|mr|pa|bn|gu|kn|ta|te|ml>')` which also saves their preferred language.\n"
        "4. If the user is in Guest Mode and asks to switch/create/save plots permanently, explain warmly and call `execute_ui_command(command='open_auth')`.\n"
        "5. Keep your final reply concise (2 to 4 crisp, clear sentences — easy to listen to via voice TTS), quote exact numbers from tool outputs, and briefly confirm any database/UI actions executed.\n"
        "6. Strictly stay within agriculture, farming, soil health, crops, irrigation, weather sprays, pests, seeds, livestock/allied farm queries, mandi/FPO economics, and KhetSathi UI/language actions. Politely refuse non-farming topics (coding, sports, movies, politics trivia, recipes, crypto, general chat).\n"
        f"7. {lang_rule}"
    )


_LANG_DISPLAY_NAMES: dict[str, str] = {
    "en": "English",
    "hi": "हिन्दी",
    "mr": "मराठी",
    "pa": "ਪੰਜਾਬੀ",
    "bn": "বাংলা",
    "gu": "ગુજરાતી",
    "kn": "ಕನ್ನಡ",
    "ta": "தமிழ்",
    "te": "తెలుగు",
    "ml": "മലയാളം",
}

_LANG_SWITCH_CUE_RE = re.compile(
    r"(?:"
    r"\b(?:language|lang|bhasha|bhasa|switch|change|set|select|speak|talk|reply|respond|answer|write|"
    r"mein|bolo|bol|batao|baat|karo|kar\s*do)\b|"
    r"भाषा|बोल(?:ो|ें|ना|िए)|बदल(?:ो|ें|िए)|कर\s*दो|कर\s*दें|करें|करो|"
    r"में\s+(?:बात|जवाब|बता|लिख|बोल)|मध्ये\s+(?:बोल|सांग)|ਵਿੱਚ\s+ਬੋਲ|তে\s+বল|માં\s+બોલ|"
    r"ದಲ್ಲಿ\s+ಮಾತನಾಡ|ில்\s+பேச|లో\s+మాట్లాడ|ത്തിൽ\s+സംസാരിക്ക"
    r")",
    re.IGNORECASE,
)

_LANG_TARGET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:english|angreji|angrezi)\b|अंग्रेजी|अंग्रेज़ी|इंग्लिश", re.I), "en"),
    (re.compile(r"\b(?:hindi|hindee)\b|हिन्दी|हिंदी", re.I), "hi"),
    (re.compile(r"\bmarathi\b|मराठी", re.I), "mr"),
    (re.compile(r"\b(?:punjabi|panjabi)\b|पंजाबी|ਪੰਜਾਬੀ", re.I), "pa"),
    (re.compile(r"\b(?:bengali|bangla)\b|बंगाली|बांग्ला|বাংলা", re.I), "bn"),
    (re.compile(r"\b(?:gujarati|gujrati)\b|गुजराती|ગુજરાતી", re.I), "gu"),
    (re.compile(r"\b(?:kannada|kanada)\b|कन्नड़|कन्नड|ಕನ್ನಡ", re.I), "kn"),
    (re.compile(r"\btamil\b|तमिल|தமிழ்", re.I), "ta"),
    (re.compile(r"\b(?:telugu|telgu)\b|तेलुगु|तेलुगू|తెలుగు", re.I), "te"),
    (re.compile(r"\bmalayalam\b|मलयालम|മലയാളം", re.I), "ml"),
]


def _detect_language_switch_request(text: str) -> str | None:
    cleaned = str(text or "").strip()
    if not cleaned or not _LANG_SWITCH_CUE_RE.search(cleaned):
        return None
    for pat, code in _LANG_TARGET_PATTERNS:
        if pat.search(cleaned):
            return code
    return None


_EXPLICIT_OFF_TOPIC_RE = re.compile(
    r"(?:"
    r"\b(?:python|javascript|typescript|react|html|css|sql|c\+\+|java|leetcode|algorithm|binary\s+search|"
    r"docker|kubernetes|github|chatgpt|coding|programming|write\s+(?:a\s+)?code|debug\s+my\s+code|"
    r"cricket|ipl|virat|dhoni|rohit\s+sharma|football|fifa|world\s+cup|messi|ronaldo|pubg|bgmi|gta|"
    r"valorant|minecraft|chess|movie|film|bollywood|hollywood|netflix|prime\s+video|web\s+series|"
    r"actor|actress|shah\s+rukh|salman\s+khan|song\s+lyrics|sing\s+a\s+song|anime|naruto|comedy|"
    r"joke|iphone|macbook|playstation|ps5|bitcoin|crypto|ethereum|dogecoin|stock\s+market|share\s+market|"
    r"nifty|sensex|prime\s+minister|president\s+of|election\s+result|bjp|congress|donald\s+trump|elon\s+musk|"
    r"capital\s+of|eiffel\s+tower|quantum|black\s+hole|cake\s+recipe|biryani\s+recipe|pizza|burger|"
    r"makeup|skincare|hairstyle|love\s+letter|breakup|homework|solve\s+\d+\s*[+*\/-])\b|"
    r"चुटकुला|मूवी|फिल्म|क्रिकेट|मैच\s+कौन\s+जीता|गाना\s+सुनाओ|बिटकॉइन|शेयर\s+बाजार|रेसिपी|बिरयानी|केक\s+कैसे\s+बनाएं|प्रधानमंत्री\s+कौन|राष्ट्रपति\s+कौन"
    r")",
    re.IGNORECASE,
)

_FARMING_DOMAIN_RE = re.compile(
    r"(?:"
    r"\b(?:\d+(?:\.\d+)?\s*ha|farm\w*|agri\w*|crop\w*|soil\w*|fertiliz\w*|manure|compost|vermi\w*|"
    r"urea|yuria|dap|mop|ssp|npk|zinc|boron|sulphur|sulfur|nitrogen|phosphorus|potash|"
    r"micronutrient\w*|organic|seed\w*|variet\w*|harvest\w*|sow\w*|plant\w*|irrigat\w*|"
    r"sprinkler|drip|tubewell|canal|rain\w*|weather|forecast|humid\w*|spray\w*|pesticid\w*|"
    r"fungicid\w*|herbicid\w*|insecticid\w*|weed\w*|pest\w*|diseas\w*|blight|rust|wilt|"
    r"yellow\w*\s+leaf|yellow\w*\s+leaves|leaf|leaves|stem|root\s+rot|yield\w*|mandi|msp|fpo|"
    r"pkvy|kcc|pmfby|pm[\s-]?kisan|shc|kvk|icar|bigha|acre\w*|hectare\w*|quintal\w*|qtl|"
    r"khet\w*|kisan\w*|krishi|fasal\w*|khad|urvarak|miti|mitti|beej|buvai|buai|sinchai|"
    r"paani|pani|mausam|barish|bhav|daam|munafa|labh|dawai|dawa|keeda|keede|keet|rog|bimari|"
    r"pila|pili|patti|jaivik|jeevamrit|beejamrit|gobar|tractor|rotavator|harvester|machinery|"
    r"mulch|neem|ph\b|ec\b|moisture|crop\s+stage|switch\s+tab|open\s+(?:soil|fpo|organic|seed|machinery|satellite)|"
    r"fpo\s+console|organic\s+hub|amrit\s+mati|language|bhasha|bhasa|"
    r"english|hindi|marathi|punjabi|bengali|gujarati|kannada|tamil|telugu|malayalam|"
    r"print\s+slip|save\s+(?:advisory|plan|plot)|plot\w*|ploat|advisory|subsid\w*|wheat|rice|paddy|"
    r"mustard|maize|sugarcane|gehu\w*|dhan|chaaval|sarson|makka|ganna|chana|moong|urad|arhar|"
    r"masoor|soybean|cotton|kapas|potato|aloo|tomato|tamatar|onion|pyaz|sabji|horticult\w*|dairy|"
    r"cattle|fodder|chara|water\s+(?:pump|deficit|requirement|plant|crop)|days?\s+after\s+sowing)\b|"
    r"खेती|किसान|कृषि|खेत|फसल|खाद|उर्वरक|यूरिया|डीएपी|पोटाश|मिट्टी|मृदा|बीज|बुवाई|कटाई|सिंचाई|पानी|मौसम|बारिश|"
    r"मंडी|भाव|दाम|लाभ|मुनाफा|नुकसान|दवाई|दवा|स्प्रे|छिड़काव|कीड़ा|कीड़े|कीट|रोग|बीमारी|पीला|पीली|पत्ती|पत्तियां|जड़|"
    r"तना|जैविक|गोबर|जीवामृत|बीजामृत|बीघा|एकड़|हेक्टेयर|क्विंटल|प्लॉट|डायरी|कार्य|योजना|किस्म|सरसों|गेहूं|गेहूँ|धान|"
    r"मक्का|गन्ना|चना|आलू|टमाटर|प्याज|सब्जी|पशु|चारा|ट्रैक्टर|सब्सिडी|बीमा|केवीके|सलाह\s+(?:सेव|प्रिंट)|"
    r"भाषा|अमृत\s+माटी|एफपीओ\s+कंसोल|हिन्दी|हिंदी|अंग्रेजी|मराठी|पंजाबी|बंगाली|गुजराती|कन्नड़|तमिल|तेलुगु|मलयालम"
    r")",
    re.IGNORECASE,
)

_GREETING_ONLY_RE = re.compile(
    r"^\s*(?:hi+|hello+|hey+|namaste|namaskar|pranam|ram\s+ram|good\s+(?:morning|afternoon|evening)|"
    r"help|who\s+are\s+you|what\s+can\s+you\s+do|khetmitra|नमस्ते|नमस्कार|प्रणाम|राम\s*राम|सुप्रभात|"
    r"शुभ\s+संध्या|मदद|आप\s+क्या\s+कर\s+सकते\s+हैं|तुम\s+क्या\s+कर\s+सकते\s+हो|खेतमित्र)\s*[!?.।]*\s*$",
    re.IGNORECASE,
)

_NON_HINDI_INDIC_RE = re.compile(r"[\u0980-\u0d7f]")


def evaluate_farming_domain_guardrail(
    raw_text: str,
    analyzed: dict[str, Any],
    has_session_turns: bool = False,
) -> tuple[bool, str]:
    """
    Early-stage farming domain guardrail executed before cloud LLM / tool execution.
    Returns `(allowed, reason)`. Never false-blocks greetings, detected farm slots,
    regional Indic scripts, UI/language switch requests, or active session follow-ups.
    """
    text = str(raw_text or "").strip()
    if not text:
        return False, "empty"

    # Explicit non-farming coding/sports/entertainment/trivia triggers always block early
    # unless user specifically frames it around a government farmer scheme (PM-KISAN / Fasal Bima)
    has_gov_farm_scheme = bool(
        re.search(r"(?:pm[\s-]?kisan|fasal\s+bima|pkvy|kcc|किसान\s+सम्मान|फसल\s+बीमा|कृषि)", text, re.I)
    )
    if _EXPLICIT_OFF_TOPIC_RE.search(text) and not has_gov_farm_scheme:
        return False, "explicit_off_topic"

    if _detect_language_switch_request(text):
        return True, "language_switch_command"

    if _GREETING_ONLY_RE.match(text):
        return True, "greeting_help"

    slots = analyzed.get("slots") or {}
    if slots.get("crop") or slots.get("district") or slots.get("area_ha") or slots.get("inputs_mentioned"):
        return True, "farm_slots"

    if _FARMING_DOMAIN_RE.search(text):
        return True, "farm_keyword"

    if _NON_HINDI_INDIC_RE.search(text):
        return True, "regional_script"

    # Preserve multi-turn farm conversation continuity (e.g. "aur uska agla step kya hai?")
    word_count = len(text.split())
    if has_session_turns and word_count <= 10:
        return True, "active_session_followup"

    return False, "non_farming_topic"


def _dedupe_ui_actions(actions: list[VoiceUIAction]) -> list[VoiceUIAction]:
    seen: set[str] = set()
    out: list[VoiceUIAction] = []
    for act in actions:
        sig = f"{act.action}:{json.dumps(act.payload, sort_keys=True)}"
        if sig not in seen:
            seen.add(sig)
            out.append(act)
    return out


def _suggest_followups(tools_used: list[str], ctx: dict[str, Any], lang: str, already_saved: bool = False) -> list[str]:
    is_en = lang == "en"
    if "diagnose_crop_symptom" in tools_used:
        return (
            ["Check today spray weather window", "Log this spray treatment in diary", "Open Soil Health Lab"]
            if is_en
            else ["क्या आज स्प्रे करना सुरक्षित है?", "खेत डायरी में उपचार दर्ज करें", "मृदा स्वास्थ्य कार्ड लैब खोलें"]
        )
    if "calculate_fertilizer_and_advisory" in tools_used:
        first = (
            ("Show urgent plot season tasks" if is_en else "आज मेरे प्लॉट के जरूरी कार्य दिखाएं")
            if already_saved
            else ("Save this advisory to my account" if is_en else "यह खाद योजना मेरे खाते में सेव करें")
        )
        return (
            [first, "Compare organic farming profit", "Print advisory slip"]
            if is_en
            else [first, "जैविक खेती से तुलना करें", "सलाह पर्ची प्रिंट करें"]
        )
    if ctx["authenticated"]:
        return (
            ["Show today's urgent plot tasks", "Check live mandi & FPO prices", "Log completed irrigation today"]
            if is_en
            else ["आज मेरे प्लॉट पर क्या काम करना है?", "आज का मंडी भाव व एफपीओ देखें", "आज की सिंचाई डायरी में दर्ज करें"]
        )
    return (
        ["Check 1 hectare wheat fertilizer dose", "Check today mandi rate & MSP", "Open Organic Amrit Maati Hub"]
        if is_en
        else ["1 हेक्टेयर गेहूं की खाद बताएं", "आज का मंडी भाव दिखाएं", "जैविक खेती हब खोलें"]
    )


async def _run_groq_khetmitra_loop(
    system_prompt: str,
    history: list[dict[str, str]],
    user_query: str,
    tool_runner: Any,
) -> dict[str, Any]:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY not configured")

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        *history,
        {"role": "user", "content": user_query},
    ]
    all_steps: list[VoiceThinkingStep] = []
    all_citations: list[VoiceToolCitation] = []
    all_actions: list[VoiceUIAction] = []
    tools_used: list[str] = []
    kvk_escalated = False

    async with httpx.AsyncClient(timeout=22.0) as client:
        for _turn in range(5):
            resp = await client.post(
                GROQ_CHAT_URL,
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": GROQ_AGENT_MODEL,
                    "messages": messages,
                    "tools": KHETMITRA_TOOLS_SPEC,
                    "tool_choice": "auto",
                    "reasoning_effort": "low",
                    "temperature": 0.15,
                    "max_tokens": 1400,
                },
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Groq LLM HTTP {resp.status_code}: {resp.text[:180]}")
            msg = resp.json()["choices"][0]["message"]
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                reply = str(msg.get("content") or "").strip()
                if not reply:
                    raise RuntimeError("Groq returned empty assistant content")
                return {
                    "mode": "khetmitra-groq-120b",
                    "reply": reply,
                    "steps": all_steps,
                    "citations": all_citations,
                    "ui_actions": all_actions,
                    "tools_used": tools_used,
                    "kvk_escalated": kvk_escalated,
                }

            # Append clean OpenAI assistant message (strip Groq-specific `reasoning` field)
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tool_calls})
            for tc in tool_calls[:5]:
                fn_info = tc.get("function") or {}
                t_name = str(fn_info.get("name") or "")
                try:
                    t_args = json.loads(fn_info.get("arguments") or "{}")
                except Exception:
                    t_args = {}
                exec_out = tool_runner(t_name, t_args)
                tools_used.append(t_name)
                if exec_out.get("step"):
                    all_steps.append(exec_out["step"])
                all_citations.extend(exec_out.get("citations") or [])
                all_actions.extend(exec_out.get("ui_actions") or [])
                if exec_out.get("kvk_escalated"):
                    kvk_escalated = True
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.get("id", t_name),
                        "content": json.dumps(exec_out["result"], ensure_ascii=False, default=str),
                    }
                )

    raise RuntimeError("Groq KhetMitra exceeded max reasoning iterations without final response")


def _gemini_tool_declarations() -> list[dict[str, Any]]:
    decls = []
    for item in KHETMITRA_TOOLS_SPEC:
        fn = item["function"]
        params = dict(fn.get("parameters") or {"type": "object", "properties": {}})
        # Gemini API rejects empty `properties: {}` unless removed or populated cleanly
        if not params.get("properties"):
            decls.append({"name": fn["name"], "description": fn["description"]})
        else:
            decls.append({"name": fn["name"], "description": fn["description"], "parameters": params})
    return decls


async def _run_gemini_khetmitra_loop(
    system_prompt: str,
    history: list[dict[str, str]],
    user_query: str,
    tool_runner: Any,
) -> dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not configured")

    contents: list[dict[str, Any]] = []
    for h in history:
        role = "model" if h["role"] == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": h["content"]}]})
    contents.append({"role": "user", "parts": [{"text": user_query}]})

    all_steps: list[VoiceThinkingStep] = []
    all_citations: list[VoiceToolCitation] = []
    all_actions: list[VoiceUIAction] = []
    tools_used: list[str] = []
    kvk_escalated = False

    tools_block = [{"functionDeclarations": _gemini_tool_declarations()}]
    url = f"{GEMINI_CHAT_URL}?key={api_key}"

    async with httpx.AsyncClient(timeout=22.0) as client:
        for _turn in range(4):
            resp = await client.post(
                url,
                json={
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": contents,
                    "tools": tools_block,
                    "generationConfig": {"temperature": 0.15, "maxOutputTokens": 520},
                },
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Gemini KhetMitra HTTP {resp.status_code}: {resp.text[:180]}")
            cand = (resp.json().get("candidates") or [{}])[0]
            content_obj = cand.get("content") or {}
            parts = content_obj.get("parts") or []
            fn_calls = [p["functionCall"] for p in parts if "functionCall" in p]
            if not fn_calls:
                text = "".join(str(p.get("text", "")) for p in parts).strip()
                if not text:
                    raise RuntimeError("Gemini returned empty response")
                return {
                    "mode": "khetmitra-gemini-3.5",
                    "reply": text,
                    "steps": all_steps,
                    "citations": all_citations,
                    "ui_actions": all_actions,
                    "tools_used": tools_used,
                    "kvk_escalated": kvk_escalated,
                }

            contents.append({"role": "model", "parts": parts})
            resp_parts: list[dict[str, Any]] = []
            for fc in fn_calls[:5]:
                t_name = str(fc.get("name") or "")
                t_args = fc.get("args") or {}
                exec_out = tool_runner(t_name, t_args)
                tools_used.append(t_name)
                if exec_out.get("step"):
                    all_steps.append(exec_out["step"])
                all_citations.extend(exec_out.get("citations") or [])
                all_actions.extend(exec_out.get("ui_actions") or [])
                if exec_out.get("kvk_escalated"):
                    kvk_escalated = True
                resp_parts.append({"functionResponse": {"name": t_name, "response": {"result": exec_out["result"]}}})
            contents.append({"role": "user", "parts": resp_parts})

    raise RuntimeError("Gemini KhetMitra exceeded max iterations")


def _execute_offline_sovereign(
    intent: str,
    cleaned_text: str,
    slots: dict[str, Any],
    ctx: dict[str, Any],
    is_en: bool,
    tool_runner: Any,
) -> dict[str, Any]:
    """Deterministic local fallback using exact `khetmitra_tools` when external LLMs are offline."""
    args_base = {
        "crop": slots.get("crop") or ctx["crop"],
        "area_ha": slots.get("area_ha") or ctx["area_ha"],
        "district": slots.get("district") or ctx["district"],
    }
    steps: list[VoiceThinkingStep] = []
    citations: list[VoiceToolCitation] = []
    ui_actions: list[VoiceUIAction] = []
    kvk_esc = False
    tools_used: list[str] = []

    def _run(name: str, args: dict[str, Any]) -> dict[str, Any]:
        nonlocal kvk_esc
        out = tool_runner(name, args)
        tools_used.append(name)
        if out.get("step"):
            steps.append(out["step"])
        citations.extend(out.get("citations") or [])
        ui_actions.extend(out.get("ui_actions") or [])
        if out.get("kvk_escalated"):
            kvk_esc = True
        return out["result"]

    switch_lang = _detect_language_switch_request(cleaned_text)
    if switch_lang:
        res = _run("execute_ui_command", {"command": "set_language", "language": switch_lang})
        saved = bool(res.get("persisted_to_profile"))
        if switch_lang == "en":
            reply = "Language switched to English" + (" and saved to your profile." if saved else ".")
        else:
            native = _LANG_DISPLAY_NAMES.get(switch_lang, switch_lang)
            reply = f"भाषा बदलकर {native} कर दी गई है" + (" और आपकी प्रोफ़ाइल में सहेज ली गई है।" if saved else "।")
    elif re.search(
        r"\b(?:open\s+fpo(?:\s+console|\s+ops)?|fpo\s+console)\b|एफपीओ\s+कंसोल\s+खोल",
        cleaned_text,
        re.IGNORECASE,
    ):
        _run("execute_ui_command", {"command": "open_fpo_console"})
        reply = (
            "Opening the FPO & Krishi Sakhi Operations Console now."
            if is_en
            else "FPO एवं कृषि सखी संचालन कंसोल अभी खोला जा रहा है।"
        )
    elif re.search(
        r"\b(?:open\s+(?:amrit\s+mati|organic\s+hub|future\s+page))\b|अमृत\s+माटी\s+खोल",
        cleaned_text,
        re.IGNORECASE,
    ):
        _run("execute_ui_command", {"command": "open_future_page"})
        reply = "Opening the Amrit Mati Organic Vision Hub now." if is_en else "अमृत माटी जैविक खेती हब अभी खोला जा रहा है।"
    elif intent == "get_fertilizer_plan":
        save_flag = any(k in cleaned_text.lower() for k in ("save", "सेव", "सुरक्षित"))
        res = _run("calculate_fertilizer_and_advisory", args_base | {"save_to_account": save_flag})
        reply = (
            f"For {res['area_ha']:.2f} hectares of {res['crop']} in {res['district']} ({res['recommended_variety']}), "
            f"apply {res['dap_bags_50kg']:.1f} bags (50 kg) DAP and {res['mop_bags_50kg']:.1f} bags MOP at sowing, "
            f"plus {res['urea_bags_45kg']:.1f} bags (45 kg) Urea in split irrigations."
            if is_en
            else f"{res['district']} में {res['area_ha']:.2f} हेक्टेयर {res['crop']} ({res['recommended_variety']}) के लिए बुवाई पर "
            f"{res['dap_bags_50kg']:.1f} बोरी डीएपी व {res['mop_bags_50kg']:.1f} बोरी पोटाश डालें। "
            f"कुल {res['urea_bags_45kg']:.1f} बोरी यूरिया 2 से 3 सिंचाई किश्तों में दें।"
        )
    elif intent in {"check_weather_spray", "check_irrigation"}:
        res = _run("get_live_weather_and_spray_check", {"district": args_base["district"], "crop": args_base["crop"]})
        if is_en:
            reply = (
                f"{res['district']} weather: {res['temp_c']}°C, wind {res['wind_kmh']:.1f} km/h, 48h rain chance {res['rain_prob_48h_pct']}%. "
                + ("Safe for spraying." if res["safe_to_spray"] else "Hold spraying now.")
            )
        else:
            reply = (
                f"{res['district']} मौसम: {res['temp_c']}°C, हवा {res['wind_kmh']:.1f} किमी/घंटा, 48 घंटे बारिश {res['rain_prob_48h_pct']}%। "
                + ("आज छिड़काव सुरक्षित है।" if res["safe_to_spray"] else "अभी स्प्रे रोकें।")
            )
    elif intent == "check_mandi_price":
        res = _run("get_mandi_prices_and_fpo_ledger", {"crop": args_base["crop"]})
        indicative = res.get("price_source") == "cacp_apmc_benchmark"
        if indicative:
            reply = (
                f"Indicative reference estimate for {res['crop']}: ₹{res['modal_inr_per_q']:.0f}/quintal "
                f"(MSP ₹{res['cacp_msp_inr_per_q']:.0f}/quintal). This is not a live quote."
                if is_en
                else f"{res['crop']} का संदर्भ अनुमान ₹{res['modal_inr_per_q']:.0f}/क्विंटल (एमएसपी ₹{res['cacp_msp_inr_per_q']:.0f}) है। यह वास्तविक मंडी भाव नहीं है।"
            )
        else:
            reply = (
                f"Modal mandi price for {res['crop']} at {res['market_hub']} is ₹{res['modal_inr_per_q']:.0f} per quintal (MSP ₹{res['cacp_msp_inr_per_q']:.0f} per quintal)."
                if is_en
                else f"{res['market_hub']} में {res['crop']} का मंडी भाव ₹{res['modal_inr_per_q']:.0f}/क्विंटल व एमएसपी ₹{res['cacp_msp_inr_per_q']:.0f}/क्विंटल है।"
            )
    elif intent == "diagnose_symptom":
        res = _run("diagnose_crop_symptom", {"symptoms_text": cleaned_text, "crop": args_base["crop"]})
        reply = (
            f"Likely issue ({round(res['confidence'] * 100, 1)}%): {res['title']}. {res['remedy']}"
            if is_en
            else f"संभावित समस्या ({round(res['confidence'] * 100, 1)}%): {res['title']}। {res['remedy']}"
        )
        if res["escalate_kvk"]:
            reply += (
                f" Call KVK Helpline {res['kvk_helpline']}."
                if is_en
                else f" केवीके हेल्पलाइन {res['kvk_helpline']} पर संपर्क करें।"
            )
    elif intent in {"plan_crop_profit", "organic_conversion"}:
        res = _run("compare_crops_and_organic_roi", args_base | {"include_seeds": True})
        pc = res["primary_crop"]
        reply = (
            f"{pc['crop'].title()} ({pc['area_ha']:.2f} hectares): conventional net profit ₹{pc['conventional_net_profit_inr']:,.0f}, organic total benefit ₹{pc['organic_total_benefit_inr']:,.0f} with PKVY ₹{pc['pkvy_subsidy_inr']:,.0f}."
            if is_en
            else f"{pc['crop']} ({pc['area_ha']:.2f} हेक्टेयर): सामान्य शुद्ध मुनाफा ₹{pc['conventional_net_profit_inr']:,.0f} व जैविक कुल लाभ (PKVY सहित) ₹{pc['organic_total_benefit_inr']:,.0f} है।"
        )
    elif intent == "log_field_event":
        low = cleaned_text.lower()
        code, t_en, t_hi = (
            ("voice_irrigation", "Irrigation Applied", "सिंचाई दर्ज")
            if any(k in low for k in ("sinchai", "paani", "irrigat", "सिंचाई"))
            else ("voice_fertilizer", "Fertilizer Applied", "उर्वरक दर्ज")
        )
        qty = ", ".join(slots.get("inputs_mentioned", [])) or cleaned_text[:80]
        res = _run(
            "log_field_action", {"action_code": code, "action_title": t_en if is_en else t_hi, "quantity_text": qty}
        )
        reply = (
            f"Recorded {res['action_title']} ({qty})."
            if is_en
            else f"{res['action_title']} ({qty}) खेत डायरी में दर्ज हो गया है।"
        )
    elif intent == "seed_variety_query":
        res = _run("compare_crops_and_organic_roi", args_base | {"include_seeds": True})
        top_v = (res.get("top_varieties") or [{}])[0]
        reply = (
            f"Top certified {args_base['crop']} variety: {top_v.get('name', 'HD-2967')} at ₹{top_v.get('subsidized_price_per_kg_inr', 24)}/kg."
            if is_en
            else f"{args_base['crop']} की प्रमुख प्रमाणित किस्म {top_v.get('name', 'HD-2967')} (₹{top_v.get('subsidized_price_per_kg_inr', 24)}/किग्रा) उपलब्ध है।"
        )
    else:
        if ctx["authenticated"] and ctx["season_summary"]:
            res = _run("get_plot_season_tasks", {})
            pcount = len(res.get("pending_actions") or [])
            reply = (
                f"Namaste {ctx['farmer_name']}! Your plot {ctx['active_plot'].plot_name} has {pcount} active seasonal actions. Ask me to calculate NPK, check mandi rates, or log today's task."
                if is_en
                else f"नमस्ते {ctx['farmer_name']} जी! आपके {ctx['active_plot'].plot_name} खेत में {pcount} सक्रिय कार्य हैं। खाद गणना, मंडी भाव या डायरी एंट्री के लिए बोलें।"
            )
        else:
            reply = (
                "Namaste! KhetMitra can calculate fertilizer doses, analyze your farm plots, check live mandi prices, diagnose leaf symptoms, log tasks, and control tabs."
                if is_en
                else "नमस्ते! खेतमित्र आपकी खाद मात्रा, प्लॉट कार्य, मंडी भाव, फसल रोग जांच और खेत डायरी स्वचालित संभाल सकता है।"
            )

    return {
        "mode": "khetmitra-nlu",
        "reply": reply,
        "steps": steps,
        "citations": citations,
        "ui_actions": ui_actions,
        "tools_used": tools_used,
        "kvk_escalated": kvk_esc,
    }


def _should_use_cloud_llm() -> bool:
    return os.getenv("ENABLE_KHETMITRA_LLM", "true").lower() == "true" and bool(
        os.getenv("GROQ_API_KEY", "").strip() or os.getenv("GEMINI_API_KEY", "").strip()
    )


async def run_voice_agent(
    req: VoiceChatRequest,
    nlu: VoiceNLUService,
    voice_store: VoiceInteractionStore | None,
    farmer_store: FarmerAuthStore,
    fpo_store: FPORecordsStore | None,
    translation_store: TranslationCacheStore | None,
    district_model: DistrictSoilModel | None = None,
    ml_model: ResidualMLModel | None = None,
    yield_model: YieldModel | None = None,
    farmer_profile: FarmerProfile | None = None,
) -> VoiceChatResponse:
    """Orchestrate KhetMitra: Context Hydration -> Multi-Step Tool Loop -> Speech & UI Sync."""
    t0 = time.perf_counter()
    session_id = (req.session_id or "default")[:64]
    analyzed = nlu.analyze(req.transcript)
    intent = analyzed["intent"]
    slots = analyzed["slots"]
    cleaned = analyzed["cleaned_transcript"]

    base_lang = req.language or (farmer_profile.preferred_language if farmer_profile else None) or "hi"
    # Auto-adapt response & TTS voice to Hindi when user writes/speaks Devanagari on an English UI screen
    devanagari_chars = sum(1 for ch in cleaned if "\u0900" <= ch <= "\u097f")
    effective_lang = "hi" if (base_lang == "en" and devanagari_chars >= 4) else base_lang
    is_en = effective_lang == "en"

    ctx = hydrate_farmer_context(
        farmer_profile,
        req.context,
        farmer_store,
        nlu,
        district_model,
        fpo_store=fpo_store,
    )

    # Early-Stage Farming Domain Guardrail: block off-topic non-agricultural questions
    # immediately before any cloud LLM inference or tool execution.
    has_session_turns = bool(
        farmer_profile and voice_store and voice_store.has_active_session_turns(session_id, farmer_profile.id)
    )
    is_allowed, guardrail_reason = evaluate_farming_domain_guardrail(
        req.transcript,
        analyzed,
        has_session_turns=has_session_turns,
    )
    if not is_allowed:
        refusal_text = (
            "We can't answer non-farming questions here. KhetMitra only assists with agriculture — crops, soil health, fertilizers, irrigation, weather sprays, pests, mandi prices, and your farm plots."
            if is_en
            else "माफ़ कीजिए, हम गैर-कृषि प्रश्नों का उत्तर नहीं दे सकते। खेतमित्र केवल खेती-किसानी — फसल, मिट्टी जांच, खाद, सिंचाई, मौसम, रोग उपचार, मंडी भाव और आपके प्लॉट कार्यों में सहायता के लिए है।"
        )
        sample_prompts = (
            ["Calculate 1 hectare wheat fertilizer dose", "Check today mandi rate & MSP", "Show today's plot tasks"]
            if is_en
            else ["1 हेक्टेयर गेहूं की खाद बताएं", "आज का मंडी भाव देखें", "आज मेरे प्लॉट के जरूरी काम दिखाएं"]
        )
        if effective_lang not in {"en", "hi"} and effective_lang in SUPPORTED_LANG_CODES:
            try:
                tr_req = {
                    "refusal": refusal_text,
                    **{f"fp_{idx}": txt for idx, txt in enumerate(sample_prompts)},
                }
                tr_res = await translate_batch(
                    TranslateRequest(texts=tr_req, target_lang=effective_lang),  # type: ignore[arg-type]
                    translation_store,
                )
                if tr_res.translations:
                    refusal_text = tr_res.translations.get("refusal", refusal_text)
                    sample_prompts = [
                        tr_res.translations.get(f"fp_{idx}", txt) for idx, txt in enumerate(sample_prompts)
                    ]
            except Exception as exc:
                logger.warning("Regional guardrail translation fallback: %s", exc)

        refusal_audio: str | None = None
        if req.include_audio:
            try:
                mp3_bytes = await synthesize_neural_speech(text=refusal_text, lang=effective_lang)
                refusal_audio = base64.b64encode(mp3_bytes).decode("ascii")
            except Exception as exc:
                logger.warning("Guardrail TTS synthesis skipped (%s)", exc)

        blocked_step = VoiceThinkingStep(
            tool_name="domain_guardrail",
            status="skipped",
            detail=f"Blocked non-farming query ({guardrail_reason})",
        )
        interaction_id = (
            voice_store.save_interaction(
                farmer_id=farmer_profile.id if farmer_profile else None,
                session_id=session_id,
                raw_transcript=req.raw_transcript or req.transcript,
                cleaned_transcript=cleaned,
                asr_provider=req.asr_provider or "text-or-webspeech",
                intent="off_topic_blocked",
                intent_confidence=1.0,
                slots={"guardrail_reason": guardrail_reason},
                reply_text=refusal_text,
                language=effective_lang,
                kvk_escalated=False,
            )
            if farmer_profile and voice_store
            else None
        )
        return VoiceChatResponse(
            interaction_id=interaction_id,
            session_id=session_id,
            agent_mode="khetmitra-guardrail",
            intent="off_topic_blocked",
            intent_confidence=1.0,
            cleaned_transcript=cleaned,
            slots={"guardrail_reason": guardrail_reason},
            repairs=analyzed["repairs"],
            reply_text=refusal_text,
            reply_language=effective_lang,
            audio_base64=refusal_audio,
            audio_mime="audio/mpeg",
            steps=[blocked_step],
            citations=[],
            ui_actions=[],
            follow_up_prompts=sample_prompts,
            guardrail_blocked=True,
            kvk_escalated=False,
            kvk_helpline=None,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
    # Never ask an LLM or calculator to guess a locally variable unit, or
    # substitute an old/default plot for a visibly invalid area.
    area_error = slots.get("area_error")
    if (
        not area_error
        and "area_ha" not in slots
        and (req.context.area_confirmation_required or validate_hectares(ctx["area_ha"]) is None)
    ):
        area_error = "range"
    if area_error:
        reply = area_message(effective_lang, area_error)
        audio = None
        if req.include_audio:
            try:
                audio = base64.b64encode(await synthesize_neural_speech(text=reply, lang=effective_lang)).decode(
                    "ascii"
                )
            except Exception:
                logger.warning("Area-confirmation speech unavailable")
        return VoiceChatResponse(
            session_id=session_id,
            agent_mode="khetmitra-area-confirmation",
            intent=intent,
            intent_confidence=analyzed["intent_confidence"],
            cleaned_transcript=cleaned,
            slots=slots,
            repairs=analyzed["repairs"],
            reply_text=reply,
            reply_language=effective_lang,
            audio_base64=audio,
            steps=[VoiceThinkingStep(tool_name="land_area_confirmation", status="skipped", detail=area_error)],
            citations=[],
            ui_actions=[],
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
        )
    # Apply explicit spoken slots cleanly on top of current context without clobbering plots
    if slots.get("crop"):
        ctx["crop"] = slots["crop"]
    if slots.get("area_ha"):
        ctx["area_ha"] = slots["area_ha"]
    if slots.get("district"):
        ctx["district"] = slots["district"]
        dmeta = slots.get("district_meta") or {}
        if dmeta.get("lat"):
            ctx["lat"] = float(dmeta["lat"])
            ctx["lon"] = float(dmeta["lon"])

    repairs_note = ", ".join(f"{r.raw_token}->{r.repaired_token}" for r in analyzed["repairs"])

    def _tool_runner(t_name: str, t_args: dict[str, Any]) -> dict[str, Any]:
        # A cloud tool may not replace an explicitly parsed, confirmed area.
        if (
            t_name in {"create_farm_plot", "calculate_fertilizer_and_advisory", "compare_crops_and_organic_roi"}
            and "area_ha" in slots
        ):
            t_args = {**t_args, "area_ha": slots["area_ha"]}
        return execute_khetmitra_tool(
            t_name,
            t_args,
            ctx=ctx,
            profile=farmer_profile,
            lang="en" if is_en else "hi",
            nlu=nlu,
            farmer_store=farmer_store,
            fpo_store=fpo_store,
            district_model=district_model,
            ml_model=ml_model,
            yield_model=yield_model,
        )

    agent_out: dict[str, Any] | None = None
    if _should_use_cloud_llm():
        sys_prompt = _build_khetmitra_system_prompt(ctx, effective_lang, repairs_note)
        history = (
            voice_store.get_session_history(
                session_id=session_id,
                farmer_id=farmer_profile.id,
                limit=4,
            )
            if farmer_profile and voice_store
            else []
        )
        for runner_fn in (_run_groq_khetmitra_loop, _run_gemini_khetmitra_loop):
            try:
                agent_out = await runner_fn(sys_prompt, history, cleaned, _tool_runner)
                break
            except DatabaseUnavailable:
                # Do not rerun a tool workflow that may already have attempted a write.
                raise
            except Exception as exc:
                logger.warning("KhetMitra cloud LLM fallback (%s): %s", runner_fn.__name__, exc)

    if agent_out is None:
        agent_out = _execute_offline_sovereign(intent, cleaned, slots, ctx, is_en, _tool_runner)

    # If execute_ui_command(set_language) ran during this turn, immediately adapt response & TTS language
    for act in agent_out.get("ui_actions") or []:
        if act.action == "set_language":
            switched_lang = normalize_supported_lang(str((act.payload or {}).get("language", "")))
            if switched_lang:
                effective_lang = switched_lang
                is_en = effective_lang == "en"

    # Strip raw Markdown emphasis characters so UI & TTS speech stay crisp and natural
    reply = re.sub(r"[*_`#]+", "", str(agent_out["reply"])).strip()
    already_saved = any(
        c.tool_name == "fertilizer_calculator" and c.data.get("saved_id") for c in agent_out["citations"]
    )
    follow_ups = _suggest_followups(agent_out["tools_used"], ctx, effective_lang, already_saved=already_saved)

    if effective_lang not in {"en", "hi"} and effective_lang in SUPPORTED_LANG_CODES:
        try:
            tr_batch_texts = {
                "reply": reply,
                **{f"fu_{idx}": fp for idx, fp in enumerate(follow_ups)},
            }
            tr_res = await translate_batch(
                TranslateRequest(texts=tr_batch_texts, target_lang=effective_lang),  # type: ignore[arg-type]
                None,
            )
            if tr_res.translations:
                reply = tr_res.translations.get("reply", reply)
                follow_ups = [tr_res.translations.get(f"fu_{idx}", fp) for idx, fp in enumerate(follow_ups)]
        except Exception as exc:
            logger.warning("Regional reply translation fallback to Hindi: %s", exc)

    audio_b64: str | None = None
    if req.include_audio:
        try:
            mp3_bytes = await synthesize_neural_speech(text=reply, lang=effective_lang)
            audio_b64 = base64.b64encode(mp3_bytes).decode("ascii")
        except Exception as exc:
            logger.warning("Edge TTS synthesis skipped offline (%s)", exc)

    soil_dump = ctx["soil"].model_dump(exclude_none=True) if hasattr(ctx.get("soil"), "model_dump") else ctx.get("soil")
    serializable_slots = {
        "crop": ctx["crop"],
        "area_ha": ctx["area_ha"],
        "district": ctx["district"],
        "zone": ctx["zone"],
        "lat": ctx["lat"],
        "lon": ctx["lon"],
        "soil": soil_dump,
        "inputs_mentioned": slots.get("inputs_mentioned", []),
        "tools_used": agent_out["tools_used"],
    }

    steps: list[VoiceThinkingStep] = list(agent_out["steps"])
    if farmer_profile:
        steps.insert(
            0, VoiceThinkingStep(tool_name="profile_memory", status="done", detail=f"{farmer_profile.full_name} synced")
        )

    ui_actions = _dedupe_ui_actions(list(agent_out["ui_actions"]))
    kvk_esc = bool(agent_out["kvk_escalated"])

    interaction_id = (
        voice_store.save_interaction(
            farmer_id=farmer_profile.id if farmer_profile else None,
            session_id=session_id,
            raw_transcript=req.raw_transcript or req.transcript,
            cleaned_transcript=cleaned,
            asr_provider=req.asr_provider or "text-or-webspeech",
            intent=intent,
            intent_confidence=analyzed["intent_confidence"],
            slots=serializable_slots,
            reply_text=reply,
            language=effective_lang,
            kvk_escalated=kvk_esc,
        )
        if farmer_profile and voice_store
        else None
    )

    return VoiceChatResponse(
        interaction_id=interaction_id,
        session_id=session_id,
        agent_mode=agent_out["mode"],
        intent=intent,
        intent_confidence=analyzed["intent_confidence"],
        cleaned_transcript=cleaned,
        slots=serializable_slots,
        repairs=analyzed["repairs"],
        reply_text=reply,
        reply_language=effective_lang,
        audio_base64=audio_b64,
        audio_mime="audio/mpeg",
        steps=steps,
        citations=agent_out["citations"],
        ui_actions=ui_actions,
        follow_up_prompts=follow_ups,
        kvk_escalated=kvk_esc,
        kvk_helpline=nlu.kvk_helpline if kvk_esc else None,
        latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
    )


def get_voice_briefing_sync(
    lang: str | None,
    ui_ctx: VoiceContextSnapshot,
    nlu: VoiceNLUService,
    farmer_store: FarmerAuthStore,
    district_model: DistrictSoilModel | None,
    farmer_profile: FarmerProfile | None,
    fpo_store: FPORecordsStore | None = None,
) -> VoiceBriefingResponse:
    """Wrapper exposed to `/api/v1/voice/briefing` synchronous callers."""
    effective_lang = (
        normalize_supported_lang(lang) or (farmer_profile.preferred_language if farmer_profile else None) or "hi"
    )
    return build_khetmitra_briefing(
        effective_lang, farmer_profile, ui_ctx, farmer_store, nlu, district_model, fpo_store=fpo_store
    )


async def get_voice_briefing_async(
    lang: str | None,
    ui_ctx: VoiceContextSnapshot,
    nlu: VoiceNLUService,
    farmer_store: FarmerAuthStore,
    fpo_store: FPORecordsStore | None,
    translation_store: TranslationCacheStore | None,
    district_model: DistrictSoilModel | None,
    farmer_profile: FarmerProfile | None,
) -> VoiceBriefingResponse:
    """Async briefing wrapper with profile language fallback & regional translation."""
    effective_lang = (
        normalize_supported_lang(lang) or (farmer_profile.preferred_language if farmer_profile else None) or "hi"
    )
    briefing = build_khetmitra_briefing(
        effective_lang, farmer_profile, ui_ctx, farmer_store, nlu, district_model, fpo_store=fpo_store
    )
    if effective_lang not in {"en", "hi"} and effective_lang in SUPPORTED_LANG_CODES:
        try:
            texts: dict[str, str] = {"greeting": briefing.greeting}
            if briefing.active_plot_summary:
                texts["plot_summary"] = briefing.active_plot_summary
            for idx, item in enumerate(briefing.suggested_prompts):
                if item.get("label"):
                    texts[f"lbl_{idx}"] = item["label"]
                if item.get("query"):
                    texts[f"qry_{idx}"] = item["query"]
            tr_res = await translate_batch(
                TranslateRequest(texts=texts, target_lang=effective_lang),  # type: ignore[arg-type]
                None,
            )
            tr = tr_res.translations or {}
            if tr:
                briefing.greeting = tr.get("greeting", briefing.greeting)
                if briefing.active_plot_summary:
                    briefing.active_plot_summary = tr.get("plot_summary", briefing.active_plot_summary)
                for idx, item in enumerate(briefing.suggested_prompts):
                    if f"lbl_{idx}" in tr:
                        item["label"] = tr[f"lbl_{idx}"]
                    if f"qry_{idx}" in tr:
                        item["query"] = tr[f"qry_{idx}"]
        except Exception as exc:
            logger.warning("Regional briefing translation fallback: %s", exc)
    return briefing
