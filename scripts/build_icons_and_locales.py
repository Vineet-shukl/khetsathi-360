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
    "printer",
    "share-2",
    "bookmark",
    "user",
    "lock",
    "globe",
    "circle-check",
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
    """Canonical English source dictionary matching frontend/index.html idMap + Hub labels."""
    return {
        "brandBadge": "VERIFIED FARM ADVICE",
        "hdrSubtitle": "Simple & Clear Crop Guidance",
        "tabKisan": "My Farm",
        "tabLab": "FPO Mandi",
        "sciToggle": "Sci Lab",
        "futureLink": "Organic",
        "heroBadge": "Kisan Mitra",
        "heroTitle": "Fertilizer & Water Plan in 3 Easy Steps",
        "heroSub": "Pick farm · Check rain · See exact bags",
        "detectGps": "My Farm (GPS)",
        "listenSpeech": "Listen",
        "step1Head": "1. Pick Your Farm & Crop",
        "step1Sub": "Choose village, crop, and land size",
        "choiceDirect": "Farm Details",
        "choiceOcr": "Soil Card Photo",
        "locSearchLabel": "Village or City",
        "locSearchPlaceholder": "Type village or district (e.g. Ghazipur)...",
        "gpsInline": "Use GPS",
        "coordToggle": "Coords",
        "mapPointerBtn": "Pinpoint on Map",
        "mapTitle": "Interactive Farmland Map Pointer",
        "mapSub": "Drop pin on your field or tap corners to measure area",
        "mapSatellite": "Satellite",
        "mapStandard": "Standard",
        "mapMeasureArea": "Measure Area",
        "mapMyGps": "My GPS",
        "mapClose": "Close Map",
        "mapLockParcel": "Lock Parcel",
        "mapApplyArea": "Apply Area",
        "mapMeasureHint": "Tap 3 or 4 corners of your field on the map to measure area.",
        "mapResetMeasure": "Reset",
        "mapOverlayTitle": "Selected Farm Position",
        "altPopupTitle": "Better Crop Option",
        "altViewMachinery": "Check Farm Tools & Steps",
        "altApplyCrop": "Try This Crop",
        "machineryBadge": "Plot-Scaled Tool Plan",
        "machineryTitle": "Farm Tools & Sowing-to-Harvest Guide",
        "toolsHeading": "Recommended Tools & Hire Rates",
        "lifecycleHeading": "5-Stage Crop Calendar",
        "seedsBadge": "Certified Seeds & Subsidy",
        "seedsTitle": "Certified Seeds & Govt Block Stores",
        "seedVarietiesHead": "Recommended Certified Varieties",
        "seedStoresHead": "Nearby Government Seed Stores & KVKs",
        "dashboardModeTitle": "Active: Chemical Fertilizer Plan",
        "dashboardModeTitleOrg": "Active: Organic Farming Plan",
        "modeConvBtn": "Fertilizer Plan",
        "modeOrgBtn": "Organic (+Profit)",
        "regionalSoilTitle": "ICAR Regional Soil Record",
        "regionalSoilSub": "Average soil values from 695-district database",
        "soilBenefitBio": "3.5x Earthworm & Soil Life Boost",
        "soilBenefitWater": "28% Better Moisture Retention",
        "soilBenefitCarbon": "Higher Soil Carbon & Fertility",
        "soilBenefitsTitle": "3 Key Soil Benefits of Organic Farming",
        "orgVcTitle": "Vermicompost",
        "orgJeevaTitle": "Fresh Jeevamrut",
        "orgNeemTitle": "Bio-NPK & Neem Cake",
        "cropCardsLabel": "Pick Crop",
        "cropWheat": "Wheat",
        "cropRice": "Rice",
        "cropMaize": "Maize",
        "cropMustard": "Mustard",
        "cropGram": "Gram",
        "cropSugarcane": "Sugarcane",
        "areaLegend": "Farm Size",
        "plotAreaVal": "Land Size",
        "plotAreaUnit": "Unit",
        "optBighaPucca": "Pucca Bigha",
        "optBighaKuccha": "Kuccha Bigha",
        "optAcre": "Acre",
        "optHa": "Hectare",
        "irrSelect": "Water Source",
        "optIrrTubewell": "Tubewell",
        "optIrrCanal": "Canal",
        "optIrrRainfed": "Rainfed",
        "noShcText": "No Soil Card (use local average)",
        "ocrDropTitle": "Drop or Choose Soil Card Photo",
        "ocrDropSub": "Take a photo or choose from gallery",
        "ocrBrowse": "Choose Photo",
        "sampleCardsTitle": "Or try a sample card:",
        "step2Head": "2. Today's Weather",
        "step2Sub": "Rain & temperature on your farm",
        "proceedCalc": "Show My Farm Plan",
        "step3Head": "3. What To Do Today",
        "step3Sub": "Exact bags & watering schedule",
        "cardDapTitle": "DAP",
        "cardUreaTitle": "Urea",
        "cardMopTitle": "Potash (MOP)",
        "outDapNote": "Apply at sowing",
        "outUreaNote": "Split in 2-3 waterings",
        "outMopNote": "Mix with DAP at sowing",
        "irrigationCardTitle": "Watering Schedule",
        "actionCardsHead": "Step-by-Step Field Tasks",
        "btnWhatsapp": "WhatsApp",
        "btnPrint": "Print Slip",
        "btnListen2": "Listen",
        "btnDownloadAudio": "Audio MP3",
        "btnSaveAdv": "Save to Profile",
        "hubBack": "Back to Farmer Home",
        "hubBadge": "MORE TOOLS",
        "hubTitle": "More Farm Tools (1-Tap)",
        "hubSub": "Each tool opens in its own clean screen",
        "hubSoilTitle": "Soil Card Scan",
        "hubSoilDesc": "Scan photo or check soil",
        "hubSeedsTitle": "Seeds & Govt Stores",
        "hubSeedsDesc": "Subsidy rates & nearby stores",
        "hubMachTitle": "Tools & Crop Steps",
        "hubMachDesc": "Sowing to harvest guide",
        "hubOrgTitle": "Organic & Profit",
        "hubOrgDesc": "PKVY subsidy & direct buyers",
        "hubSatTitle": "Satellite Crop Check",
        "hubSatDesc": "Live crop health (NDVI)",
        "hubFpoTitle": "FPO & Mandi Rates",
        "hubFpoDesc": "Live market rates & ledger",
        "logoutBtn": "Logout",
        "modeKicker": "FARMING MODE",
        "openAuth": "Farmer Login",
        "savePlot": "Save This Plot",
        "viewHistory": "My Saved Plans",
        "myPlots": "My Plots:",
    }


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
