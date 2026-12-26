"""
app/mandi_service.py — Real-Time Indian Mandi Price & CACP Benchmark Service.

Combines up to three verified data layers (in priority order):
  1. FPO Field Spot Quotes persisted in SQLite (instant coordinator updates)
  2. Live OGD Agmarknet daily mandi arrivals via api.data.gov.in (resource 9ef84268-d588-465a-a308-a864a43d0070)
     when DATA_GOV_IN_API_KEY is configured, cached for 15 minutes
  3. Official Government of India CACP 2025-26 / 2026-27 MSP/FRP benchmarks with regional APMC spread factors
"""

from __future__ import annotations

import concurrent.futures
import json
import logging
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

from app.contracts import CropId, MandiPricesResponse, MandiZoneQuote, ZoneId
from app.district_soil_model import STATE_TO_ZONE as _CANONICAL_STATE_TO_ZONE
from app.fpo_records_service import FPORecordsStore
from app.yield_model import MSP_TABLE

logger = logging.getLogger(__name__)

AGMARKNET_RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
MANDI_CACHE_TTL_SECONDS = 900.0  # 15 minutes
_AGMARKNET_CACHE: dict[str, tuple[float, dict[str, dict[str, Any]]]] = {}
_AGMARKNET_GLOBAL_BACKOFF_UNTIL = 0.0

# Current Official CACP / PIB Minimum Support Prices (2025-26 Kharif & 2026-27 Rabi / FRP)
CROP_PRICE_METADATA: dict[CropId, dict[str, Any]] = {
    "wheat": {
        "label_en": "Wheat",
        "label_hi": "गेहूं",
        "msp_inr_per_q": MSP_TABLE["wheat"],
        "season": "RMS 2026-27 CACP MSP",
        "agmarknet_commodity": "Wheat",
    },
    "rice": {
        "label_en": "Rice (Paddy Common)",
        "label_hi": "धान",
        "msp_inr_per_q": MSP_TABLE["rice"],
        "season": "KMS 2025-26 CACP MSP",
        "agmarknet_commodity": "Paddy(Dhan)(Common)",
    },
    "maize": {
        "label_en": "Maize",
        "label_hi": "मक्का",
        "msp_inr_per_q": MSP_TABLE["maize"],
        "season": "KMS 2025-26 CACP MSP",
        "agmarknet_commodity": "Maize",
    },
    "mustard": {
        "label_en": "Rapeseed & Mustard",
        "label_hi": "सरसों",
        "msp_inr_per_q": MSP_TABLE["mustard"],
        "season": "RMS 2026-27 CACP MSP",
        "agmarknet_commodity": "Mustard",
    },
    "gram": {
        "label_en": "Gram (Chana)",
        "label_hi": "चना",
        "msp_inr_per_q": MSP_TABLE["gram"],
        "season": "RMS 2026-27 CACP MSP",
        "agmarknet_commodity": "Bengal Gram(Gram)(Whole)",
    },
    "sugarcane": {
        "label_en": "Sugarcane (FRP)",
        "label_hi": "गन्ना (FRP)",
        "msp_inr_per_q": MSP_TABLE["sugarcane"],
        "season": "FRP Central Gov Benchmark",
        "agmarknet_commodity": "Sugarcane",
    },
}

ZONE_MARKET_HUBS: list[dict[str, Any]] = [
    {
        "zone": "zone4",
        "label": "Zone 4 · UP",
        "hub": "Ghazipur / Varanasi APMC",
        "state": "Uttar Pradesh",
        "min_f": 0.96,
        "modal_f": 1.03,
        "max_f": 1.09,
    },
    {
        "zone": "zone6",
        "label": "Zone 6 · PB/HR",
        "hub": "Khanna / Karnal Mandi",
        "state": "Punjab",
        "min_f": 0.99,
        "modal_f": 1.06,
        "max_f": 1.12,
    },
    {
        "zone": "zone8",
        "label": "Zone 8 · MP",
        "hub": "Sehore / Indore Mandi",
        "state": "Madhya Pradesh",
        "min_f": 0.94,
        "modal_f": 1.01,
        "max_f": 1.08,
    },
    {
        "zone": "zone9",
        "label": "Zone 9 · MH",
        "hub": "Nashik / Vashi APMC",
        "state": "Maharashtra",
        "min_f": 0.93,
        "modal_f": 0.99,
        "max_f": 1.06,
    },
    {
        "zone": "zone10",
        "label": "Zone 10 · KA",
        "hub": "Mandya / Hubli APMC",
        "state": "Karnataka",
        "min_f": 0.96,
        "modal_f": 1.02,
        "max_f": 1.09,
    },
    {
        "zone": "zone13",
        "label": "Zone 13 · GJ",
        "hub": "Anand / Unjha APMC",
        "state": "Gujarat",
        "min_f": 0.97,
        "modal_f": 1.04,
        "max_f": 1.11,
    },
]

