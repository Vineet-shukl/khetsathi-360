"""
app/khetmitra_tools.py — KhetMitra (खेतमित्र) Personal Context Hydrator & Executable Platform Tools.

Connects the agentic LLM reasoning loop directly to real farmer database state,
saved plots, season phenology analytics, Soil Health Cards, ICAR/Residual ML/FAO-56,
mandi/FPO ledgers, crop diagnostics, organic economics, and live frontend UI automation.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.baseline_engine import (
    CROPS,
    ZONES,
    compute_baseline_npk_ha,
    convert_to_bags,
    evaluate_soil_alerts,
    resolve_soil,
)
from app.contracts import (
    AdvisoryRequest,
    CropId,
    FarmerPlot,
    FarmerPlotCreate,
    FarmerProfile,
    FarmerProfileUpdate,
    FPOAssimilationEventCreate,
    IrrigationId,
    PlotActionLogCreate,
    PlotSeasonStartRequest,
    SavedAdvisoryCreate,
    VoiceBriefingResponse,
    VoiceContextSnapshot,
    VoiceThinkingStep,
    VoiceToolCitation,
    VoiceUIAction,
    ZoneId,
)
from app.deployment_mode import legacy_fpo_operations_enabled
from app.district_soil_model import STATE_TO_ZONE, DistrictSoilModel
from app.farmer_auth_service import FarmerAuthStore
from app.fpo_records_service import FPORecordsStore
from app.land_area import area_message, validate_hectares
from app.mandi_service import get_benchmark_mandi_prices, get_cluster_modal_price_map, get_live_mandi_prices
from app.ml_residual import ResidualMLModel
from app.organic_engine import calculate_organic_advisory
from app.season_analytics_service import build_plot_season_report, validate_sowing_date
from app.seed_store_service import get_certified_seed_varieties, get_nearby_government_seed_stores
from app.voice_nlu_service import VoiceNLUService
from app.weather_service import fetch_live_weather
from app.yield_model import YieldModel

logger = logging.getLogger(__name__)
ARTIFACTS_DIR = Path(__file__).resolve().parent.parent / "artifacts"

SUPPORTED_LANG_CODES: tuple[str, ...] = ("en", "hi", "mr", "bn", "gu", "kn", "ml", "ta", "te", "pa")

_LANG_ALIAS_MAP: dict[str, str] = {
    "en": "en",
    "en-in": "en",
    "en-us": "en",
    "english": "en",
    "angreji": "en",
    "angrezi": "en",
    "अंग्रेजी": "en",
    "अंग्रेज़ी": "en",
    "इंग्लिश": "en",
    "hi": "hi",
    "hi-in": "hi",
    "hindi": "hi",
    "hindee": "hi",
    "हिन्दी": "hi",
    "हिंदी": "hi",
    "mr": "mr",
    "mr-in": "mr",
    "marathi": "mr",
    "मराठी": "mr",
    "pa": "pa",
    "pa-in": "pa",
    "punjabi": "pa",
    "panjabi": "pa",
    "पंजाबी": "pa",
    "ਪੰਜਾਬੀ": "pa",
    "bn": "bn",
    "bn-in": "bn",
    "bengali": "bn",
    "bangla": "bn",
    "बंगाली": "bn",
    "बांग्ला": "bn",
    "বাংলা": "bn",
    "gu": "gu",
    "gu-in": "gu",
    "gujarati": "gu",
    "gujrati": "gu",
    "गुजराती": "gu",
    "ગુજરાતી": "gu",
    "kn": "kn",
    "kn-in": "kn",
    "kannada": "kn",
    "kanada": "kn",
    "कन्नड़": "kn",
    "कन्नड": "kn",
    "ಕನ್ನಡ": "kn",
    "ta": "ta",
    "ta-in": "ta",
    "tamil": "ta",
    "तमिल": "ta",
    "தமிழ்": "ta",
    "te": "te",
    "te-in": "te",
    "telugu": "te",
    "telgu": "te",
    "तेलुगु": "te",
    "तेलुगू": "te",
    "తెలుగు": "te",
    "ml": "ml",
    "ml-in": "ml",
    "malayalam": "ml",
    "मलयालम": "ml",
    "മലയാളം": "ml",
}


def normalize_supported_lang(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = str(raw).strip().lower()
    if cleaned in SUPPORTED_LANG_CODES:
        return cleaned
    if cleaned in _LANG_ALIAS_MAP:
        return _LANG_ALIAS_MAP[cleaned]
    short = cleaned.split("-", 1)[0].split("_", 1)[0]
    if short in SUPPORTED_LANG_CODES:
        return short
    return _LANG_ALIAS_MAP.get(short)


# ---------------------------------------------------------------------------
# OpenAI / Groq / Gemini Compatible Tool Definitions
# ---------------------------------------------------------------------------
KHETMITRA_TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_farmer_profile_and_plots",
            "description": "Inspect the signed-in farmer's personal profile, all saved farm plots, Soil Health Cards, active plot, and recent saved advisories.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "switch_active_plot",
            "description": "Switch the farmer's active plot by plot ID, plot name, crop, or village, and sync the dashboard UI.",
            "parameters": {
                "type": "object",
                "properties": {
                    "plot_query": {"type": "string", "description": "Plot ID, plot name, crop, or village to match."}
                },
                "required": ["plot_query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_farm_plot",
            "description": "Create and activate a new farm plot in the signed-in farmer's database account.",
            "parameters": {
                "type": "object",
                "properties": {
                    "plot_name": {"type": "string"},
                    "crop": {"type": "string", "description": "wheat, rice, maize, mustard, gram, or sugarcane"},
                    "area_ha": {
                        "type": "number",
                        "description": "Confirmed area in hectares (0.1–100); never guess a local bigha conversion",
                    },
                    "district": {"type": "string"},
                    "village": {"type": "string"},
                    "irrigation": {"type": "string", "description": "tubewell, canal, or rainfed"},
                    "sowing_date": {"type": "string", "description": "Optional YYYY-MM-DD sowing date"},
                },
                "required": ["plot_name", "crop", "area_ha", "district"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_plot_season_tasks",
            "description": "Fetch crop growth stage (days after sowing, GDD, water deficit) and urgent recommended field tasks for a plot.",
            "parameters": {
                "type": "object",
                "properties": {
                    "plot_id": {"type": "integer"},
                    "refresh_weather": {"type": "boolean"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_or_update_plot_season",
            "description": "Set or update sowing date (YYYY-MM-DD) for the active/specified plot to start tracking live weather and crop stage tasks.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sowing_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "crop": {"type": "string"},
                    "plot_id": {"type": "integer"},
                },
                "required": ["sowing_date"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "log_field_action",
            "description": "Persist a completed farming activity (irrigation, fertilizer application, sowing, spray) to the farmer's cloud diary.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action_code": {
                        "type": "string",
                        "description": "e.g. voice_irrigation, voice_fertilizer, voice_spray, voice_sowing",
                    },
                    "action_title": {"type": "string"},
                    "quantity_text": {"type": "string"},
                    "notes": {"type": "string"},
                    "plot_id": {"type": "integer"},
                },
                "required": ["action_code", "action_title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_fertilizer_and_advisory",
            "description": "Run hybrid ICAR + Residual ML + Live Weather NPK bag & irrigation plan. Can also save the generated advisory into the farmer's database history and run the dashboard calculator.",
            "parameters": {
                "type": "object",
                "properties": {
                    "crop": {"type": "string"},
                    "area_ha": {"type": "number"},
                    "district": {"type": "string"},
                    "save_to_account": {"type": "boolean"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_live_weather_and_spray_check",
            "description": "Check live temperature, wind speed, 48h rain probability, FAO-56 ETc, and whether spraying pesticides or Urea is safe right now.",
            "parameters": {
                "type": "object",
                "properties": {
                    "district": {"type": "string"},
                    "crop": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_mandi_prices_and_fpo_ledger",
            "description": "Get live mandi modal/min/max prices, official CACP MSP, and FPO member aggregation/lot status from the FPO ledger.",
            "parameters": {
                "type": "object",
                "properties": {
                    "crop": {"type": "string"},
                    "status_filter": {
                        "type": "string",
                        "description": "optional: ready_to_sell, growing, low_n, verified_shc, dispatched",
                    },
                    "search": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "diagnose_crop_symptom",
            "description": "Diagnose crop yellowing, spots, pests, wilt, or abiotic stress using the ICAR symptom ML classifier and plot Soil Health Card readings, plus KVK safety triage.",
            "parameters": {
                "type": "object",
                "properties": {
                    "symptoms_text": {"type": "string"},
                    "crop": {"type": "string"},
                    "log_fpo_alert": {"type": "boolean"},
                },
                "required": ["symptoms_text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_crops_and_organic_roi",
            "description": "Compare conventional ROI vs organic conversion economics (with PKVY subsidies) or compare two candidate crops for net income, yield, and certified seeds.",
            "parameters": {
                "type": "object",
                "properties": {
                    "crop": {"type": "string"},
                    "compare_with_crop": {"type": "string"},
                    "area_ha": {"type": "number"},
                    "district": {"type": "string"},
                    "include_seeds": {"type": "boolean"},
                },
                "required": ["crop"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "execute_ui_command",
            "description": "Control the KhetSathi web interface on the user's screen (switch views like soil-lab/seeds-stores/machinery-plan/organic-hub/satellite-radar/agronomist-lab/fpo, open /fpo FPO Operations Console, switch language and persist user preference, print advisory slip, or open account login).",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "One of: switch_tab_fpo, switch_tab_my_farm, open_soil_lab, open_seeds_stores, open_machinery_plan, open_organic_hub, open_satellite_radar, open_agronomist_lab, open_future_page, open_fpo_console, open_auth, print_slip, set_language",
                    },
                    "language": {
                        "type": "string",
                        "description": "One of: en, hi, mr, pa, bn, gu, kn, ta, te, ml (used when command='set_language')",
                    },
                },
                "required": ["command"],
            },
        },
    },
]


def _ist_greeting(lang: str, name: str | None) -> str:
    ist_hour = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).hour
    if lang == "en":
        tod = "Good morning" if ist_hour < 12 else ("Good afternoon" if ist_hour < 17 else "Good evening")
        who = f", {name}" if name else ""
        return f"{tod}{who}. KhetMitra is online."
    tod_hi = "सुप्रभात" if ist_hour < 12 else ("नमस्कार" if ist_hour < 17 else "शुभ संध्या")
    who_hi = f" {name} जी" if name else ""
    return f"{tod_hi}{who_hi}! खेतमित्र आपकी सेवा में सक्रिय है।"


def _resolve_crop(raw: str | None, nlu: VoiceNLUService, fallback: CropId = "wheat") -> CropId:
    if not raw:
        return fallback
    low = raw.strip().lower()
    if low in CROPS:
        return low  # type: ignore[return-value]
    _, _, slots = nlu.repair_tokens_and_extract_slots(low)
    c = slots.get("crop")
    return c if c in CROPS else fallback  # type: ignore[return-value]


def _resolve_district_coords(
    district_raw: str | None,
    nlu: VoiceNLUService,
    district_model: DistrictSoilModel | None,
    default_dist: str,
    default_lat: float,
    default_lon: float,
    default_zone: ZoneId,
) -> tuple[str, float, float, ZoneId]:
    dist = default_dist
    lat, lon, zone = default_lat, default_lon, default_zone
    if district_raw:
        _, _, slots = nlu.repair_tokens_and_extract_slots(district_raw)
        cand = slots.get("district") or district_raw.strip()
        dist = cand
        dmeta = slots.get("district_meta") or {}
        if dmeta.get("lat"):
            lat = float(dmeta["lat"])
            lon = float(dmeta["lon"])
            z = STATE_TO_ZONE.get(str(dmeta.get("region", "")).lower())
            if z in ZONES:
                zone = z  # type: ignore[assignment]
            return dist, lat, lon, zone
    if district_model:
        rec = district_model.lookup_by_name(dist)
        if rec:
            addr = str(rec.get("address", "")).split(",")[0].strip()
            dist = addr or dist
            lat = float(rec.get("lat") or lat)
            lon = float(rec.get("lon") or lon)
            z = STATE_TO_ZONE.get(str(rec.get("region", "")).lower())
            if z in ZONES:
                zone = z  # type: ignore[assignment]
    return dist, lat, lon, zone


def _find_active_plot(profile: FarmerProfile | None, plot_id: int | None = None) -> FarmerPlot | None:
    if not profile or not profile.plots:
        return None
    target_id = plot_id or profile.active_plot_id
    return next((p for p in profile.plots if p.id == target_id), profile.plots[0])


def hydrate_farmer_context(
    profile: FarmerProfile | None,
    ui_ctx: VoiceContextSnapshot,
    farmer_store: FarmerAuthStore,
    nlu: VoiceNLUService,
    district_model: DistrictSoilModel | None,
    fpo_store: FPORecordsStore | None = None,
) -> dict[str, Any]:
    """Assemble verified farmer profile, active plot, pending season actions, and UI state."""
    active_plot = _find_active_plot(profile, ui_ctx.plot_id)
    season_summary = None
    pending_actions: list[dict[str, Any]] = []
    advisories_list: list[dict[str, Any]] = []
    coordinator_clusters: list[dict[str, Any]] = []

    if profile and active_plot:
        try:
            report = build_plot_season_report(farmer_store, profile.id, active_plot, refresh=False, lang="en")
            if report.summary:
                season_summary = {
                    "days_after_sowing": report.summary.days_after_sowing,
                    "crop_stage": report.summary.crop_stage_label,
                    "water_deficit_mm": report.summary.net_water_deficit_mm,
                    "season_rain_mm": report.summary.season_rain_mm,
                }
            pending_actions = [
                {
                    "code": a.code,
                    "title": a.title,
                    "priority": a.priority,
                    "how_much": a.how_much,
                    "completed": a.completed,
                }
                for a in report.actions
            ]
        except Exception as exc:
            logger.warning("KhetMitra season hydration fallback: %s", exc)
        try:
            advisories_list = [
                {
                    "id": a.id,
                    "crop": a.crop,
                    "area_ha": a.area_ha,
                    "dap": a.dap_bags,
                    "urea": a.urea_bags,
                    "mop": a.mop_bags,
                }
                for a in farmer_store.list_advisories(profile.id, limit=3)
            ]
        except Exception:
            advisories_list = []

    if legacy_fpo_operations_enabled() and profile and profile.role in {"fpo", "agronomist"} and fpo_store is not None:
        try:
            coordinator_clusters = [
                {
                    "id": c.id,
                    "cluster_code": c.cluster_code,
                    "cluster_name": c.cluster_name,
                    "district": c.district,
                    "zone": c.zone,
                    "target_cohort_size": c.target_cohort_size,
                }
                for c in fpo_store.list_clusters_for_user(profile.id, is_admin=(profile.role == "agronomist"))
            ]
        except Exception as exc:
            logger.warning("KhetMitra cluster hydration fallback: %s", exc)

    default_crop = ui_ctx.crop or (active_plot.crop if active_plot else "wheat")
    if default_crop not in CROPS:
        default_crop = "wheat"
    default_area = float(ui_ctx.area_ha or (active_plot.area_ha if active_plot else 1.0))
    default_dist = ui_ctx.district or (
        active_plot.district if active_plot else (profile.district if profile else "Ghazipur")
    )
    default_lat = float(ui_ctx.lat or (active_plot.lat if active_plot else 25.5928))
    default_lon = float(ui_ctx.lon or (active_plot.lon if active_plot else 83.5770))
    raw_zone = ui_ctx.zone or (active_plot.zone if active_plot else (profile.zone if profile else "zone4"))
    default_zone: ZoneId = raw_zone if raw_zone in ZONES else "zone4"  # type: ignore[assignment]
    default_soil = ui_ctx.soil or (active_plot.soil if active_plot else None)

    dist, lat, lon, zone = _resolve_district_coords(
        default_dist, nlu, district_model, default_dist, default_lat, default_lon, default_zone
    )

    return {
        "authenticated": profile is not None,
        "farmer_id": profile.id if profile else None,
        "farmer_name": profile.full_name if profile else None,
        "role": profile.role if profile else "guest",
        "preferred_language": profile.preferred_language if profile else None,
        "plots": [
            {
                "id": p.id,
                "plot_name": p.plot_name,
                "crop": p.crop,
                "area_ha": p.area_ha,
                "district": p.district,
                "village": p.village,
                "sowing_date": p.sowing_date,
                "is_active": active_plot is not None and p.id == active_plot.id,
            }
            for p in (profile.plots if profile else [])
        ],
        "active_plot": active_plot,
        "coordinator_clusters": coordinator_clusters,
        "season_summary": season_summary,
        "pending_actions": pending_actions,
        "saved_advisories": advisories_list,
        "crop": default_crop,
        "area_ha": default_area,
        "district": dist,
        "lat": lat,
        "lon": lon,
        "zone": zone,
        "soil": default_soil,
    }


def build_khetmitra_briefing(
    lang: str,
    profile: FarmerProfile | None,
    ui_ctx: VoiceContextSnapshot,
    farmer_store: FarmerAuthStore,
    nlu: VoiceNLUService,
    district_model: DistrictSoilModel | None,
    fpo_store: FPORecordsStore | None = None,
) -> VoiceBriefingResponse:
    """Build proactive KhetMitra greeting + personalized action chips on assistant launch."""
    ctx = hydrate_farmer_context(profile, ui_ctx, farmer_store, nlu, district_model, fpo_store=fpo_store)
    greeting = _ist_greeting(lang, ctx["farmer_name"])
    active_plot: FarmerPlot | None = ctx["active_plot"]
    pending = [a for a in ctx["pending_actions"] if not a["completed"]]
    coord_clusters = ctx.get("coordinator_clusters") or []

    if active_plot:
        s = ctx["season_summary"]
        stage_txt = (
            f" · Day {s['days_after_sowing']} ({s['crop_stage']})"
            if s
            else (" · Active Plot" if lang == "en" else " · सक्रिय खेत")
        )
        plot_summary = f"{active_plot.plot_name}: {active_plot.crop.title()} · {active_plot.area_ha:.2f} ha ({active_plot.district}){stage_txt}"
    elif profile and profile.role in {"fpo", "agronomist"} and coord_clusters:
        first_c = coord_clusters[0]
        if lang == "en":
            plot_summary = (
                f"FPO Coordinator · {len(coord_clusters)} cluster(s) ({first_c['cluster_name']}, {first_c['district']})"
            )
        else:
            plot_summary = (
                f"FPO समन्वयक · {len(coord_clusters)} क्लस्टर ({first_c['cluster_name']}, {first_c['district']})"
            )
    else:
        plot_summary = f"{ctx['crop'].title()} · {ctx['area_ha']:.2f} ha · {ctx['district']}"

    if lang == "en":
        if profile and profile.role in {"fpo", "agronomist"}:
            prompts = [
                {
                    "label": "FPO Mandi & Lots",
                    "query": f"Check live mandi rates and FPO ledger lots for {ctx['crop']}",
                },
                {
                    "label": "Spray Weather Check",
                    "query": f"Check live weather and spray safety in {ctx['district']} for {ctx['crop']}",
                },
                {
                    "label": "Switch Language to Hindi",
                    "query": "Switch language to Hindi",
                },
            ]
        elif profile:
            prompts = [
                {
                    "label": "Today's Plot Tasks",
                    "query": "Check my active plot weather, growth stage and what urgent work I should do today",
                },
                {
                    "label": "Calculate & Save NPK",
                    "query": f"Calculate exact fertilizer plan for my {active_plot.plot_name if active_plot else ctx['crop']} and save it to my account",
                },
                {
                    "label": "Compare Organic Profit",
                    "query": f"Compare conventional vs organic net profit for my {ctx['area_ha']:.2f} ha {ctx['crop']}",
                },
            ]
        else:
            prompts = [
                {
                    "label": "1 Hectare Wheat Urea",
                    "query": "Calculate fertilizer and urea bags for 1 hectare wheat and show dashboard",
                },
                {
                    "label": "Mandi vs MSP Rates",
                    "query": f"Check today's {ctx['crop']} mandi price vs CACP MSP and FPO status",
                },
                {
                    "label": "Open Soil Health Lab",
                    "query": "Check symptoms of yellow lower leaves in wheat and open Soil Health Lab",
                },
            ]
    else:
        if profile and profile.role in {"fpo", "agronomist"}:
            prompts = [
                {
                    "label": "मंडी भाव व FPO लॉट",
                    "query": f"आज {ctx['district']} मंडी में {ctx['crop']} का भाव और एफपीओ लॉट स्थिति बताएं",
                },
                {
                    "label": "आज का मौसम व स्प्रे",
                    "query": f"{ctx['district']} में आज मौसम और {ctx['crop']} पर छिड़काव की सुरक्षा जांचें",
                },
                {
                    "label": "भाषा बदलें (English)",
                    "query": "Switch language to English",
                },
            ]
        elif profile:
            prompts = [
                {"label": "आज खेत के जरूरी काम", "query": "मेरे सक्रिय प्लॉट का मौसम, फसल अवस्था और आज का सबसे जरूरी काम बताइए"},
                {
                    "label": "खाद योजना बनाएं व सेव करें",
                    "query": "मेरे सक्रिय प्लॉट की सही यूरिया डीएपी मात्रा निकालें और खाते में सेव करें",
                },
                {
                    "label": "जैविक बनाम रासायनिक लाभ",
                    "query": f"मेरे {ctx['area_ha']:.2f} हेक्टेयर {ctx['crop']} में जैविक व रासायनिक मुनाफे की तुलना करें",
                },
            ]
        else:
            prompts = [
                {"label": "1 हेक्टेयर गेहूं की खाद", "query": "मेरे 1 हेक्टेयर गेहूं में कितनी यूरिया और डीएपी डालनी है डैशबोर्ड पर दिखाएं"},
                {
                    "label": "मंडी भाव और एमएसपी",
                    "query": f"आज {ctx['district']} मंडी में {ctx['crop']} का भाव और एफपीओ स्थिति बताएं",
                },
                {
                    "label": "पीली पत्ती जांच व लैब खोलें",
                    "query": "गेहूं की निचली पत्ती पीली पड़ रही है इलाज बताएं और मिट्टी लैब खोलें",
                },
            ]

    brain = (
        "khetmitra-groq-120b"
        if os.getenv("GROQ_API_KEY", "").strip()
        else ("khetmitra-gemini-flash" if os.getenv("GEMINI_API_KEY", "").strip() else "khetmitra-nlu")
    )
    return VoiceBriefingResponse(
        greeting=greeting,
        authenticated=ctx["authenticated"],
        farmer_name=ctx["farmer_name"],
        active_plot_summary=plot_summary,
        pending_tasks_count=len(pending),
        suggested_prompts=prompts,
        agent_brain=brain,
        preferred_language=ctx["preferred_language"],
        briefing_language=lang,
    )


def execute_khetmitra_tool(
    tool_name: str,
    args: dict[str, Any],
    *,
    ctx: dict[str, Any],
    profile: FarmerProfile | None,
    lang: str,
    nlu: VoiceNLUService,
    farmer_store: FarmerAuthStore,
    fpo_store: FPORecordsStore | None,
    district_model: DistrictSoilModel | None,
    ml_model: ResidualMLModel | None,
    yield_model: YieldModel | None,
) -> dict[str, Any]:
    """
    Execute a single KhetMitra tool deterministically against live database and agronomic engines.
    Returns structured dict with `result`, optional `step`, `citation`, `ui_actions`, `kvk_escalated`.
    """
    is_en = lang == "en"
    ui_actions: list[VoiceUIAction] = []
    citations: list[VoiceToolCitation] = []

    if tool_name == "get_farmer_profile_and_plots":
        if not profile:
            return {
                "result": {
                    "authenticated": False,
                    "note": "Farmer is currently in Guest Mode. Invite them to sign in or tap Account if they want personal plots saved.",
                },
                "step": VoiceThinkingStep(tool_name="profile_read", status="done", detail="Guest workspace active"),
                "ui_actions": [],
                "citations": [],
                "kvk_escalated": False,
            }
        return {
            "result": {
                "authenticated": True,
                "farmer_name": profile.full_name,
                "district": profile.district,
                "village": profile.village,
                "role": profile.role,
                "preferred_language": profile.preferred_language,
                "active_plot_id": ctx["active_plot"].id if ctx["active_plot"] else None,
                "plots": ctx["plots"],
                "coordinator_clusters": ctx.get("coordinator_clusters", []),
                "saved_advisories": ctx["saved_advisories"],
            },
            "step": VoiceThinkingStep(
                tool_name="profile_read",
                status="done",
                detail=f"{profile.full_name} ({len(profile.plots)} plots loaded)",
            ),
            "ui_actions": [],
            "citations": [
                VoiceToolCitation(
                    tool_name="farmer_profile",
                    summary=f"{profile.full_name} · {len(profile.plots)} plots",
                    data={"farmer_id": profile.id, "plots_count": len(profile.plots)},
                )
            ],
            "kvk_escalated": False,
        }

    if tool_name == "switch_active_plot":
        if not profile:
            return {
                "result": {"error": "Sign-in required to switch saved plots. Opening sign-in dialog."},
                "step": VoiceThinkingStep(
                    tool_name="switch_plot", status="skipped", detail="Guest mode -> prompted login"
                ),
                "ui_actions": [VoiceUIAction(action="open_auth", payload={"mode": "login"})],
                "citations": [],
                "kvk_escalated": False,
            }
        q = str(args.get("plot_query", "")).strip().lower()
        q_crop = _resolve_crop(q, nlu, fallback="wheat") if q else ""
        matched = next(
            (
                p
                for p in profile.plots
                if str(p.id) == q
                or q in p.plot_name.lower()
                or q in p.crop.lower()
                or (q_crop and p.crop == q_crop)
                or q in p.village.lower()
                or q in p.district.lower()
            ),
            None,
        )
        if not matched:
            return {
                "result": {"error": f"No plot matched '{q}'.", "available_plots": ctx["plots"]},
                "step": VoiceThinkingStep(tool_name="switch_plot", status="skipped", detail="Plot not matched"),
                "ui_actions": [],
                "citations": [],
                "kvk_escalated": False,
            }
        farmer_store.update_profile(profile.id, FarmerProfileUpdate(active_plot_id=matched.id))
        ctx["active_plot"] = matched
        ctx["crop"] = matched.crop
        ctx["area_ha"] = matched.area_ha
        ctx["district"] = matched.district
        ctx["lat"] = matched.lat
        ctx["lon"] = matched.lon
        ctx["zone"] = matched.zone
        ctx["soil"] = matched.soil
        ui_actions.append(
            VoiceUIAction(action="select_plot", payload={"plot_id": matched.id, "plot_name": matched.plot_name})
        )
        ui_actions.append(VoiceUIAction(action="refresh_profile", payload={}))
        return {
            "result": {"switched": True, "active_plot": matched.model_dump(exclude_none=True)},
            "step": VoiceThinkingStep(
                tool_name="switch_plot", status="done", detail=f"Switched to {matched.plot_name} ({matched.crop})"
            ),
            "ui_actions": ui_actions,
            "citations": [
                VoiceToolCitation(
                    tool_name="plot_switch",
                    summary=f"Active: {matched.plot_name} ({matched.area_ha:.2f} ha {matched.crop})",
                    data={"plot_id": matched.id},
                )
            ],
            "kvk_escalated": False,
        }

    if tool_name == "create_farm_plot":
        if not profile:
            return {
                "result": {"error": "Sign-in required to create persistent farm plots. Opening sign-in dialog."},
                "step": VoiceThinkingStep(tool_name="create_plot", status="skipped", detail="Sign-in required"),
                "ui_actions": [VoiceUIAction(action="open_auth", payload={"mode": "login"})],
                "citations": [],
                "kvk_escalated": False,
            }
        crop = _resolve_crop(str(args.get("crop") or ctx["crop"]), nlu, fallback=ctx["crop"])
        area_ha = validate_hectares(args["area_ha"] if "area_ha" in args else ctx["area_ha"])
        if area_ha is None:
            return {
                "result": {"error": area_message(lang, "range")},
                "ui_actions": [],
                "citations": [],
                "step": VoiceThinkingStep(tool_name="land_area_confirmation", status="skipped", detail="range"),
            }
        dist, lat, lon, zone = _resolve_district_coords(
            str(args.get("district") or ctx["district"]),
            nlu,
            district_model,
            ctx["district"],
            ctx["lat"],
            ctx["lon"],
            ctx["zone"],
        )
        irr_raw = str(args.get("irrigation") or "tubewell").lower()
        irr: IrrigationId = irr_raw if irr_raw in ("tubewell", "canal", "rainfed") else "tubewell"  # type: ignore[assignment]
        sow_date = args.get("sowing_date")
        if sow_date:
            try:
                validate_sowing_date(str(sow_date))
            except ValueError:
                sow_date = None
        new_plot = farmer_store.add_plot(
            profile.id,
            FarmerPlotCreate(
                plot_name=str(args.get("plot_name") or f"{dist} {crop.title()}").strip()[:60],
                crop=crop,
                area_ha=area_ha,
                irrigation=irr,
                zone=zone,
                district=dist,
                village=str(args.get("village") or profile.village or dist)[:80],
                lat=lat,
                lon=lon,
                sowing_date=str(sow_date) if sow_date else None,
            ),
        )
        ctx["active_plot"] = new_plot
        ctx["crop"], ctx["area_ha"], ctx["district"], ctx["lat"], ctx["lon"], ctx["zone"] = (
            new_plot.crop,
            new_plot.area_ha,
            new_plot.district,
            new_plot.lat,
            new_plot.lon,
            new_plot.zone,
        )
        ui_actions.append(VoiceUIAction(action="refresh_profile", payload={"active_plot_id": new_plot.id}))
        return {
            "result": {"created": True, "plot": new_plot.model_dump(exclude_none=True)},
            "step": VoiceThinkingStep(
                tool_name="create_plot", status="done", detail=f"Created '{new_plot.plot_name}' ({area_ha} ha {crop})"
            ),
            "ui_actions": ui_actions,
            "citations": [
                VoiceToolCitation(
                    tool_name="plot_created",
                    summary=f"{new_plot.plot_name} ({area_ha} ha, {dist})",
                    data={"plot_id": new_plot.id},
                )
            ],
            "kvk_escalated": False,
        }

    if tool_name == "get_plot_season_tasks":
        plot = _find_active_plot(profile, args.get("plot_id"))
        if not profile or not plot:
            return {
                "result": {
                    "note": "No saved plot with sowing date yet. Ask user for sowing date or recommend generic stage schedule."
                },
                "step": VoiceThinkingStep(tool_name="season_tasks", status="skipped", detail="No active saved plot"),
                "ui_actions": [],
                "citations": [],
                "kvk_escalated": False,
            }
        report = build_plot_season_report(
            farmer_store,
            profile.id,
            plot,
            refresh=bool(args.get("refresh_weather", False)),
            lang="en" if is_en else "hi",
        )
        pending = [a.model_dump() for a in report.actions if not a.completed]
        completed = [a.model_dump() for a in report.actions if a.completed]
        citations.append(
            VoiceToolCitation(
                tool_name="season_tasks",
                summary=f"{plot.plot_name}: {len(pending)} pending / {len(completed)} done",
                data={"plot_id": plot.id, "pending": len(pending)},
            )
        )
        return {
            "result": {
                "plot_name": plot.plot_name,
                "sync_status": report.sync_status,
                "summary": report.summary.model_dump() if report.summary else None,
                "pending_actions": pending,
                "completed_actions": completed,
            },
            "step": VoiceThinkingStep(
                tool_name="season_tasks", status="done", detail=f"{plot.plot_name}: {len(pending)} tasks active"
            ),
            "ui_actions": [],
            "citations": citations,
            "kvk_escalated": False,
        }

    if tool_name == "start_or_update_plot_season":
        plot = _find_active_plot(profile, args.get("plot_id"))
        if not profile or not plot:
            return {
                "result": {"error": "Sign in required to save sowing dates on a plot."},
                "step": VoiceThinkingStep(tool_name="start_season", status="skipped", detail="Guest mode"),
                "ui_actions": [VoiceUIAction(action="open_auth", payload={"mode": "login"})],
                "citations": [],
                "kvk_escalated": False,
            }
        sow_date = str(args.get("sowing_date", "")).strip()
        try:
            validate_sowing_date(sow_date)
        except ValueError as ve:
            return {
                "result": {"error": str(ve)},
                "step": VoiceThinkingStep(tool_name="start_season", status="skipped", detail=str(ve)),
                "ui_actions": [],
                "citations": [],
                "kvk_escalated": False,
            }
        crop = _resolve_crop(args.get("crop"), nlu, fallback=plot.crop)
        updated = farmer_store.update_plot_season(
            profile.id, plot.id, PlotSeasonStartRequest(sowing_date=sow_date, crop=crop)
        )
        ui_actions.append(VoiceUIAction(action="refresh_profile", payload={"active_plot_id": plot.id}))
        return {
            "result": {"updated": True, "plot": updated.model_dump(exclude_none=True) if updated else None},
            "step": VoiceThinkingStep(tool_name="start_season", status="done", detail=f"Sowing date set to {sow_date}"),
            "ui_actions": ui_actions,
            "citations": [
                VoiceToolCitation(
                    tool_name="season_started",
                    summary=f"{plot.plot_name}: Sowing {sow_date}",
                    data={"plot_id": plot.id, "sowing_date": sow_date},
                )
            ],
            "kvk_escalated": False,
        }

    if tool_name == "log_field_action":
        plot = _find_active_plot(profile, args.get("plot_id"))
        code = str(args.get("action_code") or "voice_activity")[:60]
        title = str(args.get("action_title") or "Field Activity Logged")[:140]
        qty = str(args.get("quantity_text") or "")[:200]
        notes = str(args.get("notes") or "Logged via KhetMitra")[:300]
        persisted_id = None
        if profile and plot:
            rec = farmer_store.record_plot_action(
                profile.id,
                plot.id,
                PlotActionLogCreate(action_code=code, action_title=title, quantity_text=qty, notes=notes),
            )
            persisted_id = rec.id
            ui_actions.append(VoiceUIAction(action="refresh_profile", payload={"active_plot_id": plot.id}))
        ui_actions.append(
            VoiceUIAction(
                action="log_event",
                payload={
                    "action_code": code,
                    "action_title": title,
                    "quantity_text": qty,
                    "persisted": persisted_id is not None,
                },
            )
        )
        return {
            "result": {
                "logged": True,
                "persisted_id": persisted_id,
                "plot_name": plot.plot_name if plot else "local_session",
                "action_title": title,
                "quantity_text": qty,
            },
            "step": VoiceThinkingStep(
                tool_name="log_action",
                status="done",
                detail=f"{title}" + (" (Cloud Synced)" if persisted_id else " (Diary Ready)"),
            ),
            "ui_actions": ui_actions,
            "citations": [
                VoiceToolCitation(
                    tool_name="field_diary",
                    summary=f"{title}" + (f" #{persisted_id}" if persisted_id else ""),
                    data={"action_code": code, "persisted_id": persisted_id},
                )
            ],
            "kvk_escalated": False,
        }

    if tool_name == "calculate_fertilizer_and_advisory":
        crop = _resolve_crop(args.get("crop"), nlu, fallback=ctx["crop"])
        area_ha = validate_hectares(args["area_ha"] if "area_ha" in args else ctx["area_ha"])
        if area_ha is None:
            return {
                "result": {"error": area_message(lang, "range")},
                "ui_actions": [],
                "citations": [],
                "step": VoiceThinkingStep(tool_name="land_area_confirmation", status="skipped", detail="range"),
            }
        dist, lat, lon, zone = _resolve_district_coords(
            args.get("district"), nlu, district_model, ctx["district"], ctx["lat"], ctx["lon"], ctx["zone"]
        )
        try:
            w = fetch_live_weather(lat=lat, lon=lon, language="en" if is_en else "hi")
            et0 = w.et0_fao_mm_day if w.et0_fao_mm_day > 0 else 3.8
            rain_prob = w.rain_prob_48h_pct
        except Exception:
            et0, rain_prob = 3.8, 20

        adv_req = AdvisoryRequest(
            zone=zone,
            crop=crop,
            area_ha=area_ha,
            lat=lat,
            lon=lon,
            soil=ctx["soil"],
            et0_mm_day=et0,
            rain_prob_48h_pct=rain_prob,
            language="en" if is_en else "hi",
        )
        soil, is_est = resolve_soil(adv_req)
        base_n, base_p, base_k = compute_baseline_npk_ha(adv_req, soil)
        delta_n = 0.0
        if ml_model is not None:
            try:
                delta_n, _ = ml_model.predict_bounded(adv_req, soil, base_n)
            except Exception:
                delta_n = 0.0
        adj_n = max(0.0, base_n + delta_n)
        plan = convert_to_bags(adj_n * area_ha, base_p * area_ha, base_k * area_ha)
        variety = ZONES[zone]["varieties"][crop]
        hold_urea = rain_prob > 60
        alerts = evaluate_soil_alerts(soil, lang="en" if is_en else "hi")
        peak_etc = round(CROPS[crop]["kc_mid"] * et0, 2)

        saved_id = None
        if bool(args.get("save_to_account")) and profile:
            ap = ctx["active_plot"]
            saved = farmer_store.save_advisory(
                profile.id,
                SavedAdvisoryCreate(
                    plot_id=ap.id if ap else None,
                    crop=crop,
                    area_ha=area_ha,
                    mode="conventional",
                    summary=f"{dist} {area_ha:.2f}ha {crop}: DAP {plan.dap_bags_50kg} | Urea {plan.urea_bags_45kg} | MOP {plan.mop_bags_50kg} bags",
                    dap_bags=plan.dap_bags_50kg,
                    urea_bags=plan.urea_bags_45kg,
                    mop_bags=plan.mop_bags_50kg,
                ),
            )
            saved_id = saved.id

        ui_actions.extend(
            [
                VoiceUIAction(action="set_crop", payload={"crop": crop}),
                VoiceUIAction(action="set_area", payload={"area_ha": area_ha}),
                VoiceUIAction(action="set_location", payload={"district": dist, "lat": lat, "lon": lon}),
                VoiceUIAction(action="run_advisory", payload={"crop": crop, "area_ha": area_ha}),
            ]
        )
        return {
            "result": {
                "crop": crop,
                "area_ha": area_ha,
                "district": dist,
                "recommended_variety": variety,
                "shc_mode": "baseline_estimate" if is_est else "shc_verified",
                "dap_bags_50kg": plan.dap_bags_50kg,
                "urea_bags_45kg": plan.urea_bags_45kg,
                "mop_bags_50kg": plan.mop_bags_50kg,
                "rain_prob_48h_pct": rain_prob,
                "rain_guardrail_hold_urea": hold_urea,
                "peak_etc_mm_day": peak_etc,
                "soil_alerts": alerts,
                "saved_advisory_id": saved_id,
            },
            "step": VoiceThinkingStep(
                tool_name="fertilizer_engine",
                status="done",
                detail=f"{crop} {area_ha}ha -> DAP {plan.dap_bags_50kg}, Urea {plan.urea_bags_45kg}"
                + (f" (Saved #{saved_id})" if saved_id else ""),
            ),
            "ui_actions": ui_actions,
            "citations": [
                VoiceToolCitation(
                    tool_name="fertilizer_calculator",
                    summary=f"DAP {plan.dap_bags_50kg:.1f} | Urea {plan.urea_bags_45kg:.1f} | MOP {plan.mop_bags_50kg:.1f} bags"
                    + (f" · Saved #{saved_id}" if saved_id else ""),
                    data={
                        "dap_bags_50kg": plan.dap_bags_50kg,
                        "urea_bags_45kg": plan.urea_bags_45kg,
                        "mop_bags_50kg": plan.mop_bags_50kg,
                        "saved_id": saved_id,
                    },
                )
            ],
            "kvk_escalated": False,
        }

    if tool_name == "get_live_weather_and_spray_check":
        crop = _resolve_crop(args.get("crop"), nlu, fallback=ctx["crop"])
        dist, lat, lon, _ = _resolve_district_coords(
            args.get("district"), nlu, district_model, ctx["district"], ctx["lat"], ctx["lon"], ctx["zone"]
        )
        w = fetch_live_weather(lat=lat, lon=lon, language="en" if is_en else "hi")
        wind = float(w.wind_speed_kmh or 8.0)
        safe_spray = w.rain_prob_48h_pct < 50 and wind <= 15.0
        etc = round(CROPS[crop]["kc_mid"] * w.et0_fao_mm_day, 2)
        ui_actions.append(VoiceUIAction(action="set_location", payload={"district": dist, "lat": lat, "lon": lon}))
        return {
            "result": {
                "district": dist,
                "condition": w.weather_condition,
                "temp_c": w.current_temp_c,
                "humidity_pct": w.relative_humidity_pct,
                "wind_kmh": wind,
                "rain_prob_48h_pct": w.rain_prob_48h_pct,
                "precipitation_sum_mm": w.precipitation_sum_mm,
                "et0_mm_day": w.et0_fao_mm_day,
                "crop_etc_mm_day": etc,
                "safe_to_spray": safe_spray,
                "hold_urea": w.rain_guardrail_hold_urea,
                "source": w.source,
            },
            "step": VoiceThinkingStep(
                tool_name="weather_nwp",
                status="done",
                detail=f"{dist}: {w.current_temp_c}°C, Rain {w.rain_prob_48h_pct}%",
            ),
            "ui_actions": ui_actions,
            "citations": [
                VoiceToolCitation(
                    tool_name="weather_nwp",
                    summary=f"{dist} | {w.current_temp_c}°C | Wind {wind:.1f} km/h | Rain 48h {w.rain_prob_48h_pct}%",
                    data={"rain_prob_48h_pct": w.rain_prob_48h_pct, "safe_to_spray": safe_spray},
                )
            ],
            "kvk_escalated": False,
        }

    if tool_name == "get_mandi_prices_and_fpo_ledger":
        crop = _resolve_crop(args.get("crop"), nlu, fallback=ctx["crop"])
        ledger = None
        if fpo_store is not None and legacy_fpo_operations_enabled():
            mandi = get_live_mandi_prices(crop=crop, store=fpo_store, force_refresh=False)
            price_map = get_cluster_modal_price_map(fpo_store)
            ledger = fpo_store.list_ledger(
                modal_price_lookup=price_map,
                crop_filter=crop,
                status_filter=args.get("status_filter"),
                search=args.get("search"),
            )
        else:
            mandi = get_benchmark_mandi_prices(crop, reason="public reference only; live ledger not enabled")
        zone_quote = next((z for z in mandi.zones if z.zone == ctx["zone"]), mandi.zones[0])
        coord_clusters: list[dict[str, Any]] = []
        if (
            fpo_store is not None
            and legacy_fpo_operations_enabled()
            and profile
            and profile.role in {"fpo", "agronomist"}
        ):
            try:
                coord_clusters = [
                    {
                        "id": c.id,
                        "cluster_code": c.cluster_code,
                        "cluster_name": c.cluster_name,
                        "district": c.district,
                        "zone": c.zone,
                        "target_cohort_size": c.target_cohort_size,
                    }
                    for c in fpo_store.list_clusters_for_user(profile.id, is_admin=(profile.role == "agronomist"))
                ]
            except Exception as exc:
                logger.warning("Unable to load coordinator clusters in mandi tool: %s", exc)
        ui_actions.append(VoiceUIAction(action="set_crop", payload={"crop": crop}))
        return {
            "result": {
                "crop": crop,
                "market_hub": zone_quote.market_hub,
                "min_inr_per_q": zone_quote.min_price_inr_per_q,
                "modal_inr_per_q": zone_quote.modal_price_inr_per_q,
                "max_inr_per_q": zone_quote.max_price_inr_per_q,
                "cacp_msp_inr_per_q": mandi.cacp_msp_inr_per_q,
                "cluster_modal_inr_per_q": mandi.cluster_modal_price_inr_per_q,
                "price_source": zone_quote.price_source,
                "fpo_summary": ledger.summary.model_dump() if ledger is not None else None,
                "matching_lots_count": len(ledger.records) if ledger is not None else None,
                "fpo_operations_available": ledger is not None,
                "source_note": mandi.primary_source,
                "coordinator_clusters": coord_clusters,
            },
            "step": VoiceThinkingStep(
                tool_name="mandi_fpo",
                status="done",
                detail=f"{crop}: ₹{zone_quote.modal_price_inr_per_q:.0f}/q (MSP ₹{mandi.cacp_msp_inr_per_q:.0f})",
            ),
            "ui_actions": ui_actions,
            "citations": [
                VoiceToolCitation(
                    tool_name="mandi_prices",
                    summary=f"{zone_quote.market_hub}: ₹{zone_quote.modal_price_inr_per_q:.0f}/q (MSP ₹{mandi.cacp_msp_inr_per_q:.0f})",
                    data={
                        "modal_inr_per_q": zone_quote.modal_price_inr_per_q,
                        "msp_inr_per_q": mandi.cacp_msp_inr_per_q,
                    },
                )
            ],
            "kvk_escalated": False,
        }

    if tool_name == "diagnose_crop_symptom":
        crop = _resolve_crop(args.get("crop"), nlu, fallback=ctx["crop"])
        sym_txt = str(args.get("symptoms_text", "")).strip()
        rain_mm, hum_pct, et0 = 0.0, 55.0, 3.2
        try:
            w = fetch_live_weather(lat=ctx["lat"], lon=ctx["lon"], language="en")
            rain_mm = w.precipitation_sum_mm
            hum_pct = float(w.relative_humidity_pct or 55.0)
            et0 = w.et0_fao_mm_day
        except Exception:
            pass
        diag = nlu.diagnose_symptom(
            sym_txt, crop=crop, soil=ctx["soil"], rain_mm=rain_mm, humidity_pct=hum_pct, et0_mm=et0
        )
        syn = diag["top_syndrome"]
        esc = bool(diag["escalate_kvk"])
        event_id = None
        if bool(args.get("log_fpo_alert")) and fpo_store is not None and legacy_fpo_operations_enabled():
            farmer_prefix = f"{ctx['farmer_name']}: " if ctx.get("farmer_name") else ""
            ev = fpo_store.add_assimilation_event(
                FPOAssimilationEventCreate(
                    district=ctx["district"],
                    crop=crop,
                    event_type="yellowing",
                    note=(farmer_prefix + sym_txt)[:280],
                )
            )
            event_id = ev.id
        return {
            "result": {
                "crop": crop,
                "syndrome_id": syn["id"],
                "title": syn["title_en"] if is_en else syn["title_hi"],
                "confidence": diag["top_confidence"],
                "remedy": syn["remedy_en"] if is_en else syn["remedy_hi"],
                "escalate_kvk": esc,
                "kvk_helpline": diag["kvk_helpline"] if esc else None,
                "fpo_event_id": event_id,
                "fpo_alert_logged": event_id is not None,
            },
            "step": VoiceThinkingStep(
                tool_name="symptom_triage",
                status="done",
                detail=f"{syn['title_en']} ({round(diag['top_confidence'] * 100)}%)",
            ),
            "ui_actions": [VoiceUIAction(action="set_crop", payload={"crop": crop})],
            "citations": [
                VoiceToolCitation(
                    tool_name="symptom_triage",
                    summary=f"{syn['title_en']} ({round(diag['top_confidence'] * 100, 1)}%)",
                    data={"syndrome_id": syn["id"], "escalate_kvk": esc},
                )
            ],
            "kvk_escalated": esc,
        }

    if tool_name == "compare_crops_and_organic_roi":
        crop = _resolve_crop(args.get("crop"), nlu, fallback=ctx["crop"])
        area_ha = validate_hectares(args["area_ha"] if "area_ha" in args else ctx["area_ha"])
        if area_ha is None:
            return {
                "result": {"error": area_message(lang, "range")},
                "ui_actions": [],
                "citations": [],
                "step": VoiceThinkingStep(tool_name="land_area_confirmation", status="skipped", detail="range"),
            }
        dist = str(args.get("district") or ctx["district"])
        ym = yield_model or YieldModel(ARTIFACTS_DIR / "yield_model_bundle.json")
        roi1 = ym.calculate_roi(crop=crop, area_ha=area_ha, district=dist)
        org = calculate_organic_advisory(crop=crop, area_ha=area_ha)
        payload: dict[str, Any] = {
            "primary_crop": {
                "crop": crop,
                "area_ha": area_ha,
                "conventional_net_profit_inr": roi1.net_profit_inr,
                "conventional_roi_pct": roi1.roi_pct,
                "organic_net_profit_inr": org.economics.organic_net_profit_inr,
                "pkvy_subsidy_inr": org.economics.pkvy_annual_assistance_inr,
                "organic_total_benefit_inr": org.economics.total_farmer_benefit_inr,
                "vermicompost_bags_50kg": org.input_plan.vermicompost_bags_50kg,
                "jeevamrut_litres": org.input_plan.jeevamrut_litres,
            }
        }
        if args.get("compare_with_crop"):
            c2 = _resolve_crop(args.get("compare_with_crop"), nlu, fallback="mustard")
            roi2 = ym.calculate_roi(crop=c2, area_ha=area_ha, district=dist)
            payload["compared_crop"] = {
                "crop": c2,
                "area_ha": area_ha,
                "conventional_net_profit_inr": roi2.net_profit_inr,
                "conventional_roi_pct": roi2.roi_pct,
            }
        if bool(args.get("include_seeds")):
            lang_k = "en" if is_en else "hi"
            payload["top_varieties"] = get_certified_seed_varieties(crop=crop, language=lang_k)[:2]
            payload["seed_stores"] = get_nearby_government_seed_stores(
                district=dist, lat=ctx["lat"], lon=ctx["lon"], language=lang_k
            )[:2]
        return {
            "result": payload,
            "step": VoiceThinkingStep(
                tool_name="economics_roi",
                status="done",
                detail=f"{crop} Conv ₹{roi1.net_profit_inr:,.0f} vs Org Benefit ₹{org.economics.total_farmer_benefit_inr:,.0f}",
            ),
            "ui_actions": [
                VoiceUIAction(action="set_crop", payload={"crop": crop}),
                VoiceUIAction(action="set_area", payload={"area_ha": area_ha}),
            ],
            "citations": [
                VoiceToolCitation(
                    tool_name="roi_calculator",
                    summary=f"{crop.title()} Net ₹{roi1.net_profit_inr:,.0f} | Organic Gain ₹{org.economics.total_farmer_benefit_inr:,.0f}",
                    data={
                        "net_profit_inr": roi1.net_profit_inr,
                        "organic_benefit_inr": org.economics.total_farmer_benefit_inr,
                    },
                )
            ],
            "kvk_escalated": False,
        }

    if tool_name == "execute_ui_command":
        cmd = str(args.get("command", "")).strip()
        cmd_map: dict[str, VoiceUIAction] = {
            "switch_tab_fpo": VoiceUIAction(action="switch_tab", payload={"tab": "fpo"}),
            "switch_tab_my_farm": VoiceUIAction(action="switch_tab", payload={"tab": "advisory"}),
            "open_soil_lab": VoiceUIAction(action="set_farmer_view", payload={"view": "soil-lab"}),
            "open_seeds_stores": VoiceUIAction(action="set_farmer_view", payload={"view": "seeds-stores"}),
            "open_machinery_plan": VoiceUIAction(action="set_farmer_view", payload={"view": "machinery-plan"}),
            "open_organic_hub": VoiceUIAction(action="set_farmer_view", payload={"view": "organic-hub"}),
            "open_satellite_radar": VoiceUIAction(action="set_farmer_view", payload={"view": "satellite-radar"}),
            "open_agronomist_lab": VoiceUIAction(action="set_farmer_view", payload={"view": "agronomist-lab"}),
            "open_future_page": VoiceUIAction(action="open_future_page", payload={"url": "/future"}),
            "open_fpo_console": VoiceUIAction(action="open_future_page", payload={"url": "/fpo"}),
            "open_auth": VoiceUIAction(action="open_auth", payload={"mode": "login"}),
            "print_slip": VoiceUIAction(action="print_slip", payload={}),
        }
        if cmd == "set_language" and args.get("language"):
            target_lang = normalize_supported_lang(str(args["language"]))
            if target_lang is None:
                return {
                    "result": {
                        "executed": False,
                        "error": f"Unsupported language: {args.get('language')}",
                        "supported": list(SUPPORTED_LANG_CODES),
                    },
                    "step": VoiceThinkingStep(
                        tool_name="ui_control",
                        status="skipped",
                        detail=f"Unsupported language {args.get('language')}",
                    ),
                    "ui_actions": [],
                    "citations": [],
                    "kvk_escalated": False,
                }
            act = VoiceUIAction(action="set_language", payload={"language": target_lang})
            ui_actions.append(act)
            persisted = False
            if profile is not None:
                try:
                    farmer_store.update_profile(profile.id, FarmerProfileUpdate(preferred_language=target_lang))  # type: ignore[arg-type]
                    ctx["preferred_language"] = target_lang
                    persisted = True
                except Exception as exc:
                    logger.warning("Unable to persist preferred_language for farmer %s: %s", profile.id, exc)
            return {
                "result": {
                    "executed": True,
                    "command": cmd,
                    "language": target_lang,
                    "persisted_to_profile": persisted,
                },
                "step": VoiceThinkingStep(tool_name="ui_control", status="done", detail=f"Language -> {target_lang}"),
                "ui_actions": ui_actions,
                "citations": [
                    VoiceToolCitation(
                        tool_name="ui_control",
                        summary=f"Switched language to {target_lang}",
                        data={"command": cmd, "language": target_lang, "persisted_to_profile": persisted},
                    )
                ],
                "kvk_escalated": False,
            }
        if cmd in cmd_map:
            ui_actions.append(cmd_map[cmd])
        return {
            "result": {"executed": True, "command": cmd},
            "step": VoiceThinkingStep(tool_name="ui_control", status="done", detail=f"Triggered {cmd}"),
            "ui_actions": ui_actions,
            "citations": [VoiceToolCitation(tool_name="ui_control", summary=f"Executed {cmd}", data={"command": cmd})],
            "kvk_escalated": False,
        }

    return {
        "result": {"error": f"Unknown tool: {tool_name}"},
        "step": VoiceThinkingStep(tool_name=tool_name, status="skipped", detail="Unknown tool"),
        "ui_actions": [],
        "citations": [],
        "kvk_escalated": False,
    }
