"""
app/season_analytics_service.py — Personalized Logged-In Farmer Crop Season Analytics.

Syncs daily recorded weather (from sowing_date to today) per farmer plot and
computes:
  - Cumulative Thermal Time (GDD) & current crop phenology stage
  - Stage-weighted FAO-56 Crop Evapotranspiration (ETc) vs Effective Rainfall
  - Heat stress, frost, heavy-rain leaching, and high-humidity windows
  - Exact plot-scaled prescriptions: WHAT to perform today & HOW MUCH (liters/hours,
    Urea kg / 45kg bags, Zinc Sulphate kg), personalized to soil & irrigation.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING

from app.baseline_engine import compute_baseline_npk_ha, convert_to_bags, resolve_soil
from app.contracts import (
    AdvisoryRequest,
    CropId,
    DailyWeatherRecord,
    FarmerPlot,
    PlotSeasonWeatherResponse,
    RecommendedPlotAction,
    SeasonActionSummary,
)
from app.weather_service import fetch_historical_weather_range, ist_today

if TYPE_CHECKING:
    from app.farmer_auth_service import FarmerAuthStore
    from app.fpo_records_service import FPORecordsStore

MAX_LOOKBACK_DAYS = 240

# (t_base_c, maturity_das, [(stage_code, max_das, kc, en_label, hi_label), ...])
_CROP_PHENOLOGY: dict[CropId, dict] = {
    "wheat": {
        "t_base": 5.0,
        "maturity_das": 130,
        "stages": [
            ("emergence", 15, 0.45, "Emergence & Seedling", "अंकुरण व प्रारंभिक अवस्था"),
            ("cri", 28, 0.78, "CRI Root Initiation (Critical)", "ताज जड़ (CRI) — अति संवेदनशील"),
            ("tillering", 55, 1.05, "Active Tillering", "कल्ले निकलने की अवस्था"),
            ("flowering", 88, 1.15, "Booting & Flowering", "बाली निकलना व फूल अवस्था"),
            ("grain_fill", 118, 0.90, "Grain Filling / Milking", "दाना भराव अवस्था"),
            ("maturity", 999, 0.40, "Harvest Maturity", "कटाई के लिए तैयार"),
        ],
    },
    "rice": {
        "t_base": 10.0,
        "maturity_das": 125,
        "stages": [
            ("establishment", 20, 1.05, "Transplanting & Root Set", "रोपाई व जड़ पकड़ अवस्था"),
            ("tillering", 45, 1.12, "Active Tillering", "कल्ले निकलना"),
            ("panicle", 75, 1.20, "Panicle Initiation (PI)", "बाली बनना (PI) अवस्था"),
            ("flowering", 98, 1.20, "Heading & Flowering", "फूल व दाना बनना"),
            ("ripening", 118, 0.95, "Grain Ripening", "दाना पकना"),
            ("maturity", 999, 0.65, "Harvest Maturity", "कटाई हेतु पकना"),
        ],
    },
    "maize": {
        "t_base": 10.0,
        "maturity_das": 105,
        "stages": [
            ("emergence", 15, 0.45, "Emergence (V2)", "अंकुरण अवस्था"),
            ("knee_high", 38, 0.85, "Knee-High Vegetative (V6)", "घुटने तक बढ़वार अवस्था"),
            ("tasseling", 65, 1.20, "Tasseling & Silking (Critical)", "मंजरी व रेशा (क्रांतिक अवस्था)"),
            ("grain_fill", 92, 0.95, "Cob Filling", "भुट्टा दाना भराव"),
            ("maturity", 999, 0.55, "Physiological Maturity", "पकाई व कटाई अवस्था"),
        ],
    },
    "mustard": {
        "t_base": 5.0,
        "maturity_das": 120,
        "stages": [
            ("rosette", 25, 0.48, "Seedling & Rosette", "प्रारंभिक व पत्ती फैलाव"),
            ("branching", 48, 0.85, "Vegetative Branching", "शाखा निकलना"),
            ("flowering", 78, 1.10, "Flowering & Pod Set (Critical)", "फूल व फली बनना"),
            ("pod_fill", 108, 0.90, "Seed Filling in Pods", "फली में दाना भराव"),
            ("maturity", 999, 0.40, "Pod Yellowing & Harvest", "फली पीली व कटाई"),
        ],
    },
    "gram": {
        "t_base": 5.0,
        "maturity_das": 115,
        "stages": [
            ("seedling", 22, 0.42, "Emergence & Establishment", "अंकुरण व जड़ जमाव"),
            ("branching", 50, 0.82, "Pre-Flowering Branching", "फूल पूर्व शाखा विकास"),
            ("flowering", 78, 1.05, "Flowering & Pod Initiation", "फूल व घेंटी बनना"),
            ("pod_fill", 102, 0.85, "Pod Filling", "दाना भराव अवस्था"),
            ("maturity", 999, 0.35, "Dry Pod Maturity", "कटाई के लिए तैयार"),
        ],
    },
    "sugarcane": {
        "t_base": 10.0,
        "maturity_das": 300,
        "stages": [
            ("germination", 35, 0.50, "Germination & Sett Sprout", "अंकुरण अवस्था"),
            ("tillering", 95, 0.88, "Formative Tillering", "कल्ले फूटने की अवस्था"),
            ("grand_growth", 210, 1.25, "Grand Growth Phase", "तीव्र बढ़वार अवस्था"),
            ("maturity", 999, 0.78, "Ripening & Sucrose Accumulation", "पकाई व रस मिठास अवस्था"),
        ],
    },
}


def validate_sowing_date(sowing_date_str: str) -> date:
    """Validate YYYY-MM-DD sowing date is not in the future and within lookback bounds."""
    try:
        parsed = date.fromisoformat(sowing_date_str)
    except ValueError as exc:
        raise ValueError("Invalid sowing_date format. Use YYYY-MM-DD.") from exc
    today = ist_today()
    if parsed > today:
        raise ValueError("sowing_date cannot be in the future.")
    if (today - parsed).days > MAX_LOOKBACK_DAYS:
        raise ValueError(f"sowing_date cannot be older than {MAX_LOOKBACK_DAYS} days.")
    return parsed


def _stage_for_das(crop: CropId, das: int) -> tuple[str, float, str, str]:
    cfg = _CROP_PHENOLOGY.get(crop, _CROP_PHENOLOGY["wheat"])
    for code, max_das, kc, label_en, label_hi in cfg["stages"]:
        if das <= max_das:
            return code, kc, label_en, label_hi
    code, _, kc, label_en, label_hi = cfg["stages"][-1]
    return code, kc, label_en, label_hi


def sync_plot_season_weather(
    store: FarmerAuthStore,
    plot: FarmerPlot,
    refresh: bool = False,
) -> tuple[list[DailyWeatherRecord], str]:
    """
    Incrementally backfill and store missing weather dates from plot.sowing_date through today.
    Already stored historical dates remain in DB without re-fetching unless `refresh=True`.
    """
    if not plot.sowing_date:
        return [], "not_started"

    start = validate_sowing_date(plot.sowing_date)
    today = ist_today()
    existing_logs = store.list_plot_weather_logs(plot.id)
    existing_map = {rec.log_date: rec for rec in existing_logs}

    total_days = (today - start).days + 1
    expected_dates = [(start + timedelta(days=i)).isoformat() for i in range(total_days)]

    if refresh:
        # Refresh last 3 days + fill any missing earlier dates
        recent_cutoff = (today - timedelta(days=2)).isoformat()
        missing = [
            d
            for d in expected_dates
            if d not in existing_map or d >= recent_cutoff or existing_map[d].source == "seasonal_baseline_estimate"
        ]
    else:
        missing = [d for d in expected_dates if d not in existing_map]

    if not missing:
        return [existing_map[d] for d in expected_dates if d in existing_map], "cached"

    fetch_start = date.fromisoformat(missing[0])
    fetch_end = date.fromisoformat(missing[-1])
    fetched_records, sync_status = fetch_historical_weather_range(
        lat=plot.lat,
        lon=plot.lon,
        start_date=fetch_start,
        end_date=fetch_end,
    )
    missing_set = set(missing)
    to_upsert = [rec for rec in fetched_records if rec.log_date in missing_set]
    store.upsert_plot_weather_logs(plot.id, to_upsert)

    final_logs = store.list_plot_weather_logs(plot.id)
    return final_logs, sync_status


def compute_season_analytics(
    plot: FarmerPlot,
    logs: list[DailyWeatherRecord],
    completed_codes: set[str],
    lang: str = "en",
) -> tuple[SeasonActionSummary, list[RecommendedPlotAction]]:
    """Compute cumulative GDD, ETc water balance, climate stresses, and exact plot-scaled actions."""
    is_hi = lang == "hi"
    today = ist_today()
    sowing_dt = date.fromisoformat(plot.sowing_date or today.isoformat())
    das = max(0, (today - sowing_dt).days)

    cfg = _CROP_PHENOLOGY.get(plot.crop, _CROP_PHENOLOGY["wheat"])
    t_base = float(cfg["t_base"])
    stage_code, _current_kc, stage_en, stage_hi = _stage_for_das(plot.crop, das)

    cumulative_gdd = 0.0
    season_rain_mm = 0.0
    season_et0_mm = 0.0
    season_etc_mm = 0.0
    recent_14d_deficit_mm = 0.0
    heat_stress_days = 0
    frost_risk_days = 0
    heavy_rain_days = 0
    temp_sum = 0.0
    humidity_recent_max = 0.0
    rain_last_3d = 0.0

    cutoff_14d = (today - timedelta(days=13)).isoformat()
    cutoff_3d = (today - timedelta(days=2)).isoformat()

    for rec in logs:
        rec_date = date.fromisoformat(rec.log_date)
        rec_das = max(0, (rec_date - sowing_dt).days)
        _, rec_kc, _, _ = _stage_for_das(plot.crop, rec_das)

        gdd_day = max(0.0, rec.temp_mean_c - t_base)
        etc_day = rec.et0_mm * rec_kc
        eff_rain_day = min(rec.rain_mm, 45.0) * 0.80

        cumulative_gdd += gdd_day
        season_rain_mm += rec.rain_mm
        season_et0_mm += rec.et0_mm
        season_etc_mm += etc_day
        temp_sum += rec.temp_mean_c

        if rec.temp_max_c >= 35.0:
            heat_stress_days += 1
        if rec.temp_min_c <= 4.0:
            frost_risk_days += 1
        if rec.rain_mm >= 25.0:
            heavy_rain_days += 1

        if rec.log_date >= cutoff_14d:
            recent_14d_deficit_mm += max(0.0, etc_day) - eff_rain_day
        if rec.log_date >= cutoff_3d:
            rain_last_3d += rec.rain_mm
            humidity_recent_max = max(humidity_recent_max, rec.humidity_pct)

    n_logs = len(logs)
    avg_temp = round(temp_sum / n_logs, 1) if n_logs > 0 else 20.0
    eff_season_rain = season_rain_mm * 0.80
    cumulative_net_deficit = max(0.0, season_etc_mm - eff_season_rain)
    active_deficit = round(max(0.0, min(80.0, max(recent_14d_deficit_mm, cumulative_net_deficit * 0.45))), 1)
    if rain_last_3d >= 20.0:
        active_deficit = 0.0

    summary = SeasonActionSummary(
        sowing_date=sowing_dt.isoformat(),
        days_after_sowing=das,
        crop=plot.crop,
        crop_stage_code=stage_code,
        crop_stage_label=stage_hi if is_hi else stage_en,
        cumulative_gdd=round(cumulative_gdd, 1),
        avg_temp_c=avg_temp,
        season_rain_mm=round(season_rain_mm, 1),
        season_et0_mm=round(season_et0_mm, 1),
        season_etc_mm=round(season_etc_mm, 1),
        net_water_deficit_mm=round(active_deficit, 1),
        heat_stress_days=heat_stress_days,
        frost_risk_days=frost_risk_days,
        heavy_rain_days=heavy_rain_days,
        recorded_days=n_logs,
    )

    actions = _build_plot_actions(
        plot=plot,
        summary=summary,
        rain_last_3d=rain_last_3d,
        humidity_recent_max=humidity_recent_max,
        completed_codes=completed_codes,
        lang=lang,
    )
    return summary, actions


def _build_plot_actions(
    *,
    plot: FarmerPlot,
    summary: SeasonActionSummary,
    rain_last_3d: float,
    humidity_recent_max: float,
    completed_codes: set[str],
    lang: str,
) -> list[RecommendedPlotAction]:
    is_hi = lang == "hi"
    area = float(plot.area_ha)
    actions: list[RecommendedPlotAction] = []

    # 1. Personalized Plot Irrigation Prescription (What to perform & exact liters/mm/hours)
    deficit = summary.net_water_deficit_mm
    irr_depth_mm = min(60.0, max(35.0, round(deficit + 10.0, 0))) if deficit >= 18.0 else 0.0

    is_critical_water_stage = summary.crop_stage_code in ("cri", "tasseling", "panicle", "flowering")
    irr_code = f"irrigation_{summary.crop_stage_code}"

    if summary.crop_stage_code == "maturity":
        actions.append(
            RecommendedPlotAction(
                code="irrigation_stop_maturity",
                category="harvest",
                priority="recommended",
                title="Stop Irrigation Before Harvest" if not is_hi else "कटाई से पहले सिंचाई बंद करें",
                what_to_perform=(
                    "Dry out field before harvesting so grain dries evenly and machinery does not bog down."
                    if not is_hi
                    else "दाना सही से सूखने व कटाई मशीन चलाने के लिए अब सिंचाई बंद रखें।"
                ),
                how_much="0 mm (0 Liters)" if not is_hi else "0 मिमी (0 लीटर पानी)",
                reason=(
                    f"Crop reached Day {summary.days_after_sowing} ({summary.crop_stage_label}) with {summary.cumulative_gdd} GDD."
                    if not is_hi
                    else f"फसल {summary.days_after_sowing} दिन ({summary.crop_stage_label}, {summary.cumulative_gdd} GDD) पर पहुंच चुकी है।"
                ),
                completed="irrigation_stop_maturity" in completed_codes,
            )
        )
    elif rain_last_3d >= 20.0:
        actions.append(
            RecommendedPlotAction(
                code="hold_irrigation_rain",
                category="irrigation",
                priority="monitor",
                title="Hold Irrigation — Recent Rain Sufficient" if not is_hi else "सिंचाई रोकें — हाल की बारिश पर्याप्त",
                what_to_perform=(
                    "Skip irrigation and verify field drainage bunds so roots do not suffocate."
                    if not is_hi
                    else "अभी सिंचाई टालें और मेड़ नालियां खुली रखें ताकि जलभराव न हो।"
                ),
                how_much="0 mm irrigation" if not is_hi else "0 मिमी सिंचाई",
                reason=(
                    f"{rain_last_3d:.1f} mm rain recorded over last 3 days (Season total: {summary.season_rain_mm} mm)."
                    if not is_hi
                    else f"पिछले 3 दिनों में {rain_last_3d:.1f} मिमी बारिश दर्ज हुई (कुल मौसम वर्षा: {summary.season_rain_mm} मिमी)।"
                ),
                completed="hold_irrigation_rain" in completed_codes,
            )
        )
    elif deficit >= 18.0 or is_critical_water_stage:
        depth = irr_depth_mm if irr_depth_mm > 0 else 45.0
        liters = round(depth * 10_000.0 * area)
        hours = round(liters / 36_000.0, 1)
        if plot.irrigation == "rainfed":
            how_str = (
                f"{depth:.0f} mm equivalent (~{liters:,} L total); apply straw mulch @ 3 t/ha ({3 * area:.1f} t) if pond water unavailable"
                if not is_hi
                else f"{depth:.0f} मिमी पानी (~{liters:,} लीटर); सिंचाई उपलब्ध न हो तो {3 * area:.1f} टन पुआल पलवार डालें"
            )
        else:
            how_str = (
                f"{depth:.0f} mm depth = {liters:,} Liters (~{hours} hrs with 5 HP {plot.irrigation}) for {area:.2f} ha"
                if not is_hi
                else f"{depth:.0f} मिमी सिंचाई = {liters:,} लीटर (~{hours} घंटे, {area:.2f} हेक्टेयर में)"
            )
        actions.append(
            RecommendedPlotAction(
                code=irr_code,
                category="irrigation",
                priority="urgent" if (is_critical_water_stage or deficit >= 30.0) else "recommended",
                title=(
                    f"Apply Light Stage Irrigation ({summary.crop_stage_code.upper()})"
                    if not is_hi
                    else f"फसल अवस्था सिंचाई करें ({summary.crop_stage_code.upper()})"
                ),
                what_to_perform=(
                    "Irrigate root zone evenly during early morning or late evening to match cumulative ETc loss."
                    if not is_hi
                    else "मिट्टी की नमी पूरी करने के लिए सुबह या शाम के समय समान रूप से सिंचाई दें।"
                ),
                how_much=how_str,
                reason=(
                    f"14-day water deficit is {deficit:.1f} mm (Season ETc {summary.season_etc_mm} mm vs Rain {summary.season_rain_mm} mm, DAS {summary.days_after_sowing})."
                    if not is_hi
                    else f"फसल वाष्पीकरण कमी {deficit:.1f} मिमी है (कुल मौसम खपत {summary.season_etc_mm} मिमी, वर्षा {summary.season_rain_mm} मिमी, {summary.days_after_sowing} दिन)।"
                ),
                completed=irr_code in completed_codes,
            )
        )
    else:
        actions.append(
            RecommendedPlotAction(
                code=irr_code,
                category="irrigation",
                priority="monitor",
                title="Moisture Adequate — Next Check in 3 Days" if not is_hi else "मिट्टी में नमी ठीक — 3 दिन बाद जांचें",
                what_to_perform=(
                    "Check root-zone moisture at 5 cm depth before turning on pump."
                    if not is_hi
                    else "पंप चलाने से पहले 5 सेमी गहराई पर मिट्टी की नमी जांच लें।"
                ),
                how_much="0 mm today" if not is_hi else "आज 0 मिमी सिंचाई",
                reason=(
                    f"Current water deficit is low ({deficit:.1f} mm) at {summary.days_after_sowing} DAS."
                    if not is_hi
                    else f"अभी पानी की कमी कम ({deficit:.1f} मिमी) है।"
                ),
                completed=irr_code in completed_codes,
            )
        )

    # 2. Personalized Nitrogen Split & Leaching Adjustment (What fertilizer & exact kg / bags)
    adv_req = AdvisoryRequest(
        zone=plot.zone,
        crop=plot.crop,
        area_ha=max(0.1, min(100.0, area)),
        irrigation=plot.irrigation,
        soil=plot.soil,
        language="hi" if is_hi else "en",
    )
    resolved_soil, _ = resolve_soil(adv_req)
    n_ha, p_ha, k_ha = compute_baseline_npk_ha(adv_req, resolved_soil)
    total_plan = convert_to_bags(n_ha * area, p_ha * area, k_ha * area)

    if summary.days_after_sowing <= 65 and plot.crop != "gram":
        split_fraction = 0.50 if summary.days_after_sowing <= 38 else 0.25
        leaching_boost = 1.10 if summary.heavy_rain_days >= 2 else 1.0
        urea_split_kg = round(total_plan.urea_kg * split_fraction * leaching_boost, 1)
        urea_bags = round((urea_split_kg / 45.0) * 2.0) / 2.0
        split_code = f"urea_split_{'1' if summary.days_after_sowing <= 38 else '2'}"

        if rain_last_3d >= 25.0:
            what_u = (
                "Hold Urea top-dressing for 48–72 hours until heavy rain runoff stops."
                if not is_hi
                else "तेज बारिश के कारण अभी 48-72 घंटे यूरिया का छिड़काव रोकें।"
            )
            prio_u = "urgent"
        else:
            what_u = (
                "Broadcast split Urea top-dressing immediately after light irrigation."
                if not is_hi
                else "हल्की सिंचाई के ठीक बाद खड़ी फसल में संतुलित यूरिया की टॉप-ड्रेसिंग करें।"
            )
            prio_u = "recommended"

        leaching_note_en = (
            f" Includes +10% recovery for {summary.heavy_rain_days} heavy rain days."
            if summary.heavy_rain_days >= 2
            else ""
        )
        leaching_note_hi = (
            f" ({summary.heavy_rain_days} भारी बारिश दिनों के कारण +10% भरपाई सहित)"
            if summary.heavy_rain_days >= 2
            else ""
        )

        actions.append(
            RecommendedPlotAction(
                code=split_code,
                category="fertilizer",
                priority=prio_u,
                title=(
                    f"Nitrogen Top-Dressing ({'1st' if split_code.endswith('1') else '2nd'} Split)"
                    if not is_hi
                    else f"नाइट्रोजन टॉप-ड्रेसिंग ({'पहली' if split_code.endswith('1') else 'दूसरी'} खुराक)"
                ),
                what_to_perform=what_u,
                how_much=(
                    f"{urea_split_kg:.1f} kg Urea ({urea_bags:.1f} bags × 45 kg) across {area:.2f} ha"
                    if not is_hi
                    else f"{urea_split_kg:.1f} किग्रा यूरिया ({urea_bags:.1f} बोरी × 45 किग्रा, {area:.2f} हेक्टेयर में)"
                ),
                reason=(
                    f"Based on soil N={resolved_soil['n']:.0f} kg/ha & crop {plot.crop} at {summary.crop_stage_label}.{leaching_note_en}"
                    if not is_hi
                    else f"मिट्टी नाइट्रोजन {resolved_soil['n']:.0f} किग्रा/हे व {summary.crop_stage_label} अवस्था पर आधारित।{leaching_note_hi}"
                ),
                completed=split_code in completed_codes,
            )
        )

    # 3. Zinc Deficiency or Weather Stress / Fungal Guardrails
    if resolved_soil["zn"] < 0.50:
        zn_kg = round(25.0 * area, 1)
        actions.append(
            RecommendedPlotAction(
                code="zinc_sulphate_application",
                category="fertilizer",
                priority="recommended",
                title="Zinc Micronutrient Correction" if not is_hi else "जिंक सल्फेट पूर्ति खुराक",
                what_to_perform=(
                    "Broadcast Zinc Sulphate (21%) mixed with dry sand or spray 0.5% chelated Zinc."
                    if not is_hi
                    else "जिंक सल्फेट (21%) को सूखी मिट्टी में मिलाकर डालें या 0.5% घोल का छिड़काव करें।"
                ),
                how_much=f"{zn_kg:.1f} kg Zinc Sulphate (21%) for {area:.2f} ha"
                if not is_hi
                else f"{zn_kg:.1f} किग्रा जिंक सल्फेट (21%) ({area:.2f} हेक्टेयर में)",
                reason=(
                    f"Plot soil Zinc is low ({resolved_soil['zn']:.2f} ppm < 0.50 ppm threshold)."
                    if not is_hi
                    else f"प्लॉट की मिट्टी में जिंक कम ({resolved_soil['zn']:.2f} ppm < 0.50 ppm) है।"
                ),
                completed="zinc_sulphate_application" in completed_codes,
            )
        )

    if summary.heat_stress_days >= 2 or summary.frost_risk_days >= 1 or humidity_recent_max >= 85.0:
        if summary.heat_stress_days >= 2:
            code_p = "heat_stress_spray"
            title_p = "Heat Stress Protection" if not is_hi else "लू / उच्च तापमान बचाव"
            what_p = (
                "Apply light sprinkler/evening irrigation and spray 2% Potassium Nitrate (NPK 13:0:45) to protect grain weight."
                if not is_hi
                else "दाना सिकुड़ने से बचाने के लिए शाम को हल्की सिंचाई व 2% पोटाश (13:0:45) का छिड़काव करें।"
            )
            how_p = (
                f"{round(4.0 * area, 1)} kg KNO3 in {round(400 * area)} L water"
                if not is_hi
                else f"{round(4.0 * area, 1)} किग्रा पोटाश (13:0:45) {round(400 * area)} लीटर पानी में"
            )
            reason_p = (
                f"{summary.heat_stress_days} days >= 35°C recorded this season."
                if not is_hi
                else f"इस मौसम में {summary.heat_stress_days} दिन >= 35°C तापमान दर्ज हुआ।"
            )
        elif summary.frost_risk_days >= 1:
            code_p = "frost_protection"
            title_p = "Frost / Cold Wave Guardrail" if not is_hi else "पाला / शीतलहर बचाव"
            what_p = (
                "Provide light evening irrigation and create upwind orchard/bund smoke barrier on calm cold nights."
                if not is_hi
                else "पाला पड़ने वाली रात को खेत में हल्की सिंचाई व मेड़ पर धुआं करें।"
            )
            how_p = (
                f"20 mm light irrigation ({round(200_000 * area):,} L)"
                if not is_hi
                else f"20 मिमी हल्की सिंचाई ({round(200_000 * area):,} लीटर)"
            )
            reason_p = (
                f"{summary.frost_risk_days} cold nights (<= 4°C) logged since sowing."
                if not is_hi
                else f"बुवाई के बाद {summary.frost_risk_days} ठंडी रातें (<= 4°C) दर्ज हुईं।"
            )
        else:
            code_p = "humidity_fungal_scout"
            title_p = "High Humidity Disease Scout" if not is_hi else "अधिक नमी — फफूंद निगरानी"
            what_p = (
                "Inspect lower leaves for yellow rust / blight spots; spray Mancozeb or Propiconazole only if lesions appear."
                if not is_hi
                else "पत्तियों पर पीला रतुआ या धब्बों की जांच करें; लक्षण दिखने पर ही फफूंदनाशक छिड़कें।"
            )
            how_p = (
                f"{round(0.5 * area, 2)} L Propiconazole / {round(1.0 * area, 1)} kg Mancozeb in {round(400 * area)} L water"
                if not is_hi
                else f"{round(0.5 * area, 2)} ली प्रोपिकोनाज़ोल या {round(1.0 * area, 1)} किग्रा मैंकोज़ेब ({round(400 * area)} ली पानी)"
            )
            reason_p = (
                f"Peak recent humidity reached {humidity_recent_max:.0f}% (>= 85%)."
                if not is_hi
                else f"हाल में नमी {humidity_recent_max:.0f}% (>= 85%) तक पहुंची।"
            )

        actions.append(
            RecommendedPlotAction(
                code=code_p,
                category="protection",
                priority="urgent" if summary.frost_risk_days >= 1 or summary.heat_stress_days >= 3 else "recommended",
                title=title_p,
                what_to_perform=what_p,
                how_much=how_p,
                reason=reason_p,
                completed=code_p in completed_codes,
            )
        )

    return actions


def build_plot_season_report(
    store: FarmerAuthStore,
    farmer_id: int,
    plot: FarmerPlot,
    refresh: bool = False,
    lang: str = "en",
    fpo_store: FPORecordsStore | None = None,
) -> PlotSeasonWeatherResponse:
    """Orchestrate weather backfill, action retrieval, and plot-scaled recommendations."""
    logs, sync_status = sync_plot_season_weather(store, plot, refresh=refresh)
    completed_logs = store.list_plot_actions(farmer_id, plot.id, limit=30)
    completed_codes = {a.action_code for a in completed_logs}

    enrollment = fpo_store.get_active_enrollment_for_plot(farmer_id, plot.id) if fpo_store else None
    bag_ledger = fpo_store.get_bag_ledger(enrollment.id) if (fpo_store and enrollment) else None
    alert_comp = fpo_store.list_alert_compliance(enrollment.id) if (fpo_store and enrollment) else []
    outcome = fpo_store.get_season_outcome(enrollment.id) if (fpo_store and enrollment) else None

    if not plot.sowing_date:
        return PlotSeasonWeatherResponse(
            plot=plot,
            sync_status="not_started",
            summary=None,
            actions=[],
            daily_logs=[],
            completed_logs=completed_logs,
            pilot_enrollment=enrollment,
            fertilizer_ledger=bag_ledger,
            alert_compliance=alert_comp,
            season_outcome=outcome,
        )
    summary, actions = compute_season_analytics(plot, logs, completed_codes=completed_codes, lang=lang)
    return PlotSeasonWeatherResponse(
        plot=plot,
        sync_status=sync_status,
        summary=summary,
        actions=actions,
        daily_logs=logs,
        completed_logs=completed_logs,
        pilot_enrollment=enrollment,
        fertilizer_ledger=bag_ledger,
        alert_compliance=alert_comp,
        season_outcome=outcome,
    )