_STATE_TO_ZONE: dict[str, ZoneId] = _CANONICAL_STATE_TO_ZONE  # type: ignore[assignment]


def _format_market_name(rec: dict[str, Any], fallback_state: str) -> str:
    raw = str(rec.get("market") or rec.get("district") or fallback_state.title()).strip()
    lowered = raw.lower()
    if any(tok in lowered for tok in ("apmc", "mandi", "market", "samiti")):
        return raw
    return f"{raw} APMC"


def _fetch_agmarknet_records(commodity: str, force_refresh: bool = False) -> dict[str, dict[str, Any]]:
    """Fetch live Agmarknet prices by state if DATA_GOV_IN_API_KEY is configured."""
    global _AGMARKNET_GLOBAL_BACKOFF_UNTIL
    api_key = (os.getenv("DATA_GOV_IN_API_KEY") or "").strip()
    if not api_key:
        return {}

    now_ts = time.time()
    cached = _AGMARKNET_CACHE.get(commodity)
    if cached and not force_refresh and (now_ts - cached[0]) < MANDI_CACHE_TTL_SECONDS:
        return cached[1]
    if not force_refresh and now_ts < _AGMARKNET_GLOBAL_BACKOFF_UNTIL:
        return {}

    params = urllib.parse.urlencode(
        {
            "api-key": api_key,
            "format": "json",
            "limit": "300",
            "filters[commodity]": commodity,
        }
    )
    url = f"https://api.data.gov.in/resource/{AGMARKNET_RESOURCE_ID}?{params}"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "KhetSathi360/2.0"})
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        records = payload.get("records", [])
        by_zone: dict[str, dict[str, Any]] = {}
        for rec in records:
            state = str(rec.get("state", "")).strip().lower()
            zone = _STATE_TO_ZONE.get(state)
            if not zone or zone in by_zone:
                continue
            try:
                modal_p = float(rec["modal_price"])
                if modal_p <= 0:
                    continue
                raw_min = float(rec.get("min_price") or modal_p)
                raw_max = float(rec.get("max_price") or modal_p)
            except (KeyError, TypeError, ValueError):
                continue
            min_p = raw_min if raw_min > 0 else modal_p
            max_p = raw_max if raw_max >= modal_p else modal_p
            by_zone[zone] = {
                "market_hub": _format_market_name(rec, state),
                "min_price_inr_per_q": round(min_p, 1),
                "modal_price_inr_per_q": round(modal_p, 1),
                "max_price_inr_per_q": round(max_p, 1),
                "arrival_date": str(rec.get("arrival_date", datetime.now(timezone.utc).strftime("%Y-%m-%d"))),
            }
        if len(_AGMARKNET_CACHE) >= 32 and commodity not in _AGMARKNET_CACHE:
            _AGMARKNET_CACHE.pop(next(iter(_AGMARKNET_CACHE)), None)
        _AGMARKNET_CACHE[commodity] = (now_ts, by_zone)
        return by_zone
    except Exception as exc:
        if now_ts >= _AGMARKNET_GLOBAL_BACKOFF_UNTIL:
            logger.warning("Agmarknet API unreachable (%s); backing off all commodities for 10 minutes.", exc)
        _AGMARKNET_GLOBAL_BACKOFF_UNTIL = max(_AGMARKNET_GLOBAL_BACKOFF_UNTIL, now_ts + 600.0)
        # Short-circuit repeated stalls when upstream times out
        if len(_AGMARKNET_CACHE) >= 32 and commodity not in _AGMARKNET_CACHE:
            _AGMARKNET_CACHE.pop(next(iter(_AGMARKNET_CACHE)), None)
        _AGMARKNET_CACHE[commodity] = (now_ts - (MANDI_CACHE_TTL_SECONDS - 600.0), {})
        return {}


