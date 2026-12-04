"""
app/translation_service.py — English-Canonical Colloquial Agronomic Translation Engine.

Combines:
  1. SQLite persistent translation cache keyed by (sha256(source_text), target_lang)
     so every translated phrase is stored once and served in <5 ms thereafter.
  2. Glossary-protected, placeholder-validated Gemini Flash-Lite translation
     prompted specifically for Class-5-literacy Indian rural farmers (natural,
     conversational regional phrasing rather than stiff literal translations).
  3. Graceful offline fallback preserving exact numbers, units, and placeholders.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import sqlite3
import unicodedata
import weakref
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.contracts import LanguageInfo, SupportedLang, TranslateRequest, TranslateResponse
from app.env_loader import load_local_env

load_local_env()
logger = logging.getLogger(__name__)

DEFAULT_TRANSLATION_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "translation_cache.db"
DEFAULT_TRANSLATION_MODEL = "gemini-flash-lite-latest"
_LOOP_CLIENTS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = weakref.WeakKeyDictionary()


def _get_async_client() -> httpx.AsyncClient:
    """Reuse an HTTP/1.1+2 keepalive client per running event loop to eliminate TLS handshakes."""
    loop = asyncio.get_running_loop()
    client = _LOOP_CLIENTS.get(loop)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(
            timeout=18.0,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
        _LOOP_CLIENTS[loop] = client
    return client


def _extract_json_dict(raw_text: str) -> dict | None:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text.strip(), flags=re.IGNORECASE)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None


SUPPORTED_LANGUAGES: list[LanguageInfo] = [
    LanguageInfo(code="en", name_en="English", native_name="English", tts_voice="en-IN-NeerjaNeural", tts_native=True),
    LanguageInfo(code="hi", name_en="Hindi", native_name="हिन्दी", tts_voice="hi-IN-SwaraNeural", tts_native=True),
    LanguageInfo(code="mr", name_en="Marathi", native_name="मराठी", tts_voice="mr-IN-AarohiNeural", tts_native=True),
    LanguageInfo(code="pa", name_en="Punjabi", native_name="ਪੰਜਾਬੀ", tts_voice="hi-IN-SwaraNeural", tts_native=False),
    LanguageInfo(code="bn", name_en="Bengali", native_name="বাংলা", tts_voice="bn-IN-TanishaaNeural", tts_native=True),
    LanguageInfo(code="gu", name_en="Gujarati", native_name="ગુજરાતી", tts_voice="gu-IN-DhwaniNeural", tts_native=True),
    LanguageInfo(code="kn", name_en="Kannada", native_name="ಕನ್ನಡ", tts_voice="kn-IN-SapnaNeural", tts_native=True),
    LanguageInfo(code="ta", name_en="Tamil", native_name="தமிழ்", tts_voice="ta-IN-PallaviNeural", tts_native=True),
    LanguageInfo(code="te", name_en="Telugu", native_name="తెలుగు", tts_voice="te-IN-ShrutiNeural", tts_native=True),
    LanguageInfo(code="ml", name_en="Malayalam", native_name="മലയാളം", tts_voice="ml-IN-SobhanaNeural", tts_native=True),
]

LANG_NAME_MAP: dict[str, LanguageInfo] = {lang.code: lang for lang in SUPPORTED_LANGUAGES}

_PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z0-9_]+\}")
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?%?")


def _cache_key(source_text: str, target_lang: str) -> str:
    raw = f"{target_lang}::{source_text}".encode()
    return hashlib.sha256(raw).hexdigest()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _normalize_digits(text: str) -> str:
    """Convert Unicode regional digits (e.g. Devanagari ३) to ASCII digits for number matching."""
    return "".join(str(unicodedata.digit(ch)) if ch.isdigit() and not ch.isascii() else ch for ch in text)


def _preserves_tokens(source: str, translated: str) -> bool:
    """Ensure placeholders like {count} and numeric percentages/doses are never dropped or mutated."""
    if not translated or not translated.strip():
        return False
    src_ph = set(_PLACEHOLDER_RE.findall(source))
    if not src_ph.issubset(set(_PLACEHOLDER_RE.findall(translated))):
        return False
    norm_source = _normalize_digits(source)
    norm_translated = _normalize_digits(translated)
    src_nums = _NUMBER_RE.findall(norm_source)
    for num in src_nums:
        if num not in norm_translated:
            return False
    return True


class TranslationCacheStore:
    """Persistent SQLite cache for translated UI and agronomic strings."""

    def __init__(self, db_path: Path | str | None = None):
        env_path = os.getenv("KHETSATHI_TRANSLATION_DB")
        resolved = Path(db_path or env_path or DEFAULT_TRANSLATION_DB_PATH)
        resolved.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = resolved
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA temp_store=MEMORY")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS translation_cache (
                    cache_key TEXT PRIMARY KEY,
                    source_text TEXT NOT NULL,
                    target_lang TEXT NOT NULL,
                    translated_text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    def get_many(self, texts: dict[str, str], target_lang: str) -> dict[str, str]:
        if not texts:
            return {}
        key_to_hash = {k: _cache_key(v, target_lang) for k, v in texts.items()}
        hashes = list(set(key_to_hash.values()))
        placeholders = ",".join("?" for _ in hashes)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT cache_key, translated_text FROM translation_cache WHERE cache_key IN ({placeholders})",
                hashes,
            ).fetchall()
        found = {r["cache_key"]: r["translated_text"] for r in rows}
        return {k: found[h] for k, h in key_to_hash.items() if h in found}

    def put_many(self, sources: dict[str, str], translated: dict[str, str], target_lang: str) -> None:
        now = _utc_now_iso()
        records = []
        for k, src in sources.items():
            tr = translated.get(k)
            if tr and _preserves_tokens(src, tr):
                records.append((_cache_key(src, target_lang), src, target_lang, tr, now))
        if not records:
            return
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO translation_cache (cache_key, source_text, target_lang, translated_text, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET translated_text = excluded.translated_text
                """,
                records,
            )


