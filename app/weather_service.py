"""
app/weather_service.py — Real-Time Multi-Provider Weather, FAO-56 ET0 & Historical Season Weather Service.

Fetches high-resolution numerical weather prediction (NWP) & historical daily weather
across India without requiring third-party API keys:
  1. Primary Live: Open-Meteo NWP (/v1/forecast)
  2. Live Failover (on 429/error): MET Norway Locationforecast 2.0 (/weatherapi/locationforecast/2.0/compact)
  3. Offline Fallback: Month x Latitude Agro-Climatic Indian Seasonal Baseline
  4. Historical Season Backfill: Open-Meteo Historical Archive -> NASA POWER Agro-Climatology -> Live Today
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

from app.contracts import (
    DailyWeatherRecord,
    LocationSearchResult,
    WeatherForecastResponse,
    WeatherIrregularity,
)

logger = logging.getLogger(__name__)

_HTTP_HEADERS = {"User-Agent": "KhetSathi360/2.1 (+https://khetsathi-360.onrender.com; support@khetsathi.in)"}

# Bounded process-local forecasts at the existing two-decimal coordinate granularity.
# Weather data is independent of UI language; response labels are localized on return.
_WEATHER_CACHE: dict[tuple[float, float], tuple[float, WeatherForecastResponse]] = {}
_WEATHER_IN_FLIGHT: dict[tuple[float, float], Future[WeatherForecastResponse]] = {}
_WEATHER_LOCK = threading.Lock()
CACHE_TTL_SECONDS = 900.0  # 15 minutes for a live forecast
WEATHER_FALLBACK_TTL_SECONDS = 180.0
_MAX_WEATHER_CACHE = 512
_OPENMETEO_COOLDOWN_UNTIL = 0.0

# Cache upstream geocoder results only; merge the caller's local district list each time.
_GEOCODE_CACHE: dict[tuple[str, int], tuple[float, list[LocationSearchResult], bool]] = {}
_GEOCODE_LOCK = threading.Lock()
GEOCODE_TTL_SECONDS = 1800.0
GEOCODE_FALLBACK_TTL_SECONDS = 180.0
_MAX_GEOCODE_CACHE = 256


def _set_bounded(cache: dict, key: Any, val: Any, max_size: int) -> None:
    if len(cache) >= max_size and key not in cache:
        oldest_key = next(iter(cache))
        cache.pop(oldest_key, None)
    cache[key] = val


# WMO Weather interpretation codes (WMO 4501)
WMO_CODE_MAP = {
    0: ("Clear sky", "साफ आसमान"),
    1: ("Mainly clear", "मुख्य रूप से साफ"),
    2: ("Partly cloudy", "आंशिक रूप से बादल"),
    3: ("Overcast", "घने बादल"),
    45: ("Fog", "कोहरा"),
    48: ("Depositing rime fog", "कोहरा"),
    51: ("Light drizzle", "हल्की बूंदाबांदी"),
    53: ("Moderate drizzle", "बूंदाबांदी"),
    55: ("Dense drizzle", "घनी बूंदाबांदी"),
    61: ("Slight rain", "हल्की बारिश"),
    63: ("Moderate rain", "मध्यम बारिश"),
    65: ("Heavy rain", "तेज़ बारिश"),
    71: ("Slight snow", "हल्की बर्फबारी"),
    73: ("Moderate snow", "बर्फबारी"),
    75: ("Heavy snow", "भारी बर्फबारी"),
    80: ("Slight rain showers", "हल्की बौछारें"),
    81: ("Moderate rain showers", "मध्यम बौछारें"),
    82: ("Violent rain showers", "तेज़ मूसलाधार बौछारें"),
    95: ("Thunderstorm", "गरज-चमक के साथ आंधी"),
    96: ("Thunderstorm with slight hail", "ओलावृष्टि के साथ आंधी"),
    99: ("Thunderstorm with heavy hail", "भारी ओलावृष्टि के साथ आंधी"),
}


def _get_wmo_description(code: int, lang: str = "en") -> str:
    en_desc, hi_desc = WMO_CODE_MAP.get(code, ("Variable conditions", "सामान्य मौसम"))
    return hi_desc if lang == "hi" else en_desc


def _symbol_code_to_wmo(symbol_code: str) -> int:
    s = (symbol_code or "").lower()
    if "thunder" in s:
        return 95
    if "heavyrain" in s:
        return 65
    if "rain" in s or "sleet" in s:
        return 61 if "light" in s else 63
    if "fog" in s:
        return 45
    if "cloudy" in s:
        return 3
    if "partlycloudy" in s:
        return 2
    if "fair" in s:
        return 1
    return 0


# Monthly mean temperature (°C) and ET0 (mm/day) across Indian agro-latitudes
# Indexed by month 1..12: (north_temp, central_temp, south_temp, typical_rh, base_et0)
_INDIA_MONTHLY_CLIMATOLOGY: dict[int, tuple[float, float, float, float, float]] = {
    1: (14.5, 19.5, 24.5, 68.0, 2.4),
    2: (17.8, 22.8, 26.5, 58.0, 3.2),
    3: (24.0, 27.8, 29.0, 44.0, 4.4),
    4: (30.5, 32.5, 31.0, 36.0, 5.6),
    5: (34.5, 35.0, 31.5, 38.0, 6.2),
    6: (33.5, 31.8, 28.2, 62.0, 5.2),
    7: (30.2, 27.8, 26.5, 82.0, 3.8),
    8: (29.5, 27.2, 26.2, 84.0, 3.6),
    9: (28.5, 27.5, 26.8, 76.0, 3.7),
    10: (25.5, 26.5, 26.5, 64.0, 3.4),
    11: (20.2, 23.0, 25.2, 62.0, 2.8),
    12: (15.8, 20.0, 24.0, 66.0, 2.3),
}


def ist_today() -> date:
    """Return current calendar date in India Standard Time (UTC+05:30)."""
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()


def estimate_seasonal_baseline(lat: float, target_date: date | None = None) -> dict[str, float]:
    """Return month- and latitude-calibrated daily weather baseline for India."""
    d = target_date or ist_today()
    n_t, c_t, s_t, rh, et0 = _INDIA_MONTHLY_CLIMATOLOGY[d.month]
    if lat >= 24.0:
        mean_t = n_t
    elif lat >= 18.0:
        mean_t = c_t
    else:
        mean_t = s_t
    diurnal = 6.5 if rh < 65 else 4.2
    rain = 6.5 if d.month in (7, 8) else (2.0 if d.month in (6, 9) else 0.0)
    return {
        "temp_mean_c": round(mean_t, 1),
        "temp_min_c": round(mean_t - diurnal, 1),
        "temp_max_c": round(mean_t + diurnal, 1),
        "humidity_pct": round(rh, 1),
        "et0_mm": round(et0, 2),
        "rain_mm": rain,
    }


def _estimate_hargreaves_et0(
    temp_mean_c: float, temp_min_c: float, temp_max_c: float, day_of_year: int, lat: float
) -> float:
    """Compact FAO/Hargreaves reference ET0 approximation (mm/day) when radiation is absent."""
    temp_range = max(2.0, temp_max_c - temp_min_c)
    seasonal_ra = 11.5 + 3.5 * math.sin((2.0 * math.pi * (day_of_year - 80)) / 365.0)
    lat_factor = max(0.82, min(1.15, 1.0 - (abs(lat - 23.0) * 0.008)))
    ra = seasonal_ra * lat_factor
    et0 = 0.0023 * ra * (temp_mean_c + 17.8) * math.sqrt(temp_range)
    return round(max(1.2, min(9.5, et0)), 2)


def evaluate_weather_irregularities(
    current_temp_c: float | None,
    relative_humidity_pct: float | None,
    et0_fao_mm_day: float,
    rain_prob_48h_pct: int,
    precipitation_sum_mm: float,
    language: str = "en",
) -> tuple[bool, bool, bool, bool, list[WeatherIrregularity]]:
    """
    Evaluates 4 critical microclimatic irregularities and produces plain-language actionable advisories:
      1. Heavy Rain: rain_prob_48h > 60% or precip_sum >= 25mm -> Hold urea top-dressing.
      2. Heat Stress: temp >= 35°C -> Terminal heat warning, evening irrigation advised.
      3. High ET0 / Dry Deficit: ET0 >= 5.0 mm/d -> Soil moisture depletion, shorten irrigation cycle.
      4. High Humidity: RH >= 80% -> Fungal pathogen/pest incubation risk, moderate N and scout.
    """
    hold_urea = rain_prob_48h_pct > 60 or precipitation_sum_mm >= 25.0
    heat_stress = current_temp_c is not None and current_temp_c >= 35.0
    high_et0 = et0_fao_mm_day >= 5.0
    high_humidity = relative_humidity_pct is not None and relative_humidity_pct >= 80.0

    irregularities: list[WeatherIrregularity] = []

    if hold_urea:
        irregularities.append(
            WeatherIrregularity(
                code="heavy_rain",
                severity="alert",
                title_en="⚠️ Heavy Rain Warning — Hold Urea",
                title_hi="⚠️ भारी बारिश चेतावनी — यूरिया रोकें",
                message_en=f"Rain probability is {rain_prob_48h_pct}% with expected {precipitation_sum_mm:.1f} mm precipitation in the next 48 hours.",
                message_hi=f"अगले 48 घंटे में {rain_prob_48h_pct}% बारिश ({precipitation_sum_mm:.1f} मिमी) की संभावना है।",
                action_en="Do NOT broadcast Urea right now. Water will wash away nitrogen. Open field drainage channels to prevent waterlogging.",
                action_hi="अभी यूरिया का छिड़काव बिल्कुल न करें। पानी में बहने से खाद का भारी नुकसान होगा। खेत की जल निकासी नालियां खोल दें।",
            )
        )

    if heat_stress:
        irregularities.append(
            WeatherIrregularity(
                code="heat_stress",
                severity="warning",
                title_en="🌡️ High Temperature / Heat Stress Advisory",
                title_hi="🌡️ उच्च तापमान / लू (Heat Stress) चेतावनी",
                message_en=f"Current temperature is {current_temp_c:.1f}°C, which exceeds normal vegetative thresholds and accelerates transpiration.",
                message_hi=f"वर्तमान तापमान {current_temp_c:.1f}°C है, जिससे फसल में नमी की कमी व दाना सिकुड़ने का खतरा रहता है।",
                action_en="Apply light irrigation during early morning or late evening to buffer soil temperature and protect yield.",
                action_hi="सुबह या देर शाम के समय हल्की सिंचाई दें ताकि मिट्टी का तापमान नियंत्रित रहे और फसल को लू से बचाया जा सके।",
            )
        )

    if high_et0:
        irregularities.append(
            WeatherIrregularity(
                code="high_et0",
                severity="warning",
                title_en="☀️ High Evaporative Demand / Dry Spell",
                title_hi="☀️ तीव्र वाष्पीकरण व जल संकट चेतावनी",
                message_en=f"Daily water loss (ET0) is elevated at {et0_fao_mm_day:.2f} mm/day due to high solar radiation and wind.",
                message_hi=f"धूप व हवा के कारण मिट्टी से पानी खर्च (ET0) {et0_fao_mm_day:.2f} मिमी/दिन तक बढ़ गया है।",
                action_en="Advance your irrigation schedule by 2–3 days. Apply mulch or soil cover to conserve root-zone moisture.",
                action_hi="सिंचाई का समय 2-3 दिन पहले कर लें। नमी बनाए रखने के लिए पलवार (mulching) का उपयोग करें।",
            )
        )

    if high_humidity:
        irregularities.append(
            WeatherIrregularity(
                code="high_humidity",
                severity="info",
                title_en="💧 High Humidity — Disease & Pest Risk",
                title_hi="💧 अत्यधिक नमी — फफूंद व कीट जोखिम",
                message_en=f"Relative humidity is {relative_humidity_pct:.0f}%, creating favorable microclimate for fungal foliar diseases (rust, blast, blight).",
                message_hi=f"हवा में नमी {relative_humidity_pct:.0f}% है, जिससे पत्ती धब्बा, गेरुआ व झुलसा जैसे फफूंद रोगों का खतरा बढ़ जाता है।",
                action_en="Inspect crop canopy daily. Avoid excess nitrogen application and spray recommended biocontrol / fungicide if lesions appear.",
                action_hi="फसल की पत्तियों की नियमित जांच करें। अधिक यूरिया देने से बचें और लक्षण दिखने पर तुरंत अनुशंसित फफूंदनाशक का छिड़काव करें।",
            )
        )

    return hold_urea, heat_stress, high_et0, high_humidity, irregularities


def _build_weather_response(
    *,
    status: str,
    lat: float,
    lon: float,
    timezone_name: str,
    current_temp_c: float | None,
    relative_humidity_pct: float | None,
    wind_speed_kmh: float | None,
    weather_code: int,
    et0_val: float,
    rain_prob_48h: int,
    precip_sum: float,
    language: str,
    source: str,
) -> WeatherForecastResponse:
    hold_urea, heat_stress, high_et0, high_humidity, irregularities = evaluate_weather_irregularities(
        current_temp_c=current_temp_c,
        relative_humidity_pct=relative_humidity_pct,
        et0_fao_mm_day=et0_val,
        rain_prob_48h_pct=rain_prob_48h,
        precipitation_sum_mm=precip_sum,
        language=language,
    )
    return WeatherForecastResponse(
        status=status,
        lat=round(lat, 4),
        lon=round(lon, 4),
        timezone=timezone_name,
        current_temp_c=round(current_temp_c, 1) if current_temp_c is not None else None,
        relative_humidity_pct=round(relative_humidity_pct, 1) if relative_humidity_pct is not None else None,
        wind_speed_kmh=round(wind_speed_kmh, 1) if wind_speed_kmh is not None else None,
        weather_code=weather_code,
        weather_condition=_get_wmo_description(weather_code, lang=language),
        et0_fao_mm_day=round(et0_val, 2),
        rain_prob_48h_pct=rain_prob_48h,
        precipitation_sum_mm=round(precip_sum, 1),
        rain_guardrail_hold_urea=hold_urea,
        heat_stress_alert=heat_stress,
        high_et0_alert=high_et0,
        high_humidity_alert=high_humidity,
        irregularities=irregularities,
        source=source,
    )


def _fetch_open_meteo_live(lat: float, lon: float, timeout_s: float, language: str) -> WeatherForecastResponse:
    params = {
        "latitude": f"{lat:.4f}",
        "longitude": f"{lon:.4f}",
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
        "daily": "et0_fao_evapotranspiration,precipitation_probability_max,precipitation_sum",
        "timezone": "auto",
        "forecast_days": 3,
    }
    resp = httpx.get("https://api.open-meteo.com/v1/forecast", params=params, headers=_HTTP_HEADERS, timeout=timeout_s)
    resp.raise_for_status()
    data = resp.json()

    current = data.get("current", {})
    daily = data.get("daily", {})

    et0_list = daily.get("et0_fao_evapotranspiration", [])
    et0_val = round(float(et0_list[0]), 2) if et0_list and et0_list[0] is not None else 3.5

    rain_probs = [p for p in daily.get("precipitation_probability_max", [])[:2] if p is not None]
    rain_prob_48h = int(max(rain_probs)) if rain_probs else 15

    rain_sums = daily.get("precipitation_sum", [])[:2]
    precip_sum = round(float(sum(x for x in rain_sums if x is not None)), 1)

    return _build_weather_response(
        status="ok",
        lat=lat,
        lon=lon,
        timezone_name=data.get("timezone", "Asia/Kolkata"),
        current_temp_c=current.get("temperature_2m"),
        relative_humidity_pct=current.get("relative_humidity_2m"),
        wind_speed_kmh=current.get("wind_speed_10m"),
        weather_code=int(current.get("weather_code", 0) or 0),
        et0_val=et0_val,
        rain_prob_48h=rain_prob_48h,
        precip_sum=precip_sum,
        language=language,
        source="Open-Meteo High-Resolution NWP (Real-Time Live)",
    )


def _weatherapi_code_to_wmo(code: int) -> int:
    if code == 1000:
        return 0
    if code == 1003:
        return 2
    if code in (1006, 1009):
        return 3
    if code in (1030, 1135, 1147):
        return 45
    if code in (1063, 1150, 1153, 1180, 1183):
        return 61
    if code in (1186, 1189, 1240):
        return 63
    if code in (1192, 1195, 1243, 1246):
        return 65
    if code in (1087, 1273, 1276, 1279, 1282):
        return 95
    return 1


def _fetch_weatherapi_live(
    lat: float, lon: float, api_key: str, timeout_s: float, language: str
) -> WeatherForecastResponse:
    """Commercial-tier WeatherAPI.com live station + 48h forecast lookup."""
    resp = httpx.get(
        "https://api.weatherapi.com/v1/forecast.json",
        params={"key": api_key, "q": f"{lat:.4f},{lon:.4f}", "days": 2, "aqi": "no", "alerts": "no"},
        headers=_HTTP_HEADERS,
        timeout=timeout_s,
    )
    resp.raise_for_status()
    data = resp.json()
    current = data.get("current", {})
    forecast_days = data.get("forecast", {}).get("forecastday", [])

    current_temp = current.get("temp_c")
    rh = current.get("humidity")
    wind_kmh = current.get("wind_kph")
    w_code = _weatherapi_code_to_wmo(int(current.get("condition", {}).get("code", 1000) or 1000))

    d0 = forecast_days[0].get("day", {}) if forecast_days else {}
    t_min = float(d0.get("mintemp_c", (current_temp or 24.0) - 5.0))
    t_max = float(d0.get("maxtemp_c", (current_temp or 24.0) + 5.0))
    t_mean = float(d0.get("avgtemp_c", (t_min + t_max) / 2.0))
    et0_val = _estimate_hargreaves_et0(t_mean, t_min, t_max, ist_today().timetuple().tm_yday, lat)

    rain_probs = [int(day.get("day", {}).get("daily_chance_of_rain", 0) or 0) for day in forecast_days[:2]]
    rain_prob_48h = max(rain_probs) if rain_probs else 10
    precip_sum = round(
        sum(float(day.get("day", {}).get("totalprecip_mm", 0.0) or 0.0) for day in forecast_days[:2]),
        1,
    )

    return _build_weather_response(
        status="ok",
        lat=lat,
        lon=lon,
        timezone_name=data.get("location", {}).get("tz_id", "Asia/Kolkata"),
        current_temp_c=float(current_temp) if current_temp is not None else None,
        relative_humidity_pct=float(rh) if rh is not None else None,
        wind_speed_kmh=float(wind_kmh) if wind_kmh is not None else None,
        weather_code=w_code,
        et0_val=et0_val,
        rain_prob_48h=rain_prob_48h,
        precip_sum=precip_sum,
        language=language,
        source="WeatherAPI Live Station NWP",
    )


def _fetch_met_norway_live(lat: float, lon: float, timeout_s: float, language: str) -> WeatherForecastResponse:
    """Secondary live NWP provider using MET Norway Locationforecast 2.0 (free, zero API key)."""
    resp = httpx.get(
        "https://api.met.no/weatherapi/locationforecast/2.0/compact",
        params={"lat": f"{lat:.4f}", "lon": f"{lon:.4f}"},
        headers=_HTTP_HEADERS,
        timeout=timeout_s,
    )
    resp.raise_for_status()
    payload = resp.json()
    series = payload.get("properties", {}).get("timeseries", [])
    if not series:
        raise ValueError("MET Norway returned empty timeseries")

    first = series[0].get("data", {})
    instant = first.get("instant", {}).get("details", {})
    current_temp = float(instant.get("air_temperature"))
    rh = float(instant.get("relative_humidity", 55.0))
    wind_ms = float(instant.get("wind_speed", 2.2))
    wind_kmh = round(wind_ms * 3.6, 1)

    next_1h = first.get("next_1_hours") or first.get("next_6_hours") or {}
    symbol = next_1h.get("summary", {}).get("symbol_code", "clearsky_day")
    w_code = _symbol_code_to_wmo(symbol)

    # Aggregate next ~48h temps & precip from timeseries
    temps: list[float] = []
    precip_48h = 0.0
    rainy_slots = 0
    for step in series[:48]:
        st_data = step.get("data", {})
        t = st_data.get("instant", {}).get("details", {}).get("air_temperature")
        if t is not None:
            temps.append(float(t))
        n1 = st_data.get("next_1_hours", {})
        p1 = n1.get("details", {}).get("precipitation_amount")
        if p1 is not None:
            precip_48h += float(p1)
            if float(p1) >= 0.2:
                rainy_slots += 1
        elif step.get("data", {}).get("next_6_hours"):
            p6 = st_data["next_6_hours"].get("details", {}).get("precipitation_amount")
            if p6 is not None:
                precip_48h += float(p6) / 6.0
                if float(p6) >= 1.0:
                    rainy_slots += 1

    t_min = min(temps) if temps else current_temp - 5.0
    t_max = max(temps) if temps else current_temp + 5.0
    t_mean = (t_min + t_max) / 2.0
    et0_val = _estimate_hargreaves_et0(t_mean, t_min, t_max, datetime.now(timezone.utc).timetuple().tm_yday, lat)
    rain_prob = min(95, max(5 if precip_48h < 0.5 else 35, int((rainy_slots / max(1, min(len(series), 24))) * 100)))

    return _build_weather_response(
        status="ok",
        lat=lat,
        lon=lon,
        timezone_name="Asia/Kolkata",
        current_temp_c=current_temp,
        relative_humidity_pct=rh,
        wind_speed_kmh=wind_kmh,
        weather_code=w_code,
        et0_val=et0_val,
        rain_prob_48h=rain_prob,
        precip_sum=round(precip_48h, 1),
        language=language,
        source="MET Norway Global NWP (Live Failover)",
    )


def _build_seasonal_offline_fallback(lat: float, lon: float, language: str, note: str) -> WeatherForecastResponse:
    base = estimate_seasonal_baseline(lat)
    return _build_weather_response(
        status="fallback",
        lat=lat,
        lon=lon,
        timezone_name="Asia/Kolkata",
        current_temp_c=base["temp_mean_c"],
        relative_humidity_pct=base["humidity_pct"],
        wind_speed_kmh=7.5,
        weather_code=1,
        et0_val=base["et0_mm"],
        rain_prob_48h=20 if base["rain_mm"] == 0 else 55,
        precip_sum=base["rain_mm"],
        language=language,
        source=f"Seasonal Agro-Climatic Estimate ({note})",
    )


def _localized_weather_response(
    response: WeatherForecastResponse, lat: float, lon: float, language: str
) -> WeatherForecastResponse:
    # Cached objects are never mutated. Coordinates describe this request, not
    # the precise coordinates of the first caller in the shared forecast cell.
    return response.model_copy(
        update={
            "lat": round(lat, 4),
            "lon": round(lon, 4),
            "weather_condition": _get_wmo_description(response.weather_code, lang=language),
        },
        deep=True,
    )


def _fetch_uncached_weather(lat: float, lon: float, timeout_s: float) -> WeatherForecastResponse:
    """Provider order and fallback policy unchanged, with canonical English labels."""
    global _OPENMETEO_COOLDOWN_UNTIL
    language = "en"
    weatherapi_key = os.getenv("WEATHERAPI_KEY", "").strip()
    if weatherapi_key:
        try:
            return _fetch_weatherapi_live(lat, lon, weatherapi_key, timeout_s=max(timeout_s, 5.0), language=language)
        except Exception as exc:
            logger.warning("WeatherAPI live fetch failed (%s); falling back to Open-Meteo/MET Norway.", exc)

    # A forced cache refresh must still respect an upstream rate-limit cooldown.
    with _WEATHER_LOCK:
        openmeteo_available = time.monotonic() >= _OPENMETEO_COOLDOWN_UNTIL
    if openmeteo_available:
        try:
            return _fetch_open_meteo_live(lat, lon, timeout_s, language)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                with _WEATHER_LOCK:
                    _OPENMETEO_COOLDOWN_UNTIL = max(_OPENMETEO_COOLDOWN_UNTIL, time.monotonic() + 300.0)
                logger.warning("Open-Meteo returned HTTP 429; switching to MET Norway failover.")
            else:
                logger.warning("Open-Meteo HTTP error %s; switching to MET Norway failover.", exc.response.status_code)
        except Exception as exc:
            logger.warning("Open-Meteo failed (%s); switching to MET Norway failover.", exc)

    try:
        return _fetch_met_norway_live(lat, lon, timeout_s=max(timeout_s, 5.0), language=language)
    except Exception as exc:
        logger.warning("MET Norway failover failed (%s); using seasonal climatology.", exc)
    return _build_seasonal_offline_fallback(lat, lon, language, note="Offline Fallback")


def fetch_live_weather(
    lat: float,
    lon: float,
    timeout_s: float = 4.0,
    force_refresh: bool = False,
    language: str = "en",
) -> WeatherForecastResponse:
    """Coalesce concurrent weather/plan requests for a cell and share across languages.

    The existing forecast resolution and TTLs are retained. Independent cells
    remain concurrent, and the lock is never held during provider network I/O.
    """
    cache_key = (round(lat, 2), round(lon, 2))
    with _WEATHER_LOCK:
        now = time.monotonic()
        cached = _WEATHER_CACHE.get(cache_key)
        if cached is not None and not force_refresh:
            cached_time, cached_resp = cached
            ttl = CACHE_TTL_SECONDS if cached_resp.status == "ok" else WEATHER_FALLBACK_TTL_SECONDS
            if now - cached_time < ttl:
                return _localized_weather_response(cached_resp, lat, lon, language)
        pending = _WEATHER_IN_FLIGHT.get(cache_key)
        leader = pending is None
        if pending is None:
            pending = Future()
            _WEATHER_IN_FLIGHT[cache_key] = pending

    if not leader:
        # Do not let another slow request block this caller indefinitely. A
        # timeout returns a clearly marked seasonal estimate, not a stale live
        # forecast and not a duplicate upstream request.
        try:
            max_wait = min(20.0, max(5.0, 3.0 * max(timeout_s, 5.0) + 1.0))
            response = pending.result(timeout=max_wait)
        except FutureTimeout:
            return _build_seasonal_offline_fallback(lat, lon, language, note="Concurrent weather lookup timeout")
        return _localized_weather_response(response, lat, lon, language)

    try:
        response = _fetch_uncached_weather(lat, lon, timeout_s)
        with _WEATHER_LOCK:
            _set_bounded(_WEATHER_CACHE, cache_key, (time.monotonic(), response), _MAX_WEATHER_CACHE)
    except BaseException as exc:
        pending.set_exception(exc)
        raise
    else:
        pending.set_result(response)
    finally:
        with _WEATHER_LOCK:
            if _WEATHER_IN_FLIGHT.get(cache_key) is pending:
                _WEATHER_IN_FLIGHT.pop(cache_key, None)
    return _localized_weather_response(response, lat, lon, language)


def _fetch_open_meteo_archive(
    lat: float,
    lon: float,
    start_date: date,
    end_date: date,
    timeout_s: float = 8.0,
) -> dict[str, DailyWeatherRecord]:
    params = {
        "latitude": f"{lat:.4f}",
        "longitude": f"{lon:.4f}",
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "daily": "temperature_2m_max,temperature_2m_min,relative_humidity_2m_mean,precipitation_sum,et0_fao_evapotranspiration",
        "timezone": "Asia/Kolkata",
    }
    resp = httpx.get(
        "https://archive-api.open-meteo.com/v1/archive",
        params=params,
        headers=_HTTP_HEADERS,
        timeout=timeout_s,
    )
    resp.raise_for_status()
    daily = resp.json().get("daily", {})
    dates = daily.get("time", [])
    tmax_list = daily.get("temperature_2m_max", [])
    tmin_list = daily.get("temperature_2m_min", [])
    rh_list = daily.get("relative_humidity_2m_mean", [])
    rain_list = daily.get("precipitation_sum", [])
    et0_list = daily.get("et0_fao_evapotranspiration", [])

    records: dict[str, DailyWeatherRecord] = {}
    for idx, dt_str in enumerate(dates):
        tmax = tmax_list[idx] if idx < len(tmax_list) else None
        tmin = tmin_list[idx] if idx < len(tmin_list) else None
        if tmax is None or tmin is None:
            continue
        tmean = (float(tmax) + float(tmin)) / 2.0
        rh = float(rh_list[idx]) if idx < len(rh_list) and rh_list[idx] is not None else 60.0
        rain = float(rain_list[idx]) if idx < len(rain_list) and rain_list[idx] is not None else 0.0
        et0_raw = et0_list[idx] if idx < len(et0_list) else None
        d_obj = date.fromisoformat(dt_str)
        et0 = (
            float(et0_raw)
            if et0_raw is not None
            else _estimate_hargreaves_et0(tmean, float(tmin), float(tmax), d_obj.timetuple().tm_yday, lat)
        )
        records[dt_str] = DailyWeatherRecord(
            log_date=dt_str,
            temp_min_c=round(float(tmin), 1),
            temp_max_c=round(float(tmax), 1),
            temp_mean_c=round(tmean, 1),
            humidity_pct=round(rh, 1),
            rain_mm=round(rain, 1),
            et0_mm=round(et0, 2),
            source="open_meteo_archive",
        )
    return records


def _fetch_nasa_power_archive(
    lat: float,
    lon: float,
    start_date: date,
    end_date: date,
    timeout_s: float = 10.0,
) -> dict[str, DailyWeatherRecord]:
    params = {
        "parameters": "T2M_MAX,T2M_MIN,T2M,RH2M,PRECTOTCORR",
        "community": "AG",
        "longitude": f"{lon:.4f}",
        "latitude": f"{lat:.4f}",
        "start": start_date.strftime("%Y%m%d"),
        "end": end_date.strftime("%Y%m%d"),
        "format": "JSON",
    }
    resp = httpx.get(
        "https://power.larc.nasa.gov/api/temporal/daily/point",
        params=params,
        headers=_HTTP_HEADERS,
        timeout=timeout_s,
    )
    resp.raise_for_status()
    p = resp.json().get("properties", {}).get("parameter", {})
    tmax_map = p.get("T2M_MAX", {})
    tmin_map = p.get("T2M_MIN", {})
    tmean_map = p.get("T2M", {})
    rh_map = p.get("RH2M", {})
    rain_map = p.get("PRECTOTCORR", {})

    records: dict[str, DailyWeatherRecord] = {}
    for ymd, tmax_raw in tmax_map.items():
        tmin_raw = tmin_map.get(ymd)
        if tmax_raw is None or tmin_raw is None or float(tmax_raw) <= -900 or float(tmin_raw) <= -900:
            continue
        dt_str = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
        d_obj = date.fromisoformat(dt_str)
        tmax = float(tmax_raw)
        tmin = float(tmin_raw)
        tmean_raw = tmean_map.get(ymd)
        tmean = float(tmean_raw) if tmean_raw is not None and float(tmean_raw) > -900 else (tmax + tmin) / 2.0
        rh_raw = rh_map.get(ymd)
        rh = float(rh_raw) if rh_raw is not None and float(rh_raw) > -900 else 60.0
        rain_raw = rain_map.get(ymd)
        rain = float(rain_raw) if rain_raw is not None and float(rain_raw) > -900 else 0.0
        et0 = _estimate_hargreaves_et0(tmean, tmin, tmax, d_obj.timetuple().tm_yday, lat)
        records[dt_str] = DailyWeatherRecord(
            log_date=dt_str,
            temp_min_c=round(tmin, 1),
            temp_max_c=round(tmax, 1),
            temp_mean_c=round(tmean, 1),
            humidity_pct=round(rh, 1),
            rain_mm=round(rain, 1),
            et0_mm=round(et0, 2),
            source="nasa_power_agro",
        )
    return records


def fetch_historical_weather_range(
    lat: float,
    lon: float,
    start_date: date,
    end_date: date,
    timeout_s: float = 8.0,
) -> tuple[list[DailyWeatherRecord], str]:
    """
    Fetch daily weather records for [start_date, end_date] inclusive.
    Chains Open-Meteo Archive -> NASA POWER -> Live Today -> Seasonal Baseline so every day is filled.
    Returns (ordered DailyWeatherRecord list, sync_status).
    """
    if end_date < start_date:
        return [], "synced"

    today = ist_today()
    merged: dict[str, DailyWeatherRecord] = {}
    used_offline_gap = False

    # 1. Primary Historical Archive (up to end_date)
    try:
        merged.update(_fetch_open_meteo_archive(lat, lon, start_date, end_date, timeout_s=timeout_s))
    except Exception as exc:
        logger.warning("Open-Meteo archive failed (%s); falling back to NASA POWER.", exc)

    # 2. NASA POWER fill for any missing days (common for recent 2-5 days or if Open-Meteo throttles)
    total_days = (end_date - start_date).days + 1
    expected_dates = [(start_date + timedelta(days=i)).isoformat() for i in range(total_days)]
    missing_before_nasa = [d for d in expected_dates if d not in merged]
    if missing_before_nasa:
        try:
            nasa_start = date.fromisoformat(missing_before_nasa[0])
            nasa_end = date.fromisoformat(missing_before_nasa[-1])
            nasa_records = _fetch_nasa_power_archive(lat, lon, nasa_start, nasa_end, timeout_s=timeout_s)
            for dt_str, rec in nasa_records.items():
                merged.setdefault(dt_str, rec)
        except Exception as exc:
            logger.warning("NASA POWER historical fetch failed (%s).", exc)

    # 3. Live weather point for today (if requested and missing)
    today_str = today.isoformat()
    if today_str in expected_dates and today_str not in merged:
        live = fetch_live_weather(lat, lon, timeout_s=4.0)
        if live.status == "ok" and live.current_temp_c is not None:
            merged[today_str] = DailyWeatherRecord(
                log_date=today_str,
                temp_min_c=round(live.current_temp_c - 4.5, 1),
                temp_max_c=round(live.current_temp_c + 4.5, 1),
                temp_mean_c=round(live.current_temp_c, 1),
                humidity_pct=round(live.relative_humidity_pct or 60.0, 1),
                rain_mm=round(live.precipitation_sum_mm, 1),
                et0_mm=round(live.et0_fao_mm_day, 2),
                source="live_nwp_today",
            )

    # 4. Deterministic seasonal baseline gap-fill for any still-missing recent/offline dates
    ordered: list[DailyWeatherRecord] = []
    for dt_str in expected_dates:
        if dt_str in merged:
            ordered.append(merged[dt_str])
        else:
            used_offline_gap = True
            d_obj = date.fromisoformat(dt_str)
            base = estimate_seasonal_baseline(lat, d_obj)
            ordered.append(
                DailyWeatherRecord(
                    log_date=dt_str,
                    temp_min_c=base["temp_min_c"],
                    temp_max_c=base["temp_max_c"],
                    temp_mean_c=base["temp_mean_c"],
                    humidity_pct=base["humidity_pct"],
                    rain_mm=base["rain_mm"],
                    et0_mm=base["et0_mm"],
                    source="seasonal_baseline_estimate",
                )
            )

    sync_status = "partial_offline" if used_offline_gap else "synced"
    return ordered, sync_status


def search_pinpoint_locations(
    query: str,
    count: int = 8,
    district_records: list[dict[str, Any]] | None = None,
) -> list[LocationSearchResult]:
    """
    Searches villages, tehsils, mandis, towns, and districts across India:
      1. Calls Open-Meteo Geocoding API with country_code=IN.
      2. Cross-references against local district records.
      3. Merges and deduplicates coordinates.
    """
    q = query.strip()
    if not q or len(q) < 2:
        return []

    cache_key = (q.lower(), count)
    now = time.monotonic()
    with _GEOCODE_LOCK:
        cached = _GEOCODE_CACHE.get(cache_key)
    upstream: list[LocationSearchResult] | None = None
    if cached is not None:
        cached_time, cached_results, provider_ok = cached
        ttl = GEOCODE_TTL_SECONDS if provider_ok else GEOCODE_FALLBACK_TTL_SECONDS
        if now - cached_time < ttl:
            upstream = [item.model_copy(deep=True) for item in cached_results]

    results: list[LocationSearchResult] = []
    seen_coords = set()
    if upstream is not None:
        results = upstream
        seen_coords = {(round(item.lat, 2), round(item.lon, 2)) for item in results}
    else:
        provider_ok = False
        try:
            resp = httpx.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": q, "count": count, "country_code": "IN", "language": "en", "format": "json"},
                headers=_HTTP_HEADERS,
                timeout=3.0,
            )
            resp.raise_for_status()
            data = resp.json()

            for r in data.get("results", []):
                if r.get("country_code") != "IN" and r.get("country") != "India":
                    continue
                name = r.get("name", "")
                admin1 = r.get("admin1")
                admin2 = r.get("admin2")
                lat = round(float(r.get("latitude")), 4)
                lon = round(float(r.get("longitude")), 4)

                coord_key = (round(lat, 2), round(lon, 2))
                if coord_key in seen_coords:
                    continue
                seen_coords.add(coord_key)

                display_parts = [name]
                if admin2 and admin2 != name:
                    display_parts.append(admin2)
                if admin1:
                    display_parts.append(admin1)

                results.append(
                    LocationSearchResult(
                        name=name,
                        admin1=admin1,
                        admin2=admin2,
                        lat=lat,
                        lon=lon,
                        country="India",
                        source="open_meteo_geocoding",
                        display_name=", ".join(display_parts),
                    )
                )
            provider_ok = True
        except Exception as exc:
            logger.debug("Open-Meteo geocoding search failed: %s", exc)
        # Cache only public upstream results; do not cache request-specific district fallback.
        with _GEOCODE_LOCK:
            _set_bounded(
                _GEOCODE_CACHE,
                cache_key,
                (time.monotonic(), [item.model_copy(deep=True) for item in results], provider_ok),
                _MAX_GEOCODE_CACHE,
            )

    if district_records and len(results) < count:
        q_lower = q.lower()
        for rec in district_records:
            addr = rec.get("address", "")
            region = rec.get("region", "")
            if q_lower in addr.lower() or q_lower in region.lower():
                lat = round(float(rec.get("lat")), 4)
                lon = round(float(rec.get("lon")), 4)
                coord_key = (round(lat, 2), round(lon, 2))
                if coord_key in seen_coords:
                    continue
                seen_coords.add(coord_key)

                results.append(
                    LocationSearchResult(
                        name=addr,
                        admin1=region,
                        admin2=addr,
                        lat=lat,
                        lon=lon,
                        country="India",
                        source="district_database",
                        display_name=f"{addr}, {region}, India",
                    )
                )
                if len(results) >= count:
                    break

    return results[:count]
