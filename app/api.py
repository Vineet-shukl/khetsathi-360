"""
app/api.py — KhetSathi 360 Hybrid Agronomy API.

Serves deterministic ICAR/FAO-56 baseline with optional ML residual overlay.
Model artifact is loaded from artifacts/model_bundle.json at startup.
Set ENABLE_ML_RESIDUAL=false to disable ML overlay and use pure deterministic rules.
"""

import hmac
import logging
import os
import threading
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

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
    AdvisoryResponse,
    AnalyticsCoverageResponse,
    ClusterPilotKPIResponse,
    CropId,
    EcosystemDirectoryResponse,
    FarmerAuthResponse,
    FarmerFeedbackCreate,
    FarmerFeedbackRecord,
    FarmerLoginRequest,
    FarmerPlot,
    FarmerPlotCreate,
    FarmerProfile,
    FarmerProfileUpdate,
    FertilizerBagLedgerRecord,
    FertilizerBagLedgerUpsert,
    FPOAssimilationEvent,
    FPOAssimilationEventCreate,
    FPOClusterCreateRequest,
    FPOClusterSummary,
    FPOCoordinatorRegisterRequest,
    FPOFarmerRecord,
    FPOFarmerRecordCreate,
    FPOFarmerRecordUpdate,
    FPOLedgerResponse,
    LanguageInfo,
    LocationSearchResult,
    MandiPricesResponse,
    MandiQuoteCreateRequest,
    OrganicAdvisoryResponse,
    PilotDoseRecallUpdate,
    PilotEnrollmentRecord,
    PilotFarmerOnboardRequest,
    PlotActionLogCreate,
    PlotActionLogRecord,
    PlotSeasonStartRequest,
    PlotSeasonWeatherResponse,
    ROIEstimate,
    ROIEstimateRequest,
    SatelliteVegetationIndex,
    SavedAdvisoryCreate,
    SavedAdvisoryRecord,
    SeasonOutcomeRecord,
    SeasonOutcomeUpsert,
    SHCClassification,
    SHCOCRResponse,
    SHCParseRequest,
    SHCParseResponse,
    StateCoverageSummary,
    TranslateRequest,
    TranslateResponse,
    VoiceBriefingResponse,
    VoiceChatRequest,
    VoiceChatResponse,
    VoiceContextSnapshot,
    VoiceFeedbackRequest,
    VoiceFeedbackResponse,
    VoiceTranscribeResponse,
    WeatherAlertComplianceCreate,
    WeatherAlertComplianceRecord,
    WeatherForecastResponse,
    YieldPredictionRequest,
    YieldPredictionResponse,
)
from app.crop_machinery_service import (
    evaluate_alternative_crop,
    get_cultivation_lifecycle_stages,
    get_plot_scaled_machinery_plan,
)
from app.db import DatabaseUnavailable
from app.deployment_mode import email_feature_requested, legacy_fpo_operations_enabled, local_demo_mode
from app.district_soil_model import STATE_TO_ZONE, DistrictSoilModel
from app.email_recovery_service import (
    ChallengeResponse,
    EmailRecoveryError,
    EmailRecoveryService,
    EnrollChallengeRequest,
    EnrollConfirmRequest,
    PublicChallengeRequest,
    ResetPinRequest,
    VerifiedRegistrationRequest,
    configured_email_settings,
)
from app.env_loader import load_local_env
from app.farmer_auth_service import (
    EmailVerificationRequired,
    FarmerAuthStore,
    NewPinPolicyError,
    get_ecosystem_directory,
)
from app.fpo_records_service import FPORecordsStore
from app.launch_hardening import (
    GLOBAL_RATE_LIMITER,
    apply_security_headers,
    build_robots_txt,
    build_sitemap_xml,
    check_auth_identity,
    parse_cors_config,
    rate_limit_exceeded_response,
    rate_limit_rule_for_path,
    resolve_client_ip,
)
from app.mandi_service import get_benchmark_mandi_prices, get_cluster_modal_price_map, get_live_mandi_prices
from app.ml_residual import ResidualMLModel
from app.pilot_service import PilotService
from app.public_guides import router as public_guides_router
from app.satellite_service import calculate_satellite_vegetation
from app.season_analytics_service import build_plot_season_report, validate_sowing_date
from app.seed_store_service import (
    get_certified_seed_varieties,
    get_nearby_government_seed_stores,
)
from app.translation_service import SUPPORTED_LANGUAGES, TranslationCacheStore, translate_batch
from app.voice_agent_service import (
    VoiceInteractionStore,
    get_voice_briefing_async,
    run_voice_agent,
)
from app.voice_asr_service import configured_asr_providers, transcribe_audio_cascade
from app.voice_nlu_service import VoiceNLUService
from app.weather_service import fetch_live_weather, search_pinpoint_locations
from app.yield_model import YieldModel

load_local_env()
logger = logging.getLogger(__name__)

ARTIFACT_PATH = Path(__file__).resolve().parent.parent / "artifacts" / "model_bundle.json"
DISTRICT_PATH = Path(__file__).resolve().parent.parent / "artifacts" / "district_soil_bundle.json"
YIELD_PATH = Path(__file__).resolve().parent.parent / "artifacts" / "yield_model_bundle.json"

app = FastAPI(title="KhetSathi 360 Hybrid Agronomy API", version="2.1.0")

_cors_origins, _cors_credentials = parse_cors_config()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_cors_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def launch_hardening_middleware(request: Request, call_next):
    path = request.url.path
    if (
        path.startswith(("/api/v1/fpo/", "/api/v1/auth/fpo/"))
        and not (path == "/api/v1/fpo/mandi-prices" and request.method in {"GET", "HEAD"})
        and not legacy_fpo_operations_enabled()
    ):
        response = JSONResponse(
            status_code=503,
            content={
                "detail": "FPO record operations are disabled until tenant access is secured. "
                "Public reference market prices and farmer planning remain available.",
                "code": "fpo_operations_disabled",
            },
            headers={"Cache-Control": "no-store"},
        )
        apply_security_headers(response, request)
        return response
    rate_limits_enabled = os.getenv("KHETSATHI_RATE_LIMIT_ENABLED", "true").lower() == "true"
    if rate_limits_enabled or (path.startswith("/api/v1/auth/") and not local_demo_mode()):
        rule = rate_limit_rule_for_path(request.url.path, request.method)
        if rule is not None:
            bucket, max_req, win_s = rule
            client_key = resolve_client_ip(request)
            if client_key is None:
                return rate_limit_exceeded_response(max(1, int(win_s)))
            allowed, retry_after = GLOBAL_RATE_LIMITER.check((client_key, bucket), max_req, win_s)
            if not allowed:
                return rate_limit_exceeded_response(retry_after)
    response = await call_next(request)
    # Private responses must not be retained by a browser or intermediary even
    # when the service worker correctly bypasses authenticated endpoints.
    if (
        request.headers.get("authorization")
        or path.startswith(("/api/v1/auth/", "/api/v1/farmers/", "/api/v1/voice/"))
        or (path.startswith("/api/v1/fpo/") and path != "/api/v1/fpo/mandi-prices")
    ):
        response.headers["Cache-Control"] = "no-store"
    apply_security_headers(response, request)
    return response


@app.exception_handler(RequestValidationError)
async def auth_validation_error_handler(request: Request, exc: RequestValidationError):
    # Pydantic's default validation response echoes invalid input (including a
    # PIN, email address, or OTP). Never echo authentication input.
    if request.url.path.startswith("/api/v1/auth/"):
        return JSONResponse(
            status_code=422,
            content={"detail": "Check the required account fields and try again."},
            headers={"Cache-Control": "no-store"},
        )
    return await request_validation_exception_handler(request, exc)


@app.exception_handler(DatabaseUnavailable)
async def database_unavailable_handler(request: Request, exc: DatabaseUnavailable):
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Saved accounts and records are temporarily unavailable. Guest planning remains available. "
            "Do not assume an interrupted save succeeded; check before retrying.",
            "code": "database_unavailable",
        },
        headers={"Retry-After": str(exc.retry_after), "Cache-Control": "no-store"},
    )


@app.exception_handler(Exception)
async def safe_unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error. Please try again shortly."},
    )


