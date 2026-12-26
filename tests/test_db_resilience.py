"""Outage isolation, cooldown, safe degraded API behavior and frontend continuity."""

import re
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import psycopg
from fastapi.testclient import TestClient
from synthetic_test_data import synthetic_phone, synthetic_pin

from app.api import app
from app.db import DatabaseManager, DatabaseUnavailable, DbTarget, _PostgresCircuit


class TestPostgresResilience(unittest.TestCase):
    def setUp(self):
        self.clock = [100.0]
        self.circuit = _PostgresCircuit(lambda: self.clock[0])
        self.target = DbTarget(backend="postgres", postgres_dsn="postgresql://fake.invalid/test")

    def test_quota_failure_suppresses_repeated_connections_across_stores(self):
        first, second = DatabaseManager(self.target), DatabaseManager(self.target)
        recovered = MagicMock()
        with (
            patch("app.db._circuit_for_dsn", return_value=self.circuit),
            patch("psycopg.connect", side_effect=[psycopg.OperationalError("compute quota exceeded"), recovered]) as pg,
            patch("sqlite3.connect", side_effect=AssertionError("Production must never switch to SQLite")) as sqlite,
        ):
            with self.assertRaises(DatabaseUnavailable) as exc, first.connect():
                self.fail("Connection should not succeed")
            self.assertEqual(exc.exception.retry_after, 900)
            self.assertNotIn("quota", str(exc.exception).lower())
            with self.assertRaises(DatabaseUnavailable), second.connect():
                self.fail("Second store must share cooldown")
            self.assertEqual(pg.call_count, 1)
            self.clock[0] += 901
            with second.connect() as conn:
                self.assertEqual(conn.backend, "postgres")
            self.assertEqual(pg.call_count, 2)
            recovered.commit.assert_called_once()
            recovered.close.assert_called_once()
            sqlite.assert_not_called()

    def test_transient_backoff_and_single_recovery_probe(self):
        self.assertFalse(self.circuit.permit())
        self.assertEqual(self.circuit.fail(psycopg.OperationalError("timeout")).retry_after, 30)
        self.clock[0] += 31
        self.assertTrue(self.circuit.permit())
        with self.assertRaises(DatabaseUnavailable):
            self.circuit.permit()
        self.assertEqual(self.circuit.fail(psycopg.OperationalError("timeout")).retry_after, 60)
        self.clock[0] += 61
        self.assertTrue(self.circuit.permit())
        self.circuit.connected(True)
        self.assertFalse(self.circuit.permit())

    def test_configuration_failure_has_long_cooldown_and_programming_errors_propagate(self):
        self.assertEqual(self.circuit.fail(psycopg.errors.InvalidPassword("authentication failed")).retry_after, 900)
        circuit = _PostgresCircuit(lambda: self.clock[0])
        with (
            patch("app.db._circuit_for_dsn", return_value=circuit),
            patch("psycopg.connect", side_effect=psycopg.ProgrammingError("invalid connection argument")),
        ):
            with self.assertRaises(psycopg.ProgrammingError), DatabaseManager(self.target).connect():
                self.fail("Programming errors must not become availability responses")
        self.assertFalse(circuit.permit())

    def test_interrupted_transaction_is_not_retried(self):
        raw = MagicMock()
        raw.commit.side_effect = psycopg.OperationalError("connection terminated")
        with (
            patch("app.db._circuit_for_dsn", return_value=self.circuit),
            patch("psycopg.connect", return_value=raw) as pg,
        ):
            with self.assertRaises(DatabaseUnavailable), DatabaseManager(self.target).connect() as conn:
                conn.execute("INSERT INTO synthetic_test VALUES (?)", (1,))
            pg.assert_called_once()
            raw.execute.assert_called_once()
            raw.rollback.assert_called_once()
            raw.close.assert_called_once()


