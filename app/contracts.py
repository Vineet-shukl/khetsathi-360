import secrets
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

ZoneId = Literal["zone4", "zone6", "zone8", "zone9", "zone10", "zone13"]
CropId = Literal["wheat", "rice", "maize", "mustard", "gram", "sugarcane"]
IrrigationId = Literal["tubewell", "canal", "rainfed"]


class SoilTestInput(BaseModel):
    n_kg_ha: float | None = Field(default=None, ge=10.0, le=1000.0)
    p_kg_ha: float | None = Field(default=None, ge=1.0, le=150.0)
    k_kg_ha: float | None = Field(default=None, ge=10.0, le=1000.0)
    oc_pct: float | None = Field(default=None, ge=0.05, le=3.0)
    ph: float | None = Field(default=None, ge=3.5, le=10.0)
    zn_ppm: float | None = Field(default=None, ge=0.05, le=10.0)
    s_ppm: float | None = Field(default=None, ge=0.5, le=100.0)
    ec_dsm: float | None = Field(default=None, ge=0.05, le=15.0)


class AdvisoryRequest(BaseModel):
    zone: ZoneId = "zone4"
    crop: CropId = "wheat"
    area_ha: float = Field(default=1.0, ge=0.1, le=100.0)
    irrigation: IrrigationId = "tubewell"
    et0_mm_day: float = Field(default=3.8, ge=0.5, le=15.0)
    sowing_delay_days: int = Field(default=0, ge=0, le=45)
    rain_prob_48h_pct: int = Field(default=25, ge=0, le=100)
    lat: float | None = Field(default=None, ge=6.0, le=38.0)
    lon: float | None = Field(default=None, ge=68.0, le=98.0)
    soil: SoilTestInput | None = None
    language: Literal["en", "hi"] = "en"


class ProductPlan(BaseModel):
    dap_kg: float
    dap_bags_50kg: float
    urea_kg: float
    urea_bags_45kg: float
    mop_kg: float
    mop_bags_50kg: float
    n_credit_from_dap_kg: float


class SatelliteVegetationIndex(BaseModel):
    source_type: Literal["modeled_estimate"] = "modeled_estimate"
    ndvi: float
    ndre: float
    crop_vigor_status: str
    crop_vigor_status_hi: str
    satellite_name: str = "Crop-stage and regional soil model (not satellite observations)"
    resolution_meters: float = Field(
        default=10.0, description="Legacy reference grid size, retained for compatibility; no imagery is retrieved."
    )
    soilgrids_clay_pct: float = 24.5
    soilgrids_bulk_density_g_cm3: float = 1.35
    soilgrids_cec_mmol_kg: float = 18.2
    remote_sensing_action_en: str
    remote_sensing_action_hi: str


class AdvisoryResponse(BaseModel):
    model_version: str
    serving_mode: Literal["hybrid_ml", "deterministic_fallback"]
    confidence_mode: Literal["shc_verified", "block_baseline_estimate"]
    uncertainty_pct: float
    rain_guardrail_hold_urea: bool
    recommended_variety: str
    elemental_target_kg: dict[str, float]
    ml_residual_delta_n_kg_ha: float
    ml_confidence_band_kg_ha: list[float]
    product_plan: ProductPlan
    peak_etc_mm_day: float
    soil_alerts: list[str]
    farmer_summary: str
    sources: list[str]
    live_weather: Optional["WeatherForecastResponse"] = None
    satellite: SatelliteVegetationIndex | None = None


class SHCParseRequest(BaseModel):
    n_kg_ha: float = Field(ge=0.0, le=1000.0)
    p_kg_ha: float = Field(ge=0.0, le=150.0)
    k_kg_ha: float = Field(ge=0.0, le=1000.0)
    oc_pct: float = Field(ge=0.0, le=3.0)
    ph: float = Field(ge=3.5, le=10.0)
    zn_ppm: float = Field(ge=0.0, le=10.0)
    s_ppm: float = Field(default=12.0, ge=0.0, le=100.0)
    ec_dsm: float = Field(default=0.5, ge=0.0, le=15.0)


class SHCClassification(BaseModel):
    parameter: str
    value: float
    unit: str
    status: str


class SHCParseResponse(BaseModel):
    classifications: list[SHCClassification]
    amendment_flags: list[str]


