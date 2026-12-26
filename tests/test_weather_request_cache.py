"""Weather and geocoder cache regressions with deterministic public fixtures."""

import threading
import time
import unittest
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError
from unittest.mock import MagicMock, patch

import httpx
from fastapi.testclient import TestClient

from app import weather_service as weather
from app.api import app


def fixture_forecast(lat: float, lon: float, status: str = "ok"):
    return weather._build_weather_response(
        status=status,
        lat=lat,
        lon=lon,
        timezone_name="Asia/Kolkata",
        current_temp_c=26.1,
        relative_humidity_pct=70.0,
        wind_speed_kmh=4.0,
        weather_code=61,
        et0_val=3.5,
        rain_prob_48h=75,
        precip_sum=28.0,
        language="en",
        source="Controlled forecast fixture",
    )


class TestWeatherRequestCache(unittest.TestCase):
    def setUp(self):
        weather._WEATHER_CACHE.clear()
        weather._WEATHER_IN_FLIGHT.clear()
        weather._GEOCODE_CACHE.clear()
        weather._OPENMETEO_COOLDOWN_UNTIL = 0.0
        self.client = TestClient(app)

    def tearDown(self):
        weather._WEATHER_CACHE.clear()
        weather._WEATHER_IN_FLIGHT.clear()
        weather._GEOCODE_CACHE.clear()
        weather._OPENMETEO_COOLDOWN_UNTIL = 0.0

    def test_concurrent_weather_and_advisory_share_one_forecast_across_languages(self):
        def provider(lat, lon, timeout_s):
            time.sleep(0.08)
            return fixture_forecast(lat, lon)

        def request(index):
            language = "hi" if index % 2 else "en"
            if index % 3 == 0:
                response = self.client.post(
                    "/api/v1/advisory",
                    json={
                        "crop": "wheat",
                        "zone": "zone4",
                        "area_ha": 1.0,
                        "irrigation": "tubewell",
                        "lat": 25.5912,
                        "lon": 83.5791,
                        "language": language,
                    },
                )
                self.assertEqual(response.status_code, 200, response.text)
                payload = response.json()["live_weather"]
            else:
                response = self.client.get("/api/v1/weather", params={"lat": 25.5912, "lon": 83.5791, "lang": language})
                self.assertEqual(response.status_code, 200, response.text)
                payload = response.json()
            self.assertEqual(payload["weather_condition"], weather._get_wmo_description(61, language))
            self.assertTrue(payload["rain_guardrail_hold_urea"])
            self.assertEqual(payload["source"], "Controlled forecast fixture")
            return payload

        with patch.object(weather, "_fetch_uncached_weather", side_effect=provider) as fetch:
            with ThreadPoolExecutor(max_workers=12) as pool:
                results = list(pool.map(request, range(12)))
            fetch.assert_called_once()
        self.assertEqual(len(results), 12)
        self.assertEqual(weather._WEATHER_IN_FLIGHT, {})

    def test_shared_cache_preserves_requested_coordinates_and_return_object_isolation(self):
        with patch.object(
            weather, "_fetch_uncached_weather", side_effect=lambda lat, lon, timeout: fixture_forecast(lat, lon)
        ) as fetch:
            first = weather.fetch_live_weather(25.5912, 83.5791, language="en")
            first.irregularities.clear()
            second = weather.fetch_live_weather(25.5922, 83.5811, language="hi")
            self.assertEqual((second.lat, second.lon), (25.5922, 83.5811))
            self.assertEqual(second.weather_condition, weather._get_wmo_description(61, "hi"))
            self.assertTrue(second.irregularities)
            fetch.assert_called_once()

    def test_independent_cells_fetch_concurrently(self):
        barrier = threading.Barrier(2, timeout=2)

        def provider(lat, lon, timeout):
            barrier.wait()
            return fixture_forecast(lat, lon)

        with patch.object(weather, "_fetch_uncached_weather", side_effect=provider) as fetch:
            with ThreadPoolExecutor(max_workers=2) as pool:
                a = pool.submit(weather.fetch_live_weather, 25.59, 83.58)
                b = pool.submit(weather.fetch_live_weather, 28.62, 77.21)
                self.assertEqual(a.result(timeout=3).status, "ok")
                self.assertEqual(b.result(timeout=3).status, "ok")
            self.assertEqual(fetch.call_count, 2)

    def test_cache_ttl_distinguishes_live_from_seasonal_fallback_and_force(self):
        clock = [100.0]

        def now():
            return clock[0]

        with (
            patch.object(weather.time, "monotonic", side_effect=now),
            patch.object(
                weather,
                "_fetch_uncached_weather",
                side_effect=[
                    fixture_forecast(25.59, 83.58, "fallback"),
                    fixture_forecast(25.59, 83.58),
                    fixture_forecast(25.59, 83.58),
                    fixture_forecast(25.59, 83.58),
                ],
            ) as fetch,
        ):
            self.assertEqual(weather.fetch_live_weather(25.59, 83.58).status, "fallback")
            clock[0] += 179
            self.assertEqual(weather.fetch_live_weather(25.59, 83.58).status, "fallback")
            self.assertEqual(fetch.call_count, 1)
            clock[0] += 2
            self.assertEqual(weather.fetch_live_weather(25.59, 83.58).status, "ok")
            clock[0] += 899
            self.assertEqual(weather.fetch_live_weather(25.59, 83.58).status, "ok")
            self.assertEqual(fetch.call_count, 2)
            clock[0] += 2
            weather.fetch_live_weather(25.59, 83.58)
            self.assertEqual(fetch.call_count, 3)
            weather.fetch_live_weather(25.59, 83.58, force_refresh=True)
            self.assertEqual(fetch.call_count, 4)

    def test_follower_timeout_is_marked_seasonal_and_does_not_retry_upstream(self):
        pending = MagicMock(spec=Future)
        pending.result.side_effect = TimeoutError()
        weather._WEATHER_IN_FLIGHT[(25.59, 83.58)] = pending
        with patch.object(weather, "_fetch_uncached_weather") as fetch:
            response = weather.fetch_live_weather(25.59, 83.58, language="hi")
        self.assertEqual(response.status, "fallback")
        self.assertIn("Concurrent weather lookup timeout", response.source)
        self.assertNotIn((25.59, 83.58), weather._WEATHER_CACHE)
        fetch.assert_not_called()

    def test_forced_refresh_respects_primary_rate_limit_cooldown(self):
        weather._OPENMETEO_COOLDOWN_UNTIL = time.monotonic() + 300
        with (
            patch.dict("os.environ", {"WEATHERAPI_KEY": ""}),
            patch.object(weather, "_fetch_open_meteo_live") as primary,
            patch.object(
                weather,
                "_fetch_met_norway_live",
                return_value=fixture_forecast(25.59, 83.58),
            ) as failover,
        ):
            response = weather.fetch_live_weather(25.59, 83.58, force_refresh=True)
        self.assertEqual(response.status, "ok")
        primary.assert_not_called()
        failover.assert_called_once()

    def test_geocoder_cache_count_and_local_district_records_are_not_aliased(self):
        def provider(_url, *, params, **kwargs):
            count = params["count"]
            response = MagicMock()
            response.json.return_value = {
                "results": [
                    {"country_code": "IN", "name": f"Place {i}", "latitude": 25.5 + i, "longitude": 83.5}
                    for i in range(count)
                ]
            }
            return response

        with patch.object(weather.httpx, "get", side_effect=provider) as fetch:
            self.assertEqual(len(weather.search_pinpoint_locations("Place", count=1)), 1)
            self.assertEqual(len(weather.search_pinpoint_locations("Place", count=3)), 3)
            self.assertEqual(len(weather.search_pinpoint_locations("place", count=3)), 3)
        self.assertEqual(fetch.call_count, 2)

        records_a = [{"address": "Sample A", "region": "Region", "lat": 21.0, "lon": 79.0}]
        records_b = [{"address": "Sample B", "region": "Region", "lat": 22.0, "lon": 80.0}]
        with patch.object(weather.httpx, "get", side_effect=httpx.TimeoutException("provider timeout")) as fetch:
            a = weather.search_pinpoint_locations("Sample", count=2, district_records=records_a)
            b = weather.search_pinpoint_locations("Sample", count=2, district_records=records_b)
            self.assertEqual(a[0].name, "Sample A")
            self.assertEqual(b[0].name, "Sample B")
            self.assertEqual(fetch.call_count, 1)

    def test_geocoder_retries_failed_provider_after_short_ttl(self):
        clock = [100.0]
        success = MagicMock()
        success.json.return_value = {
            "results": [{"country_code": "IN", "name": "Example", "latitude": 25.59, "longitude": 83.58}]
        }
        with (
            patch.object(weather.time, "monotonic", side_effect=lambda: clock[0]),
            patch.object(weather.httpx, "get", side_effect=[httpx.TimeoutException("timeout"), success]) as fetch,
        ):
            self.assertEqual(weather.search_pinpoint_locations("Example"), [])
            clock[0] += 179
            self.assertEqual(weather.search_pinpoint_locations("Example"), [])
            self.assertEqual(fetch.call_count, 1)
            clock[0] += 2
            self.assertEqual(weather.search_pinpoint_locations("Example")[0].source, "open_meteo_geocoding")
            self.assertEqual(fetch.call_count, 2)


if __name__ == "__main__":
    unittest.main()