_MODEL: ResidualMLModel | None = ResidualMLModel(ARTIFACT_PATH) if ARTIFACT_PATH.exists() else None
_DISTRICT_MODEL: DistrictSoilModel | None = DistrictSoilModel(DISTRICT_PATH) if DISTRICT_PATH.exists() else None
_YIELD_MODEL: YieldModel | None = YieldModel(YIELD_PATH) if YIELD_PATH.exists() else None
_VOICE_NLU: VoiceNLUService | None = (
    VoiceNLUService()
    if (ARTIFACT_PATH.parent / "voice_intent_bundle.json").exists()
    and (ARTIFACT_PATH.parent / "voice_lexicon_trie.json").exists()
    and (ARTIFACT_PATH.parent / "symptom_triage_bundle.json").exists()
    and (ARTIFACT_PATH.parent.parent / "data" / "symptom_knowledge_base.json").exists()
    else None
)


def ml_enabled() -> bool:
    return os.getenv("ENABLE_ML_RESIDUAL", "true").lower() == "true" and _MODEL is not None


@app.get("/api/v1/liveness")
@app.head("/api/v1/liveness", include_in_schema=False)
async def liveness(response: Response) -> dict[str, str]:
    """Fast process reachability probe; does not initialize stores or contact dependencies."""
    response.headers["Cache-Control"] = "no-store"
    return {"status": "ok"}


@app.api_route("/api/v1/health", methods=["GET", "HEAD"])
def health():
    """On-demand detailed diagnostic; may initialize the store and connect to the database."""
    try:
        db_info = _get_farmer_store().db.health_check()
    except Exception as exc:
        backend = (
            "postgres"
            if os.getenv("DATABASE_URL", "").strip().startswith(("postgres://", "postgresql://"))
            else "sqlite"
        )
        db_info = {"backend": backend, "ok": False, "error": str(exc)[:120]}
    providers = ["weatherapi"] if os.getenv("WEATHERAPI_KEY", "").strip() else []
    providers.extend(["open-meteo", "met.no", "nasa-power", "seasonal-climatology"])
    return {
        "status": "ok" if db_info.get("ok") else "degraded",
        "db_backend": db_info.get("backend", "sqlite"),
        "db_ok": db_info.get("ok", False),
        "ml_loaded": _MODEL is not None,
        "district_model_loaded": _DISTRICT_MODEL is not None,
        "yield_model_loaded": _YIELD_MODEL is not None,
        "districts_indexed": len(_DISTRICT_MODEL.records) if _DISTRICT_MODEL else 0,
        "ml_enabled": ml_enabled(),
        "model_version": _MODEL.version if _MODEL else "deterministic-only",
        "data_source": "real" if _MODEL and "real" in _MODEL.version else "synthetic",
        "weather_providers": providers,
        "voice_ml_loaded": _VOICE_NLU is not None,
        "voice_asr_providers": configured_asr_providers(),
    }


@app.get("/api/v1/district/baseline")
def district_baseline(
    query: str | None = Query(default=None, description="District name, e.g. Ghazipur"),
    lat: float | None = Query(default=None, ge=6.0, le=38.0),
    lon: float | None = Query(default=None, ge=68.0, le=98.0),
):
    if _DISTRICT_MODEL is None:
        raise HTTPException(status_code=503, detail="District model artifact not loaded")
    if query:
        rec = _DISTRICT_MODEL.lookup_by_name(query)
        if rec:
            return {"match_type": "exact_district", **rec, "expected_soil": _DISTRICT_MODEL.dist_to_expected_soil(rec)}
    if lat is not None and lon is not None:
        pred = _DISTRICT_MODEL.predict_by_coords(lat, lon)
        return {"match_type": "spatial_idw", **pred, "expected_soil": _DISTRICT_MODEL.dist_to_expected_soil(pred)}
    raise HTTPException(status_code=400, detail="Provide either 'query' or both 'lat' and 'lon'")


@app.get("/api/v1/weather", response_model=WeatherForecastResponse)
def get_weather(
    lat: float = Query(..., ge=6.0, le=38.0, description="Latitude (India: 6.0 to 38.0)"),
    lon: float = Query(..., ge=68.0, le=98.0, description="Longitude (India: 68.0 to 98.0)"),
    lang: str = Query(default="en", description="Language (en or hi)"),
):
    """Real-time numerical weather prediction & FAO-56 ET0 forecast from Open-Meteo."""
    return fetch_live_weather(lat=lat, lon=lon, language=lang)


@app.get("/api/v1/location/search", response_model=list[LocationSearchResult])
def search_location(
    query: str = Query(..., min_length=2, description="Village, tehsil, town, or district name across India"),
):
    """Blinkit/Swiggy style pinpoint location search across Indian localities and 695 districts."""
    records = _DISTRICT_MODEL.records if _DISTRICT_MODEL else None
    return search_pinpoint_locations(query=query, count=8, district_records=records)


@app.get("/api/v1/crop/alternative-and-machinery")
def crop_alternative_and_machinery(
    crop: str = Query(
        ..., min_length=1, max_length=50, pattern=r"^[a-zA-Z0-9_\-]+$", description="Crop identifier, e.g. wheat, rice"
    ),
    area_ha: float = Query(default=1.0, gt=0, le=500.0, description="Area in hectares"),
    lat: float | None = Query(default=None, ge=6.0, le=38.0),
    lon: float | None = Query(default=None, ge=68.0, le=98.0),
    rain_prob_pct: int = Query(default=15, ge=0, le=100),
    et0: float = Query(default=4.0, ge=0.0, le=25.0),
    lang: str = Query(
        default="hi", min_length=2, max_length=5, pattern=r"^(hi|en)$", description="Language (hi or en)"
    ),
):
    """
    Evaluates microclimate-triggered alternative crop suggestions and
    delivers farm-size calibrated machinery and 5-stage cultivation timelines.
    """
    if lat is not None and lon is not None:
        try:
            live_w = fetch_live_weather(lat=lat, lon=lon, language=lang)
            if live_w:
                rain_prob_pct = live_w.rain_prob_48h_pct
                et0 = live_w.et0_fao_mm_day
        except Exception:
            pass

    alt = evaluate_alternative_crop(
        crop=crop,
        area_ha=area_ha,
        rain_prob_48h_pct=rain_prob_pct,
        et0_fao_mm_day=et0,
        language=lang,
    )
    mach = get_plot_scaled_machinery_plan(area_ha=area_ha, language=lang)
    stages = get_cultivation_lifecycle_stages(crop=crop, area_ha=area_ha, language=lang)

    return {
        "status": "success",
        "crop": crop,
        "area_ha": area_ha,
        "alternative": alt,
        "machinery": mach,
        "lifecycle_stages": stages,
    }


@app.get("/api/v1/seed/certified-and-stores")
def seed_certified_and_stores(
    crop: str = Query(
        ..., min_length=1, max_length=50, pattern=r"^[a-zA-Z0-9_\-]+$", description="Crop identifier, e.g. wheat, rice"
    ),
    district: str = Query(default="Ghazipur", min_length=1, max_length=100, description="District name"),
    area_ha: float = Query(default=1.0, gt=0, le=500.0, description="Area in hectares"),
    lat: float | None = Query(default=None, ge=6.0, le=38.0),
    lon: float | None = Query(default=None, ge=68.0, le=98.0),
    lang: str = Query(
        default="hi", min_length=2, max_length=5, pattern=r"^(hi|en)$", description="Language (hi or en)"
    ),
):
    """
    Returns ICAR-certified seed varieties with transparent government subsidized prices,
    calculated seed requirements for the parcel, and nearby verified Government Block
    Seed Stores (राजकीय कृषि बीज भंडार), KVKs, and PACS.
    """
    import math

    varieties = get_certified_seed_varieties(crop=crop, region="Uttar Pradesh", language=lang)
    stores = get_nearby_government_seed_stores(district=district, lat=lat or 25.5928, lon=lon or 83.5770, language=lang)

    seed_rate = varieties[0]["seed_rate_kg_ha"] if varieties else 100
    sub_price = varieties[0]["subsidized_price_per_kg_inr"] if varieties else 22.0
    mkt_price = varieties[0]["market_price_per_kg_inr"] if varieties else 38.0

    total_seed_kg = round(seed_rate * area_ha, 1)
    crop_l = crop.lower()
    bag_size_kg = 40.0 if crop_l == "wheat" else (25.0 if crop_l == "rice" else (5.0 if crop_l == "mustard" else 40.0))
    bags_count = math.ceil(total_seed_kg / bag_size_kg)
    subsidized_total = round(total_seed_kg * sub_price, 2)
    market_total = round(total_seed_kg * mkt_price, 2)
    total_savings = round(market_total - subsidized_total, 2)
    savings_pct = round((total_savings / market_total) * 100, 1) if market_total > 0 else 0.0

    seed_requirement = {
        "crop": crop,
        "area_ha": area_ha,
        "seed_rate_kg_ha": seed_rate,
        "total_seed_kg": total_seed_kg,
        "bag_size_kg": bag_size_kg,
        "bags_count": bags_count,
        "subsidized_total_inr": subsidized_total,
        "market_total_inr": market_total,
        "total_savings_inr": total_savings,
        "savings_pct": savings_pct,
    }

    return {
        "status": "success",
        "crop": crop,
        "district": district,
        "area_ha": area_ha,
        "varieties": varieties,
        "stores": stores,
        "seed_requirement": seed_requirement,
    }