class SHCOCRResponse(BaseModel):
    n_kg_ha: float
    p_kg_ha: float
    k_kg_ha: float
    oc_pct: float
    ph: float
    zn_ppm: float
    s_ppm: float = 12.0
    ec_dsm: float = 0.5
    district: str | None = None
    state: str | None = None
    confidence_pct: float = 95.0
    extracted_via: str = "gemini_vision"
    raw_summary: str | None = None


class WeatherIrregularity(BaseModel):
    code: Literal["heavy_rain", "heat_stress", "high_et0", "high_humidity"]
    severity: Literal["warning", "alert", "info"] = "warning"
    title_en: str
    title_hi: str
    message_en: str
    message_hi: str
    action_en: str
    action_hi: str


class LocationSearchResult(BaseModel):
    name: str
    admin1: str | None = None  # State
    admin2: str | None = None  # District
    lat: float
    lon: float
    country: str = "India"
    source: Literal["open_meteo_geocoding", "district_database"]
    display_name: str
    zone: str | None = None


class WeatherForecastResponse(BaseModel):
    status: Literal["ok", "fallback"]
    lat: float
    lon: float
    timezone: str
    current_temp_c: float | None = None
    relative_humidity_pct: float | None = None
    wind_speed_kmh: float | None = None
    weather_code: int = 0
    weather_condition: str
    et0_fao_mm_day: float
    rain_prob_48h_pct: int
    precipitation_sum_mm: float
    rain_guardrail_hold_urea: bool
    heat_stress_alert: bool = False
    high_et0_alert: bool = False
    high_humidity_alert: bool = False
    irregularities: list[WeatherIrregularity] = Field(default_factory=list)
    source: str


# ---------------------------------------------------------------------------
# Investor & Economic Decision Support Models
# ---------------------------------------------------------------------------
class YieldPredictionRequest(BaseModel):
    crop: CropId = "wheat"
    district_name: str | None = Field(default=None, description="Target district name, e.g. Ghazipur, Ludhiana")
    year: int = Field(default=2026, ge=1990, le=2030)
    area_ha: float = Field(default=1.0, ge=0.1, le=100.0)
    soil: SoilTestInput | None = None
    lat: float | None = Field(default=None, ge=6.0, le=38.0)
    lon: float | None = Field(default=None, ge=68.0, le=98.0)


class YieldPredictionResponse(BaseModel):
    crop: CropId
    district: str
    predicted_yield_t_ha: float
    confidence_interval_t_ha: list[float]
    historical_avg_yield_t_ha: float
    improvement_potential_pct: float
    model_version: str
    data_sources: list[str]


class ROIEstimateRequest(BaseModel):
    crop: CropId = "wheat"
    area_ha: float = Field(default=1.0, ge=0.1, le=100.0)
    current_yield_t_ha: float | None = Field(default=None, ge=0.1, le=200.0)
    district_name: str | None = None


class ROIEstimate(BaseModel):
    crop: CropId
    area_ha: float
    yield_t_ha: float
    production_tonnes: float
    msp_price_inr_per_q: float
    gross_revenue_inr: float
    total_input_cost_inr: float
    net_profit_inr: float
    roi_pct: float
    break_even_area_ha: float
    cost_benefit_ratio: float


class StateCoverageSummary(BaseModel):
    state: str
    zone: str
    districts_count: int
    representative_crops: list[str]


class AnalyticsCoverageResponse(BaseModel):
    total_districts: int
    total_states: int
    states: list[StateCoverageSummary]
    crops_supported: list[str]
    zones_covered: list[str]


class OrganicInputPlan(BaseModel):
    vermicompost_tonnes: float
    vermicompost_bags_50kg: float
    bio_npk_consortia_litres: float
    jeevamrut_litres: float
    neem_cake_kg: float
    neem_cake_bags_50kg: float
    bio_control_agent: str
    application_guidelines_hi: list[str]
    application_guidelines_en: list[str]


class OrganicEconomics(BaseModel):
    crop: CropId
    area_ha: float
    conventional_input_cost_inr: float
    organic_input_cost_inr: float
    input_cost_savings_inr: float
    organic_market_premium_pct: float
    expected_organic_price_per_q_inr: float
    conventional_net_profit_inr: float
    organic_net_profit_inr: float
    net_profit_increase_inr: float
    pkvy_annual_assistance_inr: float
    total_farmer_benefit_inr: float