def get_live_mandi_prices(
    crop: CropId,
    store: FPORecordsStore | None,
    force_refresh: bool = False,
    preloaded_fpo_quotes: dict[str, dict[str, Any]] | None = None,
    preloaded_live_zones: dict[str, dict[str, Any]] | None = None,
) -> MandiPricesResponse:
    """Return zone-wise mandi quotes merged from live Agmarknet, persisted spot quotes, and CACP MSP."""
    meta = CROP_PRICE_METADATA[crop]
    msp = float(meta["msp_inr_per_q"])
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    live_api_by_zone = (
        preloaded_live_zones
        if preloaded_live_zones is not None
        else _fetch_agmarknet_records(meta["agmarknet_commodity"], force_refresh=force_refresh)
    )
    if preloaded_fpo_quotes is not None:
        fpo_quotes_by_zone = preloaded_fpo_quotes
    elif store is not None:
        fpo_quotes_by_zone = store.get_mandi_quotes_for_crop(crop)
    else:
        raise ValueError("FPO quote source required")

    zones: list[MandiZoneQuote] = []
    live_hits = 0
    fpo_hits = 0

    for cfg in ZONE_MARKET_HUBS:
        z_id: ZoneId = cfg["zone"]
        if z_id in fpo_quotes_by_zone:
            q = fpo_quotes_by_zone[z_id]
            hub = str(q["market_hub"])
            min_p = float(q["min_price_inr_per_q"])
            modal_p = float(q["modal_price_inr_per_q"])
            max_p = float(q["max_price_inr_per_q"])
            arr_date = str(q["recorded_at"])[:10]
            arrivals = q.get("arrivals_tonnes")
            src = "fpo_spot_quote"
            fpo_hits += 1
        elif z_id in live_api_by_zone:
            q = live_api_by_zone[z_id]
            hub = str(q["market_hub"])
            min_p = float(q["min_price_inr_per_q"])
            modal_p = float(q["modal_price_inr_per_q"])
            max_p = float(q["max_price_inr_per_q"])
            arr_date = str(q["arrival_date"])
            arrivals = None
            src = "agmarknet_live"
            live_hits += 1
        else:
            hub = cfg["hub"]
            min_p = round(msp * cfg["min_f"])
            modal_p = round(msp * cfg["modal_f"])
            max_p = round(msp * cfg["max_f"])
            arr_date = today_str
            arrivals = None
            src = "cacp_apmc_benchmark"

        delta_inr = round(modal_p - msp, 1)
        delta_pct = round((delta_inr / max(1.0, msp)) * 100.0, 1)

        zones.append(
            MandiZoneQuote(
                zone=z_id,
                zone_label=cfg["label"],
                market_hub=hub,
                state=cfg["state"],
                min_price_inr_per_q=round(min_p, 1),
                modal_price_inr_per_q=round(modal_p, 1),
                max_price_inr_per_q=round(max_p, 1),
                msp_delta_inr_per_q=delta_inr,
                msp_delta_pct=delta_pct,
                price_source=src,
                arrival_date=arr_date,
                arrivals_tonnes=arrivals,
            )
        )

    cluster_modal = round(sum(z.modal_price_inr_per_q for z in zones) / max(1, len(zones)), 1)
    cluster_spread_pct = round(((cluster_modal - msp) / max(1.0, msp)) * 100.0, 1)

    if live_hits > 0 and fpo_hits > 0:
        primary_source = "Agmarknet Live + FPO Spot Quotes"
    elif live_hits > 0:
        primary_source = "Agmarknet Live (data.gov.in)"
    elif fpo_hits > 0:
        primary_source = "FPO Verified Spot Quote + CACP"
    else:
        primary_source = f"{meta['season']} + Regional APMC"

    return MandiPricesResponse(
        crop=crop,
        crop_label_en=meta["label_en"],
        crop_label_hi=meta["label_hi"],
        cacp_msp_inr_per_q=msp,
        cacp_msp_season=meta["season"],
        cluster_modal_price_inr_per_q=cluster_modal,
        cluster_msp_spread_pct=cluster_spread_pct,
        live_feed_connected=(live_hits > 0 or fpo_hits > 0),
        primary_source=primary_source,
        fetched_at_iso=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        zones=zones,
    )


def get_benchmark_mandi_prices(crop: CropId, reason: str = "saved/live quotes unavailable") -> MandiPricesResponse:
    """Public reference estimate when DB is unavailable; no live or stored quotes."""
    result = get_live_mandi_prices(crop, store=None, preloaded_fpo_quotes={}, preloaded_live_zones={})
    return result.model_copy(
        update={
            "primary_source": f"{result.cacp_msp_season} reference benchmark only ({reason})",
            "live_feed_connected": False,
            "zones": [quote.model_copy(update={"arrival_date": "Not observed"}) for quote in result.zones],
        }
    )


def get_cluster_modal_price_map(store: FPORecordsStore) -> dict[CropId, float]:
    """Compute live modal prices across all crops using a single batched quote query."""
    crop_ids: list[CropId] = ["wheat", "rice", "maize", "mustard", "gram", "sugarcane"]
    quotes_by_crop = store.get_all_mandi_quotes()
    api_key = (os.getenv("DATA_GOV_IN_API_KEY") or "").strip()

    live_by_crop: dict[CropId, dict[str, dict[str, Any]]] = {}
    if api_key and time.time() >= _AGMARKNET_GLOBAL_BACKOFF_UNTIL:
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(crop_ids)) as pool:
            futures = {
                cid: pool.submit(_fetch_agmarknet_records, CROP_PRICE_METADATA[cid]["agmarknet_commodity"], False)
                for cid in crop_ids
            }
            for cid, fut in futures.items():
                try:
                    live_by_crop[cid] = fut.result(timeout=4.0)
                except Exception:
                    live_by_crop[cid] = {}

    return {
        cid: get_live_mandi_prices(
            cid,
            store,
            force_refresh=False,
            preloaded_fpo_quotes=quotes_by_crop.get(cid, {}),
            preloaded_live_zones=live_by_crop.get(cid, {}),
        ).cluster_modal_price_inr_per_q
        for cid in crop_ids
    }