@app.post("/api/v1/advisory", response_model=AdvisoryResponse)
def generate_advisory(req: AdvisoryRequest):
    live_w = None
    if req.lat is not None and req.lon is not None:
        try:
            live_w = fetch_live_weather(lat=req.lat, lon=req.lon, language=req.language)
            # If user kept default ET0 / rain prob, adapt directly from live meteorological data
            if req.et0_mm_day == 3.8 and live_w.et0_fao_mm_day > 0:
                req.et0_mm_day = live_w.et0_fao_mm_day
            if req.rain_prob_48h_pct == 25:
                req.rain_prob_48h_pct = live_w.rain_prob_48h_pct
        except Exception:
            live_w = None

    soil, is_baseline_estimate = resolve_soil(req)
    base_n_ha, base_p_ha, base_k_ha = compute_baseline_npk_ha(req, soil)

    serving_mode = "deterministic_fallback"
    model_version = "deterministic-v1"
    delta_n_ha = 0.0
    conf_band = [0.0, 0.0]

    if ml_enabled() and _MODEL is not None:
        try:
            delta_n_ha, conf_band = _MODEL.predict_bounded(req, soil, base_n_ha)
            serving_mode = "hybrid_ml"
            model_version = _MODEL.version
        except Exception:
            delta_n_ha = 0.0
            conf_band = [0.0, 0.0]
            serving_mode = "deterministic_fallback"

    adj_n_ha = max(0.0, base_n_ha + delta_n_ha)
    total_n = adj_n_ha * req.area_ha
    total_p = base_p_ha * req.area_ha
    total_k = base_k_ha * req.area_ha

    plan = convert_to_bags(total_n, total_p, total_k)
    peak_etc = round(CROPS[req.crop]["kc_mid"] * req.et0_mm_day, 2)
    hold_urea = req.rain_prob_48h_pct > 60
    variety = ZONES[req.zone]["varieties"][req.crop]
    alerts = evaluate_soil_alerts(soil, lang=req.language)
    uncertainty_pct = 15.0 if is_baseline_estimate else 5.0

    if req.language == "hi":
        summary = (
            f"{req.area_ha:.1f} हेक्टेयर {req.crop} ({variety}) के लिए बुवाई पर {plan.dap_bags_50kg:.1f} बोरी डीएपी और "
            f"{plan.mop_bags_50kg:.1f} बोरी पोटाश डालें। कुल {plan.urea_bags_45kg:.1f} बोरी यूरिया 2-3 किश्तों में दें।"
        )
        if hold_urea:
            summary += " अगले 48 घंटे में बारिश की संभावना अधिक है—अभी यूरिया न डालें।"
    else:
        summary = (
            f"For {req.area_ha:.1f} ha {req.crop} ({variety}): apply {plan.dap_bags_50kg:.1f} bags DAP and "
            f"{plan.mop_bags_50kg:.1f} bags MOP at sowing; split {plan.urea_bags_45kg:.1f} bags Urea across 2–3 irrigations."
        )
        if hold_urea:
            summary += " 48h rain probability > 60%: hold Urea top-dressing."

    # Modeled crop-stage and regional soil context (no satellite retrieval)
    lat_val = req.lat or (live_w.lat if live_w else 25.59)
    lon_val = req.lon or (live_w.lon if live_w else 83.58)
    sat_info = calculate_satellite_vegetation(
        lat=lat_val,
        lon=lon_val,
        crop=req.crop,
        days_after_sowing=req.sowing_delay_days + 25,
        et0_mm_day=req.et0_mm_day,
    )

    return AdvisoryResponse(
        model_version=model_version,
        serving_mode=serving_mode,
        confidence_mode="shc_verified" if not is_baseline_estimate else "block_baseline_estimate",
        uncertainty_pct=uncertainty_pct,
        rain_guardrail_hold_urea=hold_urea,
        recommended_variety=variety,
        elemental_target_kg={
            "n_kg": round(total_n, 1),
            "p2o5_kg": round(total_p, 1),
            "k2o_kg": round(total_k, 1),
        },
        ml_residual_delta_n_kg_ha=delta_n_ha,
        ml_confidence_band_kg_ha=conf_band,
        product_plan=plan,
        peak_etc_mm_day=peak_etc,
        soil_alerts=alerts,
        farmer_summary=summary,
        sources=[
            "ICAR Package of Practices",
            "FCO Fertilizer Grades",
            "FAO-56 Table 12",
            "DAC&FW Soil Health Card (695-District Dataset)",
            "DES APY District×Crop×Year Yield Data (data/raw/)",
            "Modeled crop-stage vigor and regional soil estimate (not observed satellite data)",
        ]
        + ([f"Weather: {live_w.source}"] if live_w else []),
        live_weather=live_w,
        satellite=sat_info,
    )


@app.get("/api/v1/satellite/vegetation", response_model=SatelliteVegetationIndex)
def get_satellite_vegetation(
    lat: float = Query(..., ge=6.0, le=38.0, description="Latitude in decimal degrees"),
    lon: float = Query(..., ge=68.0, le=98.0, description="Longitude in decimal degrees"),
    crop: str = Query("wheat", description="Crop identifier"),
    days: int = Query(25, ge=1, le=180, description="Days after sowing"),
):
    """
    Returns modeled crop-stage vigor and regional soil texture estimates, not observed satellite imagery or SoilGrids data.
    """
    return calculate_satellite_vegetation(lat=lat, lon=lon, crop=crop, days_after_sowing=days)


@app.post("/api/v1/shc/parse", response_model=SHCParseResponse)
def parse_shc(req: SHCParseRequest):
    classifications = [
        SHCClassification(
            parameter="Available N",
            value=req.n_kg_ha,
            unit="kg/ha",
            status="Low" if req.n_kg_ha < 280 else ("Medium" if req.n_kg_ha <= 560 else "High"),
        ),
        SHCClassification(
            parameter="Available P",
            value=req.p_kg_ha,
            unit="kg/ha",
            status="Low" if req.p_kg_ha < 10 else ("Medium" if req.p_kg_ha <= 25 else "High"),
        ),
        SHCClassification(
            parameter="Available K",
            value=req.k_kg_ha,
            unit="kg/ha",
            status="Low" if req.k_kg_ha < 120 else ("Medium" if req.k_kg_ha <= 280 else "High"),
        ),
        SHCClassification(
            parameter="Organic Carbon",
            value=req.oc_pct,
            unit="%",
            status="Low" if req.oc_pct < 0.5 else ("Medium" if req.oc_pct <= 0.75 else "High"),
        ),
        SHCClassification(
            parameter="Soil pH",
            value=req.ph,
            unit="pH",
            status="Acidic" if req.ph < 6.0 else ("Optimal" if req.ph <= 7.5 else "Alkaline"),
        ),
        SHCClassification(
            parameter="Zinc (Zn)",
            value=req.zn_ppm,
            unit="ppm",
            status="Low" if req.zn_ppm < 0.5 else ("Medium" if req.zn_ppm <= 1.0 else "High"),
        ),
    ]
    flags = evaluate_soil_alerts({"ph": req.ph, "zn": req.zn_ppm})
    return SHCParseResponse(classifications=classifications, amendment_flags=flags)


@app.post("/api/v1/shc/ocr-upload", response_model=SHCOCRResponse)
async def ocr_upload_shc(
    file: UploadFile = File(..., description="Soil Health Card image (JPEG, PNG, WEBP) or PDF scan"),
    district: str | None = Query(None, description="Optional target district context for boundary validation"),
):
    """
    Multimodal Vision OCR endpoint for Soil Health Cards (मृदा स्वास्थ्य कार्ड).
    Uses Gemini Vision to parse physical card photos and extract 12 numerical soil health parameters.
    """
    from app.shc_vision_service import extract_shc_from_image

    content = await file.read()
    if not content:
        raise HTTPException(status_code=422, detail="Uploaded file is empty.")

    mime = file.content_type or "image/jpeg"
    try:
        result = await extract_shc_from_image(
            image_bytes=content,
            mime_type=mime,
            preferred_district=district,
            filename=file.filename,
        )
        return result
    except ValueError as ve:
        raise HTTPException(status_code=422, detail=str(ve)) from ve
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Soil Health Card extraction error: {e}") from e