class OrganicSupplierRoute(BaseModel):
    channel_name: str
    channel_type: Literal["Government Portal", "Buyer Network", "Certification System", "FPO Cluster"]
    url: str
    contact_info: str
    benefit_description_hi: str
    benefit_description_en: str


class OrganicAdvisoryResponse(BaseModel):
    input_plan: OrganicInputPlan
    economics: OrganicEconomics
    supplier_routes: list[OrganicSupplierRoute]
    conversion_timeline: list[str]


LotStatus = Literal["growing", "ready_to_sell", "dispatched"]
SoilRecordSource = Literal["verified_shc", "ocr_scan", "block_baseline"]


class MandiZoneQuote(BaseModel):
    zone: ZoneId
    zone_label: str
    market_hub: str
    state: str
    min_price_inr_per_q: float
    modal_price_inr_per_q: float
    max_price_inr_per_q: float
    msp_delta_inr_per_q: float
    msp_delta_pct: float
    price_source: Literal["agmarknet_live", "fpo_spot_quote", "cacp_apmc_benchmark"]
    arrival_date: str
    arrivals_tonnes: float | None = None


class MandiPricesResponse(BaseModel):
    crop: CropId
    crop_label_en: str
    crop_label_hi: str
    cacp_msp_inr_per_q: float
    cacp_msp_season: str
    cluster_modal_price_inr_per_q: float
    cluster_msp_spread_pct: float
    live_feed_connected: bool
    primary_source: str
    fetched_at_iso: str
    zones: list[MandiZoneQuote]


class MandiQuoteCreateRequest(BaseModel):
    crop: CropId
    zone: ZoneId = "zone4"
    market_hub: str = Field(..., min_length=2, max_length=80)
    min_price_inr_per_q: float = Field(..., ge=100.0, le=50000.0)
    modal_price_inr_per_q: float = Field(..., ge=100.0, le=50000.0)
    max_price_inr_per_q: float = Field(..., ge=100.0, le=50000.0)
    arrivals_tonnes: float | None = Field(default=None, ge=0.0, le=50000.0)


class FPOFarmerRecord(BaseModel):
    id: int
    farmer_name: str
    village: str
    district: str
    zone: ZoneId
    crop: CropId
    area_ha: float
    expected_quintals: float
    n_kg_ha: float
    p_kg_ha: float
    k_kg_ha: float
    oc_pct: float
    ph: float
    zn_ppm: float
    soil_source: SoilRecordSource
    lot_status: LotStatus
    live_modal_price_inr_per_q: float
    estimated_value_inr: float
    updated_at: str


class FPOFarmerRecordCreate(BaseModel):
    farmer_name: str = Field(..., min_length=2, max_length=80)
    village: str = Field(default="Cluster Member", min_length=1, max_length=80)
    district: str = Field(..., min_length=2, max_length=80)
    zone: ZoneId = "zone4"
    crop: CropId = "wheat"
    area_ha: float = Field(..., ge=0.05, le=200.0)
    expected_quintals: float | None = Field(default=None, ge=0.5, le=20000.0)
    n_kg_ha: float = Field(default=220.0, ge=10.0, le=1000.0)
    p_kg_ha: float = Field(default=14.0, ge=1.0, le=150.0)
    k_kg_ha: float = Field(default=170.0, ge=10.0, le=1000.0)
    oc_pct: float = Field(default=0.45, ge=0.05, le=3.0)
    ph: float = Field(default=7.2, ge=3.5, le=10.0)
    zn_ppm: float = Field(default=0.55, ge=0.05, le=10.0)
    soil_source: SoilRecordSource = "verified_shc"
    lot_status: LotStatus = "growing"


class FPOFarmerRecordUpdate(BaseModel):
    lot_status: LotStatus | None = None
    area_ha: float | None = Field(default=None, ge=0.05, le=200.0)
    expected_quintals: float | None = Field(default=None, ge=0.5, le=20000.0)
    soil_source: SoilRecordSource | None = None


