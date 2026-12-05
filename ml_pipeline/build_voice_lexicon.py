"""
ml_pipeline/build_voice_lexicon.py — ML #2: Indic Phonetic Glossary & Entity Repair Builder.

Builds artifacts/voice_lexicon_trie.json by indexing:
- All districts from data/CropDataset-Enhanced.csv
- Crops & vernacular aliases from app/baseline_engine.py + regional synonyms
- Certified varieties from app/seed_store_service.py
- Bio-inputs from app/organic_engine.py
- Regional Indian land measurement units & fertilizer/symptom terms
Every entry is keyed by its Wispr-style `indic_phonetic_skeleton` from app/voice_features.py.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.baseline_engine import CROPS, ZONES
from app.organic_engine import ORGANIC_INPUT_SPECS
from app.seed_store_service import CERTIFIED_VARIETIES_CATALOG
from app.voice_features import indic_phonetic_skeleton, normalize_digits_and_space

CROP_ALIASES: dict[str, list[str]] = {
    "wheat": [
        "wheat",
        "gehu",
        "gehun",
        "gehoon",
        "gahu",
        "kank",
        "kanak",
        "godhi",
        "गेहूं",
        "गेहूँ",
        "गेहुं",
        "गेंहू",
        "गहू",
        "कनक",
        "व्हीट",
    ],
    "rice": [
        "rice",
        "paddy",
        "dhan",
        "dhaan",
        "chawal",
        "bhat",
        "sali",
        "nellu",
        "धान",
        "चावल",
        "पैडी",
        "भात",
        "राइस",
    ],
    "maize": [
        "maize",
        "corn",
        "makka",
        "makkai",
        "bhutta",
        "makai",
        "chhali",
        "मक्का",
        "मक्कई",
        "भुट्टा",
        "मकई",
    ],
    "mustard": [
        "mustard",
        "sarson",
        "sarso",
        "sarsav",
        "rai",
        "raya",
        "toria",
        "mohari",
        "सरसों",
        "सरसो",
        "राई",
        "तोरिया",
        "मोहरी",
    ],
    "gram": [
        "gram",
        "chickpea",
        "chana",
        "channa",
        "bengal gram",
        "harbara",
        "kadalai",
        "चना",
        "देसी चना",
        "छोला",
        "हरभरा",
    ],
    "sugarcane": [
        "sugarcane",
        "cane",
        "ganna",
        "ikh",
        "ookh",
        "us",
        "sherdi",
        "karumbu",
        "गन्ना",
        "ईख",
        "ऊख",
        "ऊस",
    ],
}

UNIT_CATALOG: dict[str, dict] = {
    "hectare": {
        "to_ha": 1.0,
        "label_hi": "हेक्टेयर",
        "aliases": ["hectare", "hectares", "ha", "hektar", "hekteyar", "hek", "हेक्टेयर", "हेक्टर", "हे."],
    },
    "acre": {
        "to_ha": 0.404686,
        "label_hi": "एकड़",
        "aliases": ["acre", "acres", "ekad", "ekar", "ekadh", "acer", "एकड़", "एकड", "एकड़"],
    },
    "bigha_pucca": {
        "to_ha": 0.252929,
        "label_hi": "पक्का बीघा",
        "aliases": [
            "bigha",
            "bighe",
            "beegha",
            "beeghe",
            "bega",
            "vigha",
            "pucca bigha",
            "pakka bigha",
            "बीघा",
            "बीघे",
            "बिघा",
            "पक्का बीघा",
        ],
    },
    "bigha_kaccha": {
        "to_ha": 0.101171,
        "label_hi": "कच्चा बीघा",
        "aliases": ["kaccha bigha", "kachcha bigha", "kacha bigha", "कच्चा बीघा"],
    },
    "kattha": {
        "to_ha": 0.012646,
        "label_hi": "कट्ठा",
        "aliases": ["kattha", "katha", "kattah", "cuttha", "कट्ठा", "कठ्ठा", "कठा"],
    },
    "biswa": {
        "to_ha": 0.012646,
        "label_hi": "बिस्वा",
        "aliases": ["biswa", "bisva", "bissa", "बिस्वा", "बिस्सा"],
    },
    "gunta": {
        "to_ha": 0.010117,
        "label_hi": "गुंठा",
        "aliases": ["gunta", "guntha", "गुंठा", "गुन्ठा"],
    },
    "decimal": {
        "to_ha": 0.004047,
        "label_hi": "डिसमिल",
        "aliases": ["decimal", "dismil", "dismal", "cent", "cents", "डिसमिल", "सेंट"],
    },
}

AGRI_INPUT_TERMS: dict[str, dict] = {
    "Urea": {"category": "fertilizer", "aliases": ["urea", "yuria", "yuriya", "uria", "यूरिया", "यूरीया"]},
    "DAP": {"category": "fertilizer", "aliases": ["dap", "di ammonium", "di-ammonium", "डी.ए.पी", "डीएपी", "डी ए पी"]},
    "MOP": {"category": "fertilizer", "aliases": ["mop", "potash", "muriate of potash", "पोटाश", "एमओपी"]},
    "SSP": {"category": "fertilizer", "aliases": ["ssp", "single super phosphate", "सुपर फास्फेट", "एसएसपी"]},
    "Nano Urea": {"category": "fertilizer", "aliases": ["nano urea", "nano yuria", "नैनो यूरिया"]},
    "Zinc Sulphate": {
        "category": "micronutrient",
        "aliases": ["zinc sulphate", "zinc sulfate", "jink", "zinc", "जिंक", "जिंक सल्फेट"],
    },
    "Ferrous Sulphate": {
        "category": "micronutrient",
        "aliases": ["ferrous sulphate", "iron", "feso4", "फेरस सल्फेट", "आयरन"],
    },
    "Vermicompost": {
        "category": "bio_input",
        "aliases": ["vermicompost", "vermi compost", "kechua khad", "वर्मीकम्पोस्ट", "केंचुआ खाद"],
    },
    "Jeevamrut": {"category": "bio_input", "aliases": ["jeevamrut", "jeevamrit", "jivamrit", "जीवामृत"]},
    "Neemastra": {"category": "bio_input", "aliases": ["neemastra", "neem oil", "nimastra", "नीमास्त्र", "नीम तेल"]},
    "Trichoderma": {"category": "bio_input", "aliases": ["trichoderma", "tricoderma", "ट्राइकोडर्मा"]},
    "Khaira Disease": {"category": "symptom", "aliases": ["khaira", "khaira rog", "खैरा", "खैरा रोग"]},
    "Yellow Rust": {
        "category": "symptom",
        "aliases": ["peela ratua", "pila ratua", "yellow rust", "ratua", "पीला रतुआ", "रतुआ"],
    },
    "Aphid (Mahu)": {"category": "symptom", "aliases": ["mahu", "chepa", "aphid", "tela", "माहू", "चेपा"]},
    "Wilt (Ukatha)": {"category": "symptom", "aliases": ["ukatha", "uktha", "wilt", "उकठा"]},
    "Red Rot": {"category": "symptom", "aliases": ["lal sadan", "red rot", "लाल सड़न"]},
}

# Popular district spelling variations / phonetic ASR corruptions mapped to canonical dataset districts
DISTRICT_POPULAR_ALIASES: dict[str, str] = {
    "banaras": "Varanasi",
    "varansi": "Varanasi",
    "kashi": "Varanasi",
    "वाराणसी": "Varanasi",
    "बनारस": "Varanasi",
    "lakhnow": "Lucknow",
    "luckhnow": "Lucknow",
    "लखनऊ": "Lucknow",
    "ludiana": "Ludhiana",
    "loodhiana": "Ludhiana",
    "लुधियाना": "Ludhiana",
    "gajipur": "Ghazipur",
    "gazipur": "Ghazipur",
    "गाजीपुर": "Ghazipur",
    "indore": "Indore",
    "indor": "Indore",
    "इंदौर": "Indore",
    "patna": "Patna",
    "पटना": "Patna",
    "pune": "Pune",
    "poona": "Pune",
    "पुणे": "Pune",
    "nashik": "Nashik",
    "nasik": "Nashik",
    "नाशिक": "Nashik",
    "akola": "Akola",
    "अकोला": "Akola",
    "amravti": "Amravati",
    "अमरावती": "Amravati",
    "meerut": "Meerut",
    "merath": "Meerut",
    "मेरठ": "Meerut",
    "jaipur": "Jaipur",
    "jaypur": "Jaipur",
    "जयपुर": "Jaipur",
    "bhopal": "Bhopal",
    "भोपाल": "Bhopal",
    "carnal": "Karnal",
    "karnal": "Karnal",
    "करनाल": "Karnal",
    "hisar": "Hisar",
    "hissar": "Hisar",
    "हिसार": "Hisar",
    "anand": "Anand",
    "आनंद": "Anand",
    "gorakhpur": "Gorakhpur",
    "गोरखपुर": "Gorakhpur",
    "kanpur": "Kanpur Nagar",
    "कानपुर": "Kanpur Nagar",
    "prayagraj": "Prayagraj",
    "allahabad": "Prayagraj",
    "प्रयागराज": "Prayagraj",
    "nagpur": "Nagpur",
    "नागपुर": "Nagpur",
    "muzaffarpur": "Muzaffarpur",
    "मुजफ्फरपुर": "Muzaffarpur",
    "guntur": "Guntur",
    "गुंटूर": "Guntur",
}


def load_districts_from_csv(csv_path: Path) -> list[dict]:
    """Load distinct normalized district metadata from CropDataset-Enhanced.csv."""
    seen: dict[str, dict] = {}
    with csv_path.open("r", encoding="utf-8", errors="ignore") as f:
        reader = csv.DictReader(f)
        for row in reader:
            raw_addr = normalize_digits_and_space(row.get("Address", ""))
            region = normalize_digits_and_space(row.get("Region", ""))
            if not raw_addr:
                continue
            # Address formats include 'Varanasi' or 'Beed, Maharashtra'
            clean_name = raw_addr.split(",")[0].strip()
            key = clean_name.lower()
            if key in seen:
                continue
            try:
                lat = float(row.get("Latitude", 0.0) or 0.0)
                lon = float(row.get("Longitude", 0.0) or 0.0)
            except ValueError:
                lat, lon = 0.0, 0.0
            seen[key] = {
                "name": clean_name,
                "region": region,
                "lat": round(lat, 5),
                "lon": round(lon, 5),
                "skeleton": indic_phonetic_skeleton(clean_name),
            }
    return sorted(seen.values(), key=lambda x: x["name"])


def build_lexicon_bundle() -> dict:
    """Assemble and serialize the full Indic Phonetic Glossary & Entity Repair lexicon."""
    csv_path = ROOT / "data" / "CropDataset-Enhanced.csv"
    districts = load_districts_from_csv(csv_path)

    phonetic_index: dict[str, list[dict]] = defaultdict(list)

    def _index_entry(surface: str, canonical: str, entity_type: str, extra: dict | None = None) -> None:
        skel = indic_phonetic_skeleton(surface)
        if not skel:
            return
        entry = {
            "surface": surface.lower(),
            "canonical": canonical,
            "entity_type": entity_type,
        }
        if extra:
            entry.update(extra)
        # Avoid exact duplicates under the same skeleton
        existing = phonetic_index[skel]
        if not any(e["surface"] == entry["surface"] and e["entity_type"] == entity_type for e in existing):
            existing.append(entry)

    # 1. Index crops
    for crop_id in CROPS:
        aliases = CROP_ALIASES.get(crop_id, [crop_id])
        for alias in aliases:
            _index_entry(alias, crop_id, "crop")

    # 2. Index land units
    for unit_id, meta in UNIT_CATALOG.items():
        for alias in meta["aliases"]:
            _index_entry(alias, unit_id, "unit", {"to_ha": meta["to_ha"]})

    # 3. Index certified varieties from seed store + baseline engine
    varieties: list[dict] = []
    for crop_id, items in CERTIFIED_VARIETIES_CATALOG.items():
        for item in items:
            code = item["name_en"].split("(")[0].strip()
            varieties.append({"code": code, "crop": crop_id, "full_name": item["name_en"]})
            _index_entry(code, code, "variety", {"crop": crop_id})
            compact = re.sub(r"[^a-zA-Z0-9]", "", code)
            _index_entry(compact, code, "variety", {"crop": crop_id})
    for zone_id, zdata in ZONES.items():
        for crop_id, vstr in zdata.get("varieties", {}).items():
            for part in [p.strip() for p in vstr.split("/")]:
                if part and part.lower() != "local check":
                    _index_entry(part, part, "variety", {"crop": crop_id, "zone": zone_id})

    # 4. Index fertilizers, bio-inputs, and symptoms
    for canonical, meta in AGRI_INPUT_TERMS.items():
        for alias in meta["aliases"]:
            _index_entry(alias, canonical, meta["category"])
    for crop_id, spec in ORGANIC_INPUT_SPECS.items():
        bio = spec.get("bio_control", "").split("(")[0].strip()
        if bio:
            _index_entry(bio, bio, "bio_input", {"crop": crop_id})

    # 5. Index all 695+ districts + phonetic spelling aliases
    for d in districts:
        _index_entry(d["name"], d["name"], "district", {"region": d["region"], "lat": d["lat"], "lon": d["lon"]})
    dist_lookup = {d["name"].lower(): d for d in districts}
    for alias, target in DISTRICT_POPULAR_ALIASES.items():
        meta = dist_lookup.get(target.lower(), {})
        extra = {"region": meta.get("region", ""), "lat": meta.get("lat", 0.0), "lon": meta.get("lon", 0.0)}
        _index_entry(alias, target, "district", extra)

    # Whisper context bias dictionary string (~1200 chars, stays well inside Whisper 224-token prompt cap)
    prompt_terms = [
        "KhetSathi",
        "KVK",
        "Soil Health Card",
        "NPK",
        "Urea",
        "DAP",
        "MOP",
        "SSP",
        "Nano Urea",
        "Zinc Sulphate",
        "Ferrous Sulphate",
        "Vermicompost",
        "Jeevamrut",
        "Beejamrit",
        "Neemastra",
        "Trichoderma",
        "Wheat",
        "Paddy",
        "Dhan",
        "Gehu",
        "Sarson",
        "Mustard",
        "Maize",
        "Makka",
        "Gram",
        "Chana",
        "Sugarcane",
        "Ganna",
        "HD-2967",
        "DBW-187",
        "PBW-826",
        "PR-126",
        "Pusa Basmati 1121",
        "Co-0238",
        "JG-11",
        "RH-749",
        "Bigha",
        "Acre",
        "Hectare",
        "Kattha",
        "Biswa",
        "Mandi",
        "e-NAM",
        "MSP",
        "Khaira",
        "Peela Ratua",
        "Mahu",
        "Ukatha",
        "Sundi",
        "Varanasi",
        "Lucknow",
        "Ludhiana",
        "Karnal",
        "Indore",
        "Patna",
        "Akola",
        "Pune",
    ]
    whisper_prompt = (
        "Indian agriculture voice advisory in Hindi, Hinglish, Marathi, Punjabi, Bengali, English. "
        "Domain glossary: " + ", ".join(prompt_terms) + "."
    )

    bundle = {
        "version": "1.0.0",
        "district_count": len(districts),
        "skeleton_bucket_count": len(phonetic_index),
        "whisper_bias_prompt": whisper_prompt,
        "crops": CROP_ALIASES,
        "units": UNIT_CATALOG,
        "agri_terms": AGRI_INPUT_TERMS,
        "varieties": varieties,
        "districts": districts,
        "district_aliases": DISTRICT_POPULAR_ALIASES,
        "phonetic_index": dict(phonetic_index),
    }
    return bundle


def main() -> None:
    artifacts_dir = ROOT / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    out_path = artifacts_dir / "voice_lexicon_trie.json"
    bundle = build_lexicon_bundle()
    out_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"Built {out_path} -> districts={bundle['district_count']}, phonetic_buckets={bundle['skeleton_bucket_count']}"
    )


if __name__ == "__main__":
    main()
