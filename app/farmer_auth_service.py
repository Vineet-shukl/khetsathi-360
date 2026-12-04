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
import os
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.contracts import (
    EcosystemDirectoryResponse,
    EcosystemPersona,
    EcosystemToolItem,
    FarmerAuthResponse,
    FarmerLoginRequest,
    FarmerPlot,
    FarmerPlotCreate,
    FarmerProfile,
    FarmerProfileUpdate,
    SavedAdvisoryCreate,
    SavedAdvisoryRecord,
    SoilTestInput,
)

DEFAULT_FARMER_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "farmer_profiles.db"
PIN_HASH_ITERATIONS = 120_000
SESSION_TTL_DAYS = 30


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _utc_now_iso() -> str:
    return _utc_now().isoformat()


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
        EcosystemPersona(
            id="investor",
            title_hi="पार्टनर व राष्ट्रीय एनालिटिक्स",
            title_en="Partner & Analytics",
            subtitle_hi="695 जिलों का डेटा, उपज पूर्वानुमान और ROI अर्थशास्त्र",
            subtitle_en="695-district coverage, yield prediction & CACP MSP/C2 ROI",
            icon="🏛️",
            default_view="investor-portal",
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
            title_hi="उपग्रह NDVI व मौसम सुरक्षा",
            title_en="Satellite & Weather Radar",
            desc_hi="Sentinel-2 फसल हरियाली, SoilGrids और 48 घंटे की बारिश चेतावनी",
            desc_en="Sentinel-2 10m NDVI/NDRE, SoilGrids & 4-axis microclimate",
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
        EcosystemToolItem(
            id="national-portal",
            role="investor",
            title_hi="राष्ट्रीय एनालिटिक्स व ROI पोर्टल",
            title_en="National Analytics & ROI",
            desc_hi="695-जिला कवरेज, उपज पूर्वानुमान और CACP मुनाफा मॉडल",
            desc_en="District yield forecast, CACP C2 ROI & investor benchmarks",
            icon="🏛️",
            endpoint="/api/v1/investor/metrics",
            target_view="investor-portal",
        ),
    ]
    return EcosystemDirectoryResponse(personas=personas, tools=tools)