class FPOLedgerSummary(BaseModel):
    total_records: int
    total_area_ha: float
    verified_shc_count: int
    ready_lots_count: int
    ready_quintals: float
    total_expected_quintals: float
    estimated_cluster_revenue_inr: float
    low_nitrogen_plots: int


class FPOLedgerResponse(BaseModel):
    summary: FPOLedgerSummary
    records: list[FPOFarmerRecord]
    synced_at_iso: str


class FPOAssimilationEventCreate(BaseModel):
    event_type: Literal["heavy_rain", "yellowing", "dry_spell"]
    note: str = Field(default="", max_length=240)
    district: str = Field(default="Cluster Plot", max_length=80)
    crop: CropId = "wheat"


class FPOAssimilationEvent(BaseModel):
    id: int
    event_type: Literal["heavy_rain", "yellowing", "dry_spell"]
    note: str
    district: str
    crop: CropId
    action_summary_en: str
    action_summary_hi: str
    created_at: str


PersonaRole = Literal["farmer", "fpo", "agronomist"]
SupportedLang = Literal["en", "hi", "mr", "bn", "gu", "kn", "ml", "ta", "te", "pa"]


class FarmerLoginRequest(BaseModel):
    phone: str = Field(..., pattern=r"^[6-9]\d{9}$", description="10-digit Indian mobile number")
    pin: str = Field(..., pattern=r"^\d{4,6}$", description="4 to 6 digit numeric PIN")
    mode: Literal["auto", "login", "register"] = Field(
        default="auto",
        description="'login' requires an existing account, 'register' requires a new phone, 'auto' creates or signs in.",
    )
    full_name: str | None = Field(default=None, min_length=2, max_length=80)
    village: str | None = Field(default=None, max_length=80)
    district: str | None = Field(default=None, max_length=80)
    zone: ZoneId = "zone4"
    preferred_language: SupportedLang = "en"


class FarmerPlotCreate(BaseModel):
    plot_name: str = Field(..., min_length=1, max_length=60)
    crop: CropId = "wheat"
    area_ha: float = Field(default=1.0, ge=0.01, le=200.0)
    irrigation: IrrigationId = "tubewell"
    zone: ZoneId = "zone4"
    district: str = Field(default="Ghazipur", min_length=2, max_length=80)
    village: str = Field(default="", max_length=80)
    lat: float = Field(default=25.5928, ge=6.0, le=38.0)
    lon: float = Field(default=83.5770, ge=68.0, le=98.0)
    soil: SoilTestInput | None = None
    sowing_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    season_name: Literal["Rabi", "Kharif", "Zaid"] | None = None


class FarmerPlot(FarmerPlotCreate):
    id: int
    farmer_id: int
    created_at: str


class FarmerProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=80)
    village: str | None = Field(default=None, max_length=80)
    district: str | None = Field(default=None, max_length=80)
    zone: ZoneId | None = None
    preferred_language: SupportedLang | None = None
    active_plot_id: int | None = None


class FarmerProfile(BaseModel):
    id: int
    phone_masked: str
    full_name: str
    village: str
    district: str
    zone: ZoneId
    preferred_language: SupportedLang
    role: PersonaRole = "farmer"
    demo_read_only: bool = False
    primary_cluster_id: int | None = None
    active_plot_id: int | None = None
    plots: list[FarmerPlot] = Field(default_factory=list)
    created_at: str


class FarmerAuthResponse(BaseModel):
    token: str
    is_new_farmer: bool
    profile: FarmerProfile


class SavedAdvisoryCreate(BaseModel):
    plot_id: int | None = None
    crop: CropId = "wheat"
    area_ha: float = Field(default=1.0, ge=0.01, le=200.0)
    mode: Literal["conventional", "organic"] = "conventional"
    summary: str = Field(..., min_length=2, max_length=500)
    dap_bags: float = Field(default=0.0, ge=0.0)
    urea_bags: float = Field(default=0.0, ge=0.0)
    mop_bags: float = Field(default=0.0, ge=0.0)


class SavedAdvisoryRecord(SavedAdvisoryCreate):
    id: int
    farmer_id: int
    created_at: str


class EcosystemPersona(BaseModel):
    id: PersonaRole
    title_hi: str
    title_en: str
    subtitle_hi: str
    subtitle_en: str
    icon: str
    default_view: str


