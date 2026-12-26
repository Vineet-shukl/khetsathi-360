"""Production lockout and opt-in synthetic read-only demo boundaries."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from synthetic_test_data import synthetic_phone, synthetic_pin

from app.api import app
from app.deployment_mode import legacy_fpo_operations_enabled, local_demo_mode, sample_demo_enabled
from app.farmer_auth_service import FarmerAuthStore
from app.fpo_records_service import FPORecordsStore
from app.khetmitra_tools import execute_khetmitra_tool
from app.voice_nlu_service import VoiceNLUService


class TestProductionSafety(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.farmer_path = Path(self.tmp.name) / "farmer.sqlite3"
        self.fpo_path = Path(self.tmp.name) / "fpo.sqlite3"
        self.env = patch.dict(
            os.environ,
            {
                "KHETSATHI_DEPLOYMENT_MODE": "production",
                "KHETSATHI_ENABLE_SAMPLE_DEMO": "false",
                "KHETSATHI_ENABLE_LEGACY_FPO": "true",  # even misconfigured true cannot unlock production
                "KHETSATHI_FARMER_DB": str(self.farmer_path),
                "KHETSATHI_FPO_DB": str(self.fpo_path),
                "KHETSATHI_TRANSLATION_DB": str(Path(self.tmp.name) / "translation.sqlite3"),
            },
        )
        self.env.start()
        self.client = TestClient(app)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_safe_defaults_and_postgres_cannot_be_legacy_demo_by_flag(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(local_demo_mode())
            self.assertFalse(sample_demo_enabled())
            self.assertFalse(legacy_fpo_operations_enabled())
        with patch.dict(
            os.environ,
            {
                "KHETSATHI_DEPLOYMENT_MODE": "local_demo",
                "KHETSATHI_ENABLE_LEGACY_FPO": "true",
                "DATABASE_URL": "postgresql://fake.invalid/test",
            },
        ):
            self.assertFalse(local_demo_mode())
            self.assertFalse(legacy_fpo_operations_enabled())

    def test_production_setup_creates_schema_without_synthetic_records(self):
        farmers = FarmerAuthStore(self.farmer_path)
        fpo = FPORecordsStore(self.fpo_path)
        with farmers.db.connect() as conn:
            self.assertEqual(conn.fetchone("SELECT COUNT(*) AS c FROM farmer_profiles")["c"], 0)
        with fpo.db.connect() as conn:
            self.assertEqual(conn.fetchone("SELECT COUNT(*) AS c FROM farmer_records")["c"], 0)
            self.assertEqual(conn.fetchone("SELECT COUNT(*) AS c FROM assimilation_events")["c"], 0)
        sample = self.client.post(
            "/api/v1/auth/login",
            json={"phone": os.environ["KHETSATHI_SAMPLE_DEMO_PHONE"], "pin": os.environ["KHETSATHI_SAMPLE_DEMO_PIN"]},
        )
        self.assertEqual(sample.status_code, 401)

    def test_all_production_fpo_sensitive_routes_fail_closed_without_store_access(self):
        paths = (
            ("GET", "/api/v1/fpo/records"),
            ("POST", "/api/v1/fpo/records"),
            ("PATCH", "/api/v1/fpo/records/123"),
            ("DELETE", "/api/v1/fpo/records/123"),
            ("GET", "/api/v1/fpo/events"),
            ("POST", "/api/v1/fpo/events"),
            ("POST", "/api/v1/fpo/mandi-prices/quote"),
            ("GET", "/api/v1/fpo/clusters"),
            ("POST", "/api/v1/fpo/clusters"),
            ("POST", "/api/v1/auth/fpo/register"),
            ("GET", "/api/v1/fpo/enrollments/123/outcome"),
        )
        with patch("app.api._get_fpo_store", side_effect=AssertionError("no FPO access")) as fpo:
            for method, path in paths:
                for headers in ({}, {"Authorization": "Bearer synthetic-tenant"}):
                    with self.subTest(method=method, path=path, headers=bool(headers)):
                        r = self.client.request(method, path, headers=headers)
                        self.assertEqual(r.status_code, 503)
                        self.assertEqual(r.json()["code"], "fpo_operations_disabled")
            mandi = self.client.get("/api/v1/fpo/mandi-prices?crop=wheat")
            self.assertEqual(mandi.status_code, 200)
            self.assertFalse(mandi.json()["live_feed_connected"])
            self.assertIn("reference benchmark only", mandi.json()["primary_source"])
            self.assertEqual(self.client.get("/fpo").status_code, 200)
            self.assertIn("FPO operations temporarily unavailable", self.client.get("/fpo").text)
            fpo.assert_not_called()

    def test_sample_is_read_only_when_explicitly_seeded_and_disable_keeps_rows(self):
        with patch.dict(os.environ, {"KHETSATHI_ENABLE_SAMPLE_DEMO": "true"}):
            r = self.client.post(
                "/api/v1/auth/login",
                json={
                    "phone": os.environ["KHETSATHI_SAMPLE_DEMO_PHONE"],
                    "pin": os.environ["KHETSATHI_SAMPLE_DEMO_PIN"],
                },
            )
            self.assertEqual(r.status_code, 200, r.text)
            profile = r.json()["profile"]
            self.assertTrue(profile["demo_read_only"])
            self.assertEqual(profile["role"], "farmer")
            self.assertEqual(len(profile["plots"]), 2)
            token = {"Authorization": f"Bearer {r.json()['token']}"}
            self.assertEqual(self.client.get("/api/v1/farmers/me", headers=token).status_code, 200)
            plot = profile["plots"][0]["id"]
            for method, path, json in (
                ("PUT", "/api/v1/farmers/me", {"full_name": "Changed sample"}),
                ("POST", "/api/v1/farmers/me/plots", {"plot_name": "new sample"}),
                ("DELETE", f"/api/v1/farmers/me/plots/{plot}", None),
                ("GET", f"/api/v1/farmers/me/plots/{plot}/season-weather", None),
                ("POST", "/api/v1/farmers/me/advisories", {"summary": "sample"}),
                ("GET", "/api/v1/farmers/me/export", None),
                ("POST", "/api/v1/voice/chat", {"transcript": "wheat fertilizer", "include_audio": False}),
            ):
                result = self.client.request(method, path, headers=token, json=json)
                self.assertEqual(result.status_code, 403, (path, result.text))
            guest_plan = self.client.post("/api/v1/advisory", json={"crop": "wheat", "zone": "zone4", "area_ha": 1})
            self.assertEqual(guest_plan.status_code, 200)
        # Flag off revokes access logically; it does not delete or mutate seeded data.
        self.assertEqual(self.client.get("/api/v1/farmers/me", headers=token).status_code, 401)
        store = FarmerAuthStore(self.farmer_path)
        with store.db.connect() as conn:
            self.assertEqual(conn.fetchone("SELECT COUNT(*) AS c FROM farmer_profiles")["c"], 1)
            self.assertEqual(conn.fetchone("SELECT COUNT(*) AS c FROM farmer_plots")["c"], 2)
            self.assertEqual(conn.fetchone("SELECT COUNT(*) AS c FROM farmer_profiles WHERE demo_account = 1")["c"], 1)
        with patch.dict(os.environ, {"KHETSATHI_SAMPLE_DEMO_PHONE": "", "KHETSATHI_SAMPLE_DEMO_PIN": ""}):
            self.assertEqual(self.client.get("/api/v1/farmers/me", headers=token).status_code, 401)

    def test_configured_sample_cannot_relabel_existing_real_profile(self):
        credentials = {
            "phone": synthetic_phone("existing-profile"),
            "pin": synthetic_pin("existing-profile"),
        }
        registration = self.client.post(
            "/api/v1/auth/register", json={**credentials, "full_name": "Synthetic private record"}
        )
        self.assertEqual(registration.status_code, 200)
        headers = {"Authorization": f"Bearer {registration.json()['token']}"}
        with patch.dict(
            os.environ,
            {
                "KHETSATHI_ENABLE_SAMPLE_DEMO": "true",
                "KHETSATHI_SAMPLE_DEMO_PHONE": credentials["phone"],
                "KHETSATHI_SAMPLE_DEMO_PIN": credentials["pin"],
            },
        ):
            self.assertEqual(self.client.post("/api/v1/auth/login", json=credentials).status_code, 401)
            self.assertEqual(self.client.get("/api/v1/farmers/me", headers=headers).status_code, 401)
            store = FarmerAuthStore(self.farmer_path)
            with store.db.connect() as conn:
                row = conn.fetchone("SELECT demo_account FROM farmer_profiles WHERE phone = ?", (credentials["phone"],))
                self.assertEqual(row["demo_account"], 0)
        self.assertEqual(self.client.get("/api/v1/farmers/me", headers=headers).status_code, 200)

    def test_multiple_historical_reservations_revoke_unmarked_demo_sessions(self):
        identities = [
            {"phone": synthetic_phone(f"historical-{index}"), "pin": synthetic_pin(f"historical-{index}")}
            for index in range(2)
        ]
        sessions = []
        for credentials in identities:
            r = self.client.post("/api/v1/auth/register", json=credentials)
            self.assertEqual(r.status_code, 200)
            sessions.append({"Authorization": f"Bearer {r.json()['token']}"})
        with patch.dict(
            os.environ,
            {
                "KHETSATHI_RESERVED_DEMO_PHONES": ", ".join(item["phone"] for item in identities),
                "KHETSATHI_ENABLE_SAMPLE_DEMO": "true",
                "KHETSATHI_SAMPLE_DEMO_PHONE": identities[0]["phone"],
                "KHETSATHI_SAMPLE_DEMO_PIN": identities[0]["pin"],
            },
        ):
            for credentials, headers in zip(identities, sessions, strict=True):
                self.assertEqual(self.client.post("/api/v1/auth/login", json=credentials).status_code, 401)
                self.assertEqual(self.client.get("/api/v1/farmers/me", headers=headers).status_code, 401)
            store = FarmerAuthStore(self.farmer_path)
            with store.db.connect() as conn:
                self.assertEqual(conn.fetchone("SELECT COUNT(*) AS c FROM farmer_profiles")["c"], 2)
                self.assertEqual(
                    conn.fetchone("SELECT COUNT(*) AS c FROM farmer_profiles WHERE demo_account = 1")["c"], 0
                )

    def test_two_synthetic_farmers_stay_separate_and_can_plan(self):
        accounts = []
        for number in (synthetic_phone("account-0"), synthetic_phone("account-1")):
            r = self.client.post(
                "/api/v1/auth/register",
                json={"phone": number, "pin": synthetic_pin("production-tenant", 6), "full_name": "Synthetic farmer"},
            )
            self.assertEqual(r.status_code, 200, r.text)
            accounts.append(r.json())
        headers_a = {"Authorization": f"Bearer {accounts[0]['token']}"}
        headers_b = {"Authorization": f"Bearer {accounts[1]['token']}"}
        plot_a = accounts[0]["profile"]["plots"][0]["id"]
        plot_b = accounts[1]["profile"]["plots"][0]["id"]
        self.assertNotEqual(plot_a, plot_b)
        self.assertEqual(self.client.delete(f"/api/v1/farmers/me/plots/{plot_a}", headers=headers_b).status_code, 404)
        self.assertEqual(
            self.client.get(f"/api/v1/farmers/me/plots/{plot_a}/season-weather", headers=headers_b).status_code, 404
        )
        self.assertEqual(self.client.get("/api/v1/farmers/me", headers=headers_a).json()["plots"][0]["id"], plot_a)
        self.assertEqual(self.client.get("/api/v1/farmers/me", headers=headers_b).json()["plots"][0]["id"], plot_b)
        self.assertEqual(self.client.get("/api/v1/fpo/records", headers=headers_a).status_code, 503)
        self.assertEqual(self.client.get("/api/v1/fpo/records", headers=headers_b).status_code, 503)

    def test_voice_mandi_tool_never_reads_fpo_ledger_when_production_locked(self):
        fpo = MagicMock()
        result = execute_khetmitra_tool(
            "get_mandi_prices_and_fpo_ledger",
            {"crop": "wheat", "search": "tenant private"},
            ctx={"crop": "wheat", "zone": "zone4"},
            profile=None,
            lang="en",
            nlu=VoiceNLUService(),
            farmer_store=MagicMock(),
            fpo_store=fpo,
            district_model=None,
            ml_model=None,
            yield_model=None,
        )
        self.assertIsNone(result["result"]["fpo_summary"])
        self.assertIsNone(result["result"]["matching_lots_count"])
        self.assertFalse(result["result"]["fpo_operations_available"])
        self.assertEqual(result["result"]["price_source"], "cacp_apmc_benchmark")
        with patch("app.khetmitra_tools.fetch_live_weather", side_effect=RuntimeError("offline")):
            symptom = execute_khetmitra_tool(
                "diagnose_crop_symptom",
                {"crop": "wheat", "symptoms_text": "yellow lower leaves in wheat", "log_fpo_alert": True},
                ctx={"crop": "wheat", "district": "Ghazipur", "lat": 25.59, "lon": 83.58, "soil": None},
                profile=None,
                lang="en",
                nlu=VoiceNLUService(),
                farmer_store=MagicMock(),
                fpo_store=fpo,
                district_model=None,
                ml_model=None,
                yield_model=None,
            )
        self.assertIsNone(symptom["result"]["fpo_event_id"])
        self.assertFalse(symptom["result"]["fpo_alert_logged"])
        self.assertEqual(fpo.mock_calls, [])