@app.get("/api/v1/organic/advisory", response_model=OrganicAdvisoryResponse)
def get_organic_advisory_endpoint(
    crop: CropId = Query("wheat", description="Target crop identifier"),
    area_ha: float = Query(1.0, ge=0.05, le=100.0, description="Field area in hectares"),
    conventional_profit: float = Query(0.0, ge=0.0, description="Conventional net profit benchmark in INR"),
):
    """
    Returns complete bio-input schedule, comparative cost-benefit economics,
    PKVY subsidies, and direct supplier/FPO market routes to motivate organic transition.
    """
    from app.organic_engine import calculate_organic_advisory

    return calculate_organic_advisory(crop=crop, area_ha=area_ha, current_conventional_profit=conventional_profit)


@app.post("/api/v1/yield/predict", response_model=YieldPredictionResponse)
def predict_crop_yield(req: YieldPredictionRequest):
    """Predicts district-level crop yield (t/ha) with uncertainty bands and SHC uplift."""
    model = _YIELD_MODEL or YieldModel(YIELD_PATH)

    district_name = req.district_name or ""
    if not district_name and req.lat is not None and req.lon is not None and _DISTRICT_MODEL:
        spatial = _DISTRICT_MODEL.predict_by_coords(req.lat, req.lon)
        district_name = spatial.get("nearest_district", "Regional Estimate")
    elif not district_name:
        district_name = "National Average"

    soil_dict = None
    if req.soil:
        soil_dict = {
            "n": req.soil.n_kg_ha,
            "p": req.soil.p_kg_ha,
            "k": req.soil.k_kg_ha,
            "oc": req.soil.oc_pct,
            "ph": req.soil.ph,
            "zn": req.soil.zn_ppm,
        }

    pred_y, ci, hist_y, imp_pct = model.predict_yield(req.crop, district=district_name, soil=soil_dict)
    return YieldPredictionResponse(
        crop=req.crop,
        district=district_name,
        predicted_yield_t_ha=pred_y,
        confidence_interval_t_ha=ci,
        historical_avg_yield_t_ha=hist_y,
        improvement_potential_pct=imp_pct,
        model_version=model.version,
        data_sources=[
            "DES APY District Yield Database (data/raw/)",
            "DAC&FW Soil Health Card 2024-25 (695 Districts)",
            "ICAR Package of Practices",
        ],
    )


@app.post("/api/v1/roi/estimate", response_model=ROIEstimate)
def estimate_farmer_roi(req: ROIEstimateRequest):
    """Computes farmer ROI economics using official CACP MSP and C2 cultivation cost."""
    model = _YIELD_MODEL or YieldModel(YIELD_PATH)
    return model.calculate_roi(
        crop=req.crop,
        area_ha=req.area_ha,
        yield_t_ha=req.current_yield_t_ha,
        district=req.district_name,
    )


@app.get("/api/v1/analytics/coverage", response_model=AnalyticsCoverageResponse)
def get_analytics_coverage():
    """Returns spatial and crop coverage analytics across India."""
    state_map: dict[str, list[dict]] = {}
    if _DISTRICT_MODEL and _DISTRICT_MODEL.records:
        for r in _DISTRICT_MODEL.records:
            region = r.get("region", "Other").strip()
            state_map.setdefault(region, []).append(r)

    summaries: list[StateCoverageSummary] = []
    for state_name, recs in sorted(state_map.items()):
        zone = STATE_TO_ZONE.get(state_name.lower(), "zone4")
        all_crops = set()
        for r in recs:
            for c in r.get("crops", []):
                all_crops.add(c.strip())
        summaries.append(
            StateCoverageSummary(
                state=state_name,
                zone=zone,
                districts_count=len(recs),
                representative_crops=sorted(all_crops)[:6],
            )
        )

    return AnalyticsCoverageResponse(
        total_districts=len(_DISTRICT_MODEL.records) if _DISTRICT_MODEL else 695,
        total_states=len(summaries),
        states=summaries,
        crops_supported=list(CROPS.keys()),
        zones_covered=list(ZONES.keys()),
    )


# ---------------------------------------------------------------------------
# FPO Real-Time Mandi Prices & SQLite Cluster Records Endpoints
# ---------------------------------------------------------------------------
class _EnvKeyedStoreCache:
    """Thread-safe singleton store cache keyed by an environment variable override."""

    def __init__(self, env_var: str, factory):
        self._env_var = env_var
        self._factory = factory
        self._instance = None
        self._path: str | None = "__uninitialized__"
        self._lock = threading.Lock()

    def get(self):
        env_db = os.getenv(self._env_var)
        if self._instance is None or self._path != env_db:
            with self._lock:
                if self._instance is None or self._path != env_db:
                    self._instance = self._factory(env_db)
                    self._path = env_db
        return self._instance


_FPO_CACHE = _EnvKeyedStoreCache("KHETSATHI_FPO_DB", FPORecordsStore)
_FARMER_CACHE = _EnvKeyedStoreCache("KHETSATHI_FARMER_DB", FarmerAuthStore)


def _get_fpo_store() -> FPORecordsStore:
    return _FPO_CACHE.get()


def _get_farmer_store() -> FarmerAuthStore:
    return _FARMER_CACHE.get()


def _extract_bearer_token(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Authentication required.")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return token


def _require_farmer_profile(token: str = Depends(_extract_bearer_token)) -> FarmerProfile:
    profile = _get_farmer_store().get_profile_by_token(token)
    if profile is None:
        raise HTTPException(status_code=401, detail="Session expired or invalid.")
    return profile


def _reject_read_only_demo(profile: FarmerProfile | None) -> None:
    if profile is not None and profile.demo_read_only:
        raise HTTPException(
            status_code=403,
            detail="Public sample account is read-only. Use the prefilled plots for plan previews, not personal records.",
        )


def _require_writable_farmer_profile(profile: FarmerProfile = Depends(_require_farmer_profile)) -> FarmerProfile:
    _reject_read_only_demo(profile)
    return profile


def _require_fpo_coordinator(profile: FarmerProfile = Depends(_require_farmer_profile)) -> FarmerProfile:
    if profile.role not in ("fpo", "agronomist"):
        raise HTTPException(status_code=403, detail="FPO coordinator role required.")
    return profile


def _require_fpo_write_access(authorization: str | None = Header(default=None)) -> FarmerProfile | None:
    """Enforce coordinator auth on FPO write/delete endpoints unless explicitly disabled for isolated tests."""
    strict = os.getenv("KHETSATHI_FPO_WRITE_AUTH_REQUIRED", "true").lower() == "true"
    if not authorization or not authorization.lower().startswith("bearer "):
        if strict:
            raise HTTPException(status_code=401, detail="FPO coordinator sign-in required for cluster modifications.")
        return None
    token = authorization.split(" ", 1)[1].strip()
    profile = _get_farmer_store().get_profile_by_token(token) if token else None
    if profile is None:
        raise HTTPException(status_code=401, detail="Session expired or invalid.")
    if profile.role not in ("fpo", "agronomist"):
        raise HTTPException(status_code=403, detail="FPO coordinator role required.")
    return profile


@app.get("/api/v1/fpo/mandi-prices", response_model=MandiPricesResponse)
def get_fpo_mandi_prices(
    crop: CropId = Query("wheat", description="Crop key for mandi price lookup"),
    refresh: bool = Query(False, description="Bypass 15-minute upstream Agmarknet cache"),
):
    """Public indicative benchmark; local synthetic demo may also show local market fixtures."""
    if not legacy_fpo_operations_enabled():
        return get_benchmark_mandi_prices(crop, reason="public reference only; live ledger not enabled")
    try:
        store = _get_fpo_store()
        return get_live_mandi_prices(crop=crop, store=store, force_refresh=refresh)
    except DatabaseUnavailable:
        # Public, reference-only estimates do not need private records.
        return get_benchmark_mandi_prices(crop)


@app.post("/api/v1/fpo/mandi-prices/quote", response_model=MandiPricesResponse)
def upsert_fpo_mandi_quote(
    req: MandiQuoteCreateRequest,
    _coord: FarmerProfile | None = Depends(_require_fpo_write_access),
):
    """Persists a verified live FPO/APMC spot quote and returns refreshed prices."""
    store = _get_fpo_store()
    store.upsert_mandi_quote(
        crop=req.crop,
        zone=req.zone,
        market_hub=req.market_hub,
        min_price=req.min_price_inr_per_q,
        modal_price=req.modal_price_inr_per_q,
        max_price=req.max_price_inr_per_q,
        arrivals_tonnes=req.arrivals_tonnes,
    )
    return get_live_mandi_prices(crop=req.crop, store=store, force_refresh=False)


@app.get("/api/v1/fpo/records", response_model=FPOLedgerResponse)
def get_fpo_records(
    crop: CropId | None = Query(None, description="Optional crop filter"),
    status: str | None = Query(None, description="Filter: verified_shc | low_n | growing | ready_to_sell | dispatched"),
    q: str | None = Query(None, max_length=80, description="Search farmer, village, district, or crop"),
):
    """Lists real-time persisted FPO farmer records valued at current live mandi modal prices."""
    store = _get_fpo_store()
    modal_map = get_cluster_modal_price_map(store)
    return store.list_ledger(modal_price_lookup=modal_map, crop_filter=crop, status_filter=status, search=q)


@app.post("/api/v1/fpo/records", response_model=FPOFarmerRecord)
def create_fpo_record(
    req: FPOFarmerRecordCreate,
    _coord: FarmerProfile | None = Depends(_require_fpo_write_access),
):
    """Creates a real-time farmer soil/procurement lot record in the FPO SQLite ledger."""
    store = _get_fpo_store()
    modal_map = get_cluster_modal_price_map(store)
    return store.create_record(req, modal_price_lookup=modal_map)


@app.patch("/api/v1/fpo/records/{record_id}", response_model=FPOFarmerRecord)
def update_fpo_record(
    record_id: int,
    req: FPOFarmerRecordUpdate,
    _coord: FarmerProfile | None = Depends(_require_fpo_write_access),
):
    """Updates lot status, area, or soil verification badge for an existing FPO record."""
    store = _get_fpo_store()
    modal_map = get_cluster_modal_price_map(store)
    updated = store.update_record(record_id, req, modal_price_lookup=modal_map)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"FPO record {record_id} not found")
    return updated