class EcosystemToolItem(BaseModel):
    id: str
    role: PersonaRole
    title_hi: str
    title_en: str
    desc_hi: str
    desc_en: str
    icon: str
    endpoint: str
    target_view: str


class EcosystemDirectoryResponse(BaseModel):
    personas: list[EcosystemPersona]
    tools: list[EcosystemToolItem]


class LanguageInfo(BaseModel):
    code: SupportedLang
    name_en: str
    native_name: str
    tts_voice: str
    tts_native: bool


class TranslateRequest(BaseModel):
    texts: dict[str, str] = Field(..., min_length=1, max_length=150)
    target_lang: SupportedLang
    context: str = Field(default="agronomy_ui", max_length=100)


class TranslateResponse(BaseModel):
    target_lang: SupportedLang
    translations: dict[str, str]
    provider: Literal["identity", "sqlite_cache", "gemini_colloquial", "partial_fallback", "offline_fallback"]
    cached_count: int
    translated_count: int


# ---------------------------------------------------------------------------
# Farmer Season Weather Ledger, Analytics & Market Launch Feedback Contracts
# ---------------------------------------------------------------------------
class PlotSeasonStartRequest(BaseModel):
    sowing_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    crop: CropId | None = None
    season_name: Literal["Rabi", "Kharif", "Zaid"] | None = None


class DailyWeatherRecord(BaseModel):
    log_date: str
    temp_min_c: float
    temp_max_c: float
    temp_mean_c: float
    humidity_pct: float
    rain_mm: float
    et0_mm: float
    source: str


class RecommendedPlotAction(BaseModel):
    code: str
    category: Literal["irrigation", "fertilizer", "protection", "harvest"]
    priority: Literal["urgent", "recommended", "monitor"]
    title: str
    what_to_perform: str
    how_much: str
    reason: str
    completed: bool = False


class SeasonActionSummary(BaseModel):
    sowing_date: str
    days_after_sowing: int
    crop: CropId
    crop_stage_code: str
    crop_stage_label: str
    cumulative_gdd: float
    avg_temp_c: float
    season_rain_mm: float
    season_et0_mm: float
    season_etc_mm: float
    net_water_deficit_mm: float
    heat_stress_days: int
    frost_risk_days: int
    heavy_rain_days: int
    recorded_days: int


class PlotActionLogCreate(BaseModel):
    action_code: str = Field(..., min_length=2, max_length=60)
    action_title: str = Field(..., min_length=2, max_length=140)
    quantity_text: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=300)


class PlotActionLogRecord(PlotActionLogCreate):
    id: int
    farmer_id: int
    plot_id: int
    action_date: str
    completed_at: str


# ---------------------------------------------------------------------------
# FPO Cluster Pilot Onboarding & Seasonal Outcome Tracking Contracts
# ---------------------------------------------------------------------------
SeasonName = Literal["Rabi", "Kharif", "Zaid"]
AlertComplianceStatus = Literal["complied", "partial", "skipped"]
SaleChannel = Literal["mandi", "organic", "fpo_pool", "local_trader"]
BaselineSource = Literal["dealer", "neighbour", "habit"]
LandStrata = Literal["lt_1_ha", "1_to_2_ha", "gt_2_ha"]
DecisionTag = Literal[
    "reduced_dap",
    "split_urea_on_time",
    "held_irrigation_on_rain",
    "held_urea_on_rain",
    "added_zinc",
    "organic_transition",
    "changed_variety",
]
WeatherAlertCode = Literal[
    "hold_irrigation_rain",
    "urea_split_1",
    "urea_split_2",
    "urea_rain_hold",
    "heat_stress_spray",
    "frost_protection",
    "humidity_fungal_scout",
]


class FPOCoordinatorRegisterRequest(BaseModel):
    phone: str = Field(..., pattern=r"^[6-9]\d{9}$")
    pin: str = Field(..., pattern=r"^\d{4,6}$")
    full_name: str = Field(..., min_length=2, max_length=80)
    village: str = Field(default="Cluster HQ", max_length=80)
    district: str = Field(..., min_length=2, max_length=80)
    zone: ZoneId = "zone4"
    preferred_language: SupportedLang = "hi"
    invite_code: str = Field(..., min_length=4, max_length=64)
    cluster_id: int | None = None


