"""Canonical advisory land-area policy shared with the generated offline UI."""

import json
import math
from pathlib import Path

POLICY = json.loads(
    (Path(__file__).resolve().parents[1] / "frontend" / "land-area-policy.json").read_text(encoding="utf-8")
)
MIN_HA = POLICY["min_ha"]
MAX_HA = POLICY["max_ha"]


def validate_hectares(value):
    """Return exact supported hectares or None; never floor, clamp or default."""
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return value if math.isfinite(value) and MIN_HA <= value <= MAX_HA else None


def normalize_area(quantity, unit):
    """Local units require a known total in a standard unit, not a guessed factor."""
    unit = "hectare" if unit == "ha" else unit
    if unit not in POLICY["to_ha"]:
        return None, "local"
    if isinstance(quantity, bool):
        return None, "range"
    try:
        area = float(quantity) * POLICY["to_ha"][unit]
    except (ValueError, TypeError, OverflowError):
        return None, "range"
    area = validate_hectares(area)
    return (area, None) if area is not None else (None, "range")


def area_message(lang, code):
    return POLICY["messages"].get(lang, POLICY["messages"]["en"])[code]