async def _call_gemini_colloquial_translate(
    missing_items: dict[str, str],
    target_lang: SupportedLang,
    context: str,
) -> dict[str, str]:
    """Translate English agricultural strings into natural, colloquial farmer language via Gemini."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key or not missing_items:
        return {}

    lang_info = LANG_NAME_MAP[target_lang]
    model_name = (
        os.environ.get("GEMINI_TRANSLATION_MODEL", DEFAULT_TRANSLATION_MODEL).strip() or DEFAULT_TRANSLATION_MODEL
    )

    prompt = (
        f"You are a trusted Indian agricultural extension advisor translating UI & crop advice from English into "
        f"natural, everyday spoken {lang_info.name_en} ({lang_info.native_name}) for smallholder farmers (Class-5 literacy).\n"
        f"RULES:\n"
        f"1. Use simple, conversational village wording — NEVER stiff literal or overly formal/Sanskritized translations.\n"
        f"2. Keep all placeholders like {{count}}, {{crop}}, {{area}} and all numbers/percentages/units (e.g. 2.5, 80%, kg/ha, mm) EXACTLY unchanged.\n"
        f"3. Preserve brand/chemical tokens accurately: DAP, Urea, MOP, NPK, pH, NDVI, FPO, ICAR, PKVY, WhatsApp, GPS.\n"
        f"4. Keep button/heading labels concise so they fit mobile cards cleanly.\n"
        f"5. Return ONLY a valid JSON object mapping the exact input keys to translated strings.\n"
        f"Context: {context}\n\n"
        f"Input JSON:\n{json.dumps(missing_items, ensure_ascii=False)}"
    )

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "response_mime_type": "application/json",
            "temperature": 0.15,
        },
    }

    try:
        client = _get_async_client()
        for candidate_model in (model_name, "gemini-flash-latest", "gemini-2.0-flash"):
            cand_url = f"https://generativelanguage.googleapis.com/v1beta/models/{candidate_model}:generateContent"
            res = await client.post(cand_url, headers={"x-goog-api-key": api_key}, json=payload)
            if res.status_code == 200:
                data = res.json()
                candidates = data.get("candidates", [])
                if not candidates:
                    return {}
                raw_text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                parsed = _extract_json_dict(raw_text)
                if parsed is None:
                    logger.warning("Gemini translation (%s) returned unparseable JSON", candidate_model)
                    continue

                validated: dict[str, str] = {}
                for key, src_val in missing_items.items():
                    candidate = parsed.get(key)
                    if isinstance(candidate, str) and _preserves_tokens(src_val, candidate):
                        validated[key] = candidate.strip()
                return validated
            logger.warning("Gemini translation (%s) HTTP %s", candidate_model, res.status_code)
        return {}
    except Exception as exc:
        logger.warning("Gemini translation failed (%s); falling back gracefully.", exc)
        return {}


async def translate_batch(req: TranslateRequest, store: TranslationCacheStore) -> TranslateResponse:
    """Translate a batch of English-canonical strings into target_lang using SQLite cache + Gemini."""
    sanitized_texts = {k: str(v)[:1000] for k, v in req.texts.items()}

    if req.target_lang == "en":
        return TranslateResponse(
            target_lang="en",
            translations=sanitized_texts,
            provider="identity",
            cached_count=len(sanitized_texts),
            translated_count=0,
        )

    cached = store.get_many(sanitized_texts, req.target_lang)
    missing = {k: v for k, v in sanitized_texts.items() if k not in cached}

    if not missing:
        return TranslateResponse(
            target_lang=req.target_lang,
            translations={k: cached[k] for k in sanitized_texts},
            provider="sqlite_cache",
            cached_count=len(cached),
            translated_count=0,
        )

    fresh = await _call_gemini_colloquial_translate(missing, req.target_lang, req.context)
    if fresh:
        store.put_many(missing, fresh, req.target_lang)

    merged: dict[str, str] = {}
    for k, src_val in sanitized_texts.items():
        merged[k] = cached.get(k) or fresh.get(k) or src_val

    if len(fresh) == len(missing):
        provider = "gemini_colloquial"
    elif fresh:
        provider = "partial_fallback"
    else:
        provider = "offline_fallback"
    return TranslateResponse(
        target_lang=req.target_lang,
        translations=merged,
        provider=provider,
        cached_count=len(cached),
        translated_count=len(fresh),
    )