class FPOClusterCreateRequest(BaseModel):
    cluster_code: str = Field(..., pattern=r"^[A-Za-z0-9_-]{3,32}$")
    cluster_name: str = Field(..., min_length=3, max_length=100)
    district: str = Field(..., min_length=2, max_length=80)
    state: str = Field(..., min_length=2, max_length=60)
    zone: ZoneId = "zone4"
    season_name: SeasonName = "Rabi"
    target_cohort_size: int = Field(default=30, ge=1, le=10000)
    target_changed_decision_pct: float = Field(default=30.0, ge=1.0, le=100.0)


class FPOClusterSummary(BaseModel):
    id: int
    cluster_code: str
    cluster_name: str
    district: str
    state: str
    zone: ZoneId
    season_name: SeasonName
    target_cohort_size: int
    target_changed_decision_pct: float
    created_at: str


class PilotFarmerOnboardRequest(BaseModel):
    phone: str = Field(..., pattern=r"^[6-9]\d{9}$")
    temporary_pin: str = Field(default_factory=lambda: f"{secrets.randbelow(10**6):06d}", pattern=r"^\d{4,6}$")
    full_name: str = Field(..., min_length=2, max_length=80)
    village: str = Field(..., min_length=1, max_length=80)
    district: str = Field(..., min_length=2, max_length=80)
    zone: ZoneId = "zone4"
    preferred_language: SupportedLang = "hi"
    plot_name: str = Field(default="Pilot Plot 1", min_length=1, max_length=60)
    crop: CropId = "wheat"
    area_ha: float = Field(..., ge=0.05, le=200.0)
    irrigation: IrrigationId = "tubewell"
    lat: float = Field(default=25.5928, ge=6.0, le=38.0)
    lon: float = Field(default=83.5770, ge=68.0, le=98.0)
    sowing_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    season_name: SeasonName = "Rabi"
    land_strata: LandStrata = "1_to_2_ha"
    soil: SoilTestInput | None = None
    soil_source: SoilRecordSource = "verified_shc"
    habitual_dap_bags: float | None = Field(default=None, ge=0.0, le=500.0)
    habitual_urea_bags: float | None = Field(default=None, ge=0.0, le=500.0)
    habitual_mop_bags: float | None = Field(default=None, ge=0.0, le=500.0)
    baseline_source: BaselineSource = "habit"


class PilotEnrollmentRecord(BaseModel):
    id: int
    cluster_id: int
    farmer_id: int
    plot_id: int
    fpo_record_id: int | None = None
    research_code: str
    season_name: SeasonName
    farmer_name: str
    phone_masked: str
    village: str
    district: str
    zone: ZoneId
    crop: CropId
    area_ha: float
    land_strata: LandStrata = "1_to_2_ha"
    sowing_date: str | None = None
    enrollment_status: Literal["active", "harvested", "dropped"] = "active"
    dose_recall_accurate: bool | None = None
    dose_recall_notes: str = ""
    is_new_farmer_account: bool = False
    enrolled_at: str
    updated_at: str


class PilotDoseRecallUpdate(BaseModel):
    dose_recall_accurate: bool
    dose_recall_notes: str = Field(default="", max_length=300)


class FertilizerBagLedgerUpsert(BaseModel):
    habitual_dap_bags: float = Field(..., ge=0.0, le=500.0)
    habitual_urea_bags: float = Field(..., ge=0.0, le=500.0)
    habitual_mop_bags: float = Field(default=0.0, ge=0.0, le=500.0)
    actual_dap_bags: float = Field(..., ge=0.0, le=500.0)
    actual_urea_bags: float = Field(..., ge=0.0, le=500.0)
    actual_mop_bags: float = Field(default=0.0, ge=0.0, le=500.0)
    recommended_dap_bags: float | None = Field(default=None, ge=0.0, le=500.0)
    recommended_urea_bags: float | None = Field(default=None, ge=0.0, le=500.0)
    recommended_mop_bags: float | None = Field(default=None, ge=0.0, le=500.0)
    baseline_source: BaselineSource = "habit"
    notes: str = Field(default="", max_length=300)


