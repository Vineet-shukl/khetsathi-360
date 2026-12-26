"""
tests/test_season_weather_and_launch.py — Regression & Feature Tests for:
  1. Multi-provider weather failover (Open-Meteo 429 -> MET Norway Live -> Seasonal Climatology)
  2. Dual-engine DB adapter (SQLite + PostgreSQL dialect translation & health reporting)
  3. Logged-in Farmer Season Weather Ledger & Plot-Scaled Action Engine (GDD, ETc, Liters, Urea bags)
  4. Market-launch Security Headers, Rate Limiter, SEO (/robots.txt, /sitemap.xml), Export & Feedback
"""

import os
import secrets
import tempfile
import unittest
from contextlib import ExitStack
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient


class _MockHttpResp:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload
        self.request = httpx.Request("GET", "https://example.test")

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=self.request, response=self)

    def json(self) -> dict:
        return self._payload


class TestSeasonWeatherAndMarketLaunch(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_farmers_launch.db"
        os.environ["KHETSATHI_FARMER_DB"] = str(self.db_path)

        from app.api import app
        from app.launch_hardening import GLOBAL_RATE_LIMITER

        GLOBAL_RATE_LIMITER.reset()
        self.client = TestClient(app)

    def tearDown(self):
        os.environ.pop("KHETSATHI_FARMER_DB", None)
        self.tmp_dir.cleanup()

    def test_db_adapter_dialect_translation_and_resolution(self):
        from app.db import resolve_db_target, translate_qmarks_to_pg

        pg_sql = translate_qmarks_to_pg("SELECT * FROM t WHERE a = ? AND b = '?' AND c = ?")
        self.assertEqual(pg_sql, "SELECT * FROM t WHERE a = %s AND b = '?' AND c = %s")

        with patch.dict(os.environ, {"DATABASE_URL": "postgres://example.invalid:5432/khetsathi"}):
            # Explicit SQLite test override must still isolate tests
            t_isolated = resolve_db_target(None, "KHETSATHI_FARMER_DB", Path("data/default.db"))
            self.assertEqual(t_isolated.backend, "sqlite")

            # Without SQLite override, DATABASE_URL activates normalized PostgreSQL DSN
            with patch.dict(os.environ, {"KHETSATHI_FARMER_DB": ""}):
                t_pg = resolve_db_target(None, "KHETSATHI_FARMER_DB", Path("data/default.db"))
                self.assertEqual(t_pg.backend, "postgres")
                self.assertTrue(t_pg.postgres_dsn.startswith("postgresql://"))

    def test_weather_failover_openmeteo_429_to_met_norway_and_seasonal_fallback(self):
        from app import weather_service

        weather_service._WEATHER_CACHE.clear()
        weather_service._OPENMETEO_COOLDOWN_UNTIL = 0.0

        met_payload = {
            "properties": {
                "timeseries": [
                    {
                        "data": {
                            "instant": {
                                "details": {"air_temperature": 14.5, "relative_humidity": 62.0, "wind_speed": 2.0}
                            },
                            "next_1_hours": {
                                "summary": {"symbol_code": "clearsky_night"},
                                "details": {"precipitation_amount": 0.0},
                            },
                        }
                    }
                    for _ in range(12)
                ]
            }
        }

        def fake_get(url, **kwargs):
            if "api.open-meteo.com" in url:
                return _MockHttpResp(429, {"error": True, "reason": "Too many requests"})
            if "api.met.no" in url:
                return _MockHttpResp(200, met_payload)
            raise RuntimeError(f"Unexpected url: {url}")

        with (
            patch.dict(os.environ, {"WEATHERAPI_KEY": ""}),
            patch("app.weather_service.httpx.get", side_effect=fake_get),
        ):
            res = weather_service.fetch_live_weather(25.5928, 83.5770, force_refresh=True, language="en")

        self.assertEqual(res.status, "ok")
        self.assertEqual(res.current_temp_c, 14.5)
        self.assertIn("MET Norway", res.source)

        # Verify WeatherAPI primary tier works cleanly when WEATHERAPI_KEY is configured
        weather_service._WEATHER_CACHE.clear()
        wa_payload = {
            "location": {"tz_id": "Asia/Kolkata"},
            "current": {"temp_c": 23.5, "humidity": 43, "wind_kph": 6.8, "condition": {"code": 1000}},
            "forecast": {
                "forecastday": [
                    {
                        "day": {
                            "mintemp_c": 13.0,
                            "maxtemp_c": 24.5,
                            "avgtemp_c": 18.8,
                            "daily_chance_of_rain": 5,
                            "totalprecip_mm": 0.0,
                        }
                    },
                    {
                        "day": {
                            "mintemp_c": 13.5,
                            "maxtemp_c": 25.0,
                            "avgtemp_c": 19.2,
                            "daily_chance_of_rain": 10,
                            "totalprecip_mm": 0.0,
                        }
                    },
                ]
            },
        }
        with (
            patch.dict(os.environ, {"WEATHERAPI_KEY": secrets.token_urlsafe(24)}),
            patch("app.weather_service.httpx.get", return_value=_MockHttpResp(200, wa_payload)),
        ):
            wa_res = weather_service.fetch_live_weather(25.5928, 83.5770, force_refresh=True, language="en")
        self.assertEqual(wa_res.status, "ok")
        self.assertEqual(wa_res.current_temp_c, 23.5)
        self.assertIn("WeatherAPI", wa_res.source)

        # Verify offline seasonal estimation varies cleanly by month/latitude (no flat 27°C)
        dec_north = weather_service.estimate_seasonal_baseline(25.59, date(2026, 12, 5))
        may_north = weather_service.estimate_seasonal_baseline(25.59, date(2026, 5, 15))
        self.assertLess(dec_north["temp_mean_c"], 20.0)
        self.assertGreater(may_north["temp_mean_c"], 32.0)

        weather_service._WEATHER_CACHE.clear()
        weather_service._OPENMETEO_COOLDOWN_UNTIL = 0.0

    def test_logged_in_farmer_season_weather_backfill_and_action_analytics(self):
        # Unauthenticated rejected cleanly
        unauth = self.client.get("/api/v1/farmers/me/plots/1/season-weather")
        self.assertEqual(unauth.status_code, 401)

        # Create a disposable account locally; never rely on a published demo credential.
        credentials = {
            "phone": f"9{secrets.randbelow(10**9):09d}",
            "pin": f"{secrets.randbelow(10**6):06d}",
        }
        registered = self.client.post(
            "/api/v1/auth/register", json={**credentials, "full_name": "Synthetic Test Farmer"}
        )
        self.assertEqual(registered.status_code, 200)
        self.assertTrue(registered.json()["is_new_farmer"])
        login_res = self.client.post("/api/v1/auth/login", json=credentials)
        self.assertEqual(login_res.status_code, 200)
        auth_data = login_res.json()
        token = auth_data["token"]
        plot_id = auth_data["profile"]["active_plot_id"]
        headers = {"Authorization": f"Bearer {token}"}

        from app.weather_service import ist_today

        sowing_dt = (ist_today() - timedelta(days=22)).isoformat()

        # Future sowing date rejected with 422
        bad_patch = self.client.patch(
            f"/api/v1/farmers/me/plots/{plot_id}/season",
            headers=headers,
            json={"sowing_date": (ist_today() + timedelta(days=3)).isoformat()},
        )
        self.assertEqual(bad_patch.status_code, 422)

        # Mock historical daily weather across 23 days (dry CRI stage triggering exact irrigation & urea split)
        days = [(ist_today() - timedelta(days=i)).isoformat() for i in range(22, -1, -1)]
        archive_payload = {
            "daily": {
                "time": days,
                "temperature_2m_max": [24.0] * len(days),
                "temperature_2m_min": [11.0] * len(days),
                "relative_humidity_2m_mean": [58.0] * len(days),
                "precipitation_sum": [0.0] * len(days),
                "et0_fao_evapotranspiration": [3.2] * len(days),
            }
        }

        def fake_archive_get(url, **kwargs):
            if "archive-api.open-meteo.com" in url:
                return _MockHttpResp(200, archive_payload)
            raise RuntimeError("Should not hit real network during mocked season sync")

        with patch("app.weather_service.httpx.get", side_effect=fake_archive_get):
            season_res = self.client.patch(
                f"/api/v1/farmers/me/plots/{plot_id}/season?lang=en",
                headers=headers,
                json={"sowing_date": sowing_dt, "crop": "wheat"},
            )
        self.assertEqual(season_res.status_code, 200)
        report = season_res.json()
        self.assertEqual(report["sync_status"], "synced")
        self.assertEqual(report["summary"]["days_after_sowing"], 22)
        self.assertEqual(report["summary"]["crop_stage_code"], "cri")
        self.assertGreater(report["summary"]["cumulative_gdd"], 200.0)
        self.assertEqual(len(report["daily_logs"]), 23)
        self.assertTrue(any("Liters" in a["how_much"] and a["category"] == "irrigation" for a in report["actions"]))
        self.assertTrue(any("kg Urea" in a["how_much"] and a["category"] == "fertilizer" for a in report["actions"]))

        # Cached read uses SQLite without hitting external HTTP APIs
        with patch(
            "app.weather_service.httpx.get", side_effect=AssertionError("External HTTP must not be called on cache hit")
        ):
            cached_res = self.client.get(f"/api/v1/farmers/me/plots/{plot_id}/season-weather", headers=headers)
        self.assertEqual(cached_res.status_code, 200)
        self.assertEqual(cached_res.json()["sync_status"], "cached")

        # Mark an action completed and verify persistence
        irr_action = next(a for a in report["actions"] if a["category"] == "irrigation")
        act_res = self.client.post(
            f"/api/v1/farmers/me/plots/{plot_id}/actions",
            headers=headers,
            json={
                "action_code": irr_action["code"],
                "action_title": irr_action["title"],
                "quantity_text": irr_action["how_much"],
                "notes": "Applied CRI irrigation at 6am",
            },
        )
        self.assertEqual(act_res.status_code, 200)
        after_act = self.client.get(f"/api/v1/farmers/me/plots/{plot_id}/season-weather", headers=headers).json()
        matched = next(a for a in after_act["actions"] if a["code"] == irr_action["code"])
        self.assertTrue(matched["completed"])

        # Data portability export works cleanly
        exp_res = self.client.get("/api/v1/farmers/me/export", headers=headers)
        self.assertEqual(exp_res.status_code, 200)
        exp_json = exp_res.json()
        self.assertIn(str(plot_id), exp_json["plot_weather_logs"])
        self.assertEqual(len(exp_json["plot_action_logs"][str(plot_id)]), 1)

    def test_liveness_requires_no_database_stores_or_weather_providers(self):
        """GET and HEAD stay usable even with an unavailable configured database."""
        dependencies = (
            "app.api._get_farmer_store",
            "app.api._get_fpo_store",
            "app.api._get_translation_store",
            "app.api._get_voice_store",
            "app.api.fetch_live_weather",
            "app.api.configured_asr_providers",
            "app.db.DatabaseManager.connect",
        )
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, {"DATABASE_URL": "postgresql://example.invalid/unused"}))
            mocks = [
                stack.enter_context(patch(target, side_effect=RuntimeError("Dependency unavailable")))
                for target in dependencies
            ]
            live_get = self.client.get("/api/v1/liveness")
            live_head = self.client.head("/api/v1/liveness")

        self.assertEqual(live_get.status_code, 200)
        self.assertEqual(live_get.json(), {"status": "ok"})
        self.assertEqual(live_get.headers["cache-control"], "no-store")
        self.assertEqual(live_head.status_code, 200)
        self.assertEqual(live_head.content, b"")
        self.assertEqual(live_head.headers["cache-control"], "no-store")
        for dependency in mocks:
            dependency.assert_not_called()

    def test_application_lifespan_and_stateless_pages_with_unavailable_db(self):
        """An unavailable database must not prevent ASGI startup or stateless usage."""
        from app.api import app

        with (
            patch.dict(os.environ, {"DATABASE_URL": "postgresql://example.invalid/unused"}),
            patch("app.api._get_farmer_store", side_effect=RuntimeError("DB unavailable")) as farmer_store,
            patch("app.api._get_fpo_store", side_effect=RuntimeError("DB unavailable")) as fpo_store,
            patch("app.db.DatabaseManager.connect", side_effect=RuntimeError("DB unavailable")) as connect,
            TestClient(app) as live_client,
        ):
            # The TestClient context enters/exits the ASGI application lifespan.
            homepage = live_client.get("/")
            self.assertEqual(homepage.status_code, 200)
            self.assertIn("KhetSathi 360", homepage.text)
            coverage = live_client.get("/api/v1/analytics/coverage")
            self.assertEqual(coverage.status_code, 200)
            self.assertGreater(coverage.json()["total_districts"], 600)
            liveness = live_client.get("/api/v1/liveness")
            self.assertEqual(liveness.status_code, 200)
            self.assertEqual(liveness.json(), {"status": "ok"})
        farmer_store.assert_not_called()
        fpo_store.assert_not_called()
        connect.assert_not_called()

    def test_detailed_health_retains_degraded_json_during_db_failure(self):
        """Detailed health remains an on-demand DB diagnostic, not liveness."""
        with (
            patch.dict(os.environ, {"DATABASE_URL": "postgresql://example.invalid/unused"}),
            patch("app.api._get_farmer_store", side_effect=RuntimeError("Test database unavailable")) as store,
        ):
            result = self.client.get("/api/v1/health")
        store.assert_called_once()
        self.assertEqual(result.status_code, 200)
        data = result.json()
        self.assertEqual(data["status"], "degraded")
        self.assertEqual(data["db_backend"], "postgres")
        self.assertFalse(data["db_ok"])
        self.assertEqual(
            set(data),
            {
                "status",
                "db_backend",
                "db_ok",
                "ml_loaded",
                "district_model_loaded",
                "yield_model_loaded",
                "districts_indexed",
                "ml_enabled",
                "model_version",
                "data_source",
                "weather_providers",
                "voice_ml_loaded",
                "voice_asr_providers",
            },
        )

    def test_connectivity_probe_is_explicitly_uncached(self):
        """Browser startup and container probe use liveness, not the DB diagnostic."""
        root = Path(__file__).resolve().parent.parent
        html = (root / "frontend" / "index.html").read_text(encoding="utf-8")
        sw = (root / "frontend" / "sw.js").read_text(encoding="utf-8")
        dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
        render_config = (root / "render.yaml").read_text(encoding="utf-8")
        self.assertIn('fetch("/api/v1/liveness", { cache: "no-store" })', html)
        self.assertNotIn('fetch("/api/v1/health")', html)
        self.assertIn("isBackendOnline = res.ok && (await res.json()).status", html)
        probe_branch = sw.index("url.pathname === '/api/v1/liveness' || url.pathname === '/api/v1/health'")
        generic_branch = sw.index("url.pathname.startsWith('/api/v1/')")
        self.assertLess(probe_branch, generic_branch)
        self.assertIn("event.respondWith(fetch(req, { cache: 'no-store' }))", sw[probe_branch:generic_branch])
        self.assertIn("/api/v1/liveness", dockerfile)
        # After the verified cutover, Render must keep using process-only liveness.
        self.assertIn("healthCheckPath: /api/v1/liveness", render_config)
        self.assertNotIn("healthCheckPath: /api/v1/health", render_config)

    def test_market_launch_security_headers_seo_health_and_feedback(self):
        # Health & HEAD parity
        h_get = self.client.get("/api/v1/health")
        self.assertEqual(h_get.status_code, 200)
        h_data = h_get.json()
        self.assertEqual(h_data["status"], "ok")
        self.assertEqual(h_data["db_backend"], "sqlite")
        self.assertTrue(h_data["db_ok"])
        self.assertEqual(h_get.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(h_get.headers.get("x-frame-options"), "SAMEORIGIN")

        self.assertEqual(self.client.head("/api/v1/health").status_code, 200)
        self.assertEqual(self.client.head("/").status_code, 200)

        # SEO endpoints
        rob = self.client.get("/robots.txt")
        self.assertEqual(rob.status_code, 200)
        self.assertIn("Sitemap:", rob.text)

        sm = self.client.get("/sitemap.xml")
        self.assertEqual(sm.status_code, 200)
        self.assertIn("<urlset", sm.text)

        # Feedback submission persisted cleanly
        fb = self.client.post(
            "/api/v1/feedback",
            json={
                "name": "Rameshwar",
                "contact": f"{secrets.token_hex(8)}@example.test",
                "category": "weather",
                "message": "Temperature mapping looks accurate now!",
                "lang": "en",
            },
        )
        self.assertEqual(fb.status_code, 200)
        self.assertGreater(fb.json()["id"], 0)


if __name__ == "__main__":
    unittest.main()
