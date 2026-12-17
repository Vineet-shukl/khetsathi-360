"""
scripts/build_icons_and_locales.py — Builds:
1. Unified Lucide SVG icon sprite (frontend/icons-sprite.svg) via Iconify API
   following /ios-icon-gen consistency rules.
2. Canonical English locale (frontend/locales/en.json) and colloquial
   regional Indian language packs (hi, mr, pa, bn, gu, kn, ta, te, ml)
   using Gemini Flash-Lite + glossary/placeholder validation.
"""

import asyncio
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.translation_service import SUPPORTED_LANGUAGES, _call_gemini_colloquial_translate  # noqa: E402

LUCIDE_ICONS = [
    "wheat",
    "sprout",
    "flask-conical",
    "tractor",
    "leaf",
    "satellite",
    "building",
    "cloud-sun-rain",
    "map-pin",
    "volume-2",
    "volume-x",
    "printer",
    "share-2",
    "bookmark",
    "user",
    "lock",
    "globe",
    "circle-check",
    "check",
    "log-in",
    "user-plus",
    "phone",
    "eye",
    "eye-off",
    "shield-check",
    "x",
    "sun",
    "cloud-rain",
    "droplets",
    "search",
    "arrow-left",
    "sparkles",
    "microscope",
    "bar-chart-3",
    "calendar",
    "alert-triangle",
    "thermometer",
    "mic",
    "send",
]


def build_svg_sprite() -> None:
    icons_q = ",".join(LUCIDE_ICONS)
    url = f"https://api.iconify.design/lucide.json?icons={icons_q}"
    req = urllib.request.Request(url, headers={"User-Agent": "KhetSathi360/2.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    icons_map = data.get("icons", {})
    symbols: list[str] = []
    for name in LUCIDE_ICONS:
        info = icons_map.get(name)
        if not info:
            print(f"[WARN] Icon missing from Iconify response: {name}")
            continue
        body = info["body"]
        w = info.get("width", data.get("width", 24))
        h = info.get("height", data.get("height", 24))
        symbols.append(f'  <symbol id="icon-{name}" viewBox="0 0 {w} {h}">{body}</symbol>')

    sprite_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" style="display:none" aria-hidden="true">\n'
        + "\n".join(symbols)
        + "\n</svg>\n"
    )
    out_path = ROOT / "frontend" / "icons-sprite.svg"
    out_path.write_text(sprite_svg, encoding="utf-8")
    print(f"Wrote {len(symbols)} Lucide icons to {out_path} ({len(sprite_svg)} bytes)")


def extract_canonical_en() -> dict[str, str]:
    """Read canonical English source dictionary from frontend/locales/en.json."""
    en_path = ROOT / "frontend" / "locales" / "en.json"
    return json.loads(en_path.read_text(encoding="utf-8"))


async def build_locales() -> None:
    locales_dir = ROOT / "frontend" / "locales"
    locales_dir.mkdir(parents=True, exist_ok=True)
    en_dict = extract_canonical_en()
    (locales_dir / "en.json").write_text(json.dumps(en_dict, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote canonical English locale ({len(en_dict)} keys)")

    # Translate in two chunks per language for reliable JSON output
    keys = list(en_dict.keys())
    mid = len(keys) // 2
    chunk1 = {k: en_dict[k] for k in keys[:mid]}
    chunk2 = {k: en_dict[k] for k in keys[mid:]}

    for lang in SUPPORTED_LANGUAGES:
        if lang.code == "en":
            continue
        out_file = locales_dir / f"{lang.code}.json"
        existing = json.loads(out_file.read_text(encoding="utf-8")) if out_file.exists() else {}
        missing_keys = [k for k in keys if not existing.get(k) or existing.get(k) == en_dict[k]]
        if not missing_keys:
            print(f"Cached {lang.code}.json ({lang.name_en}): {len(en_dict)}/{len(en_dict)} keys ready")
            continue

        mid = max(1, len(missing_keys) // 2)
        chunk1 = {k: en_dict[k] for k in missing_keys[:mid]}
        chunk2 = {k: en_dict[k] for k in missing_keys[mid:]}
        tr1 = (
            await _call_gemini_colloquial_translate(chunk1, lang.code, "farmer_ui_navigation_inputs") if chunk1 else {}
        )
        tr2 = await _call_gemini_colloquial_translate(chunk2, lang.code, "farmer_ui_advisory_hub") if chunk2 else {}

        merged = {}
        for k, v in en_dict.items():
            merged[k] = tr1.get(k) or tr2.get(k) or (existing.get(k) if existing.get(k) and existing.get(k) != v else v)
        out_file.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        translated_hits = sum(1 for k in en_dict if merged[k] != en_dict[k])
        print(f"Generated {lang.code}.json ({lang.name_en}): {translated_hits}/{len(en_dict)} keys translated")


if __name__ == "__main__":
    build_svg_sprite()
    asyncio.run(build_locales())