class FertilizerBagLedgerRecord(BaseModel):
    id: int
    enrollment_id: int
    cluster_id: int
    area_ha: float
    baseline_source: BaselineSource = "habit"
    habitual_dap_bags: float
    habitual_urea_bags: float
    habitual_mop_bags: float
    recommended_dap_bags: float
    recommended_urea_bags: float
    recommended_mop_bags: float
    actual_dap_bags: float
    actual_urea_bags: float
    actual_mop_bags: float
    dap_bags_saved: float
    urea_bags_saved: float
    mop_bags_saved: float
    total_bags_saved: float
    total_inr_saved: float
    recommendation_source: str
    notes: str
    updated_at: str


class WeatherAlertComplianceCreate(BaseModel):
    alert_code: WeatherAlertCode
    alert_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    compliance_status: AlertComplianceStatus
    trigger_source: Literal["season_analytics", "fpo_assimilation", "manual_sms"] = "season_analytics"
    farmer_action_note: str = Field(default="", max_length=300)


class WeatherAlertComplianceRecord(WeatherAlertComplianceCreate):
    id: int
    enrollment_id: int
    cluster_id: int
    plot_id: int
    logged_by_farmer_id: int
    logged_at: str


class SeasonOutcomeUpsert(BaseModel):
    actual_yield_q: float = Field(..., ge=0.0, le=50000.0)
    sale_channel: SaleChannel
    sale_price_inr_per_q: float = Field(..., ge=100.0, le=50000.0)
    actual_input_cost_inr: float = Field(..., ge=0.0, le=5000000.0)
    pkvy_subsidy_inr: float = Field(default=0.0, ge=0.0, le=500000.0)
    changed_input_decision: bool
    decision_tags: list[DecisionTag] = Field(default_factory=list, max_length=10)
    harvest_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")


class SeasonOutcomeRecord(BaseModel):
    id: int
    enrollment_id: int
    cluster_id: int
    crop: CropId
    area_ha: float
    actual_yield_q: float
    actual_yield_t_ha: float
    sale_channel: SaleChannel
    sale_price_inr_per_q: float
    gross_revenue_inr: float
    actual_input_cost_inr: float
    pkvy_subsidy_inr: float
    net_profit_inr: float
    baseline_profit_inr: float
    roi_pct: float
    net_roi_delta_inr: float
    changed_input_decision: bool
    decision_tags: list[DecisionTag]
    harvest_date: str
    updated_at: str


class PlotSeasonWeatherResponse(BaseModel):
    plot: FarmerPlot
    sync_status: Literal["synced", "cached", "partial_offline", "not_started"]
    summary: SeasonActionSummary | None = None
    actions: list[RecommendedPlotAction] = Field(default_factory=list)
    daily_logs: list[DailyWeatherRecord] = Field(default_factory=list)
    completed_logs: list[PlotActionLogRecord] = Field(default_factory=list)
    pilot_enrollment: PilotEnrollmentRecord | None = None
    fertilizer_ledger: FertilizerBagLedgerRecord | None = None
    alert_compliance: list[WeatherAlertComplianceRecord] = Field(default_factory=list)
    season_outcome: SeasonOutcomeRecord | None = None


class ChannelROIBreakdown(BaseModel):
    channel: SaleChannel
    lots_count: int
    total_yield_q: float
    avg_sale_price_inr_per_q: float
    total_net_profit_inr: float
    avg_roi_pct: float


class ClusterPilotKPIResponse(BaseModel):
    cluster: FPOClusterSummary
    enrolled_farmers_count: int
    cohort_progress_pct: float
    ledgers_recorded_count: int
    total_dap_bags_saved: float
    total_urea_bags_saved: float
    total_mop_bags_saved: float
    total_bags_saved: float
    total_fertilizer_inr_saved: float
    avg_bags_saved_per_farmer: float
    alerts_logged_count: int
    alerts_complied_count: int
    alerts_partial_count: int
    alerts_skipped_count: int
    weather_alert_compliance_pct: float
    outcomes_recorded_count: int
    changed_input_decision_count: int
    changed_input_decision_pct: float
    target_changed_decision_met: bool
    dose_recall_checked_count: int
    dose_recall_accurate_pct: float
    avg_realized_roi_pct: float
    total_net_roi_delta_inr: float
    channel_breakdown: list[ChannelROIBreakdown]
    computed_at_iso: str


