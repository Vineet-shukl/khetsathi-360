"""
app/fpo_records_service.py — Real-Time SQLite Ledger for FPO Farmer Plots, SHC Scans, and In-Season Events.

Persists real member farmer soil cards, aggregation harvest lots, local APMC spot quotes,
and closed-loop in-season assimilation events using Python stdlib sqlite3.
Initializes empty stores with real district baselines grounded in DAC&FW SHC records.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.contracts import (
    CropId,
    FertilizerBagLedgerRecord,
    FPOAssimilationEvent,
    FPOAssimilationEventCreate,
    FPOClusterCreateRequest,
    FPOClusterSummary,
    FPOFarmerRecord,
    FPOFarmerRecordCreate,
    FPOFarmerRecordUpdate,
    FPOLedgerResponse,
    FPOLedgerSummary,
    LotStatus,
    PilotEnrollmentRecord,
    SeasonOutcomeRecord,
    WeatherAlertComplianceRecord,
    ZoneId,
)
from app.db import DatabaseManager, resolve_db_target
from app.deployment_mode import legacy_fpo_operations_enabled
from app.yield_model import TYPICAL_YIELDS

_FPORECORDS_SQLITE_DDL = """
    CREATE TABLE IF NOT EXISTS farmer_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        farmer_name TEXT NOT NULL,
        village TEXT NOT NULL,
        district TEXT NOT NULL,
        zone TEXT NOT NULL,
        crop TEXT NOT NULL,
        area_ha REAL NOT NULL,
        expected_quintals REAL NOT NULL,
        n_kg_ha REAL NOT NULL,
        p_kg_ha REAL NOT NULL,
        k_kg_ha REAL NOT NULL,
        oc_pct REAL NOT NULL,
        ph REAL NOT NULL,
        zn_ppm REAL NOT NULL,
        soil_source TEXT NOT NULL,
        lot_status TEXT NOT NULL,
        cluster_id INTEGER,
        farmer_id INTEGER,
        plot_id INTEGER,
        season_name TEXT,
        phone_masked TEXT,
        updated_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS mandi_quotes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        crop TEXT NOT NULL,
        zone TEXT NOT NULL,
        market_hub TEXT NOT NULL,
        min_price_inr_per_q REAL NOT NULL,
        modal_price_inr_per_q REAL NOT NULL,
        max_price_inr_per_q REAL NOT NULL,
        arrivals_tonnes REAL,
        recorded_at TEXT NOT NULL,
        UNIQUE(crop, zone)
    );

    CREATE TABLE IF NOT EXISTS assimilation_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_type TEXT NOT NULL,
        note TEXT NOT NULL,
        district TEXT NOT NULL,
        crop TEXT NOT NULL,
        action_summary_en TEXT NOT NULL,
        action_summary_hi TEXT NOT NULL,
        cluster_id INTEGER,
        created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS fpo_clusters (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cluster_code TEXT NOT NULL UNIQUE,
        cluster_name TEXT NOT NULL,
        district TEXT NOT NULL,
        state TEXT NOT NULL,
        zone TEXT NOT NULL,
        target_cohort_size INTEGER NOT NULL DEFAULT 30,
        target_changed_decision_pct REAL NOT NULL DEFAULT 30.0,
        season_name TEXT NOT NULL,
        created_by_farmer_id INTEGER NOT NULL,
        created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS fpo_cluster_coordinators (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cluster_id INTEGER NOT NULL,
        farmer_id INTEGER NOT NULL,
        coordinator_name TEXT NOT NULL,
        phone_masked TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active',
        assigned_at TEXT NOT NULL,
        UNIQUE(cluster_id, farmer_id),
        FOREIGN KEY (cluster_id) REFERENCES fpo_clusters(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS pilot_enrollments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cluster_id INTEGER NOT NULL,
        farmer_id INTEGER NOT NULL,
        plot_id INTEGER NOT NULL,
        fpo_record_id INTEGER,
        research_code TEXT NOT NULL,
        season_name TEXT NOT NULL,
        farmer_name TEXT NOT NULL,
        phone_masked TEXT NOT NULL,
        village TEXT NOT NULL,
        district TEXT NOT NULL,
        zone TEXT NOT NULL,
        crop TEXT NOT NULL,
        area_ha REAL NOT NULL,
        land_strata TEXT NOT NULL DEFAULT '1_to_2_ha',
        sowing_date TEXT,
        enrollment_status TEXT NOT NULL DEFAULT 'active',
        dose_recall_accurate INTEGER,
        dose_recall_notes TEXT NOT NULL DEFAULT '',
        onboarded_by_farmer_id INTEGER NOT NULL,
        enrolled_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE(cluster_id, plot_id, season_name),
        FOREIGN KEY (cluster_id) REFERENCES fpo_clusters(id) ON DELETE CASCADE,
        FOREIGN KEY (fpo_record_id) REFERENCES farmer_records(id) ON DELETE SET NULL
    );

    CREATE TABLE IF NOT EXISTS fertilizer_bag_ledgers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        enrollment_id INTEGER NOT NULL UNIQUE,
        cluster_id INTEGER NOT NULL,
        area_ha REAL NOT NULL,
        baseline_source TEXT NOT NULL DEFAULT 'habit',
        habitual_dap_bags REAL NOT NULL,
        habitual_urea_bags REAL NOT NULL,
        habitual_mop_bags REAL NOT NULL,
        recommended_dap_bags REAL NOT NULL,
        recommended_urea_bags REAL NOT NULL,
        recommended_mop_bags REAL NOT NULL,
        actual_dap_bags REAL NOT NULL,
        actual_urea_bags REAL NOT NULL,
        actual_mop_bags REAL NOT NULL,
        dap_bags_saved REAL NOT NULL,
        urea_bags_saved REAL NOT NULL,
        mop_bags_saved REAL NOT NULL,
        total_bags_saved REAL NOT NULL,
        total_inr_saved REAL NOT NULL,
        recommendation_source TEXT NOT NULL DEFAULT 'baseline_stcr',
        notes TEXT NOT NULL DEFAULT '',
        recorded_by_farmer_id INTEGER NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (enrollment_id) REFERENCES pilot_enrollments(id) ON DELETE CASCADE,
        FOREIGN KEY (cluster_id) REFERENCES fpo_clusters(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS weather_alert_compliance (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        enrollment_id INTEGER NOT NULL,
        cluster_id INTEGER NOT NULL,
        plot_id INTEGER NOT NULL,
        alert_code TEXT NOT NULL,
        alert_date TEXT NOT NULL,
        trigger_source TEXT NOT NULL DEFAULT 'season_analytics',
        compliance_status TEXT NOT NULL,
        farmer_action_note TEXT NOT NULL DEFAULT '',
        logged_by_farmer_id INTEGER NOT NULL,
        logged_at TEXT NOT NULL,
        UNIQUE(enrollment_id, alert_code, alert_date),
        FOREIGN KEY (enrollment_id) REFERENCES pilot_enrollments(id) ON DELETE CASCADE,
        FOREIGN KEY (cluster_id) REFERENCES fpo_clusters(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS season_outcomes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        enrollment_id INTEGER NOT NULL UNIQUE,
        cluster_id INTEGER NOT NULL,
        crop TEXT NOT NULL,
        area_ha REAL NOT NULL,
        actual_yield_q REAL NOT NULL,
        actual_yield_t_ha REAL NOT NULL,
        sale_channel TEXT NOT NULL,
        sale_price_inr_per_q REAL NOT NULL,
        gross_revenue_inr REAL NOT NULL,
        actual_input_cost_inr REAL NOT NULL,
        pkvy_subsidy_inr REAL NOT NULL DEFAULT 0.0,
        net_profit_inr REAL NOT NULL,
        baseline_profit_inr REAL NOT NULL,
        roi_pct REAL NOT NULL,
        net_roi_delta_inr REAL NOT NULL,
        changed_input_decision INTEGER NOT NULL DEFAULT 0,
        decision_tags_json TEXT NOT NULL DEFAULT '[]',
        harvest_date TEXT NOT NULL,
        recorded_by_farmer_id INTEGER NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (enrollment_id) REFERENCES pilot_enrollments(id) ON DELETE CASCADE,
        FOREIGN KEY (cluster_id) REFERENCES fpo_clusters(id) ON DELETE CASCADE
    );

    CREATE INDEX IF NOT EXISTS idx_pilot_enrollments_cluster ON pilot_enrollments(cluster_id, season_name);
    CREATE INDEX IF NOT EXISTS idx_pilot_enrollments_plot ON pilot_enrollments(plot_id, enrollment_status);
    CREATE INDEX IF NOT EXISTS idx_farmer_records_crop_status ON farmer_records(crop, lot_status);
    CREATE INDEX IF NOT EXISTS idx_alert_compliance_cluster ON weather_alert_compliance(cluster_id, enrollment_id);
    CREATE INDEX IF NOT EXISTS idx_season_outcomes_cluster ON season_outcomes(cluster_id, changed_input_decision);
"""


def _build_postgres_ddl(sqlite_ddl: str) -> str:
    """Convert SQLite schema DDL into PostgreSQL-compatible DDL."""
    pg = sqlite_ddl.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY").replace(
        " REAL", " DOUBLE PRECISION"
    )
    for col in (
        "cluster_id",
        "farmer_id",
        "plot_id",
        "fpo_record_id",
        "enrollment_id",
        "created_by_farmer_id",
        "onboarded_by_farmer_id",
        "recorded_by_farmer_id",
        "logged_by_farmer_id",
    ):
        pg = pg.replace(f"{col} INTEGER", f"{col} BIGINT")
    return pg


DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "fpo_records.db"

_ACTION_SUMMARY_MAP: dict[str, tuple[str, str]] = {
    "heavy_rain": (
        "Urea top-dressing paused 72h; field drainage check flagged; +20mm credited to irrigation budget.",
        "यूरिया छिड़काव 72 घंटे के लिए स्थगित; जल निकासी जांच व सिंचाई बजट में +20 मिमी बचत दर्ज।",
    ),
    "yellowing": (
        "N/Zn deficiency alert flagged; Zinc Sulphate or 2% foliar Urea spray advised.",
        "नाइट्रोजन/जिंक कमी चेतावनी; जिंक सल्फेट या 2% यूरिया पर्णीय छिड़काव की सलाह।",
    ),
    "dry_spell": (
        "FAO-56 schedule advanced next irrigation by 3 days; mulching and critical-stage watering advised.",
        "FAO-56 जल मॉडल के अनुसार अगली सिंचाई 3 दिन पहले तय; पलवार (mulching) की सलाह।",
    ),
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class FPORecordsStore:
    """Dual-engine (PostgreSQL/SQLite) ledger for FPO cluster records, mandi spot quotes, and field events."""

    def __init__(self, db_path: Path | str | None = None):
        target = resolve_db_target(db_path, "KHETSATHI_FPO_DB", DEFAULT_DB_PATH)
        self.db_path = target.sqlite_path
        self.db = DatabaseManager(target)
        self._init_schema()
        if legacy_fpo_operations_enabled():
            self._seed_if_empty()

    def _connect(self):
        return self.db.connect()

    def _init_schema(self) -> None:
        self.db.ensure_sqlite_wal()
        postgres_ddl = _build_postgres_ddl(_FPORECORDS_SQLITE_DDL)
        with self._connect() as conn:
            conn.executescript(_FPORECORDS_SQLITE_DDL, postgres_ddl)
            if conn.backend == "sqlite":
                fr_cols = {r["name"] for r in conn.fetchall("PRAGMA table_info(farmer_records)")}
                for col_name, col_type in (
                    ("cluster_id", "INTEGER"),
                    ("farmer_id", "INTEGER"),
                    ("plot_id", "INTEGER"),
                    ("season_name", "TEXT"),
                    ("phone_masked", "TEXT"),
                ):
                    if col_name not in fr_cols:
                        conn.execute(f"ALTER TABLE farmer_records ADD COLUMN {col_name} {col_type}")
                ev_cols = {r["name"] for r in conn.fetchall("PRAGMA table_info(assimilation_events)")}
                if "cluster_id" not in ev_cols:
                    conn.execute("ALTER TABLE assimilation_events ADD COLUMN cluster_id INTEGER")
            else:
                for col_name, col_type in (
                    ("cluster_id", "BIGINT"),
                    ("farmer_id", "BIGINT"),
                    ("plot_id", "BIGINT"),
                    ("season_name", "TEXT"),
                    ("phone_masked", "TEXT"),
                ):
                    conn.execute(f"ALTER TABLE farmer_records ADD COLUMN IF NOT EXISTS {col_name} {col_type}")
                conn.execute("ALTER TABLE assimilation_events ADD COLUMN IF NOT EXISTS cluster_id BIGINT")

    def _seed_if_empty(self) -> None:
        """Seed initial cluster records only if empty, grounded in regional SHC baselines."""
        with self._connect() as conn:
            count_row = conn.fetchone("SELECT COUNT(*) AS c FROM farmer_records")
            if count_row and int(count_row["c"]) > 0:
                return

            now = _utc_now_iso()
            initial_records = [
                (
                    "Rameshwar Patel",
                    "Saidpur",
                    "Ghazipur",
                    "zone4",
                    "wheat",
                    1.8,
                    68.4,
                    210.0,
                    14.0,
                    165.0,
                    0.42,
                    7.3,
                    0.45,
                    "verified_shc",
                    "ready_to_sell",
                    now,
                ),
                (
                    "Harpreet Singh",
                    "Samrala",
                    "Ludhiana",
                    "zone6",
                    "wheat",
                    3.2,
                    144.0,
                    265.0,
                    22.0,
                    210.0,
                    0.54,
                    7.6,
                    0.72,
                    "verified_shc",
                    "ready_to_sell",
                    now,
                ),
                (
                    "Kailash Verma",
                    "Ashta",
                    "Sehore",
                    "zone8",
                    "gram",
                    2.0,
                    26.0,
                    225.0,
                    16.5,
                    195.0,
                    0.48,
                    7.4,
                    0.58,
                    "ocr_scan",
                    "ready_to_sell",
                    now,
                ),
                (
                    "Savita Deshmukh",
                    "Niphad",
                    "Nashik",
                    "zone9",
                    "maize",
                    1.5,
                    45.0,
                    230.0,
                    18.0,
                    240.0,
                    0.51,
                    7.1,
                    0.62,
                    "verified_shc",
                    "growing",
                    now,
                ),
                (
                    "Basavaraj Gowda",
                    "Maddur",
                    "Mandya",
                    "zone10",
                    "rice",
                    2.4,
                    86.4,
                    195.0,
                    12.5,
                    160.0,
                    0.44,
                    6.4,
                    0.48,
                    "block_baseline",
                    "growing",
                    now,
                ),
                (
                    "Bhaveshbhai Parmar",
                    "Borsad",
                    "Anand",
                    "zone13",
                    "mustard",
                    1.6,
                    25.6,
                    188.0,
                    13.0,
                    175.0,
                    0.39,
                    7.8,
                    0.42,
                    "verified_shc",
                    "dispatched",
                    now,
                ),
            ]
            conn.executemany(
                """
                INSERT INTO farmer_records (
                    farmer_name, village, district, zone, crop, area_ha, expected_quintals,
                    n_kg_ha, p_kg_ha, k_kg_ha, oc_pct, ph, zn_ppm, soil_source, lot_status, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                initial_records,
            )

            ev_row = conn.fetchone("SELECT COUNT(*) AS c FROM assimilation_events")
            events_count = int(ev_row["c"]) if ev_row else 0
            if events_count == 0:
                en_msg, hi_msg = _ACTION_SUMMARY_MAP["heavy_rain"]
                conn.execute(
                    """
                    INSERT INTO assimilation_events (
                        event_type, note, district, crop, action_summary_en, action_summary_hi, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    ("heavy_rain", "IMD warning >25mm in Eastern UP cluster", "Ghazipur", "wheat", en_msg, hi_msg, now),
                )

    def create_record(self, payload: FPOFarmerRecordCreate, modal_price_lookup: dict[CropId, float]) -> FPOFarmerRecord:
        typical_q_ha = TYPICAL_YIELDS.get(payload.crop, 3.0) * 10.0
        exp_q = round(
            payload.expected_quintals if payload.expected_quintals is not None else payload.area_ha * typical_q_ha, 1
        )
        now = _utc_now_iso()
        with self._connect() as conn:
            new_id = conn.insert_returning_id(
                """
                INSERT INTO farmer_records (
                    farmer_name, village, district, zone, crop, area_ha, expected_quintals,
                    n_kg_ha, p_kg_ha, k_kg_ha, oc_pct, ph, zn_ppm, soil_source, lot_status, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.farmer_name.strip(),
                    payload.village.strip(),
                    payload.district.strip(),
                    payload.zone,
                    payload.crop,
                    round(payload.area_ha, 2),
                    exp_q,
                    round(payload.n_kg_ha, 1),
                    round(payload.p_kg_ha, 1),
                    round(payload.k_kg_ha, 1),
                    round(payload.oc_pct, 2),
                    round(payload.ph, 2),
                    round(payload.zn_ppm, 2),
                    payload.soil_source,
                    payload.lot_status,
                    now,
                ),
            )
            row = conn.fetchone("SELECT * FROM farmer_records WHERE id = ?", (new_id,))
        return self._row_to_contract(row, modal_price_lookup)

    def update_record(
        self,
        record_id: int,
        payload: FPOFarmerRecordUpdate,
        modal_price_lookup: dict[CropId, float],
    ) -> FPOFarmerRecord | None:
        with self._connect() as conn:
            existing = conn.fetchone("SELECT * FROM farmer_records WHERE id = ?", (record_id,))
            if existing is None:
                return None

            lot_status: LotStatus = payload.lot_status or existing["lot_status"]
            area_ha = round(payload.area_ha if payload.area_ha is not None else existing["area_ha"], 2)
            expected_q = round(
                payload.expected_quintals if payload.expected_quintals is not None else existing["expected_quintals"], 1
            )
            soil_source = payload.soil_source or existing["soil_source"]
            now = _utc_now_iso()

            conn.execute(
                """
                UPDATE farmer_records
                SET lot_status = ?, area_ha = ?, expected_quintals = ?, soil_source = ?, updated_at = ?
                WHERE id = ?
                """,
                (lot_status, area_ha, expected_q, soil_source, now, record_id),
            )
            row = conn.fetchone("SELECT * FROM farmer_records WHERE id = ?", (record_id,))
        return self._row_to_contract(row, modal_price_lookup)

    def delete_record(self, record_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM farmer_records WHERE id = ?", (record_id,))
            return cur.rowcount > 0

    def list_ledger(
        self,
        modal_price_lookup: dict[CropId, float],
        crop_filter: CropId | None = None,
        status_filter: str | None = None,
        search: str | None = None,
    ) -> FPOLedgerResponse:
        with self._connect() as conn:
            all_rows = conn.fetchall("SELECT * FROM farmer_records ORDER BY id DESC")

        all_contracts = [self._row_to_contract(r, modal_price_lookup) for r in all_rows]
        summary = FPOLedgerSummary(
            total_records=len(all_contracts),
            total_area_ha=round(sum(r.area_ha for r in all_contracts), 2),
            verified_shc_count=sum(1 for r in all_contracts if r.soil_source in ("verified_shc", "ocr_scan")),
            ready_lots_count=sum(1 for r in all_contracts if r.lot_status == "ready_to_sell"),
            ready_quintals=round(sum(r.expected_quintals for r in all_contracts if r.lot_status == "ready_to_sell"), 1),
            total_expected_quintals=round(sum(r.expected_quintals for r in all_contracts), 1),
            estimated_cluster_revenue_inr=round(sum(r.estimated_value_inr for r in all_contracts), 0),
            low_nitrogen_plots=sum(1 for r in all_contracts if r.n_kg_ha < 280.0),
        )

        filtered = all_contracts
        if crop_filter:
            filtered = [r for r in filtered if r.crop == crop_filter]
        if status_filter == "verified_shc":
            filtered = [r for r in filtered if r.soil_source in ("verified_shc", "ocr_scan")]
        elif status_filter == "low_n":
            filtered = [r for r in filtered if r.n_kg_ha < 280.0]
        elif status_filter in ("growing", "ready_to_sell", "dispatched"):
            filtered = [r for r in filtered if r.lot_status == status_filter]
        if search and search.strip():
            q = search.strip().lower()
            filtered = [
                r
                for r in filtered
                if q in r.farmer_name.lower()
                or q in r.district.lower()
                or q in r.village.lower()
                or q in r.crop.lower()
            ]

        return FPOLedgerResponse(summary=summary, records=filtered, synced_at_iso=_utc_now_iso())

    def upsert_mandi_quote(
        self,
        crop: CropId,
        zone: ZoneId,
        market_hub: str,
        min_price: float,
        modal_price: float,
        max_price: float,
        arrivals_tonnes: float | None = None,
    ) -> dict[str, Any]:
        now = _utc_now_iso()
        ordered_min = round(min(min_price, modal_price, max_price), 1)
        ordered_max = round(max(min_price, modal_price, max_price), 1)
        modal_clamped = round(min(max(modal_price, ordered_min), ordered_max), 1)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO mandi_quotes (
                    crop, zone, market_hub, min_price_inr_per_q, modal_price_inr_per_q, max_price_inr_per_q, arrivals_tonnes, recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(crop, zone) DO UPDATE SET
                    market_hub = excluded.market_hub,
                    min_price_inr_per_q = excluded.min_price_inr_per_q,
                    modal_price_inr_per_q = excluded.modal_price_inr_per_q,
                    max_price_inr_per_q = excluded.max_price_inr_per_q,
                    arrivals_tonnes = excluded.arrivals_tonnes,
                    recorded_at = excluded.recorded_at
                """,
                (crop, zone, market_hub.strip(), ordered_min, modal_clamped, ordered_max, arrivals_tonnes, now),
            )
            row = conn.fetchone("SELECT * FROM mandi_quotes WHERE crop = ? AND zone = ?", (crop, zone))
        return dict(row)

    def get_mandi_quotes_for_crop(self, crop: CropId) -> dict[str, dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.fetchall("SELECT * FROM mandi_quotes WHERE crop = ?", (crop,))
        return {r["zone"]: dict(r) for r in rows}

    def get_all_mandi_quotes(self) -> dict[str, dict[str, dict[str, Any]]]:
        """Load all crop/zone spot quotes in a single database round-trip."""
        with self._connect() as conn:
            rows = conn.fetchall("SELECT * FROM mandi_quotes")
        grouped: dict[str, dict[str, dict[str, Any]]] = {}
        for row in rows:
            crop_key = str(row["crop"])
            zone_key = str(row["zone"])
            grouped.setdefault(crop_key, {})[zone_key] = dict(row)
        return grouped

    def add_assimilation_event(self, payload: FPOAssimilationEventCreate) -> FPOAssimilationEvent:
        en_msg, hi_msg = _ACTION_SUMMARY_MAP[payload.event_type]
        now = _utc_now_iso()
        with self._connect() as conn:
            new_id = conn.insert_returning_id(
                """
                INSERT INTO assimilation_events (
                    event_type, note, district, crop, action_summary_en, action_summary_hi, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.event_type,
                    payload.note.strip() or payload.event_type,
                    payload.district.strip() or "Cluster Plot",
                    payload.crop,
                    en_msg,
                    hi_msg,
                    now,
                ),
            )
            row = conn.fetchone("SELECT * FROM assimilation_events WHERE id = ?", (new_id,))
        return FPOAssimilationEvent(**row)

    def list_assimilation_events(self, limit: int = 12) -> list[FPOAssimilationEvent]:
        with self._connect() as conn:
            rows = conn.fetchall("SELECT * FROM assimilation_events ORDER BY id DESC LIMIT ?", (limit,))
        return [FPOAssimilationEvent(**r) for r in rows]

    @staticmethod
    def _row_to_contract(row: dict[str, Any], modal_price_lookup: dict[CropId, float]) -> FPOFarmerRecord:
        crop: CropId = row["crop"]
        live_price = float(modal_price_lookup.get(crop, 2500.0))
        est_value = round(float(row["expected_quintals"]) * live_price, 0)
        return FPOFarmerRecord(
            id=int(row["id"]),
            farmer_name=row["farmer_name"],
            village=row["village"],
            district=row["district"],
            zone=row["zone"],
            crop=crop,
            area_ha=float(row["area_ha"]),
            expected_quintals=float(row["expected_quintals"]),
            n_kg_ha=float(row["n_kg_ha"]),
            p_kg_ha=float(row["p_kg_ha"]),
            k_kg_ha=float(row["k_kg_ha"]),
            oc_pct=float(row["oc_pct"]),
            ph=float(row["ph"]),
            zn_ppm=float(row["zn_ppm"]),
            soil_source=row["soil_source"],
            lot_status=row["lot_status"],
            live_modal_price_inr_per_q=round(live_price, 1),
            estimated_value_inr=est_value,
            updated_at=row["updated_at"],
        )

    # ------------------------------------------------------------------
    # FPO Cluster Pilot & Seasonal Outcome Store Methods
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_cluster(row: dict[str, Any]) -> FPOClusterSummary:
        return FPOClusterSummary(
            id=int(row["id"]),
            cluster_code=row["cluster_code"],
            cluster_name=row["cluster_name"],
            district=row["district"],
            state=row["state"],
            zone=row["zone"],
            season_name=row["season_name"],
            target_cohort_size=int(row["target_cohort_size"]),
            target_changed_decision_pct=float(row["target_changed_decision_pct"]),
            created_at=row["created_at"],
        )

    @staticmethod
    def _row_to_enrollment(row: dict[str, Any], is_new_account: bool = False) -> PilotEnrollmentRecord:
        recall_raw = row.get("dose_recall_accurate")
        return PilotEnrollmentRecord(
            id=int(row["id"]),
            cluster_id=int(row["cluster_id"]),
            farmer_id=int(row["farmer_id"]),
            plot_id=int(row["plot_id"]),
            fpo_record_id=int(row["fpo_record_id"]) if row.get("fpo_record_id") is not None else None,
            research_code=row["research_code"],
            season_name=row["season_name"],
            farmer_name=row["farmer_name"],
            phone_masked=row["phone_masked"],
            village=row["village"],
            district=row["district"],
            zone=row["zone"],
            crop=row["crop"],
            area_ha=float(row["area_ha"]),
            land_strata=row.get("land_strata") or "1_to_2_ha",
            sowing_date=row.get("sowing_date"),
            enrollment_status=row["enrollment_status"],
            dose_recall_accurate=bool(recall_raw) if recall_raw is not None else None,
            dose_recall_notes=row.get("dose_recall_notes") or "",
            is_new_farmer_account=is_new_account,
            enrolled_at=row["enrolled_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_bag_ledger(row: dict[str, Any]) -> FertilizerBagLedgerRecord:
        return FertilizerBagLedgerRecord(
            id=int(row["id"]),
            enrollment_id=int(row["enrollment_id"]),
            cluster_id=int(row["cluster_id"]),
            area_ha=float(row["area_ha"]),
            baseline_source=row.get("baseline_source") or "habit",
            habitual_dap_bags=float(row["habitual_dap_bags"]),
            habitual_urea_bags=float(row["habitual_urea_bags"]),
            habitual_mop_bags=float(row["habitual_mop_bags"]),
            recommended_dap_bags=float(row["recommended_dap_bags"]),
            recommended_urea_bags=float(row["recommended_urea_bags"]),
            recommended_mop_bags=float(row["recommended_mop_bags"]),
            actual_dap_bags=float(row["actual_dap_bags"]),
            actual_urea_bags=float(row["actual_urea_bags"]),
            actual_mop_bags=float(row["actual_mop_bags"]),
            dap_bags_saved=float(row["dap_bags_saved"]),
            urea_bags_saved=float(row["urea_bags_saved"]),
            mop_bags_saved=float(row["mop_bags_saved"]),
            total_bags_saved=float(row["total_bags_saved"]),
            total_inr_saved=float(row["total_inr_saved"]),
            recommendation_source=row["recommendation_source"],
            notes=row.get("notes") or "",
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_outcome(row: dict[str, Any]) -> SeasonOutcomeRecord:
        tags_raw = row.get("decision_tags_json") or "[]"
        try:
            tags = json.loads(tags_raw)
        except Exception:
            tags = []
        return SeasonOutcomeRecord(
            id=int(row["id"]),
            enrollment_id=int(row["enrollment_id"]),
            cluster_id=int(row["cluster_id"]),
            crop=row["crop"],
            area_ha=float(row["area_ha"]),
            actual_yield_q=float(row["actual_yield_q"]),
            actual_yield_t_ha=float(row["actual_yield_t_ha"]),
            sale_channel=row["sale_channel"],
            sale_price_inr_per_q=float(row["sale_price_inr_per_q"]),
            gross_revenue_inr=float(row["gross_revenue_inr"]),
            actual_input_cost_inr=float(row["actual_input_cost_inr"]),
            pkvy_subsidy_inr=float(row["pkvy_subsidy_inr"]),
            net_profit_inr=float(row["net_profit_inr"]),
            baseline_profit_inr=float(row["baseline_profit_inr"]),
            roi_pct=float(row["roi_pct"]),
            net_roi_delta_inr=float(row["net_roi_delta_inr"]),
            changed_input_decision=bool(int(row["changed_input_decision"])),
            decision_tags=tags,
            harvest_date=row["harvest_date"],
            updated_at=row["updated_at"],
        )

    def create_cluster(
        self,
        req: FPOClusterCreateRequest,
        created_by_farmer_id: int,
        coordinator_name: str,
        phone_masked: str,
    ) -> FPOClusterSummary:
        now = _utc_now_iso()
        with self._connect() as conn:
            existing = conn.fetchone("SELECT id FROM fpo_clusters WHERE cluster_code = ?", (req.cluster_code.strip(),))
            if existing is not None:
                raise ValueError(f"Cluster code '{req.cluster_code}' already exists.")
            cluster_id = conn.insert_returning_id(
                """
                INSERT INTO fpo_clusters (
                    cluster_code, cluster_name, district, state, zone,
                    target_cohort_size, target_changed_decision_pct, season_name,
                    created_by_farmer_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    req.cluster_code.strip(),
                    req.cluster_name.strip(),
                    req.district.strip(),
                    req.state.strip(),
                    req.zone,
                    int(req.target_cohort_size),
                    float(req.target_changed_decision_pct),
                    req.season_name,
                    created_by_farmer_id,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO fpo_cluster_coordinators (
                    cluster_id, farmer_id, coordinator_name, phone_masked, status, assigned_at
                ) VALUES (?, ?, ?, ?, 'active', ?)
                """,
                (cluster_id, created_by_farmer_id, coordinator_name.strip(), phone_masked, now),
            )
            row = conn.fetchone("SELECT * FROM fpo_clusters WHERE id = ?", (cluster_id,))
        return self._row_to_cluster(row)

    def assign_coordinator(self, cluster_id: int, farmer_id: int, coordinator_name: str, phone_masked: str) -> None:
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO fpo_cluster_coordinators (
                    cluster_id, farmer_id, coordinator_name, phone_masked, status, assigned_at
                ) VALUES (?, ?, ?, ?, 'active', ?)
                ON CONFLICT(cluster_id, farmer_id) DO UPDATE SET
                    coordinator_name = excluded.coordinator_name,
                    status = 'active'
                """,
                (cluster_id, farmer_id, coordinator_name.strip(), phone_masked, now),
            )

    def is_cluster_coordinator(self, cluster_id: int, farmer_id: int) -> bool:
        with self._connect() as conn:
            row = conn.fetchone(
                "SELECT id FROM fpo_cluster_coordinators WHERE cluster_id = ? AND farmer_id = ? AND status = 'active'",
                (cluster_id, farmer_id),
            )
            return row is not None

    def get_cluster(self, cluster_id: int) -> FPOClusterSummary | None:
        with self._connect() as conn:
            row = conn.fetchone("SELECT * FROM fpo_clusters WHERE id = ?", (cluster_id,))
        return self._row_to_cluster(row) if row else None

    def list_clusters_for_user(self, farmer_id: int, is_admin: bool = False) -> list[FPOClusterSummary]:
        with self._connect() as conn:
            if is_admin:
                rows = conn.fetchall("SELECT * FROM fpo_clusters ORDER BY id DESC")
            else:
                rows = conn.fetchall(
                    """
                    SELECT c.* FROM fpo_clusters c
                    INNER JOIN fpo_cluster_coordinators cc ON cc.cluster_id = c.id
                    WHERE cc.farmer_id = ? AND cc.status = 'active'
                    ORDER BY c.id DESC
                    """,
                    (farmer_id,),
                )
        return [self._row_to_cluster(r) for r in rows]

    def create_linked_farmer_record(
        self,
        *,
        cluster_id: int,
        farmer_id: int,
        plot_id: int,
        farmer_name: str,
        phone_masked: str,
        village: str,
        district: str,
        zone: ZoneId,
        crop: CropId,
        area_ha: float,
        season_name: str,
        soil_vals: dict[str, float],
        soil_source: str,
    ) -> int:
        typical_q_ha = TYPICAL_YIELDS.get(crop, 3.0) * 10.0
        exp_q = round(area_ha * typical_q_ha, 1)
        now = _utc_now_iso()
        with self._connect() as conn:
            return conn.insert_returning_id(
                """
                INSERT INTO farmer_records (
                    farmer_name, village, district, zone, crop, area_ha, expected_quintals,
                    n_kg_ha, p_kg_ha, k_kg_ha, oc_pct, ph, zn_ppm, soil_source, lot_status,
                    cluster_id, farmer_id, plot_id, season_name, phone_masked, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'growing', ?, ?, ?, ?, ?, ?)
                """,
                (
                    farmer_name.strip(),
                    village.strip(),
                    district.strip(),
                    zone,
                    crop,
                    round(area_ha, 2),
                    exp_q,
                    round(soil_vals["n"], 1),
                    round(soil_vals["p"], 1),
                    round(soil_vals["k"], 1),
                    round(soil_vals["oc"], 2),
                    round(soil_vals["ph"], 2),
                    round(soil_vals["zn"], 2),
                    soil_source,
                    cluster_id,
                    farmer_id,
                    plot_id,
                    season_name,
                    phone_masked,
                    now,
                ),
            )

    def create_pilot_enrollment(
        self,
        *,
        cluster_id: int,
        farmer_id: int,
        plot_id: int,
        fpo_record_id: int | None,
        season_name: str,
        farmer_name: str,
        phone_masked: str,
        village: str,
        district: str,
        zone: ZoneId,
        crop: CropId,
        area_ha: float,
        land_strata: str,
        sowing_date: str | None,
        onboarded_by_farmer_id: int,
        is_new_account: bool,
    ) -> PilotEnrollmentRecord:
        now = _utc_now_iso()
        with self._connect() as conn:
            existing = conn.fetchone(
                "SELECT * FROM pilot_enrollments WHERE cluster_id = ? AND plot_id = ? AND season_name = ?",
                (cluster_id, plot_id, season_name),
            )
            if existing is not None:
                return self._row_to_enrollment(existing, is_new_account=False)

            cnt_row = conn.fetchone(
                "SELECT COUNT(*) AS c FROM pilot_enrollments WHERE cluster_id = ?",
                (cluster_id,),
            )
            seq_num = (int(cnt_row["c"]) if cnt_row else 0) + 1
            research_code = f"F{seq_num:02d}"

            enr_id = conn.insert_returning_id(
                """
                INSERT INTO pilot_enrollments (
                    cluster_id, farmer_id, plot_id, fpo_record_id, research_code, season_name,
                    farmer_name, phone_masked, village, district, zone, crop, area_ha,
                    land_strata, sowing_date, enrollment_status, onboarded_by_farmer_id,
                    enrolled_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)
                """,
                (
                    cluster_id,
                    farmer_id,
                    plot_id,
                    fpo_record_id,
                    research_code,
                    season_name,
                    farmer_name.strip(),
                    phone_masked,
                    village.strip(),
                    district.strip(),
                    zone,
                    crop,
                    round(area_ha, 2),
                    land_strata,
                    sowing_date,
                    onboarded_by_farmer_id,
                    now,
                    now,
                ),
            )
            row = conn.fetchone("SELECT * FROM pilot_enrollments WHERE id = ?", (enr_id,))
        return self._row_to_enrollment(row, is_new_account=is_new_account)

    def get_enrollment(self, enrollment_id: int) -> PilotEnrollmentRecord | None:
        with self._connect() as conn:
            row = conn.fetchone("SELECT * FROM pilot_enrollments WHERE id = ?", (enrollment_id,))
        return self._row_to_enrollment(row) if row else None

    def get_active_enrollment_for_plot(self, farmer_id: int, plot_id: int) -> PilotEnrollmentRecord | None:
        with self._connect() as conn:
            row = conn.fetchone(
                """
                SELECT * FROM pilot_enrollments
                WHERE farmer_id = ? AND plot_id = ?
                ORDER BY id DESC LIMIT 1
                """,
                (farmer_id, plot_id),
            )
        return self._row_to_enrollment(row) if row else None

    def list_enrollments(
        self,
        cluster_id: int,
        season: str | None = None,
        crop: str | None = None,
        status: str | None = None,
    ) -> list[PilotEnrollmentRecord]:
        sql = "SELECT * FROM pilot_enrollments WHERE cluster_id = ?"
        params: list[Any] = [cluster_id]
        if season:
            sql += " AND season_name = ?"
            params.append(season)
        if crop:
            sql += " AND crop = ?"
            params.append(crop)
        if status:
            sql += " AND enrollment_status = ?"
            params.append(status)
        sql += " ORDER BY id ASC"
        with self._connect() as conn:
            rows = conn.fetchall(sql, params)
        return [self._row_to_enrollment(r) for r in rows]

    def update_dose_recall(self, enrollment_id: int, accurate: bool, notes: str = "") -> PilotEnrollmentRecord | None:
        now = _utc_now_iso()
        with self._connect() as conn:
            existing = conn.fetchone("SELECT * FROM pilot_enrollments WHERE id = ?", (enrollment_id,))
            if existing is None:
                return None
            conn.execute(
                """
                UPDATE pilot_enrollments
                SET dose_recall_accurate = ?, dose_recall_notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (1 if accurate else 0, notes.strip(), now, enrollment_id),
            )
            row = conn.fetchone("SELECT * FROM pilot_enrollments WHERE id = ?", (enrollment_id,))
        return self._row_to_enrollment(row)

    def upsert_bag_ledger(
        self,
        *,
        enrollment_id: int,
        cluster_id: int,
        area_ha: float,
        baseline_source: str,
        habitual_dap_bags: float,
        habitual_urea_bags: float,
        habitual_mop_bags: float,
        recommended_dap_bags: float,
        recommended_urea_bags: float,
        recommended_mop_bags: float,
        actual_dap_bags: float,
        actual_urea_bags: float,
        actual_mop_bags: float,
        dap_bags_saved: float,
        urea_bags_saved: float,
        mop_bags_saved: float,
        total_bags_saved: float,
        total_inr_saved: float,
        recommendation_source: str,
        notes: str,
        recorded_by_farmer_id: int,
    ) -> FertilizerBagLedgerRecord:
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO fertilizer_bag_ledgers (
                    enrollment_id, cluster_id, area_ha, baseline_source,
                    habitual_dap_bags, habitual_urea_bags, habitual_mop_bags,
                    recommended_dap_bags, recommended_urea_bags, recommended_mop_bags,
                    actual_dap_bags, actual_urea_bags, actual_mop_bags,
                    dap_bags_saved, urea_bags_saved, mop_bags_saved,
                    total_bags_saved, total_inr_saved, recommendation_source,
                    notes, recorded_by_farmer_id, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(enrollment_id) DO UPDATE SET
                    baseline_source = excluded.baseline_source,
                    habitual_dap_bags = excluded.habitual_dap_bags,
                    habitual_urea_bags = excluded.habitual_urea_bags,
                    habitual_mop_bags = excluded.habitual_mop_bags,
                    recommended_dap_bags = excluded.recommended_dap_bags,
                    recommended_urea_bags = excluded.recommended_urea_bags,
                    recommended_mop_bags = excluded.recommended_mop_bags,
                    actual_dap_bags = excluded.actual_dap_bags,
                    actual_urea_bags = excluded.actual_urea_bags,
                    actual_mop_bags = excluded.actual_mop_bags,
                    dap_bags_saved = excluded.dap_bags_saved,
                    urea_bags_saved = excluded.urea_bags_saved,
                    mop_bags_saved = excluded.mop_bags_saved,
                    total_bags_saved = excluded.total_bags_saved,
                    total_inr_saved = excluded.total_inr_saved,
                    recommendation_source = excluded.recommendation_source,
                    notes = excluded.notes,
                    recorded_by_farmer_id = excluded.recorded_by_farmer_id,
                    updated_at = excluded.updated_at
                """,
                (
                    enrollment_id,
                    cluster_id,
                    area_ha,
                    baseline_source,
                    habitual_dap_bags,
                    habitual_urea_bags,
                    habitual_mop_bags,
                    recommended_dap_bags,
                    recommended_urea_bags,
                    recommended_mop_bags,
                    actual_dap_bags,
                    actual_urea_bags,
                    actual_mop_bags,
                    dap_bags_saved,
                    urea_bags_saved,
                    mop_bags_saved,
                    total_bags_saved,
                    total_inr_saved,
                    recommendation_source,
                    notes.strip(),
                    recorded_by_farmer_id,
                    now,
                ),
            )
            row = conn.fetchone("SELECT * FROM fertilizer_bag_ledgers WHERE enrollment_id = ?", (enrollment_id,))
        return self._row_to_bag_ledger(row)

    def get_bag_ledger(self, enrollment_id: int) -> FertilizerBagLedgerRecord | None:
        with self._connect() as conn:
            row = conn.fetchone("SELECT * FROM fertilizer_bag_ledgers WHERE enrollment_id = ?", (enrollment_id,))
        return self._row_to_bag_ledger(row) if row else None

    def upsert_alert_compliance(
        self,
        *,
        enrollment_id: int,
        cluster_id: int,
        plot_id: int,
        alert_code: str,
        alert_date: str,
        trigger_source: str,
        compliance_status: str,
        farmer_action_note: str,
        logged_by_farmer_id: int,
    ) -> WeatherAlertComplianceRecord:
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO weather_alert_compliance (
                    enrollment_id, cluster_id, plot_id, alert_code, alert_date,
                    trigger_source, compliance_status, farmer_action_note, logged_by_farmer_id, logged_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(enrollment_id, alert_code, alert_date) DO UPDATE SET
                    trigger_source = excluded.trigger_source,
                    compliance_status = excluded.compliance_status,
                    farmer_action_note = excluded.farmer_action_note,
                    logged_by_farmer_id = excluded.logged_by_farmer_id,
                    logged_at = excluded.logged_at
                """,
                (
                    enrollment_id,
                    cluster_id,
                    plot_id,
                    alert_code,
                    alert_date,
                    trigger_source,
                    compliance_status,
                    farmer_action_note.strip(),
                    logged_by_farmer_id,
                    now,
                ),
            )
            row = conn.fetchone(
                """
                SELECT * FROM weather_alert_compliance
                WHERE enrollment_id = ? AND alert_code = ? AND alert_date = ?
                """,
                (enrollment_id, alert_code, alert_date),
            )
        return WeatherAlertComplianceRecord(
            id=int(row["id"]),
            enrollment_id=int(row["enrollment_id"]),
            cluster_id=int(row["cluster_id"]),
            plot_id=int(row["plot_id"]),
            alert_code=row["alert_code"],
            alert_date=row["alert_date"],
            trigger_source=row["trigger_source"],
            compliance_status=row["compliance_status"],
            farmer_action_note=row.get("farmer_action_note") or "",
            logged_by_farmer_id=int(row["logged_by_farmer_id"]),
            logged_at=row["logged_at"],
        )

    def list_alert_compliance(self, enrollment_id: int) -> list[WeatherAlertComplianceRecord]:
        with self._connect() as conn:
            rows = conn.fetchall(
                "SELECT * FROM weather_alert_compliance WHERE enrollment_id = ? ORDER BY alert_date DESC, id DESC",
                (enrollment_id,),
            )
        return [
            WeatherAlertComplianceRecord(
                id=int(r["id"]),
                enrollment_id=int(r["enrollment_id"]),
                cluster_id=int(r["cluster_id"]),
                plot_id=int(r["plot_id"]),
                alert_code=r["alert_code"],
                alert_date=r["alert_date"],
                trigger_source=r["trigger_source"],
                compliance_status=r["compliance_status"],
                farmer_action_note=r.get("farmer_action_note") or "",
                logged_by_farmer_id=int(r["logged_by_farmer_id"]),
                logged_at=r["logged_at"],
            )
            for r in rows
        ]

    def upsert_season_outcome(
        self,
        *,
        enrollment_id: int,
        cluster_id: int,
        crop: CropId,
        area_ha: float,
        actual_yield_q: float,
        actual_yield_t_ha: float,
        sale_channel: str,
        sale_price_inr_per_q: float,
        gross_revenue_inr: float,
        actual_input_cost_inr: float,
        pkvy_subsidy_inr: float,
        net_profit_inr: float,
        baseline_profit_inr: float,
        roi_pct: float,
        net_roi_delta_inr: float,
        changed_input_decision: bool,
        decision_tags: list[str],
        harvest_date: str,
        recorded_by_farmer_id: int,
        fpo_record_id: int | None = None,
    ) -> SeasonOutcomeRecord:
        now = _utc_now_iso()
        tags_json = json.dumps(decision_tags)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO season_outcomes (
                    enrollment_id, cluster_id, crop, area_ha, actual_yield_q, actual_yield_t_ha,
                    sale_channel, sale_price_inr_per_q, gross_revenue_inr, actual_input_cost_inr,
                    pkvy_subsidy_inr, net_profit_inr, baseline_profit_inr, roi_pct, net_roi_delta_inr,
                    changed_input_decision, decision_tags_json, harvest_date, recorded_by_farmer_id, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(enrollment_id) DO UPDATE SET
                    actual_yield_q = excluded.actual_yield_q,
                    actual_yield_t_ha = excluded.actual_yield_t_ha,
                    sale_channel = excluded.sale_channel,
                    sale_price_inr_per_q = excluded.sale_price_inr_per_q,
                    gross_revenue_inr = excluded.gross_revenue_inr,
                    actual_input_cost_inr = excluded.actual_input_cost_inr,
                    pkvy_subsidy_inr = excluded.pkvy_subsidy_inr,
                    net_profit_inr = excluded.net_profit_inr,
                    baseline_profit_inr = excluded.baseline_profit_inr,
                    roi_pct = excluded.roi_pct,
                    net_roi_delta_inr = excluded.net_roi_delta_inr,
                    changed_input_decision = excluded.changed_input_decision,
                    decision_tags_json = excluded.decision_tags_json,
                    harvest_date = excluded.harvest_date,
                    recorded_by_farmer_id = excluded.recorded_by_farmer_id,
                    updated_at = excluded.updated_at
                """,
                (
                    enrollment_id,
                    cluster_id,
                    crop,
                    area_ha,
                    actual_yield_q,
                    actual_yield_t_ha,
                    sale_channel,
                    sale_price_inr_per_q,
                    gross_revenue_inr,
                    actual_input_cost_inr,
                    pkvy_subsidy_inr,
                    net_profit_inr,
                    baseline_profit_inr,
                    roi_pct,
                    net_roi_delta_inr,
                    1 if changed_input_decision else 0,
                    tags_json,
                    harvest_date,
                    recorded_by_farmer_id,
                    now,
                ),
            )
            conn.execute(
                "UPDATE pilot_enrollments SET enrollment_status = 'harvested', updated_at = ? WHERE id = ?",
                (now, enrollment_id),
            )
            if fpo_record_id is not None:
                conn.execute(
                    "UPDATE farmer_records SET lot_status = 'dispatched', expected_quintals = ?, updated_at = ? WHERE id = ?",
                    (round(actual_yield_q, 1), now, fpo_record_id),
                )
            row = conn.fetchone("SELECT * FROM season_outcomes WHERE enrollment_id = ?", (enrollment_id,))
        return self._row_to_outcome(row)

    def get_season_outcome(self, enrollment_id: int) -> SeasonOutcomeRecord | None:
        with self._connect() as conn:
            row = conn.fetchone("SELECT * FROM season_outcomes WHERE enrollment_id = ?", (enrollment_id,))
        return self._row_to_outcome(row) if row else None

    def clean_up_deleted_plot(self, farmer_id: int, plot_id: int) -> None:
        """Remove linked pilot enrollments and unlink FPO procurement records when a farmer deletes a plot."""
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM pilot_enrollments WHERE farmer_id = ? AND plot_id = ?",
                (farmer_id, plot_id),
            )
            conn.execute(
                "UPDATE farmer_records SET plot_id = NULL WHERE farmer_id = ? AND plot_id = ?",
                (farmer_id, plot_id),
            )

    def load_cluster_pilot_bundle(self, cluster_id: int, season: str | None = None) -> dict[str, Any]:
        """Load cluster enrollments, bag ledgers, alert compliance, and outcomes in minimal queries."""
        enrollments = self.list_enrollments(cluster_id, season=season)
        if not enrollments:
            return {"enrollments": [], "ledgers": [], "compliance": [], "outcomes": []}
        enr_id_list = [e.id for e in enrollments]
        ph = ",".join("?" for _ in enr_id_list)
        params = [cluster_id, *enr_id_list]
        with self._connect() as conn:
            led_rows = conn.fetchall(
                f"SELECT * FROM fertilizer_bag_ledgers WHERE cluster_id = ? AND enrollment_id IN ({ph})",
                params,
            )
            comp_rows = conn.fetchall(
                f"SELECT * FROM weather_alert_compliance WHERE cluster_id = ? AND enrollment_id IN ({ph})",
                params,
            )
            out_rows = conn.fetchall(
                f"SELECT * FROM season_outcomes WHERE cluster_id = ? AND enrollment_id IN ({ph})",
                params,
            )

        return {
            "enrollments": enrollments,
            "ledgers": [self._row_to_bag_ledger(r) for r in led_rows],
            "compliance": comp_rows,
            "outcomes": [self._row_to_outcome(r) for r in out_rows],
        }
