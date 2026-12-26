"""
app/farmer_auth_service.py — Login-First Farmer Personalization, Plot Profiles,
Saved Advisories & Ecosystem Role Classification Directory.

Uses Python stdlib sqlite3, salted PBKDF2-HMAC-SHA256 PIN hashing, and opaque
SHA-256-indexed bearer session tokens so every farmer gets isolated, personalized
plots, soil records, and advisory history with zero external auth dependencies.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import date, datetime, timedelta, timezone
from itertools import pairwise
from pathlib import Path
from typing import Any

from app.contracts import (
    DailyWeatherRecord,
    EcosystemDirectoryResponse,
    EcosystemPersona,
    EcosystemToolItem,
    FarmerAuthResponse,
    FarmerFeedbackCreate,
    FarmerFeedbackRecord,
    FarmerLoginRequest,
    FarmerPlot,
    FarmerPlotCreate,
    FarmerProfile,
    FarmerProfileUpdate,
    FPOCoordinatorRegisterRequest,
    PlotActionLogCreate,
    PlotActionLogRecord,
    PlotSeasonStartRequest,
    SavedAdvisoryCreate,
    SavedAdvisoryRecord,
    SoilTestInput,
)
from app.db import DatabaseManager, DbConnection, resolve_db_target
from app.deployment_mode import (
    configured_demo_seed_accounts,
    demo_login_allowed,
    email_feature_requested,
    is_reserved_demo_phone,
    local_demo_mode,
    sample_demo_enabled,
)

DEFAULT_FARMER_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "farmer_profiles.db"
PIN_HASH_ITERATIONS = 120_000
SESSION_TTL_DAYS = 30


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _ist_today() -> date:
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()


def _utc_now_iso() -> str:
    return _utc_now().isoformat()


class EmailVerificationRequired(ValueError):
    """New production accounts require mailbox ownership proof when configured."""


class NewPinPolicyError(ValueError):
    """A new account must choose a less guessable PIN."""


def suitable_new_pin(pin: str) -> bool:
    if len(pin) != 6 or not pin.isascii() or not pin.isdigit():
        return False
    if any(pin == pin[:size] * (len(pin) // size) for size in (1, 2, 3)):
        return False
    differences = {int(b) - int(a) for a, b in pairwise(pin)}
    return differences not in ({1}, {-1})


def _hash_pin(pin: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, PIN_HASH_ITERATIONS)
    return salt.hex(), digest.hex()


def _verify_pin(pin: str, salt_hex: str, expected_hash_hex: str) -> bool:
    _, candidate = _hash_pin(pin, salt_hex)
    return hmac.compare_digest(candidate, expected_hash_hex)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _mask_phone(phone: str) -> str:
    return f"******{phone[-4:]}" if len(phone) >= 4 else "******"


def get_ecosystem_directory() -> EcosystemDirectoryResponse:
    """Returns the canonical Persona -> Function routing map for the KhetSathi 360 ecosystem."""
    personas = [
        EcosystemPersona(
            id="farmer",
            title_hi="किसान मित्र (मेरा खेत)",
            title_en="Farmer Home",
            subtitle_hi="30 सेकंड में खाद, बीज, सिंचाई और मौसम की सटीक सलाह",
            subtitle_en="30-second crop, fertilizer, seed, irrigation & weather plan",
            icon="🌾",
            default_view="farmer-home",
        ),
        EcosystemPersona(
            id="fpo",
            title_hi="FPO / कृषि सखी केंद्र",
            title_en="FPO & Krishi Sakhi",
            subtitle_hi="क्लस्टर किसानों का रिकॉर्ड, मंडी भाव और फसल लॉट प्रबंधन",
            subtitle_en="Cluster farmer ledger, live APMC mandi prices & field events",
            icon="🏢",
            default_view="fpo-hub",
        ),
        EcosystemPersona(
            id="agronomist",
            title_hi="वैज्ञानिक व कृषि अधिकारी",
            title_en="Agronomist Lab",
            subtitle_hi="ICAR समीकरण, ML विश्लेषण और 12-पैरामीटर मिट्टी ऑडिट",
            subtitle_en="ICAR STCR formulas, ±15% ML residual sliders & audit trail",
            icon="🔬",
            default_view="agronomist-lab",
        ),
    ]

    tools = [
        EcosystemToolItem(
            id="quick-advisory",
            role="farmer",
            title_hi="तुरंत खेत सलाह (खाद व सिंचाई)",
            title_en="Quick Field Advisory",
            desc_hi="डीएपी, यूरिया, पोटाश बोरियां और सिंचाई समय",
            desc_en="DAP/Urea/MOP bags, rain hold guardrail & irrigation plan",
            icon="🌾",
            endpoint="/api/v1/advisory",
            target_view="farmer-home",
        ),
        EcosystemToolItem(
            id="soil-lab",
            role="farmer",
            title_hi="मृदा कार्ड स्कैन व मिट्टी जांच",
            title_en="Soil Health Card Lab",
            desc_hi="फोटो अपलोड से OCR जांच या 695-जिला अनुमान",
            desc_en="Gemini Vision SHC scan or 695-district IDW baseline",
            icon="🧪",
            endpoint="/api/v1/shc/ocr-upload",
            target_view="soil-lab",
        ),
        EcosystemToolItem(
            id="seeds-stores",
            role="farmer",
            title_hi="प्रमाणित बीज व सरकारी केंद्र",
            title_en="Certified Seeds & Stores",
            desc_hi="ICAR किस्में, सरकारी सब्सिडी बचत व नजदीकी बीज भंडार",
            desc_en="ICAR varieties, subsidy savings & nearby Beej Bhandar / KVK",
            icon="🌱",
            endpoint="/api/v1/seed/certified-and-stores",
            target_view="seeds-stores",
        ),
        EcosystemToolItem(
            id="machinery-plan",
            role="farmer",
            title_hi="बुवाई से कटाई व कृषि यंत्र",
            title_en="Crop Calendar & Machinery",
            desc_hi="खेत के आकार के अनुसार यंत्र और 5-चरणीय खेती योजना",
            desc_en="Plot-scaled farm implements, alt-crop tips & 5-stage guide",
            icon="🚜",
            endpoint="/api/v1/crop/alternative-and-machinery",
            target_view="machinery-plan",
        ),
        EcosystemToolItem(
            id="organic-hub",
            role="farmer",
            title_hi="अमृत माटी (जैविक खेती व लाभ)",
            title_en="Amrit Maati Organic Mode",
            desc_hi="जीवामृत-केंचुआ खाद, PKVY ₹50,000/हे. व सीधे खरीदार",
            desc_en="Bio-input recipes, PKVY subsidy economics & direct buyers",
            icon="🌿",
            endpoint="/api/v1/organic/advisory",
            target_view="organic-hub",
        ),
        EcosystemToolItem(
            id="satellite-radar",
            role="farmer",
            title_hi="फसल विकास का अनुमान व मौसम सुरक्षा",
            title_en="Crop Vigor Estimate & Weather",
            desc_hi="अनुमानित हरियाली व मिट्टी, और 48 घंटे की बारिश चेतावनी",
            desc_en="Modeled crop vigor and soil texture, plus weather alerts",
            icon="🛰️",
            endpoint="/api/v1/satellite/vegetation",
            target_view="satellite-radar",
        ),
        EcosystemToolItem(
            id="fpo-mandi",
            role="fpo",
            title_hi="लाइव मंडी भाव व स्पॉट रेट",
            title_en="Live APMC Mandi Prices",
            desc_hi="Agmarknet और स्थानीय FPO स्पॉट रेट तुलना",
            desc_en="Agmarknet feeds, FPO spot quote updates & MSP spread",
            icon="📈",
            endpoint="/api/v1/fpo/mandi-prices",
            target_view="fpo-hub",
        ),
        EcosystemToolItem(
            id="fpo-ledger",
            role="fpo",
            title_hi="FPO किसान रजिस्टर व इवेंट लॉग",
            title_en="FPO Ledger & Field Events",
            desc_hi="सदस्य किसानों के लॉट, सत्यापित SHC और फील्ड अलर्ट",
            desc_en="Member plot procurement ledger & mid-season assimilation",
            icon="📋",
            endpoint="/api/v1/fpo/records",
            target_view="fpo-hub",
        ),
        EcosystemToolItem(
            id="sci-console",
            role="agronomist",
            title_hi="वैज्ञानिक व ML ऑडिट कंसोल",
            title_en="Scientific & ML Console",
            desc_hi="NPK स्लाइडर, ±15% Ridge ML और उपज-प्रतिक्रिया चार्ट",
            desc_en="Interactive nutrient tuning, Ridge ML bounds & audit trail",
            icon="🔬",
            endpoint="/api/v1/advisory",
            target_view="agronomist-lab",
        ),
    ]
    return EcosystemDirectoryResponse(personas=personas, tools=tools)


class FarmerAuthStore:
    """Dual-engine (PostgreSQL/SQLite) store for farmer accounts, plots, season weather logs & feedback."""

    def __init__(self, db_path: Path | str | None = None):
        target = resolve_db_target(db_path, "KHETSATHI_FARMER_DB", DEFAULT_FARMER_DB_PATH)
        self.db_path = target.sqlite_path
        self.db = DatabaseManager(target)
        self._init_schema()
        if sample_demo_enabled():
            self._seed_demo_farmers()

    def _connect(self):
        return self.db.connect()

    def _init_schema(self) -> None:
        self.db.ensure_sqlite_wal()
        sqlite_ddl = """
            CREATE TABLE IF NOT EXISTS farmer_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone TEXT NOT NULL UNIQUE,
                pin_salt TEXT NOT NULL,
                pin_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                village TEXT NOT NULL,
                district TEXT NOT NULL,
                zone TEXT NOT NULL,
                preferred_language TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'farmer',
                demo_account INTEGER NOT NULL DEFAULT 0,
                primary_cluster_id INTEGER,
                active_plot_id INTEGER,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS farmer_plots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                farmer_id INTEGER NOT NULL,
                plot_name TEXT NOT NULL,
                crop TEXT NOT NULL,
                area_ha REAL NOT NULL,
                irrigation TEXT NOT NULL,
                zone TEXT NOT NULL,
                district TEXT NOT NULL,
                village TEXT NOT NULL,
                lat REAL NOT NULL,
                lon REAL NOT NULL,
                soil_json TEXT,
                sowing_date TEXT,
                season_name TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (farmer_id) REFERENCES farmer_profiles(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS farmer_sessions (
                token_hash TEXT PRIMARY KEY,
                farmer_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                FOREIGN KEY (farmer_id) REFERENCES farmer_profiles(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS saved_advisories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                farmer_id INTEGER NOT NULL,
                plot_id INTEGER,
                crop TEXT NOT NULL,
                area_ha REAL NOT NULL,
                mode TEXT NOT NULL,
                summary TEXT NOT NULL,
                dap_bags REAL NOT NULL,
                urea_bags REAL NOT NULL,
                mop_bags REAL NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (farmer_id) REFERENCES farmer_profiles(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS plot_weather_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plot_id INTEGER NOT NULL,
                log_date TEXT NOT NULL,
                temp_min_c REAL NOT NULL,
                temp_max_c REAL NOT NULL,
                temp_mean_c REAL NOT NULL,
                humidity_pct REAL NOT NULL,
                rain_mm REAL NOT NULL,
                et0_mm REAL NOT NULL,
                source TEXT NOT NULL,
                fetched_at TEXT NOT NULL,
                UNIQUE(plot_id, log_date),
                FOREIGN KEY (plot_id) REFERENCES farmer_plots(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS plot_action_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                farmer_id INTEGER NOT NULL,
                plot_id INTEGER NOT NULL,
                action_date TEXT NOT NULL,
                action_code TEXT NOT NULL,
                action_title TEXT NOT NULL,
                quantity_text TEXT NOT NULL,
                notes TEXT NOT NULL,
                completed_at TEXT NOT NULL,
                FOREIGN KEY (farmer_id) REFERENCES farmer_profiles(id) ON DELETE CASCADE,
                FOREIGN KEY (plot_id) REFERENCES farmer_plots(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS farmer_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                farmer_id INTEGER,
                name TEXT NOT NULL,
                contact TEXT NOT NULL,
                category TEXT NOT NULL,
                message TEXT NOT NULL,
                lang TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS farmer_verified_emails (
                farmer_id INTEGER PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                verified_at BIGINT NOT NULL,
                FOREIGN KEY (farmer_id) REFERENCES farmer_profiles(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS farmer_email_challenges (
                id TEXT PRIMARY KEY,
                purpose TEXT NOT NULL,
                phone_key TEXT NOT NULL,
                email_key TEXT NOT NULL,
                farmer_id INTEGER,
                code_hash TEXT NOT NULL,
                created_at BIGINT NOT NULL,
                expires_at BIGINT NOT NULL,
                attempts INTEGER NOT NULL,
                consumed INTEGER NOT NULL,
                sent INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS farmer_email_budget_lock (
                id INTEGER PRIMARY KEY CHECK(id=1),
                marker INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS farmer_email_reauth_attempts (
                farmer_id INTEGER PRIMARY KEY,
                window_start BIGINT NOT NULL,
                attempts INTEGER NOT NULL,
                FOREIGN KEY (farmer_id) REFERENCES farmer_profiles(id) ON DELETE CASCADE
            );
            INSERT INTO farmer_email_budget_lock(id,marker) VALUES (1,0) ON CONFLICT(id) DO NOTHING;
            CREATE INDEX IF NOT EXISTS idx_email_challenge_created ON farmer_email_challenges(created_at);
            CREATE INDEX IF NOT EXISTS idx_email_challenge_phone ON farmer_email_challenges(phone_key,created_at);
            CREATE INDEX IF NOT EXISTS idx_email_challenge_email ON farmer_email_challenges(email_key,created_at);

            CREATE INDEX IF NOT EXISTS idx_farmer_plots_farmer ON farmer_plots(farmer_id);
            CREATE INDEX IF NOT EXISTS idx_farmer_sessions_farmer ON farmer_sessions(farmer_id);
            CREATE INDEX IF NOT EXISTS idx_farmer_sessions_expires ON farmer_sessions(expires_at);
            CREATE INDEX IF NOT EXISTS idx_saved_advisories_farmer ON saved_advisories(farmer_id, id DESC);
            CREATE INDEX IF NOT EXISTS idx_plot_actions_farmer_plot ON plot_action_logs(farmer_id, plot_id, id DESC);
        """
        postgres_ddl = (
            sqlite_ddl.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
            .replace(" REAL", " DOUBLE PRECISION")
            .replace("farmer_id INTEGER", "farmer_id BIGINT")
            .replace("plot_id INTEGER", "plot_id BIGINT")
            .replace("active_plot_id INTEGER", "active_plot_id BIGINT")
            .replace("primary_cluster_id INTEGER", "primary_cluster_id BIGINT")
        )
        with self._connect() as conn:
            conn.executescript(sqlite_ddl, postgres_ddl)
            if conn.backend == "sqlite":
                cols = {r["name"] for r in conn.fetchall("PRAGMA table_info(farmer_plots)")}
                if "sowing_date" not in cols:
                    conn.execute("ALTER TABLE farmer_plots ADD COLUMN sowing_date TEXT")
                if "season_name" not in cols:
                    conn.execute("ALTER TABLE farmer_plots ADD COLUMN season_name TEXT")
                pcols = {r["name"] for r in conn.fetchall("PRAGMA table_info(farmer_profiles)")}
                if "primary_cluster_id" not in pcols:
                    conn.execute("ALTER TABLE farmer_profiles ADD COLUMN primary_cluster_id INTEGER")
                if "demo_account" not in pcols:
                    conn.execute("ALTER TABLE farmer_profiles ADD COLUMN demo_account INTEGER NOT NULL DEFAULT 0")
            else:
                conn.execute("ALTER TABLE farmer_plots ADD COLUMN IF NOT EXISTS sowing_date TEXT")
                conn.execute("ALTER TABLE farmer_plots ADD COLUMN IF NOT EXISTS season_name TEXT")
                conn.execute("ALTER TABLE farmer_profiles ADD COLUMN IF NOT EXISTS primary_cluster_id BIGINT")
                conn.execute(
                    "ALTER TABLE farmer_profiles ADD COLUMN IF NOT EXISTS demo_account INTEGER NOT NULL DEFAULT 0"
                )

    def _seed_demo_farmers(self) -> None:
        accounts = configured_demo_seed_accounts()
        if not accounts:
            return
        with self._connect() as conn:
            for phone, pin in accounts:
                existing = conn.fetchone("SELECT id FROM farmer_profiles WHERE phone = ?", (phone,))
                if existing is None:
                    self._insert_demo_farmer(conn, phone, pin, "रामेश्वर प्रसाद (Synthetic Sample)")

    def _insert_demo_farmer(self, conn: DbConnection, phone: str, pin: str, full_name: str) -> None:
        now = _utc_now_iso()
        demo_sowing = (_ist_today() - timedelta(days=24)).isoformat()
        salt, pin_hash = _hash_pin(pin)
        farmer_id = conn.insert_returning_id(
            """
            INSERT INTO farmer_profiles (
                phone, pin_salt, pin_hash, full_name, village, district,
                zone, preferred_language, role, demo_account, active_plot_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, NULL, ?)
            """,
            (
                phone,
                salt,
                pin_hash,
                full_name,
                "जमानिया",
                "Ghazipur",
                "zone4",
                "hi",
                "farmer",
                now,
            ),
        )

        soil_wheat = json.dumps(
            {"n_kg_ha": 210.0, "p_kg_ha": 14.5, "k_kg_ha": 180.0, "oc_pct": 0.44, "ph": 7.4, "zn_ppm": 0.55}
        )
        p1_id = conn.insert_returning_id(
            """
            INSERT INTO farmer_plots (
                farmer_id, plot_name, crop, area_ha, irrigation, zone, district, village, lat, lon,
                soil_json, sowing_date, season_name, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                farmer_id,
                "मुख्य गेहूं खेत (4 बीघा)",
                "wheat",
                1.0,
                "tubewell",
                "zone4",
                "Ghazipur",
                "Zamania",
                25.4196,
                83.5579,
                soil_wheat,
                demo_sowing,
                "Rabi",
                now,
            ),
        )

        soil_mustard = json.dumps(
            {"n_kg_ha": 190.0, "p_kg_ha": 12.0, "k_kg_ha": 170.0, "oc_pct": 0.42, "ph": 7.5, "zn_ppm": 0.48}
        )
        conn.execute(
            """
            INSERT INTO farmer_plots (
                farmer_id, plot_name, crop, area_ha, irrigation, zone, district, village, lat, lon,
                soil_json, sowing_date, season_name, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                farmer_id,
                "नहर पास सरसों प्लॉट (2 बीघा)",
                "mustard",
                0.5,
                "canal",
                "zone4",
                "Ghazipur",
                "Zamania",
                25.4250,
                83.5620,
                soil_mustard,
                (_ist_today() - timedelta(days=38)).isoformat(),
                "Rabi",
                now,
            ),
        )

        conn.execute("UPDATE farmer_profiles SET active_plot_id = ? WHERE id = ?", (p1_id, farmer_id))

    def _row_to_plot(self, row: dict[str, Any]) -> FarmerPlot:
        soil_data = json.loads(row["soil_json"]) if row.get("soil_json") else None
        return FarmerPlot(
            id=int(row["id"]),
            farmer_id=int(row["farmer_id"]),
            plot_name=row["plot_name"],
            crop=row["crop"],
            area_ha=float(row["area_ha"]),
            irrigation=row["irrigation"],
            zone=row["zone"],
            district=row["district"],
            village=row["village"],
            lat=float(row["lat"]),
            lon=float(row["lon"]),
            soil=SoilTestInput(**soil_data) if soil_data else None,
            sowing_date=row.get("sowing_date"),
            season_name=row.get("season_name"),
            created_at=row["created_at"],
        )

    def _build_profile(self, conn: DbConnection, row: dict[str, Any]) -> FarmerProfile:
        farmer_id = int(row["id"])
        plot_rows = conn.fetchall(
            "SELECT * FROM farmer_plots WHERE farmer_id = ? ORDER BY id ASC",
            (farmer_id,),
        )
        plots = [self._row_to_plot(pr) for pr in plot_rows]
        active_plot_id = row["active_plot_id"]
        if active_plot_id is None and plots:
            active_plot_id = plots[0].id

        return FarmerProfile(
            id=farmer_id,
            phone_masked=_mask_phone(row["phone"]),
            full_name=row["full_name"],
            village=row["village"],
            district=row["district"],
            zone=row["zone"],
            preferred_language=row["preferred_language"],
            role=row["role"],
            demo_read_only=self._is_demo_row(row) and not local_demo_mode(),
            primary_cluster_id=int(row["primary_cluster_id"]) if row.get("primary_cluster_id") is not None else None,
            active_plot_id=int(active_plot_id) if active_plot_id is not None else None,
            plots=plots,
            created_at=row["created_at"],
        )

    def _create_session(self, conn: DbConnection, farmer_id: int) -> str:
        raw_token = secrets.token_urlsafe(32)
        now = _utc_now()
        now_iso = now.isoformat()
        expires = now + timedelta(days=SESSION_TTL_DAYS)
        conn.execute("DELETE FROM farmer_sessions WHERE expires_at <= ?", (now_iso,))
        conn.execute(
            "INSERT INTO farmer_sessions (token_hash, farmer_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (_hash_token(raw_token), farmer_id, now_iso, expires.isoformat()),
        )
        return raw_token

    @staticmethod
    def _is_demo_row(row: dict) -> bool:
        return bool(row.get("demo_account")) or is_reserved_demo_phone(row["phone"])

    @staticmethod
    def _demo_row_accessible(row: dict) -> bool:
        return demo_login_allowed(row["phone"]) and (
            local_demo_mode()
            or (bool(row.get("demo_account")) and row["role"] == "farmer" and row.get("primary_cluster_id") is None)
        )

    def login_or_register(self, req: FarmerLoginRequest) -> FarmerAuthResponse:
        public_demo = is_reserved_demo_phone(req.phone)
        if public_demo and not demo_login_allowed(req.phone):
            raise PermissionError("Public sample login is disabled.")
        with self._connect() as conn:
            if conn.backend == "sqlite":
                conn.execute("BEGIN IMMEDIATE")
            suffix = " FOR UPDATE" if conn.backend == "postgres" else ""
            row = conn.fetchone("SELECT * FROM farmer_profiles WHERE phone = ?" + suffix, (req.phone,))
            if public_demo and row is None:
                raise PermissionError("Reserved sample account is unavailable.")
            if row is not None:
                if self._is_demo_row(row) and not self._demo_row_accessible(row):
                    raise PermissionError("Public sample account is disabled or requires operator review.")
                if req.mode == "register":
                    raise ValueError("Mobile number is already registered. Please Sign In instead.")
                if not _verify_pin(req.pin, row["pin_salt"], row["pin_hash"]):
                    raise PermissionError("Invalid mobile number or PIN.")
                token = self._create_session(conn, int(row["id"]))
                return FarmerAuthResponse(
                    token=token,
                    is_new_farmer=False,
                    profile=self._build_profile(conn, row),
                )

            if req.mode == "login":
                raise LookupError("No account found for this mobile number. Switch to Register to create one.")

            if email_feature_requested() and not local_demo_mode():
                raise EmailVerificationRequired("Verify your email before creating a new account.")
            return self._register_on_connection(conn, req)

    def _register_on_connection(self, conn: DbConnection, req: FarmerLoginRequest) -> FarmerAuthResponse:
        """Insert profile, starter plot and session within the caller's transaction."""
        if not local_demo_mode() and not suitable_new_pin(req.pin):
            raise NewPinPolicyError("Choose a six-digit PIN that is not repeated or sequential.")
        now = _utc_now_iso()
        salt, pin_hash = _hash_pin(req.pin)
        full_name = (req.full_name or "Kisan Mitra").strip()
        village = (req.village or "My Village").strip()
        district = (req.district or "Ghazipur").strip()
        farmer_id = conn.insert_returning_id(
            """
            INSERT INTO farmer_profiles (
                phone, pin_salt, pin_hash, full_name, village, district,
                zone, preferred_language, role, active_plot_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'farmer', NULL, ?)
            """,
            (req.phone, salt, pin_hash, full_name, village, district, req.zone, req.preferred_language, now),
        )

        starter_plot_id = conn.insert_returning_id(
            """
            INSERT INTO farmer_plots (
                farmer_id, plot_name, crop, area_ha, irrigation, zone, district, village, lat, lon, soil_json, created_at
            ) VALUES (?, ?, 'wheat', 1.0, 'tubewell', ?, ?, ?, 25.5928, 83.5770, NULL, ?)
            """,
            (farmer_id, "मेरा मुख्य खेत (Plot 1)", req.zone, district, village, now),
        )
        conn.execute("UPDATE farmer_profiles SET active_plot_id = ? WHERE id = ?", (starter_plot_id, farmer_id))

        created_row = conn.fetchone("SELECT * FROM farmer_profiles WHERE id = ?", (farmer_id,))
        token = self._create_session(conn, farmer_id)
        return FarmerAuthResponse(
            token=token,
            is_new_farmer=True,
            profile=self._build_profile(conn, created_row),
        )

    def register_fpo_coordinator(self, req: FPOCoordinatorRegisterRequest) -> FarmerAuthResponse:
        """Creates or promotes a verified FPO coordinator account (`role='fpo'`)."""
        if is_reserved_demo_phone(req.phone):
            raise PermissionError("Public sample accounts cannot become FPO coordinators.")
        with self._connect() as conn:
            row = conn.fetchone("SELECT * FROM farmer_profiles WHERE phone = ?", (req.phone,))
            if row is not None:
                if self._is_demo_row(row):
                    raise PermissionError("Public sample accounts cannot become FPO coordinators.")
                if not _verify_pin(req.pin, row["pin_salt"], row["pin_hash"]):
                    raise PermissionError("Invalid mobile number or PIN.")
                next_cluster_id = req.cluster_id if req.cluster_id is not None else row.get("primary_cluster_id")
                conn.execute(
                    "UPDATE farmer_profiles SET role = 'fpo', primary_cluster_id = ? WHERE id = ?",
                    (next_cluster_id, int(row["id"])),
                )
                updated = conn.fetchone("SELECT * FROM farmer_profiles WHERE id = ?", (int(row["id"]),))
                token = self._create_session(conn, int(row["id"]))
                return FarmerAuthResponse(
                    token=token,
                    is_new_farmer=False,
                    profile=self._build_profile(conn, updated),
                )

            now = _utc_now_iso()
            salt, pin_hash = _hash_pin(req.pin)
            farmer_id = conn.insert_returning_id(
                """
                INSERT INTO farmer_profiles (
                    phone, pin_salt, pin_hash, full_name, village, district,
                    zone, preferred_language, role, primary_cluster_id, active_plot_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'fpo', ?, NULL, ?)
                """,
                (
                    req.phone,
                    salt,
                    pin_hash,
                    req.full_name.strip(),
                    (req.village or "Cluster HQ").strip(),
                    req.district.strip(),
                    req.zone,
                    req.preferred_language,
                    req.cluster_id,
                    now,
                ),
            )
            created_row = conn.fetchone("SELECT * FROM farmer_profiles WHERE id = ?", (farmer_id,))
            token = self._create_session(conn, farmer_id)
            return FarmerAuthResponse(
                token=token,
                is_new_farmer=True,
                profile=self._build_profile(conn, created_row),
            )

    def set_primary_cluster(self, farmer_id: int, cluster_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE farmer_profiles SET primary_cluster_id = ? WHERE id = ?",
                (cluster_id, farmer_id),
            )

    def get_profile_by_phone(self, phone: str) -> FarmerProfile | None:
        with self._connect() as conn:
            row = conn.fetchone("SELECT * FROM farmer_profiles WHERE phone = ?", (phone,))
            return self._build_profile(conn, row) if row else None

    def ensure_farmer_and_plot(
        self,
        *,
        phone: str,
        temporary_pin: str,
        full_name: str,
        village: str,
        district: str,
        zone: str,
        preferred_language: str,
        plot_req: FarmerPlotCreate,
        primary_cluster_id: int,
    ) -> tuple[FarmerProfile, FarmerPlot, bool, int]:
        """
        Idempotently create or reuse a farmer profile + add/reuse a pilot plot.
        Returns (profile, plot, created_new_farmer, created_plot_id_if_new).
        """
        now = _utc_now_iso()
        soil_json = json.dumps(plot_req.soil.model_dump(exclude_none=True)) if plot_req.soil else None
        with self._connect() as conn:
            row = conn.fetchone("SELECT * FROM farmer_profiles WHERE phone = ?", (phone,))
            created_farmer = False
            if row is None:
                salt, pin_hash = _hash_pin(temporary_pin)
                farmer_id = conn.insert_returning_id(
                    """
                    INSERT INTO farmer_profiles (
                        phone, pin_salt, pin_hash, full_name, village, district,
                        zone, preferred_language, role, primary_cluster_id, active_plot_id, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'farmer', ?, NULL, ?)
                    """,
                    (
                        phone,
                        salt,
                        pin_hash,
                        full_name.strip(),
                        village.strip(),
                        district.strip(),
                        zone,
                        preferred_language,
                        primary_cluster_id,
                        now,
                    ),
                )
                created_farmer = True
            else:
                farmer_id = int(row["id"])
                if row.get("primary_cluster_id") is None:
                    conn.execute(
                        "UPDATE farmer_profiles SET primary_cluster_id = ? WHERE id = ?",
                        (primary_cluster_id, farmer_id),
                    )

            plot_id = conn.insert_returning_id(
                """
                INSERT INTO farmer_plots (
                    farmer_id, plot_name, crop, area_ha, irrigation, zone, district, village, lat, lon,
                    soil_json, sowing_date, season_name, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    farmer_id,
                    plot_req.plot_name.strip(),
                    plot_req.crop,
                    float(plot_req.area_ha),
                    plot_req.irrigation,
                    plot_req.zone,
                    plot_req.district.strip(),
                    plot_req.village.strip(),
                    float(plot_req.lat),
                    float(plot_req.lon),
                    soil_json,
                    plot_req.sowing_date,
                    plot_req.season_name,
                    now,
                ),
            )
            conn.execute("UPDATE farmer_profiles SET active_plot_id = ? WHERE id = ?", (plot_id, farmer_id))
            prof_row = conn.fetchone("SELECT * FROM farmer_profiles WHERE id = ?", (farmer_id,))
            plot_row = conn.fetchone("SELECT * FROM farmer_plots WHERE id = ?", (plot_id,))
            return self._build_profile(conn, prof_row), self._row_to_plot(plot_row), created_farmer, plot_id

    def delete_farmer_by_id(self, farmer_id: int) -> bool:
        """Compensating cleanup helper when cross-store onboarding fails."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM farmer_profiles WHERE id = ?", (farmer_id,))
            return cur.rowcount > 0

    def get_profile_by_token(self, raw_token: str) -> FarmerProfile | None:
        if not raw_token:
            return None
        token_hash = _hash_token(raw_token)
        with self._connect() as conn:
            sess = conn.fetchone(
                "SELECT farmer_id, expires_at FROM farmer_sessions WHERE token_hash = ?", (token_hash,)
            )
            if sess is None:
                return None
            if datetime.fromisoformat(sess["expires_at"]) < _utc_now():
                conn.execute("DELETE FROM farmer_sessions WHERE token_hash = ?", (token_hash,))
                return None
            row = conn.fetchone("SELECT * FROM farmer_profiles WHERE id = ?", (int(sess["farmer_id"]),))
            if row and self._is_demo_row(row) and not self._demo_row_accessible(row):
                return None
            return self._build_profile(conn, row) if row else None

    def revoke_token(self, raw_token: str) -> None:
        if not raw_token:
            return
        with self._connect() as conn:
            conn.execute("DELETE FROM farmer_sessions WHERE token_hash = ?", (_hash_token(raw_token),))

    def update_profile(self, farmer_id: int, req: FarmerProfileUpdate) -> FarmerProfile:
        with self._connect() as conn:
            row = conn.fetchone("SELECT * FROM farmer_profiles WHERE id = ?", (farmer_id,))
            if row is None:
                raise LookupError("Farmer profile not found.")
            full_name = req.full_name.strip() if req.full_name is not None else row["full_name"]
            village = req.village.strip() if req.village is not None else row["village"]
            district = req.district.strip() if req.district is not None else row["district"]
            zone = req.zone if req.zone is not None else row["zone"]
            preferred_language = (
                req.preferred_language if req.preferred_language is not None else row["preferred_language"]
            )
            active_plot_id = row["active_plot_id"]
            if req.active_plot_id is not None:
                owns = conn.fetchone(
                    "SELECT id FROM farmer_plots WHERE id = ? AND farmer_id = ?",
                    (req.active_plot_id, farmer_id),
                )
                if owns is not None:
                    active_plot_id = req.active_plot_id

            conn.execute(
                """
                UPDATE farmer_profiles
                SET full_name = ?, village = ?, district = ?, zone = ?, preferred_language = ?, active_plot_id = ?
                WHERE id = ?
                """,
                (full_name, village, district, zone, preferred_language, active_plot_id, farmer_id),
            )
            updated = conn.fetchone("SELECT * FROM farmer_profiles WHERE id = ?", (farmer_id,))
            return self._build_profile(conn, updated)

    def add_plot(self, farmer_id: int, req: FarmerPlotCreate) -> FarmerPlot:
        now = _utc_now_iso()
        soil_json = json.dumps(req.soil.model_dump(exclude_none=True)) if req.soil else None
        with self._connect() as conn:
            plot_id = conn.insert_returning_id(
                """
                INSERT INTO farmer_plots (
                    farmer_id, plot_name, crop, area_ha, irrigation, zone, district, village, lat, lon,
                    soil_json, sowing_date, season_name, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    farmer_id,
                    req.plot_name.strip(),
                    req.crop,
                    float(req.area_ha),
                    req.irrigation,
                    req.zone,
                    req.district.strip(),
                    req.village.strip(),
                    float(req.lat),
                    float(req.lon),
                    soil_json,
                    req.sowing_date,
                    req.season_name,
                    now,
                ),
            )
            conn.execute("UPDATE farmer_profiles SET active_plot_id = ? WHERE id = ?", (plot_id, farmer_id))
            row = conn.fetchone("SELECT * FROM farmer_plots WHERE id = ?", (plot_id,))
            return self._row_to_plot(row)

    def get_plot(self, farmer_id: int, plot_id: int) -> FarmerPlot | None:
        with self._connect() as conn:
            row = conn.fetchone(
                "SELECT * FROM farmer_plots WHERE id = ? AND farmer_id = ?",
                (plot_id, farmer_id),
            )
            return self._row_to_plot(row) if row else None

    def update_plot_season(self, farmer_id: int, plot_id: int, req: PlotSeasonStartRequest) -> FarmerPlot | None:
        with self._connect() as conn:
            existing = conn.fetchone(
                "SELECT * FROM farmer_plots WHERE id = ? AND farmer_id = ?",
                (plot_id, farmer_id),
            )
            if existing is None:
                return None
            new_crop = req.crop or existing["crop"]
            new_season = req.season_name or existing.get("season_name") or _infer_season_name(req.sowing_date)
            crop_changed = new_crop != existing["crop"]
            sowing_changed = req.sowing_date != existing.get("sowing_date")
            conn.execute(
                """
                UPDATE farmer_plots
                SET crop = ?, sowing_date = ?, season_name = ?
                WHERE id = ? AND farmer_id = ?
                """,
                (new_crop, req.sowing_date, new_season, plot_id, farmer_id),
            )
            if crop_changed or sowing_changed:
                conn.execute("DELETE FROM plot_weather_logs WHERE plot_id = ?", (plot_id,))
            row = conn.fetchone("SELECT * FROM farmer_plots WHERE id = ?", (plot_id,))
            return self._row_to_plot(row)

    def upsert_plot_weather_logs(self, plot_id: int, records: list[DailyWeatherRecord]) -> None:
        if not records:
            return
        now = _utc_now_iso()
        params = [
            (
                plot_id,
                r.log_date,
                round(float(r.temp_min_c), 1),
                round(float(r.temp_max_c), 1),
                round(float(r.temp_mean_c), 1),
                round(float(r.humidity_pct), 1),
                round(float(r.rain_mm), 1),
                round(float(r.et0_mm), 2),
                r.source,
                now,
            )
            for r in records
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO plot_weather_logs (
                    plot_id, log_date, temp_min_c, temp_max_c, temp_mean_c, humidity_pct, rain_mm, et0_mm, source, fetched_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(plot_id, log_date) DO UPDATE SET
                    temp_min_c = excluded.temp_min_c,
                    temp_max_c = excluded.temp_max_c,
                    temp_mean_c = excluded.temp_mean_c,
                    humidity_pct = excluded.humidity_pct,
                    rain_mm = excluded.rain_mm,
                    et0_mm = excluded.et0_mm,
                    source = excluded.source,
                    fetched_at = excluded.fetched_at
                """,
                params,
            )

    def list_plot_weather_logs(self, plot_id: int) -> list[DailyWeatherRecord]:
        with self._connect() as conn:
            rows = conn.fetchall(
                "SELECT * FROM plot_weather_logs WHERE plot_id = ? ORDER BY log_date ASC",
                (plot_id,),
            )
        return [
            DailyWeatherRecord(
                log_date=r["log_date"],
                temp_min_c=float(r["temp_min_c"]),
                temp_max_c=float(r["temp_max_c"]),
                temp_mean_c=float(r["temp_mean_c"]),
                humidity_pct=float(r["humidity_pct"]),
                rain_mm=float(r["rain_mm"]),
                et0_mm=float(r["et0_mm"]),
                source=r["source"],
            )
            for r in rows
        ]

    def record_plot_action(self, farmer_id: int, plot_id: int, req: PlotActionLogCreate) -> PlotActionLogRecord:
        now = _utc_now_iso()
        today_str = _ist_today().isoformat()
        with self._connect() as conn:
            owns = conn.fetchone("SELECT id FROM farmer_plots WHERE id = ? AND farmer_id = ?", (plot_id, farmer_id))
            if owns is None:
                raise LookupError("Plot not found.")
            action_id = conn.insert_returning_id(
                """
                INSERT INTO plot_action_logs (
                    farmer_id, plot_id, action_date, action_code, action_title, quantity_text, notes, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    farmer_id,
                    plot_id,
                    today_str,
                    req.action_code.strip(),
                    req.action_title.strip(),
                    req.quantity_text.strip(),
                    req.notes.strip(),
                    now,
                ),
            )
            row = conn.fetchone("SELECT * FROM plot_action_logs WHERE id = ?", (action_id,))
        return PlotActionLogRecord(
            id=int(row["id"]),
            farmer_id=int(row["farmer_id"]),
            plot_id=int(row["plot_id"]),
            action_date=row["action_date"],
            action_code=row["action_code"],
            action_title=row["action_title"],
            quantity_text=row["quantity_text"],
            notes=row["notes"],
            completed_at=row["completed_at"],
        )

    def list_plot_actions(self, farmer_id: int, plot_id: int, limit: int = 25) -> list[PlotActionLogRecord]:
        with self._connect() as conn:
            rows = conn.fetchall(
                """
                SELECT * FROM plot_action_logs
                WHERE farmer_id = ? AND plot_id = ?
                ORDER BY id DESC LIMIT ?
                """,
                (farmer_id, plot_id, limit),
            )
        return [
            PlotActionLogRecord(
                id=int(r["id"]),
                farmer_id=int(r["farmer_id"]),
                plot_id=int(r["plot_id"]),
                action_date=r["action_date"],
                action_code=r["action_code"],
                action_title=r["action_title"],
                quantity_text=r["quantity_text"],
                notes=r["notes"],
                completed_at=r["completed_at"],
            )
            for r in rows
        ]

    def save_feedback(self, farmer_id: int | None, req: FarmerFeedbackCreate) -> FarmerFeedbackRecord:
        now = _utc_now_iso()
        with self._connect() as conn:
            fb_id = conn.insert_returning_id(
                """
                INSERT INTO farmer_feedback (farmer_id, name, contact, category, message, lang, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    farmer_id,
                    req.name.strip(),
                    req.contact.strip(),
                    req.category,
                    req.message.strip(),
                    req.lang,
                    now,
                ),
            )
            row = conn.fetchone("SELECT * FROM farmer_feedback WHERE id = ?", (fb_id,))
        return FarmerFeedbackRecord(
            id=int(row["id"]),
            farmer_id=int(row["farmer_id"]) if row.get("farmer_id") is not None else None,
            name=row["name"],
            contact=row["contact"],
            category=row["category"],
            message=row["message"],
            lang=row["lang"],
            created_at=row["created_at"],
        )

    def delete_plot(self, farmer_id: int, plot_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM farmer_plots WHERE id = ? AND farmer_id = ?", (plot_id, farmer_id))
            if cur.rowcount == 0:
                return False
            conn.execute(
                "UPDATE farmer_profiles SET active_plot_id = NULL WHERE id = ? AND active_plot_id = ?",
                (farmer_id, plot_id),
            )
            return True

    def save_advisory(self, farmer_id: int, req: SavedAdvisoryCreate) -> SavedAdvisoryRecord:
        now = _utc_now_iso()
        with self._connect() as conn:
            if req.plot_id is not None:
                own_plot = conn.fetchone(
                    "SELECT id FROM farmer_plots WHERE id = ? AND farmer_id = ?", (req.plot_id, farmer_id)
                )
                if own_plot is None:
                    raise LookupError("Plot not found.")
            adv_id = conn.insert_returning_id(
                """
                INSERT INTO saved_advisories (
                    farmer_id, plot_id, crop, area_ha, mode, summary, dap_bags, urea_bags, mop_bags, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    farmer_id,
                    req.plot_id,
                    req.crop,
                    float(req.area_ha),
                    req.mode,
                    req.summary.strip(),
                    float(req.dap_bags),
                    float(req.urea_bags),
                    float(req.mop_bags),
                    now,
                ),
            )
            row = conn.fetchone("SELECT * FROM saved_advisories WHERE id = ?", (adv_id,))
            return SavedAdvisoryRecord(
                id=int(row["id"]),
                farmer_id=int(row["farmer_id"]),
                plot_id=row["plot_id"],
                crop=row["crop"],
                area_ha=float(row["area_ha"]),
                mode=row["mode"],
                summary=row["summary"],
                dap_bags=float(row["dap_bags"]),
                urea_bags=float(row["urea_bags"]),
                mop_bags=float(row["mop_bags"]),
                created_at=row["created_at"],
            )

    def list_advisories(self, farmer_id: int, limit: int = 10) -> list[SavedAdvisoryRecord]:
        with self._connect() as conn:
            rows = conn.fetchall(
                "SELECT * FROM saved_advisories WHERE farmer_id = ? ORDER BY id DESC LIMIT ?",
                (farmer_id, limit),
            )
            return [
                SavedAdvisoryRecord(
                    id=int(r["id"]),
                    farmer_id=int(r["farmer_id"]),
                    plot_id=r["plot_id"],
                    crop=r["crop"],
                    area_ha=float(r["area_ha"]),
                    mode=r["mode"],
                    summary=r["summary"],
                    dap_bags=float(r["dap_bags"]),
                    urea_bags=float(r["urea_bags"]),
                    mop_bags=float(r["mop_bags"]),
                    created_at=r["created_at"],
                )
                for r in rows
            ]

    def export_farmer_bundle(self, farmer_id: int) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.fetchone("SELECT * FROM farmer_profiles WHERE id = ?", (farmer_id,))
            if row is None:
                raise LookupError("Farmer profile not found.")
            profile = self._build_profile(conn, row)
            adv_rows = conn.fetchall(
                "SELECT * FROM saved_advisories WHERE farmer_id = ? ORDER BY id DESC LIMIT 50",
                (farmer_id,),
            )
            plot_ids = [p.id for p in profile.plots]
            season_logs: dict[str, list[dict[str, Any]]] = {str(pid): [] for pid in plot_ids}
            action_logs: dict[str, list[dict[str, Any]]] = {str(pid): [] for pid in plot_ids}
            if plot_ids:
                ph = ",".join("?" for _ in plot_ids)
                w_rows = conn.fetchall(
                    f"SELECT * FROM plot_weather_logs WHERE plot_id IN ({ph}) ORDER BY log_date ASC",
                    plot_ids,
                )
                for r in w_rows:
                    season_logs[str(r["plot_id"])].append(
                        DailyWeatherRecord(
                            log_date=r["log_date"],
                            temp_min_c=float(r["temp_min_c"]),
                            temp_max_c=float(r["temp_max_c"]),
                            temp_mean_c=float(r["temp_mean_c"]),
                            humidity_pct=float(r["humidity_pct"]),
                            rain_mm=float(r["rain_mm"]),
                            et0_mm=float(r["et0_mm"]),
                            source=r["source"],
                        ).model_dump()
                    )
                a_rows = conn.fetchall(
                    f"SELECT * FROM plot_action_logs WHERE farmer_id = ? AND plot_id IN ({ph}) ORDER BY action_date DESC, id DESC",
                    [farmer_id, *plot_ids],
                )
                for r in a_rows:
                    action_logs[str(r["plot_id"])].append(
                        PlotActionLogRecord(
                            id=int(r["id"]),
                            farmer_id=int(r["farmer_id"]),
                            plot_id=int(r["plot_id"]),
                            action_date=r["action_date"],
                            action_code=r["action_code"],
                            action_title=r["action_title"],
                            quantity_text=r["quantity_text"],
                            notes=r["notes"],
                            completed_at=r["completed_at"],
                        ).model_dump()
                    )
        advisories = [
            SavedAdvisoryRecord(
                id=int(r["id"]),
                farmer_id=int(r["farmer_id"]),
                plot_id=r["plot_id"],
                crop=r["crop"],
                area_ha=float(r["area_ha"]),
                mode=r["mode"],
                summary=r["summary"],
                dap_bags=float(r["dap_bags"]),
                urea_bags=float(r["urea_bags"]),
                mop_bags=float(r["mop_bags"]),
                created_at=r["created_at"],
            ).model_dump()
            for r in adv_rows
        ]
        return {
            "exported_at": _utc_now_iso(),
            "profile": profile.model_dump(),
            "saved_advisories": advisories,
            "plot_weather_logs": season_logs,
            "plot_action_logs": action_logs,
        }


def _infer_season_name(sowing_date_iso: str) -> str:
    try:
        month = int(sowing_date_iso.split("-")[1])
    except Exception:
        return "Rabi"
    if 6 <= month <= 9:
        return "Kharif"
    if 3 <= month <= 5:
        return "Zaid"
    return "Rabi"