class FarmerFeedbackCreate(BaseModel):
    name: str = Field(default="Kisan User", min_length=1, max_length=80)
    contact: str = Field(default="", max_length=80)
    category: Literal["bug", "weather", "advisory", "feature", "other"] = "other"
    message: str = Field(..., min_length=5, max_length=1000)
    lang: SupportedLang = "en"


class FarmerFeedbackRecord(FarmerFeedbackCreate):
    id: int
    farmer_id: int | None = None
    created_at: str


class VoiceEntityRepair(BaseModel):
    raw_token: str
    repaired_token: str
    entity_type: str
    similarity: float = 1.0


class VoiceTranscribeResponse(BaseModel):
    raw_transcript: str
    cleaned_transcript: str
    detected_language: str
    provider: str
    confidence: float = 0.9
    repairs: list[VoiceEntityRepair] = Field(default_factory=list)
    latency_ms: float = 0.0


class VoiceContextSnapshot(BaseModel):
    area_confirmation_required: bool = False
    crop: str | None = None
    area_ha: float | None = Field(default=None, gt=0, le=500.0)
    district: str | None = None
    zone: str | None = None
    lat: float | None = Field(default=None, ge=6.0, le=38.0)
    lon: float | None = Field(default=None, ge=68.0, le=98.0)
    plot_id: int | None = None
    soil: SoilTestInput | None = None


class VoiceChatRequest(BaseModel):
    transcript: str = Field(..., min_length=1, max_length=1200)
    language: SupportedLang | None = None
    session_id: str | None = Field(default=None, max_length=64)
    raw_transcript: str | None = Field(default=None, max_length=1200)
    asr_provider: str | None = Field(default=None, max_length=60)
    include_audio: bool = True
    context: VoiceContextSnapshot = Field(default_factory=VoiceContextSnapshot)


class VoiceToolCitation(BaseModel):
    tool_name: str
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)


class VoiceThinkingStep(BaseModel):
    tool_name: str
    status: Literal["done", "skipped"] = "done"
    detail: str


class VoiceUIAction(BaseModel):
    action: Literal[
        "set_crop",
        "set_area",
        "set_location",
        "switch_tab",
        "log_event",
        "run_advisory",
        "select_plot",
        "refresh_profile",
        "set_farmer_view",
        "set_language",
        "open_auth",
        "print_slip",
        "open_future_page",
    ]
    payload: dict[str, Any] = Field(default_factory=dict)


class VoiceBriefingResponse(BaseModel):
    greeting: str
    authenticated: bool = False
    farmer_name: str | None = None
    active_plot_summary: str | None = None
    pending_tasks_count: int = 0
    suggested_prompts: list[dict[str, str]] = Field(default_factory=list)
    agent_brain: str = "khetmitra-ready"
    preferred_language: SupportedLang | None = None
    briefing_language: str = "hi"


class VoiceChatResponse(BaseModel):
    interaction_id: int | None = None
    session_id: str = "default"
    agent_mode: str = "offline-nlu"
    intent: str
    intent_confidence: float
    cleaned_transcript: str
    slots: dict[str, Any] = Field(default_factory=dict)
    repairs: list[VoiceEntityRepair] = Field(default_factory=list)
    reply_text: str
    reply_language: str
    audio_base64: str | None = None
    audio_mime: str = "audio/mpeg"
    steps: list[VoiceThinkingStep] = Field(default_factory=list)
    citations: list[VoiceToolCitation] = Field(default_factory=list)
    ui_actions: list[VoiceUIAction] = Field(default_factory=list)
    follow_up_prompts: list[str] = Field(default_factory=list)
    guardrail_blocked: bool = False
    kvk_escalated: bool = False
    kvk_helpline: str | None = None
    latency_ms: float = 0.0


class VoiceFeedbackRequest(BaseModel):
    interaction_id: int | None = None
    transcript: str = Field(default="", max_length=1200)
    corrected_text: str = Field(default="", max_length=1200)
    helpful: bool = True
    notes: str = Field(default="", max_length=600)


class VoiceFeedbackResponse(BaseModel):
    status: Literal["saved"] = "saved"
    id: int


PlotSeasonWeatherResponse.model_rebuild()
AdvisoryResponse.model_rebuild()