@app.delete("/api/v1/fpo/records/{record_id}")
def delete_fpo_record(
    record_id: int,
    _coord: FarmerProfile | None = Depends(_require_fpo_write_access),
):
    """Deletes an FPO farmer/lot record by ID."""
    store = _get_fpo_store()
    if not store.delete_record(record_id):
        raise HTTPException(status_code=404, detail=f"FPO record {record_id} not found")
    return {"deleted": True, "id": record_id}


@app.get("/api/v1/fpo/events", response_model=list[FPOAssimilationEvent])
def list_fpo_events(limit: int = Query(12, ge=1, le=50)):
    """Lists recent persisted mid-season field assimilation events."""
    return _get_fpo_store().list_assimilation_events(limit=limit)


@app.post("/api/v1/fpo/events", response_model=FPOAssimilationEvent)
def create_fpo_event(
    req: FPOAssimilationEventCreate,
    _coord: FarmerProfile | None = Depends(_require_fpo_write_access),
):
    """Persists a mid-season weather or leaf symptom assimilation event to the FPO log."""
    return _get_fpo_store().add_assimilation_event(req)


# ---------------------------------------------------------------------------
# FPO Cluster Pilot Onboarding & Seasonal Outcome Tracking Endpoints
# ---------------------------------------------------------------------------
def _get_pilot_service() -> PilotService:
    return PilotService(_get_farmer_store(), _get_fpo_store())


def _get_fpo_store_optional() -> FPORecordsStore | None:
    """Resolve FPO store for isolated demo enrichment; production FPO data is gated."""
    if not legacy_fpo_operations_enabled():
        return None
    if os.getenv("KHETSATHI_FARMER_DB") and not os.getenv("KHETSATHI_FPO_DB"):
        return None
    try:
        return _get_fpo_store()
    except Exception as exc:
        logger.warning("Optional FPO store enrichment unavailable: %s", exc)
        return None


def _require_cluster_access(cluster_id: int, profile: FarmerProfile) -> None:
    if profile.role == "agronomist":
        return
    if profile.role != "fpo":
        raise HTTPException(status_code=403, detail="FPO coordinator role required.")
    if not _get_fpo_store().is_cluster_coordinator(cluster_id, profile.id):
        raise HTTPException(status_code=403, detail="Not assigned as coordinator for this cluster.")


def _require_enrollment_access(enrollment_id: int, profile: FarmerProfile, allow_enrolled_farmer: bool = True):
    enrollment = _get_fpo_store().get_enrollment(enrollment_id)
    if enrollment is None:
        raise HTTPException(status_code=404, detail="Pilot enrollment not found.")
    if profile.role == "agronomist":
        return enrollment
    if profile.role == "fpo" and _get_fpo_store().is_cluster_coordinator(enrollment.cluster_id, profile.id):
        return enrollment
    if allow_enrolled_farmer and enrollment.farmer_id == profile.id:
        return enrollment
    raise HTTPException(status_code=403, detail="Not authorized for this pilot enrollment.")


@app.post("/api/v1/auth/fpo/register", response_model=FarmerAuthResponse)
def register_fpo_coordinator(req: FPOCoordinatorRegisterRequest):
    """Secret-gated onboarding for FPO coordinators / Krishi Sakhis (`role='fpo'`)."""
    _guard_auth_identity(req.phone)
    expected_secret = os.getenv("KHETSATHI_FPO_ONBOARD_SECRET", "").strip()
    if not expected_secret or not hmac.compare_digest(req.invite_code.strip(), expected_secret):
        raise HTTPException(status_code=403, detail="Invalid or missing FPO coordinator invite code.")
    fpo_store = _get_fpo_store() if req.cluster_id is not None else None
    if req.cluster_id is not None and fpo_store and fpo_store.get_cluster(req.cluster_id) is None:
        raise HTTPException(status_code=404, detail="FPO cluster not found.")
    store = _get_farmer_store()
    try:
        auth_resp = store.register_fpo_coordinator(req)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    if req.cluster_id is not None and fpo_store:
        fpo_store.assign_coordinator(
            req.cluster_id,
            auth_resp.profile.id,
            auth_resp.profile.full_name,
            auth_resp.profile.phone_masked,
        )
    return auth_resp