class TestPublicDegradedMode(unittest.TestCase):
    def test_database_outage_keeps_guest_advisory_and_reference_market_but_rejects_record_access(self):
        with (
            patch("app.api._get_farmer_store", side_effect=DatabaseUnavailable(900)) as farmer_store,
            patch("app.api._get_fpo_store", side_effect=DatabaseUnavailable(900)) as fpo_store,
            patch("app.api._get_translation_store", side_effect=DatabaseUnavailable(900)),
            patch("app.api._get_voice_store", side_effect=DatabaseUnavailable(900)),
            patch("app.mandi_service._fetch_agmarknet_records") as live_market,
            TestClient(app) as client,
        ):
            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.get("/api/v1/liveness").json(), {"status": "ok"})
            self.assertEqual(client.get("/api/v1/analytics/coverage").status_code, 200)
            result = client.post(
                "/api/v1/advisory",
                json={"crop": "wheat", "zone": "zone4", "area_ha": 1.0, "irrigation": "tubewell"},
            )
            self.assertEqual(result.status_code, 200, result.text)
            self.assertIn("product_plan", result.json())
            farmer_store.assert_not_called()
            fpo_store.assert_not_called()

            # Missing credentials still fail as before; the outage does not bypass authentication.
            self.assertEqual(client.get("/api/v1/farmers/me").status_code, 401)
            result = client.get("/api/v1/farmers/me", headers={"Authorization": "Bearer synthetic-test-token"})
            self.assertEqual(result.status_code, 503)
            self.assertEqual(result.headers["retry-after"], "900")
            self.assertEqual(result.headers["cache-control"], "no-store")
            self.assertEqual(result.json()["code"], "database_unavailable")
            self.assertEqual(client.get("/api/v1/fpo/records").status_code, 503)
            result = client.post(
                "/api/v1/auth/login",
                json={"phone": synthetic_phone("db-outage"), "pin": synthetic_pin("db-outage")},
            )
            self.assertEqual(result.status_code, 503, result.text)

            # Only public, model/reference prices are returned during the failure.
            result = client.get("/api/v1/fpo/mandi-prices?crop=wheat")
            self.assertEqual(result.status_code, 200)
            prices = result.json()
            self.assertFalse(prices["live_feed_connected"])
            self.assertIn("reference benchmark only", prices["primary_source"])
            self.assertTrue(all(z["price_source"] == "cacp_apmc_benchmark" for z in prices["zones"]))
            self.assertTrue(all(z["arrival_date"] == "Not observed" for z in prices["zones"]))
            live_market.assert_not_called()
            # The legacy detailed health contract remains a manual diagnostic.
            health = client.get("/api/v1/health")
            self.assertEqual(health.status_code, 200)
            self.assertEqual(health.json()["status"], "degraded")
            self.assertFalse(health.json()["db_ok"])

    def test_frontend_does_not_poll_idle_market_or_discard_saved_token_on_503(self):
        root = Path(__file__).resolve().parent.parent
        html = (root / "frontend/index.html").read_text(encoding="utf-8")
        modules = (root / "frontend/farmer-modules.js").read_text(encoding="utf-8")
        sw = (root / "frontend/sw.js").read_text(encoding="utf-8")
        self.assertNotIn("fpoAutoPollTimer", html + modules)
        init = html[html.index("async function initFarmerAuth()") : html.index("// Wire Hub Router Buttons")]
        self.assertEqual(init.count('localStorage.removeItem("khetsathi_farmer_token")'), 1)
        self.assertIn("if (res.status === 401)", init)
        self.assertIn("savedAccountTemporarilyUnavailable = true", init)
        self.assertIn("!savedAccountTemporarilyUnavailable", init)
        self.assertIn("Reference estimates only", modules)
        farmer_asset = re.search(r"farmer-modules\.js\?v=[0-9.]+", html)
        self.assertIsNotNone(farmer_asset)
        self.assertIn(farmer_asset.group(0), sw)
        self.assertIn("url.pathname.startsWith('/api/v1/fpo/records')", sw)
        self.assertIn("url.pathname.startsWith('/api/v1/fpo/events')", sw)


if __name__ == "__main__":
    unittest.main()
