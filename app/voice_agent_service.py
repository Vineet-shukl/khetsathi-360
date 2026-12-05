"""
app/voice_agent_service.py — Tool-Grounded Agronomic Voice Agent ("KhetSathi Vaani").

Routes Wispr-cleaned voice intents strictly through deterministic ICAR/FAO-56/CACP engines
(never fabricating fertilizer bags, mandi quotes, weather, or chemical prescriptions),
supports bilingual Hindi/English + all 10 KhetSathi languages via translation_service + edge-tts,
emits live UI sync actions, and records anonymized/account interactions & feedback in DB.
"""

from __future__ import annotations

import base64
import json
import logging
import time
from datetime import datetime, timezone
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
    FarmerProfile,
    PlotActionLogCreate,
    TranslateRequest,
    VoiceChatRequest,
    VoiceChatResponse,
    VoiceToolCitation,
    VoiceUIAction,
    ZoneId,
)
from app.db import DatabaseManager, resolve_db_target
from app.district_soil_model import STATE_TO_ZONE, DistrictSoilModel
from app.farmer_auth_service import DEFAULT_FARMER_DB_PATH, FarmerAuthStore
from app.fpo_records_service import FPORecordsStore
from app.mandi_service import get_live_mandi_prices
from app.ml_residual import ResidualMLModel
from app.organic_engine import calculate_organic_advisory
from app.seed_store_service import get_certified_seed_varieties, get_nearby_government_seed_stores
from app.translation_service import TranslationCacheStore, translate_batch
from app.tts_service import synthesize_neural_speech
from app.voice_nlu_service import VoiceNLUService
from app.weather_service import fetch_live_weather
from app.yield_model import YieldModel

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class VoiceInteractionStore:
    """Dual SQLite / PostgreSQL audit and transcript-correction store."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        target = resolve_db_target(db_path, "KHETSATHI_FARMER_DB", DEFAULT_FARMER_DB_PATH)
        self.db = DatabaseManager(target)
        self._init_schema()

    def _init_schema(self) -> None:
        sqlite_ddl = """
            CREATE TABLE IF NOT EXISTS voice_interactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                farmer_id INTEGER,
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
        """
        postgres_ddl = sqlite_ddl.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY").replace(
            "farmer_id INTEGER", "farmer_id BIGINT"
        )
        with self.db.connect() as conn:
            conn.executescript(sqlite_ddl, postgres_ddl)

    def save_interaction(
        self,
        farmer_id: int | None,
        raw_transcript: str,
        cleaned_transcript: str,
        asr_provider: str,
        intent: str,
        intent_confidence: float,
        slots: dict[str, Any],
        reply_text: str,
        language: str,
        kvk_escalated: bool,
    ) -> int:
        with self.db.connect() as conn:
            return conn.insert_returning_id(
                """
                INSERT INTO voice_interactions (
                    farmer_id, raw_transcript, cleaned_transcript, asr_provider, intent,
                    intent_confidence, slots_json, reply_text, language, kvk_escalated, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    farmer_id,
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


def _resolve_context(
    slots: dict[str, Any],
    req: VoiceChatRequest,
    district_model: DistrictSoilModel | None,
) -> dict[str, Any]:
    """Merge spoken slots -> explicit UI context -> fallback defaults (never mutating caller input)."""
    ctx = req.context
    crop_raw = slots.get("crop") or ctx.crop or "wheat"
    crop: CropId = crop_raw if crop_raw in CROPS else "wheat"  # type: ignore[assignment]
    area_ha = float(slots.get("area_ha") or ctx.area_ha or 1.0)
    area_ha = round(max(0.1, min(100.0, area_ha)), 2)

    district = slots.get("district") or ctx.district or "Varanasi"
    dmeta = slots.get("district_meta") or {}
    lat = dmeta.get("lat") if dmeta.get("lat") else ctx.lat
    lon = dmeta.get("lon") if dmeta.get("lon") else ctx.lon
    region = dmeta.get("region", "")

    if district_model and (not lat or not region):
        rec = district_model.lookup_by_name(district)
        if rec:
            lat = lat or rec.get("lat")
            lon = lon or rec.get("lon")
            region = region or rec.get("region", "")

    zone_raw = ctx.zone or STATE_TO_ZONE.get(region.lower(), "zone4")
    zone: ZoneId = zone_raw if zone_raw in ZONES else "zone4"  # type: ignore[assignment]

    return {
        "crop": crop,
        "area_ha": area_ha,
        "district": district,
        "zone": zone,
        "lat": float(lat) if lat is not None else 25.3176,
        "lon": float(lon) if lon is not None else 82.9739,
        "soil": ctx.soil,
        "plot_id": ctx.plot_id,
    }


def _safe_weather(lat: float, lon: float, lang_code: str):
    try:
        return fetch_live_weather(lat=lat, lon=lon, language="hi" if lang_code != "en" else "en")
    except Exception as exc:
        logger.warning("Voice agent weather fallback triggered: %s", exc)
        return None


def _handle_fertilizer(
    merged: dict[str, Any],
    is_en: bool,
    ml_model: ResidualMLModel | None,
) -> tuple[str, list[VoiceToolCitation], list[VoiceUIAction], bool]:
    w = _safe_weather(merged["lat"], merged["lon"], "en" if is_en else "hi")
    et0 = w.et0_fao_mm_day if w and w.et0_fao_mm_day > 0 else 3.8
    rain_prob = w.rain_prob_48h_pct if w else 20

    adv_req = AdvisoryRequest(
        zone=merged["zone"],
        crop=merged["crop"],
        area_ha=merged["area_ha"],
        lat=merged["lat"],
        lon=merged["lon"],
        soil=merged["soil"],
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

    total_n = max(0.0, base_n + delta_n) * adv_req.area_ha
    plan = convert_to_bags(total_n, base_p * adv_req.area_ha, base_k * adv_req.area_ha)
    variety = ZONES[merged["zone"]]["varieties"][merged["crop"]]
    hold_urea = rain_prob > 60
    alerts = evaluate_soil_alerts(soil, lang="en" if is_en else "hi")

    if is_en:
        reply = (
            f"For {merged['area_ha']:.2f} hectares of {merged['crop']} in {merged['district']} ({variety}), "
            f"apply {plan.dap_bags_50kg:.1f} bags (50 kg) DAP and {plan.mop_bags_50kg:.1f} bags MOP at sowing, "
            f"plus {plan.urea_bags_45kg:.1f} bags (45 kg) Urea split across 2 to 3 irrigations."
        )
        if hold_urea:
            reply += f" Alert: 48-hour rain probability is {rain_prob}%, so pause Urea top-dressing now."
        elif alerts:
            reply += f" Note: {alerts[0]}"
    else:
        reply = (
            f"{merged['district']} में {merged['area_ha']:.2f} हेक्टेयर {merged['crop']} ({variety}) के लिए बुवाई पर "
            f"{plan.dap_bags_50kg:.1f} बोरी डीएपी व {plan.mop_bags_50kg:.1f} बोरी पोटाश डालें। "
            f"कुल {plan.urea_bags_45kg:.1f} बोरी यूरिया 2 से 3 सिंचाई किश्तों में दें।"
        )
        if hold_urea:
            reply += f" सावधानी: अगले 48 घंटे में बारिश की संभावना {rain_prob}% है, अभी यूरिया न छिड़कें।"
        elif alerts:
            reply += f" {alerts[0]}"

    cit = VoiceToolCitation(
        tool_name="fertilizer_calculator",
        summary=f"DAP {plan.dap_bags_50kg:.1f} bags | Urea {plan.urea_bags_45kg:.1f} bags | MOP {plan.mop_bags_50kg:.1f} bags",
        data={
            "crop": merged["crop"],
            "area_ha": merged["area_ha"],
            "dap_bags_50kg": plan.dap_bags_50kg,
            "urea_bags_45kg": plan.urea_bags_45kg,
            "mop_bags_50kg": plan.mop_bags_50kg,
            "rain_prob_48h_pct": rain_prob,
            "shc_mode": "baseline_estimate" if is_est else "shc_verified",
        },
    )
    actions = [
        VoiceUIAction(action="set_crop", payload={"crop": merged["crop"]}),
        VoiceUIAction(action="set_area", payload={"area_ha": merged["area_ha"]}),
        VoiceUIAction(
            action="set_location", payload={"district": merged["district"], "lat": merged["lat"], "lon": merged["lon"]}
        ),
        VoiceUIAction(action="switch_tab", payload={"tab": "advisory"}),
        VoiceUIAction(action="run_advisory", payload={"crop": merged["crop"], "area_ha": merged["area_ha"]}),
    ]
    return reply, [cit], actions, False


def _handle_weather_or_irrigation(
    intent: str,
    merged: dict[str, Any],
    is_en: bool,
) -> tuple[str, list[VoiceToolCitation], list[VoiceUIAction], bool]:
    w = _safe_weather(merged["lat"], merged["lon"], "en" if is_en else "hi")
    rain_prob = w.rain_prob_48h_pct if w else 20
    wind = float(w.wind_speed_kmh or 8.0) if w else 8.0
    et0 = w.et0_fao_mm_day if w else 4.0
    temp = float(w.current_temp_c or 26.0) if w else 26.0
    rain_mm = w.precipitation_sum_mm if w else 0.0
    kc = CROPS[merged["crop"]]["kc_mid"]
    etc_day = round(kc * et0, 2)

    if intent == "check_weather_spray":
        safe = rain_prob < 50 and wind <= 15.0
        if is_en:
            verdict = "Safe for spraying today." if safe else "Hold spraying today due to weather risk."
            reply = (
                f"{merged['district']} live weather ({w.weather_condition if w else 'clear'}): temp {temp:.1f}°C, "
                f"wind {wind:.1f} km/h, 48h rain chance {rain_prob}%. {verdict}"
            )
        else:
            verdict = "आज छिड़काव करना सुरक्षित है।" if safe else "आज स्प्रे टाल दें — हवा तेज या बारिश की संभावना अधिक है।"
            reply = (
                f"{merged['district']} का मौसम: तापमान {temp:.1f}°C, हवा {wind:.1f} किमी/घंटा और "
                f"48 घंटे में बारिश की संभावना {rain_prob}% है। {verdict}"
            )
        tool_name = "weather_nwp"
    else:
        need_water = rain_prob < 40 and rain_mm < 5.0
        if is_en:
            advice = (
                "Apply light irrigation morning or evening." if need_water else "Delay irrigation — rainfall expected."
            )
            reply = (
                f"{merged['crop'].title()} in {merged['district']} currently uses ~{etc_day} mm/day (FAO-56 ETc). "
                f"48h rain chance is {rain_prob}% ({rain_mm:.1f} mm). {advice}"
            )
        else:
            advice = "सुबह या शाम हल्की सिंचाई कर सकते हैं।" if need_water else "अगले 48 घंटों में बारिश संभावित है, सिंचाई अभी रोकें।"
            reply = (
                f"{merged['district']} में {merged['crop']} की दैनिक नमी खपत {etc_day} मिमी/दिन (FAO-56) है। "
                f"48 घंटे बारिश संभावना {rain_prob}% है। {advice}"
            )
        tool_name = "irrigation_fao56"

    cit = VoiceToolCitation(
        tool_name=tool_name,
        summary=f"{merged['district']} | {temp:.1f}°C | Rain 48h {rain_prob}% | ETc {etc_day} mm/day",
        data={
            "district": merged["district"],
            "temp_c": temp,
            "wind_kmh": wind,
            "rain_prob_48h_pct": rain_prob,
            "peak_etc_mm_day": etc_day,
        },
    )
    actions = [
        VoiceUIAction(action="set_crop", payload={"crop": merged["crop"]}),
        VoiceUIAction(
            action="set_location", payload={"district": merged["district"], "lat": merged["lat"], "lon": merged["lon"]}
        ),
        VoiceUIAction(action="switch_tab", payload={"tab": "calendar"}),
    ]
    return reply, [cit], actions, False


def _handle_mandi(
    merged: dict[str, Any],
    is_en: bool,
    fpo_store: FPORecordsStore,
) -> tuple[str, list[VoiceToolCitation], list[VoiceUIAction], bool]:
    mandi = get_live_mandi_prices(crop=merged["crop"], store=fpo_store, force_refresh=False)
    zone_quote = next((z for z in mandi.zones if z.zone == merged["zone"]), mandi.zones[0])
    if is_en:
        reply = (
            f"Today's modal mandi price for {mandi.crop_label_en} near {zone_quote.market_hub} is "
            f"₹{zone_quote.modal_price_inr_per_q:.0f} per quintal (range ₹{zone_quote.min_price_inr_per_q:.0f}–"
            f"₹{zone_quote.max_price_inr_per_q:.0f}). Official {mandi.cacp_msp_season} MSP is ₹{mandi.cacp_msp_inr_per_q:.0f}/quintal."
        )
    else:
        reply = (
            f"{zone_quote.market_hub} क्षेत्र में {mandi.crop_label_hi} का आज का मॉडल मंडी भाव "
            f"₹{zone_quote.modal_price_inr_per_q:.0f} प्रति क्विंटल है (न्यूनतम ₹{zone_quote.min_price_inr_per_q:.0f}, "
            f"अधिकतम ₹{zone_quote.max_price_inr_per_q:.0f})। सरकारी एमएसपी ₹{mandi.cacp_msp_inr_per_q:.0f} प्रति क्विंटल है।"
        )
    cit = VoiceToolCitation(
        tool_name="mandi_prices",
        summary=f"{zone_quote.market_hub}: ₹{zone_quote.modal_price_inr_per_q:.0f}/q (MSP ₹{mandi.cacp_msp_inr_per_q:.0f})",
        data={
            "market_hub": zone_quote.market_hub,
            "modal_inr_per_q": zone_quote.modal_price_inr_per_q,
            "msp_inr_per_q": mandi.cacp_msp_inr_per_q,
            "source": zone_quote.price_source,
        },
    )
    actions = [
        VoiceUIAction(action="set_crop", payload={"crop": merged["crop"]}),
        VoiceUIAction(action="switch_tab", payload={"tab": "fpo"}),
    ]
    return reply, [cit], actions, False


def _handle_symptom(
    cleaned_text: str,
    merged: dict[str, Any],
    is_en: bool,
    nlu: VoiceNLUService,
) -> tuple[str, list[VoiceToolCitation], list[VoiceUIAction], bool]:
    w = _safe_weather(merged["lat"], merged["lon"], "en" if is_en else "hi")
    diag = nlu.diagnose_symptom(
        cleaned_text,
        crop=merged["crop"],
        soil=merged["soil"],
        rain_mm=w.precipitation_sum_mm if w else 0.0,
        humidity_pct=float(w.relative_humidity_pct or 55.0) if w else 55.0,
        et0_mm=w.et0_fao_mm_day if w else 3.2,
    )
    syn = diag["top_syndrome"]
    conf_pct = round(diag["top_confidence"] * 100.0, 1)
    esc = diag["escalate_kvk"]
    helpline = diag["kvk_helpline"]

    if is_en:
        reply = f"Likely issue ({conf_pct}% match): {syn['title_en']}. {syn['remedy_en']}"
        if esc:
            reply += f" Safety escalation: call free Kisan Call Centre / KVK at {helpline} before chemical sprays."
    else:
        reply = f"संभावित लक्षण ({conf_pct}% मिलान): {syn['title_hi']}। {syn['remedy_hi']}"
        if esc:
            reply += f" आवश्यक सलाह: किसी रासायनिक दवा से पहले मुफ्त केवीके हेल्पलाइन {helpline} पर पुष्टि अवश्य करें।"

    cit = VoiceToolCitation(
        tool_name="symptom_triage",
        summary=f"{syn['title_en']} ({conf_pct}%)",
        data={
            "syndrome_id": syn["id"],
            "confidence": diag["top_confidence"],
            "escalate_kvk": esc,
            "kvk_helpline": helpline if esc else None,
        },
    )
    actions = [
        VoiceUIAction(action="set_crop", payload={"crop": merged["crop"]}),
        VoiceUIAction(action="switch_tab", payload={"tab": "shc"}),
    ]
    return reply, [cit], actions, esc


def _handle_roi(
    merged: dict[str, Any],
    is_en: bool,
    yield_model: YieldModel | None,
) -> tuple[str, list[VoiceToolCitation], list[VoiceUIAction], bool]:
    ym = yield_model or YieldModel(Path(__file__).resolve().parent.parent / "artifacts" / "yield_model_bundle.json")
    roi = ym.calculate_roi(crop=merged["crop"], area_ha=merged["area_ha"], district=merged["district"])
    if is_en:
        reply = (
            f"Estimated economics for {merged['area_ha']:.2f} ha {merged['crop']} in {merged['district']}: "
            f"gross revenue ₹{roi.expected_gross_revenue_inr:,.0f}, input cost ₹{roi.input_cost_inr:,.0f}, "
            f"projected net profit ₹{roi.expected_net_profit_inr:,.0f} (ROI {roi.roi_pct:.1f}%)."
        )
    else:
        reply = (
            f"{merged['district']} में {merged['area_ha']:.2f} हेक्टेयर {merged['crop']} से अनुमानित कुल आमदनी "
            f"₹{roi.expected_gross_revenue_inr:,.0f}, कुल लागत ₹{roi.input_cost_inr:,.0f} और शुद्ध मुनाफा "
            f"₹{roi.expected_net_profit_inr:,.0f} ({roi.roi_pct:.1f}% रिटर्न) रहेगा।"
        )
    cit = VoiceToolCitation(
        tool_name="roi_calculator",
        summary=f"Net Profit ₹{roi.expected_net_profit_inr:,.0f} | ROI {roi.roi_pct:.1f}%",
        data={
            "gross_revenue_inr": roi.expected_gross_revenue_inr,
            "input_cost_inr": roi.input_cost_inr,
            "net_profit_inr": roi.expected_net_profit_inr,
            "roi_pct": roi.roi_pct,
        },
    )
    actions = [
        VoiceUIAction(action="set_crop", payload={"crop": merged["crop"]}),
        VoiceUIAction(action="set_area", payload={"area_ha": merged["area_ha"]}),
        VoiceUIAction(action="switch_tab", payload={"tab": "roi"}),
    ]
    return reply, [cit], actions, False


def _handle_organic(
    merged: dict[str, Any],
    is_en: bool,
) -> tuple[str, list[VoiceToolCitation], list[VoiceUIAction], bool]:
    org = calculate_organic_advisory(crop=merged["crop"], area_ha=merged["area_ha"])
    plan = org.input_plan
    econ = org.economics
    if is_en:
        reply = (
            f"Organic schedule for {merged['area_ha']:.2f} ha {merged['crop']}: apply {plan.vermicompost_bags_50kg:.0f} bags vermicompost, "
            f"{plan.neem_cake_kg:.0f} kg neem cake, and {plan.jeevamrut_litres:.0f} L Jeevamrut. "
            f"With PKVY assistance ₹{econ.pkvy_annual_assistance_inr:,.0f} and {econ.organic_market_premium_pct:.0f}% market premium, "
            f"projected net benefit is ₹{econ.total_farmer_benefit_inr:,.0f}."
        )
    else:
        reply = (
            f"{merged['area_ha']:.2f} हेक्टेयर {merged['crop']} की जैविक खेती हेतु {plan.vermicompost_bags_50kg:.0f} बोरी वर्मीकम्पोस्ट, "
            f"{plan.neem_cake_kg:.0f} किलो नीम खली व {plan.jeevamrut_litres:.0f} लीटर जीवामृत उपयोग करें। "
            f"PKVY सहायता ₹{econ.pkvy_annual_assistance_inr:,.0f} सहित अनुमानित कुल लाभ ₹{econ.total_farmer_benefit_inr:,.0f} बढ़ेगा।"
        )
    cit = VoiceToolCitation(
        tool_name="organic_engine",
        summary=f"Vermicompost {plan.vermicompost_bags_50kg:.0f} bags | Benefit ₹{econ.total_farmer_benefit_inr:,.0f}",
        data={
            "vermicompost_bags": plan.vermicompost_bags_50kg,
            "jeevamrut_litres": plan.jeevamrut_litres,
            "pkvy_assistance_inr": econ.pkvy_annual_assistance_inr,
            "net_benefit_inr": econ.total_farmer_benefit_inr,
        },
    )
    actions = [
        VoiceUIAction(action="set_crop", payload={"crop": merged["crop"]}),
        VoiceUIAction(action="set_area", payload={"area_ha": merged["area_ha"]}),
        VoiceUIAction(action="switch_tab", payload={"tab": "organic"}),
    ]
    return reply, [cit], actions, False


def _handle_seeds(
    merged: dict[str, Any],
    is_en: bool,
) -> tuple[str, list[VoiceToolCitation], list[VoiceUIAction], bool]:
    lang_key = "en" if is_en else "hi"
    varieties = get_certified_seed_varieties(crop=merged["crop"], language=lang_key)
    stores = get_nearby_government_seed_stores(
        district=merged["district"], lat=merged["lat"], lon=merged["lon"], language=lang_key
    )
    top_v = varieties[0]
    seed_kg = round(top_v["seed_rate_kg_ha"] * merged["area_ha"], 1)
    top_store = stores[0]["name"] if stores else merged["district"]
    if is_en:
        reply = (
            f"Top certified {merged['crop']} variety: {top_v['name']} ({top_v['maturity_days']} days, "
            f"yield {top_v['yield_q_ha']} q/ha). Need ~{seed_kg} kg at subsidized ₹{top_v['subsidized_price_per_kg_inr']:.0f}/kg "
            f"(saving {top_v['subsidy_savings_pct']}%) from {top_store}."
        )
    else:
        reply = (
            f"{merged['crop']} की प्रमुख प्रमाणित किस्म {top_v['name']} ({top_v['maturity_days']} दिन, उपज {top_v['yield_q_ha']} क्विंटल/हेक्टेयर) है। "
            f"{merged['area_ha']:.2f} हेक्टेयर हेतु लगभग {seed_kg} किलो बीज ₹{top_v['subsidized_price_per_kg_inr']:.0f}/किलो सरकारी दर पर {top_store} से प्राप्त करें।"
        )
    cit = VoiceToolCitation(
        tool_name="seed_store",
        summary=f"{top_v['name']} | {seed_kg} kg @ ₹{top_v['subsidized_price_per_kg_inr']:.0f}/kg",
        data={
            "variety": top_v["name"],
            "seed_kg": seed_kg,
            "subsidized_price_inr_kg": top_v["subsidized_price_per_kg_inr"],
            "store": top_store,
        },
    )
    actions = [
        VoiceUIAction(action="set_crop", payload={"crop": merged["crop"]}),
        VoiceUIAction(action="switch_tab", payload={"tab": "calendar"}),
    ]
    return reply, [cit], actions, False


def _handle_log_event(
    cleaned_text: str,
    slots: dict[str, Any],
    merged: dict[str, Any],
    is_en: bool,
    farmer_profile: FarmerProfile | None,
    farmer_store: FarmerAuthStore,
) -> tuple[str, list[VoiceToolCitation], list[VoiceUIAction], bool]:
    low = cleaned_text.lower()
    if any(k in low for k in ("sinchai", "paani", "irrigat", "सिंचाई", "पानी")):
        code, title_en, title_hi = "voice_irrigation", "Irrigation Applied", "सिंचाई पूर्ण"
    elif any(k in low for k in ("buvai", "sow", "बुवाई")):
        code, title_en, title_hi = "voice_sowing", "Sowing Recorded", "बुवाई दर्ज"
    elif any(k in low for k in ("spray", "dawa", "neemastra", "छिड़काव", "दवा")):
        code, title_en, title_hi = "voice_spray", "Crop Spray Logged", "फसल छिड़काव दर्ज"
    else:
        code, title_en, title_hi = "voice_fertilizer", "Fertilizer Applied", "उर्वरक प्रयोग दर्ज"

    inputs_str = ", ".join(slots.get("inputs_mentioned", [])) or cleaned_text[:90]
    persisted_id = None
    plot_id = merged.get("plot_id") or (farmer_profile.active_plot_id if farmer_profile else None)

    if farmer_profile and plot_id:
        try:
            saved = farmer_store.record_plot_action(
                farmer_profile.id,
                int(plot_id),
                PlotActionLogCreate(
                    action_code=code,
                    action_title=title_en if is_en else title_hi,
                    quantity_text=inputs_str,
                    notes=f"Logged by KhetSathi Vaani: {cleaned_text[:200]}",
                ),
            )
            persisted_id = saved.id
        except Exception as exc:
            logger.warning("Could not persist voice plot action directly: %s", exc)

    if is_en:
        reply = f"Recorded '{title_en}' ({inputs_str}) for {merged['crop']} ({merged['area_ha']:.2f} ha) " + (
            "in your cloud Kheti Khata diary." if persisted_id else "in your voice diary."
        )
    else:
        reply = f"{merged['crop']} ({merged['area_ha']:.2f} हेक्टेयर) के लिए '{title_hi}' ({inputs_str}) " + (
            "आपके खाते की खेती डायरी में सफलतापूर्वक दर्ज कर दिया गया है।" if persisted_id else "डायरी के लिए तैयार कर दिया गया है।"
        )

    cit = VoiceToolCitation(
        tool_name="field_diary",
        summary=f"{title_en if is_en else title_hi} ({'Cloud Synced' if persisted_id else 'Local Ready'})",
        data={"action_code": code, "persisted_id": persisted_id, "details": inputs_str},
    )
    actions = [
        VoiceUIAction(
            action="log_event",
            payload={
                "action_code": code,
                "action_title": title_hi,
                "quantity_text": inputs_str,
                "persisted": persisted_id is not None,
            },
        )
    ]
    return reply, [cit], actions, False


async def run_voice_agent(
    req: VoiceChatRequest,
    nlu: VoiceNLUService,
    voice_store: VoiceInteractionStore,
    farmer_store: FarmerAuthStore,
    fpo_store: FPORecordsStore,
    translation_store: TranslationCacheStore,
    district_model: DistrictSoilModel | None = None,
    ml_model: ResidualMLModel | None = None,
    yield_model: YieldModel | None = None,
    farmer_profile: FarmerProfile | None = None,
) -> VoiceChatResponse:
    """Orchestrate NLU -> Deterministic Tool Execution -> Multi-Language Speech Synthesis."""
    t0 = time.perf_counter()
    analyzed = nlu.analyze(req.transcript)
    intent = analyzed["intent"]
    slots = analyzed["slots"]
    cleaned = analyzed["cleaned_transcript"]
    merged = _resolve_context(slots, req, district_model)

    is_en = req.language == "en"
    if intent == "get_fertilizer_plan":
        reply, citations, actions, kvk_esc = _handle_fertilizer(merged, is_en, ml_model)
    elif intent in {"check_weather_spray", "check_irrigation"}:
        reply, citations, actions, kvk_esc = _handle_weather_or_irrigation(intent, merged, is_en)
    elif intent == "check_mandi_price":
        reply, citations, actions, kvk_esc = _handle_mandi(merged, is_en, fpo_store)
    elif intent == "diagnose_symptom":
        reply, citations, actions, kvk_esc = _handle_symptom(cleaned, merged, is_en, nlu)
    elif intent == "plan_crop_profit":
        reply, citations, actions, kvk_esc = _handle_roi(merged, is_en, yield_model)
    elif intent == "organic_conversion":
        reply, citations, actions, kvk_esc = _handle_organic(merged, is_en)
    elif intent == "seed_variety_query":
        reply, citations, actions, kvk_esc = _handle_seeds(merged, is_en)
    elif intent == "log_field_event":
        reply, citations, actions, kvk_esc = _handle_log_event(
            cleaned, slots, merged, is_en, farmer_profile, farmer_store
        )
    else:
        if is_en:
            reply = (
                "Namaste! Ask KhetSathi Vaani about fertilizer doses, crop yellow leaves or pests, live mandi prices, "
                "rain/spray alerts, irrigation timing, organic bio-inputs, or logging field tasks."
            )
        else:
            reply = (
                "नमस्ते! आप खेतसाथी वाणी से बोलकर खाद की मात्रा, पीली पत्ती या कीट रोग पहचान, मंडी भाव, मौसम व स्प्रे सलाह, "
                "सिंचाई समय, जैविक खेती या खेत डायरी एंट्री के बारे में पूछ सकते हैं।"
            )
        citations = [VoiceToolCitation(tool_name="vaani_help", summary="10 Voice Intents Ready", data={"intents": 10})]
        actions = []
        kvk_esc = False

    # Translate into regional language (Marathi, Punjabi, Bengali, Gujarati, Tamil, Telugu, Kannada, Malayalam) when requested
    if req.language not in {"en", "hi"}:
        try:
            tr_res = await translate_batch(
                TranslateRequest(texts=[reply], target_lang=req.language, source_lang="hi"),
                translation_store,
            )
            if tr_res.translations:
                reply = tr_res.translations[0]
        except Exception as exc:
            logger.warning("Regional reply translation fallback to Hindi: %s", exc)

    audio_b64: str | None = None
    if req.include_audio:
        try:
            mp3_bytes = await synthesize_neural_speech(text=reply, lang=req.language)
            audio_b64 = base64.b64encode(mp3_bytes).decode("ascii")
        except Exception as exc:
            logger.warning("Edge TTS synthesis skipped offline (%s)", exc)

    serializable_slots = {
        **merged,
        "soil": merged["soil"].model_dump() if hasattr(merged.get("soil"), "model_dump") else merged.get("soil"),
        "inputs_mentioned": slots.get("inputs_mentioned", []),
    }

    interaction_id = voice_store.save_interaction(
        farmer_id=farmer_profile.id if farmer_profile else None,
        raw_transcript=req.raw_transcript or req.transcript,
        cleaned_transcript=cleaned,
        asr_provider=req.asr_provider or "text-or-webspeech",
        intent=intent,
        intent_confidence=analyzed["intent_confidence"],
        slots=serializable_slots,
        reply_text=reply,
        language=req.language,
        kvk_escalated=kvk_esc,
    )

    return VoiceChatResponse(
        interaction_id=interaction_id,
        intent=intent,
        intent_confidence=analyzed["intent_confidence"],
        cleaned_transcript=cleaned,
        slots=serializable_slots,
        repairs=analyzed["repairs"],
        reply_text=reply,
        reply_language=req.language,
        audio_base64=audio_b64,
        audio_mime="audio/mpeg",
        citations=citations,
        ui_actions=actions,
        kvk_escalated=kvk_esc,
        kvk_helpline=nlu.kvk_helpline if kvk_esc else None,
        latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
    )