@app.post("/api/v1/fpo/clusters", response_model=FPOClusterSummary)
def create_fpo_cluster(
    req: FPOClusterCreateRequest,
    profile: FarmerProfile = Depends(_require_fpo_coordinator),
):
    """Creates a pilot FPO cluster and assigns the caller as active coordinator."""
    try:
        cluster = _get_fpo_store().create_cluster(
            req,
            created_by_farmer_id=profile.id,
            coordinator_name=profile.full_name,
            phone_masked=profile.phone_masked,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _get_farmer_store().set_primary_cluster(profile.id, cluster.id)
    return cluster


@app.get("/api/v1/fpo/clusters", response_model=list[FPOClusterSummary])
def list_fpo_clusters(profile: FarmerProfile = Depends(_require_fpo_coordinator)):
    """Lists FPO clusters assigned to the authenticated coordinator."""
    return _get_fpo_store().list_clusters_for_user(profile.id, is_admin=(profile.role == "agronomist"))


@app.post("/api/v1/fpo/clusters/{cluster_id}/enrollments", response_model=PilotEnrollmentRecord)
def onboard_pilot_farmer(
    cluster_id: int,
    req: PilotFarmerOnboardRequest,
    profile: FarmerProfile = Depends(_require_fpo_coordinator),
):
    """Coordinator-assisted onboarding: creates/links farmer Plot Locker + FPO Ledger + pilot enrollment."""
    _require_cluster_access(cluster_id, profile)
    try:
        return _get_pilot_service().onboard_pilot_farmer(cluster_id, profile, req)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/v1/fpo/clusters/{cluster_id}/enrollments", response_model=list[PilotEnrollmentRecord])
def list_cluster_enrollments(
    cluster_id: int,
    season: str | None = Query(default=None),
    crop: CropId | None = Query(default=None),
    status: str | None = Query(default=None),
    profile: FarmerProfile = Depends(_require_fpo_coordinator),
):
    """Lists enrolled pilot plots for an FPO cluster (masked phones only)."""
    _require_cluster_access(cluster_id, profile)
    return _get_fpo_store().list_enrollments(cluster_id, season=season, crop=crop, status=status)


@app.put("/api/v1/fpo/enrollments/{enrollment_id}/fertilizer-ledger", response_model=FertilizerBagLedgerRecord)
def upsert_enrollment_fertilizer_ledger(
    enrollment_id: int,
    req: FertilizerBagLedgerUpsert,
    profile: FarmerProfile = Depends(_require_farmer_profile),
):
    """Records habitual vs recommended vs actual fertilizer bags and computes INR savings."""
    _require_enrollment_access(enrollment_id, profile, allow_enrolled_farmer=True)
    return _get_pilot_service().upsert_fertilizer_ledger(enrollment_id, profile.id, req)


@app.get("/api/v1/fpo/enrollments/{enrollment_id}/fertilizer-ledger", response_model=FertilizerBagLedgerRecord)
def get_enrollment_fertilizer_ledger(
    enrollment_id: int,
    profile: FarmerProfile = Depends(_require_farmer_profile),
):
    """Returns the fertilizer bag savings ledger for a pilot enrollment."""
    _require_enrollment_access(enrollment_id, profile, allow_enrolled_farmer=True)
    ledger = _get_fpo_store().get_bag_ledger(enrollment_id)
    if ledger is None:
        raise HTTPException(status_code=404, detail="Fertilizer ledger not recorded yet.")
    return ledger


@app.post("/api/v1/fpo/enrollments/{enrollment_id}/alert-compliance", response_model=WeatherAlertComplianceRecord)
def log_enrollment_alert_compliance(
    enrollment_id: int,
    req: WeatherAlertComplianceCreate,
    profile: FarmerProfile = Depends(_require_farmer_profile),
):
    """Records weather-alert compliance (`complied`, `partial`, or `skipped`) for a pilot plot."""
    _require_enrollment_access(enrollment_id, profile, allow_enrolled_farmer=True)
    return _get_pilot_service().record_alert_compliance(enrollment_id, profile.id, req)


@app.get("/api/v1/fpo/enrollments/{enrollment_id}/alert-compliance", response_model=list[WeatherAlertComplianceRecord])
def list_enrollment_alert_compliance(
    enrollment_id: int,
    profile: FarmerProfile = Depends(_require_farmer_profile),
):
    """Lists weather-alert compliance records for a pilot enrollment."""
    _require_enrollment_access(enrollment_id, profile, allow_enrolled_farmer=True)
    return _get_fpo_store().list_alert_compliance(enrollment_id)


@app.patch("/api/v1/fpo/enrollments/{enrollment_id}/recall", response_model=PilotEnrollmentRecord)
def update_enrollment_dose_recall(
    enrollment_id: int,
    req: PilotDoseRecallUpdate,
    profile: FarmerProfile = Depends(_require_fpo_coordinator),
):
    """Records 2-week unaided fertilizer dose comprehension audit for a pilot farmer."""
    _require_enrollment_access(enrollment_id, profile, allow_enrolled_farmer=False)
    updated = _get_fpo_store().update_dose_recall(enrollment_id, req.dose_recall_accurate, req.dose_recall_notes)
    if updated is None:
        raise HTTPException(status_code=404, detail="Pilot enrollment not found.")
    return updated


@app.put("/api/v1/fpo/enrollments/{enrollment_id}/outcome", response_model=SeasonOutcomeRecord)
def upsert_enrollment_season_outcome(
    enrollment_id: int,
    req: SeasonOutcomeUpsert,
    profile: FarmerProfile = Depends(_require_farmer_profile),
):
    """Records harvest yield, sale channel ROI, and changed-input-decision outcome."""
    _require_enrollment_access(enrollment_id, profile, allow_enrolled_farmer=True)
    return _get_pilot_service().upsert_season_outcome(enrollment_id, profile.id, req)


@app.get("/api/v1/fpo/clusters/{cluster_id}/pilot-kpis", response_model=ClusterPilotKPIResponse)
def get_cluster_pilot_kpis(
    cluster_id: int,
    season: str | None = Query(default=None),
    profile: FarmerProfile = Depends(_require_fpo_coordinator),
):
    """Returns cluster-wide bag savings, weather compliance, channel ROI, and >=30% decision-change KPIs."""
    _require_cluster_access(cluster_id, profile)
    try:
        return _get_pilot_service().compute_cluster_kpis(cluster_id, season=season)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/v1/fpo/clusters/{cluster_id}/pilot-export")
def export_cluster_pilot_report(
    cluster_id: int,
    format: str = Query(default="json", pattern=r"^(json|csv)$"),
    anonymize: bool = Query(default=True),
    season: str | None = Query(default=None),
    profile: FarmerProfile = Depends(_require_fpo_coordinator),
):
    """Exports pilot cluster KPIs and cohort outcomes as anonymized JSON or UTF-8 BOM CSV."""
    _require_cluster_access(cluster_id, profile)
    try:
        kpis, rows = _get_pilot_service().build_pilot_export(cluster_id, anonymize=anonymize, season=season)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if format == "csv":
        csv_text = PilotService.rows_to_csv_text(rows)
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="fpo_cluster_{cluster_id}_pilot.csv"'},
        )
    return {"kpis": kpis.model_dump(), "anonymized": anonymize, "records": rows}


@app.get("/api/v1/ecosystem/directory", response_model=EcosystemDirectoryResponse)
def ecosystem_directory():
    """Returns persona-classified ecosystem tools and UI diversion routes."""
    return get_ecosystem_directory()


def _guard_auth_identity(phone: str) -> None:
    if local_demo_mode() and os.getenv("KHETSATHI_RATE_LIMIT_ENABLED", "true").lower() != "true":
        return
    allowed, retry_after = check_auth_identity(phone)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many sign-in or registration attempts. Please wait before trying again.",
            headers={"Retry-After": str(retry_after), "Cache-Control": "no-store"},
        )


def _handle_farmer_auth(req: FarmerLoginRequest) -> FarmerAuthResponse:
    _guard_auth_identity(req.phone)
    if email_feature_requested() and not local_demo_mode():
        if req.mode == "register":
            raise HTTPException(status_code=428, detail="Verify your email before creating a new account.")
        # The legacy auto route is sign-in only once verification is required.
        if req.mode == "auto":
            req = req.model_copy(update={"mode": "login"})
    store = _get_farmer_store()
    try:
        return store.login_or_register(req)
    except EmailVerificationRequired as exc:
        raise HTTPException(status_code=428, detail=str(exc)) from exc
    except NewPinPolicyError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        if email_feature_requested() and not local_demo_mode():
            raise HTTPException(status_code=401, detail="Invalid mobile number or PIN.") from None
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PermissionError as exc:
        if email_feature_requested() and not local_demo_mode():
            raise HTTPException(status_code=401, detail="Invalid mobile number or PIN.") from None
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@app.post("/api/v1/auth/login-or-register", response_model=FarmerAuthResponse)
def farmer_login_or_register(req: FarmerLoginRequest):
    """Authenticates an existing farmer by mobile+PIN or onboards a new farmer with a starter plot."""
    return _handle_farmer_auth(req)


@app.post("/api/v1/auth/login", response_model=FarmerAuthResponse)
def farmer_login(req: FarmerLoginRequest):
    """Signs in an existing farmer account using phone + PIN."""
    return _handle_farmer_auth(req.model_copy(update={"mode": "login"}))


@app.post("/api/v1/auth/register", response_model=FarmerAuthResponse)
def farmer_register(req: FarmerLoginRequest):
    """Registers a new farmer account and creates a starter plot."""
    return _handle_farmer_auth(req.model_copy(update={"mode": "register"}))


@app.post("/api/v1/auth/logout")
def farmer_logout(token: str = Depends(_extract_bearer_token)):
    """Revokes the active farmer session token."""
    _get_farmer_store().revoke_token(token)
    return {"logged_out": True}


def _get_email_recovery_service() -> EmailRecoveryService:
    settings = configured_email_settings()
    if not settings or local_demo_mode():
        raise HTTPException(status_code=503, detail="Email verification is temporarily unavailable.")
    return EmailRecoveryService(_get_farmer_store(), settings)


def _run_email_operation(operation, *args):
    """Do not log account inputs or private DB/provider exception payloads."""
    try:
        return operation(*args)
    except EmailRecoveryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except DatabaseUnavailable:
        raise
    except Exception:
        logger.warning("Email account operation could not be completed.")
        raise HTTPException(status_code=503, detail="Email verification is temporarily unavailable.") from None


@app.get("/api/v1/auth/email/status")
def email_verification_status():
    requested = email_feature_requested() and not local_demo_mode()
    return {"enabled": requested and configured_email_settings() is not None, "required": requested}


@app.post("/api/v1/auth/email/challenge", response_model=ChallengeResponse)
def request_email_challenge(req: PublicChallengeRequest, background: BackgroundTasks):
    service = _get_email_recovery_service()
    response, delivery = _run_email_operation(service.request_public, req)
    # Mail provider timing must not reveal account existence to the requester.
    background.add_task(service.deliver, delivery)
    return response


@app.post("/api/v1/auth/email/register", response_model=FarmerAuthResponse)
def register_verified_farmer(req: VerifiedRegistrationRequest):
    service = _get_email_recovery_service()
    return _run_email_operation(service.complete_registration, req)