class FarmerAuthStore:
    """SQLite-backed farmer accounts, personalized plots, sessions, and advisory history."""

    def __init__(self, db_path: Path | str | None = None):
        env_path = os.getenv("KHETSATHI_FARMER_DB")
        resolved = Path(db_path or env_path or DEFAULT_FARMER_DB_PATH)
        resolved.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = resolved
        self._init_schema()
        self._seed_demo_farmers()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA synchronous=NORMAL")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(
                """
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
                """
            )

    def _seed_demo_farmers(self) -> None:
        with self._connect() as conn:
            existing = conn.execute("SELECT COUNT(*) AS c FROM farmer_profiles").fetchone()["c"]
            if existing > 0:
                return

            now = _utc_now_iso()
            salt, pin_hash = _hash_pin("1234")
            cur = conn.execute(
                """
                INSERT INTO farmer_profiles (
                    phone, pin_salt, pin_hash, full_name, village, district,
                    zone, preferred_language, role, active_plot_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
                """,
                (
                    "9876543210",
                    salt,
                    pin_hash,
                    "रामेश्वर प्रसाद (Demo)",
                    "जमानिया",
                    "Ghazipur",
                    "zone4",
                    "hi",
                    "farmer",
                    now,
                ),
            )
            farmer_id = int(cur.lastrowid)

            soil_wheat = json.dumps(
                {"n_kg_ha": 210.0, "p_kg_ha": 14.5, "k_kg_ha": 180.0, "oc_pct": 0.44, "ph": 7.4, "zn_ppm": 0.55}
            )
            p1 = conn.execute(
                """
                INSERT INTO farmer_plots (
                    farmer_id, plot_name, crop, area_ha, irrigation, zone, district, village, lat, lon, soil_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    now,
                ),
            )
            p1_id = int(p1.lastrowid)

            soil_mustard = json.dumps(
                {"n_kg_ha": 190.0, "p_kg_ha": 12.0, "k_kg_ha": 170.0, "oc_pct": 0.42, "ph": 7.5, "zn_ppm": 0.48}
            )
            conn.execute(
                """
                INSERT INTO farmer_plots (
                    farmer_id, plot_name, crop, area_ha, irrigation, zone, district, village, lat, lon, soil_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    now,
                ),
            )

            conn.execute("UPDATE farmer_profiles SET active_plot_id = ? WHERE id = ?", (p1_id, farmer_id))

    def _row_to_plot(self, row: sqlite3.Row) -> FarmerPlot:
        soil_data = json.loads(row["soil_json"]) if row["soil_json"] else None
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
            created_at=row["created_at"],
        )

    def _build_profile(self, conn: sqlite3.Connection, row: sqlite3.Row) -> FarmerProfile:
        farmer_id = int(row["id"])
        plot_rows = conn.execute(
            "SELECT * FROM farmer_plots WHERE farmer_id = ? ORDER BY id ASC",
            (farmer_id,),
        ).fetchall()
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
            active_plot_id=active_plot_id,
            plots=plots,
            created_at=row["created_at"],
        )

    def _create_session(self, conn: sqlite3.Connection, farmer_id: int) -> str:
        raw_token = secrets.token_urlsafe(32)
        now = _utc_now()
        expires = now + timedelta(days=SESSION_TTL_DAYS)
        conn.execute(
            "INSERT INTO farmer_sessions (token_hash, farmer_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (_hash_token(raw_token), farmer_id, now.isoformat(), expires.isoformat()),
        )
        return raw_token

    def login_or_register(self, req: FarmerLoginRequest) -> FarmerAuthResponse:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM farmer_profiles WHERE phone = ?", (req.phone,)).fetchone()
            if row is not None:
                if not _verify_pin(req.pin, row["pin_salt"], row["pin_hash"]):
                    raise PermissionError("Invalid mobile number or PIN.")
                token = self._create_session(conn, int(row["id"]))
                return FarmerAuthResponse(
                    token=token,
                    is_new_farmer=False,
                    profile=self._build_profile(conn, row),
                )

            now = _utc_now_iso()
            salt, pin_hash = _hash_pin(req.pin)
            full_name = (req.full_name or "किसान साथी").strip()
            village = (req.village or "मेरा गाँव").strip()
            district = (req.district or "Ghazipur").strip()
            cur = conn.execute(
                """
                INSERT INTO farmer_profiles (
                    phone, pin_salt, pin_hash, full_name, village, district,
                    zone, preferred_language, role, active_plot_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'farmer', NULL, ?)
                """,
                (req.phone, salt, pin_hash, full_name, village, district, req.zone, req.preferred_language, now),
            )
            farmer_id = int(cur.lastrowid)

            # Seed one starter plot for immediate zero-friction usability
            starter_plot = conn.execute(
                """
                INSERT INTO farmer_plots (
                    farmer_id, plot_name, crop, area_ha, irrigation, zone, district, village, lat, lon, soil_json, created_at
                ) VALUES (?, ?, 'wheat', 1.0, 'tubewell', ?, ?, ?, 25.5928, 83.5770, NULL, ?)
                """,
                (farmer_id, "मेरा मुख्य खेत (Plot 1)", req.zone, district, village, now),
            )
            conn.execute(
                "UPDATE farmer_profiles SET active_plot_id = ? WHERE id = ?", (int(starter_plot.lastrowid), farmer_id)
            )

            created_row = conn.execute("SELECT * FROM farmer_profiles WHERE id = ?", (farmer_id,)).fetchone()
            token = self._create_session(conn, farmer_id)
            return FarmerAuthResponse(
                token=token,
                is_new_farmer=True,
                profile=self._build_profile(conn, created_row),
            )

    def get_profile_by_token(self, raw_token: str) -> FarmerProfile | None:
        if not raw_token:
            return None
        token_hash = _hash_token(raw_token)
        with self._connect() as conn:
            sess = conn.execute(
                "SELECT farmer_id, expires_at FROM farmer_sessions WHERE token_hash = ?", (token_hash,)
            ).fetchone()
            if sess is None:
                return None
            if datetime.fromisoformat(sess["expires_at"]) < _utc_now():
                conn.execute("DELETE FROM farmer_sessions WHERE token_hash = ?", (token_hash,))
                return None
            row = conn.execute("SELECT * FROM farmer_profiles WHERE id = ?", (int(sess["farmer_id"]),)).fetchone()
            return self._build_profile(conn, row) if row else None

    def revoke_token(self, raw_token: str) -> None:
        if not raw_token:
            return
        with self._connect() as conn:
            conn.execute("DELETE FROM farmer_sessions WHERE token_hash = ?", (_hash_token(raw_token),))

    def update_profile(self, farmer_id: int, req: FarmerProfileUpdate) -> FarmerProfile:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM farmer_profiles WHERE id = ?", (farmer_id,)).fetchone()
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
                owns = conn.execute(
                    "SELECT id FROM farmer_plots WHERE id = ? AND farmer_id = ?",
                    (req.active_plot_id, farmer_id),
                ).fetchone()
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
            updated = conn.execute("SELECT * FROM farmer_profiles WHERE id = ?", (farmer_id,)).fetchone()
            return self._build_profile(conn, updated)

    def add_plot(self, farmer_id: int, req: FarmerPlotCreate) -> FarmerPlot:
        now = _utc_now_iso()
        soil_json = json.dumps(req.soil.model_dump(exclude_none=True)) if req.soil else None
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO farmer_plots (
                    farmer_id, plot_name, crop, area_ha, irrigation, zone, district, village, lat, lon, soil_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    now,
                ),
            )
            plot_id = int(cur.lastrowid)
            conn.execute("UPDATE farmer_profiles SET active_plot_id = ? WHERE id = ?", (plot_id, farmer_id))
            row = conn.execute("SELECT * FROM farmer_plots WHERE id = ?", (plot_id,)).fetchone()
            return self._row_to_plot(row)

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
            cur = conn.execute(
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
            adv_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM saved_advisories WHERE id = ?", (adv_id,)).fetchone()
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
            rows = conn.execute(
                "SELECT * FROM saved_advisories WHERE farmer_id = ? ORDER BY id DESC LIMIT ?",
                (farmer_id, limit),
            ).fetchall()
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