@app.post("/api/v1/auth/email/reset")
def reset_verified_farmer_pin(req: ResetPinRequest):
    service = _get_email_recovery_service()
    _run_email_operation(service.reset_pin, req)
    return {"reset": True}


@app.get("/api/v1/auth/email/account")
def recovery_email_status(profile: FarmerProfile = Depends(_require_writable_farmer_profile)):
    service = _get_email_recovery_service()
    return {"verified": _run_email_operation(service.status, profile.id)}


@app.post("/api/v1/auth/email/enroll/challenge", response_model=ChallengeResponse)
def request_recovery_enrollment(
    req: EnrollChallengeRequest, background: BackgroundTasks, token: str = Depends(_extract_bearer_token)
):
    service = _get_email_recovery_service()
    response, delivery = _run_email_operation(service.request_enrollment, req, token)
    background.add_task(service.deliver, delivery)
    return response


@app.post("/api/v1/auth/email/enroll/confirm")
def confirm_recovery_enrollment(req: EnrollConfirmRequest, token: str = Depends(_extract_bearer_token)):
    service = _get_email_recovery_service()
    _run_email_operation(service.complete_enrollment, req, token)
    return {"verified": True}


@app.get("/api/v1/farmers/me", response_model=FarmerProfile)
def get_my_farmer_profile(profile: FarmerProfile = Depends(_require_farmer_profile)):
    """Returns the authenticated farmer's profile and saved plots."""
    return profile


@app.put("/api/v1/farmers/me", response_model=FarmerProfile)
def update_my_farmer_profile(
    req: FarmerProfileUpdate,
    profile: FarmerProfile = Depends(_require_writable_farmer_profile),
):
    """Updates the authenticated farmer's profile preferences or active plot."""
    try:
        return _get_farmer_store().update_profile(profile.id, req)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/v1/farmers/me/plots", response_model=FarmerPlot)
def add_my_farmer_plot(
    req: FarmerPlotCreate,
    profile: FarmerProfile = Depends(_require_writable_farmer_profile),
):
    """Saves a personalized farmland parcel and sets it active for the farmer."""
    return _get_farmer_store().add_plot(profile.id, req)


@app.delete("/api/v1/farmers/me/plots/{plot_id}")
def delete_my_farmer_plot(
    plot_id: int,
    profile: FarmerProfile = Depends(_require_writable_farmer_profile),
):
    """Deletes one of the authenticated farmer's saved plots."""
    if not _get_farmer_store().delete_plot(profile.id, plot_id):
        raise HTTPException(status_code=404, detail="Plot not found.")
    fpo_store = _get_fpo_store_optional()
    if fpo_store is not None:
        fpo_store.clean_up_deleted_plot(profile.id, plot_id)
    return {"deleted": True, "id": plot_id}


@app.get("/api/v1/farmers/me/advisories", response_model=list[SavedAdvisoryRecord])
def list_my_saved_advisories(
    limit: int = Query(default=10, ge=1, le=50),
    profile: FarmerProfile = Depends(_require_writable_farmer_profile),
):
    """Lists recent saved advisories for the authenticated farmer."""
    return _get_farmer_store().list_advisories(profile.id, limit=limit)


@app.post("/api/v1/farmers/me/advisories", response_model=SavedAdvisoryRecord)
def save_my_advisory(
    req: SavedAdvisoryCreate,
    profile: FarmerProfile = Depends(_require_writable_farmer_profile),
):
    """Saves an advisory snapshot to the authenticated farmer's personal history."""
    try:
        return _get_farmer_store().save_advisory(profile.id, req)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Plot not found.") from exc


@app.patch("/api/v1/farmers/me/plots/{plot_id}/season", response_model=PlotSeasonWeatherResponse)
def start_or_update_plot_season(
    plot_id: int,
    req: PlotSeasonStartRequest,
    lang: str = Query(default="en"),
    profile: FarmerProfile = Depends(_require_writable_farmer_profile),
):
    """Starts or updates a crop season (sowing_date) for a logged-in farmer plot & syncs season weather."""
    try:
        validate_sowing_date(req.sowing_date)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    store = _get_farmer_store()
    updated_plot = store.update_plot_season(profile.id, plot_id, req)
    if updated_plot is None:
        raise HTTPException(status_code=404, detail="Plot not found.")
    return build_plot_season_report(
        store,
        profile.id,
        updated_plot,
        refresh=False,
        lang="hi" if lang == "hi" else "en",
        fpo_store=_get_fpo_store_optional(),
    )


@app.get("/api/v1/farmers/me/plots/{plot_id}/season-weather", response_model=PlotSeasonWeatherResponse)
def get_plot_season_weather_analytics(
    plot_id: int,
    refresh: bool = Query(default=False, description="Force refresh recent weather days"),
    lang: str = Query(default="en", description="Language (en or hi)"),
    profile: FarmerProfile = Depends(_require_writable_farmer_profile),
):
    """Fetches & analyzes full season daily weather record and prescribed plot actions for a logged-in farmer."""
    store = _get_farmer_store()
    plot = store.get_plot(profile.id, plot_id)
    if plot is None:
        raise HTTPException(status_code=404, detail="Plot not found.")
    return build_plot_season_report(
        store,
        profile.id,
        plot,
        refresh=refresh,
        lang="hi" if lang == "hi" else "en",
        fpo_store=_get_fpo_store_optional(),
    )


@app.post("/api/v1/farmers/me/plots/{plot_id}/actions", response_model=PlotActionLogRecord)
def log_completed_plot_action(
    plot_id: int,
    req: PlotActionLogCreate,
    profile: FarmerProfile = Depends(_require_writable_farmer_profile),
):
    """Records a field action completed by the logged-in farmer (irrigation, urea split, spray)."""
    try:
        record = _get_farmer_store().record_plot_action(profile.id, plot_id, req)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    fpo_store = _get_fpo_store_optional()
    if fpo_store is not None:
        PilotService(_get_farmer_store(), fpo_store).sync_plot_action_to_alert_compliance(
            farmer_id=profile.id,
            plot_id=plot_id,
            action_code=record.action_code,
            action_date=record.action_date,
            notes=record.notes,
        )
    return record


@app.get("/api/v1/farmers/me/export")
def export_my_farmer_data(profile: FarmerProfile = Depends(_require_writable_farmer_profile)):
    """Exports the authenticated farmer's personal plots, weather logs, actions & advisories as JSON."""
    return _get_farmer_store().export_farmer_bundle(profile.id)


@app.post("/api/v1/feedback", response_model=FarmerFeedbackRecord)
def submit_farmer_feedback(
    req: FarmerFeedbackCreate,
    authorization: str | None = Header(default=None),
):
    """Persists field feedback or support inquiries to the database."""
    prof = _optional_farmer_profile(authorization)
    _reject_read_only_demo(prof)
    return _get_farmer_store().save_feedback(prof.id if prof else None, req)


# ---------------------------------------------------------------------------
# English-Canonical Colloquial Multi-Language Translation Endpoints
# ---------------------------------------------------------------------------
_TRANSLATION_CACHE = _EnvKeyedStoreCache("KHETSATHI_TRANSLATION_DB", TranslationCacheStore)
_VOICE_CACHE = _EnvKeyedStoreCache("KHETSATHI_FARMER_DB", VoiceInteractionStore)


def _get_translation_store() -> TranslationCacheStore:
    return _TRANSLATION_CACHE.get()


@app.get("/api/v1/languages", response_model=list[LanguageInfo])
def list_supported_languages():
    """Returns supported Indian languages, native labels, and matched Edge Neural TTS voices."""
    return SUPPORTED_LANGUAGES


@app.post("/api/v1/translate", response_model=TranslateResponse)
async def translate_ui_and_advisory_texts(req: TranslateRequest):
    """Translates English-canonical UI/advisory strings into colloquial regional language with SQLite caching."""
    store = _get_translation_store()
    return await translate_batch(req, store)


@app.get("/api/v1/tts/synthesize")
async def synthesize_speech_endpoint(
    text: str = Query(..., min_length=1, max_length=2000, description="Plain text to synthesize into spoken audio"),
    lang: str = Query("en", description="Language code (en, hi, mr, pa, bn, gu, kn, ml, ta, te)"),
    voice: str | None = Query(None, description="Optional specific neural voice name"),
):
    """
    Synthesizes conversational advisory text into studio-grade MP3 audio bytes using free Neural TTS.
    Returns audio/mpeg with public caching headers.
    """
    from app.tts_service import synthesize_neural_speech

    try:
        audio_bytes = await synthesize_neural_speech(text=text, lang=lang, voice=voice)
        return Response(
            content=audio_bytes,
            media_type="audio/mpeg",
            headers={
                "Content-Disposition": 'inline; filename="khetsathi-advisory.mp3"',
                "Cache-Control": "public, max-age=86400",
            },
        )
    except ValueError as ve:
        raise HTTPException(status_code=422, detail=str(ve)) from ve
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Speech synthesis error: {e}") from e


# ---------------------------------------------------------------------------
# KhetMitra (खेतमित्र) — Conversational Agronomic Voice Copilot Endpoints
# ---------------------------------------------------------------------------
def _get_voice_store() -> VoiceInteractionStore:
    return _VOICE_CACHE.get()


def _optional_farmer_profile(authorization: str | None) -> FarmerProfile | None:
    if authorization and authorization.lower().startswith("bearer "):
        tok = authorization.split(" ", 1)[1].strip()
        if tok:
            return _get_farmer_store().get_profile_by_token(tok)
    return None


@app.get("/api/v1/voice/briefing", response_model=VoiceBriefingResponse)
async def voice_copilot_briefing(
    lang: str | None = Query(None, description="Preferred briefing language (defaults to profile preferred_language)"),
    crop: str | None = Query(None),
    area_ha: float | None = Query(None, gt=0, le=500.0),
    district: str | None = Query(None),
    zone: str | None = Query(None),
    authorization: str | None = Header(default=None),
):
    """
    Hydrates a proactive KhetMitra briefing tailored to the authenticated farmer's
    saved plots, crop stage, urgent tasks, coordinator clusters, or current UI guest plot.
    """
    nlu = _VOICE_NLU or VoiceNLUService()
    profile = _optional_farmer_profile(authorization)
    _reject_read_only_demo(profile)
    ui_ctx = VoiceContextSnapshot(crop=crop, area_ha=area_ha, district=district, zone=zone)
    return await get_voice_briefing_async(
        lang=lang[:10] if lang else None,
        ui_ctx=ui_ctx,
        nlu=nlu,
        farmer_store=_get_farmer_store(),
        fpo_store=_get_fpo_store() if legacy_fpo_operations_enabled() else None,
        translation_store=None,
        district_model=_DISTRICT_MODEL,
        farmer_profile=profile,
    )


@app.post("/api/v1/voice/transcribe", response_model=VoiceTranscribeResponse)
async def transcribe_voice_query(
    file: UploadFile = File(..., description="Farmer audio clip (webm, wav, mp3, ogg, m4a)"),
    language: str = Form("hi"),
):
    """
    Transcribes noisy farmer speech via Sarvam -> Groq Whisper -> Gemini cascade
    with Wispr-Flow Stage-3 transcript cleaning and phonetic glossary repair.
    """
    audio_bytes = await file.read()
    try:
        return await transcribe_audio_cascade(
            audio_bytes=audio_bytes,
            mime_type=file.content_type or "audio/webm",
            language=language[:5],
            nlu=_VOICE_NLU,
        )
    except ValueError as ve:
        raise HTTPException(status_code=422, detail=str(ve)) from ve
    except RuntimeError as re_err:
        raise HTTPException(status_code=502, detail=str(re_err)) from re_err


@app.post("/api/v1/voice/chat", response_model=VoiceChatResponse)
async def voice_copilot_chat(
    req: VoiceChatRequest,
    authorization: str | None = Header(default=None),
):
    """
    Classifies cleaned voice query -> grounds answers in live ICAR/FAO-56/Mandi/SHC tools ->
    synthesizes neural speech in farmer's chosen Indian language + emits UI sync actions.
    """
    nlu = _VOICE_NLU or VoiceNLUService()
    profile = _optional_farmer_profile(authorization)
    _reject_read_only_demo(profile)
    return await run_voice_agent(
        req=req,
        nlu=nlu,
        voice_store=_get_voice_store() if profile else None,
        farmer_store=_get_farmer_store(),
        fpo_store=_get_fpo_store() if legacy_fpo_operations_enabled() else None,
        translation_store=None,
        district_model=_DISTRICT_MODEL,
        ml_model=_MODEL if ml_enabled() else None,
        yield_model=_YIELD_MODEL,
        farmer_profile=profile,
    )


@app.post("/api/v1/voice/feedback", response_model=VoiceFeedbackResponse)
def submit_voice_feedback(
    req: VoiceFeedbackRequest,
    authorization: str | None = Header(default=None),
):
    """Captures corrected farmer transcripts for continuous glossary / LoRA improvement."""
    profile = _optional_farmer_profile(authorization)
    _reject_read_only_demo(profile)
    if req.interaction_id is not None and profile is None:
        raise HTTPException(status_code=404, detail="Voice interaction not found.")
    try:
        fb_id = _get_voice_store().save_feedback(
            interaction_id=req.interaction_id,
            farmer_id=profile.id if profile else None,
            transcript=req.transcript if profile else "",
            corrected_text=req.corrected_text if profile else "",
            helpful=req.helpful,
            notes=req.notes if profile else "",
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Voice interaction not found.") from exc
    return VoiceFeedbackResponse(status="saved", id=fb_id)


FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
@app.get("/ui", response_class=HTMLResponse)
def serve_ui():
    index_file = FRONTEND_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Frontend index.html not found")
    return FileResponse(index_file, media_type="text/html")


@app.get("/fpo", response_class=HTMLResponse)
@app.get("/fpo-console", response_class=HTMLResponse)
def serve_fpo_console_ui():
    if not legacy_fpo_operations_enabled():
        return HTMLResponse(
            """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#173e2c"><title>KhetSathi 360 | FPO operations</title>
<link rel="canonical" href="https://khetsathi.app/fpo"><meta name="robots" content="noindex, follow"><link rel="icon" href="/static/favicon.svg?v=2" type="image/svg+xml">
<link rel="stylesheet" href="/static/field-refresh.css?v=2"></head>
<body class="ks-restricted-app">
<header class="ks-restricted-brand">
<div class="ks-restricted-logo" aria-hidden="true"><img class="ks-brand-mark" width="44" height="44" src="/static/favicon.svg?v=2" alt=""></div><span>KhetSathi 360</span></header>
<main class="ks-restricted-card">
<span class="ks-restricted-badge">FPO Operations</span>
<h1>FPO operations temporarily unavailable</h1>
<p>Coordinator records are not exposed while tenant access is secured. Public market reference estimates and farmer advisories remain available.</p>
<p lang="hi">एफपीओ रिकॉर्ड अभी उपलब्ध नहीं हैं। किसान सलाह और संदर्भ मंडी भाव उपलब्ध हैं।</p>
<nav class="ks-restricted-actions" aria-label="Primary navigation"><a href="/">Continue to KhetSathi farmer planning →</a>
<a href="/?tab=fpo">FPO Mandi →</a></nav></main>
</body></html>""",
            headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, follow"},
        )
    fpo_file = FRONTEND_DIR / "fpo.html"
    if not fpo_file.exists():
        fpo_file = FRONTEND_DIR / "index.html"
    return FileResponse(fpo_file, media_type="text/html")


@app.get("/future", response_class=HTMLResponse)
@app.get("/organic", response_class=HTMLResponse)
def serve_future_organic_ui():
    future_file = FRONTEND_DIR / "future.html"
    if not future_file.exists():
        future_file = FRONTEND_DIR / "index.html"
    return FileResponse(future_file, media_type="text/html")


@app.get("/favicon.ico")
def serve_favicon():
    favicon_file = FRONTEND_DIR / "favicon.ico"
    if favicon_file.exists():
        return FileResponse(favicon_file, media_type="image/x-icon")
    return Response(status_code=204)


@app.get("/manifest.json")
def serve_manifest():
    manifest_file = FRONTEND_DIR / "manifest.json"
    if not manifest_file.exists():
        raise HTTPException(status_code=404, detail="Manifest not found")
    return FileResponse(manifest_file, media_type="application/manifest+json")


@app.get("/sw.js")
def serve_sw():
    sw_file = FRONTEND_DIR / "sw.js"
    if not sw_file.exists():
        raise HTTPException(status_code=404, detail="Service worker not found")
    return FileResponse(
        sw_file,
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
    )


app.include_router(public_guides_router)


@app.get("/robots.txt", response_class=PlainTextResponse)
def serve_robots_txt(request: Request):
    return PlainTextResponse(build_robots_txt("https://khetsathi.app"), media_type="text/plain")


@app.get("/sitemap.xml")
def serve_sitemap_xml(request: Request):
    return Response(content=build_sitemap_xml("https://khetsathi.app"), media_type="application/xml")


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
