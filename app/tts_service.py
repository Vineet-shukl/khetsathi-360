"""
app/tts_service.py — Zero-Cost Neural Text-to-Speech Engine for KhetSathi 360.

Provides studio-grade neural voice synthesis in Hindi (hi-IN), Indian English (en-IN),
and regional Indian languages using Microsoft Edge Neural TTS (edge-tts), paired with an
agronomic pronunciation normalizer so abbreviated units (ha, kg/ha, qtl, g/L, °C, DAP)
are spoken naturally (e.g. "hectare", "kilograms per hectare", "हेक्टेयर").
"""

import io
import logging
import re

logger = logging.getLogger(__name__)

# Default Neural Voices across Indian Languages (verified via edge-tts)
VOICE_MAP = {
    "hi": "hi-IN-SwaraNeural",  # Hindi female
    "hi-male": "hi-IN-MadhurNeural",  # Hindi male
    "en": "en-IN-NeerjaNeural",  # Indian English female
    "en-male": "en-IN-PrabhatNeural",  # Indian English male
    "mr": "mr-IN-AarohiNeural",  # Marathi female
    "bn": "bn-IN-TanishaaNeural",  # Bengali female
    "gu": "gu-IN-DhwaniNeural",  # Gujarati female
    "kn": "kn-IN-SapnaNeural",  # Kannada female
    "ml": "ml-IN-SobhanaNeural",  # Malayalam female
    "ta": "ta-IN-PallaviNeural",  # Tamil female
    "te": "te-IN-ShrutiNeural",  # Telugu female
    "pa": "hi-IN-SwaraNeural",  # Punjabi fallback (closest Indo-Aryan neural voice)
}

_DEVANAGARI_VOICE_LANGS = {"hi", "hi-male", "mr", "pa"}

_HI_ACRONYMS: dict[str, str] = {
    "NPK": "एन पी के",
    "DAP": "डी ए पी",
    "MOP": "एम ओ पी",
    "SSP": "एस एस पी",
    "TSP": "टी एस पी",
    "MSP": "एम एस पी",
    "FPO": "एफ पी ओ",
    "KVK": "के वी के",
    "SHC": "मृदा स्वास्थ्य कार्ड",
    "PKVY": "पी के वी वाई",
    "ICAR": "आई सी ए आर",
    "FYM": "गोबर की खाद",
    "EC": "ई सी",
    "OC": "ऑर्गेनिक कार्बन",
}

_EN_ACRONYMS: dict[str, str] = {
    "NPK": "N P K",
    "DAP": "D A P",
    "MOP": "M O P",
    "SSP": "S S P",
    "TSP": "T S P",
    "MSP": "M S P",
    "FPO": "F P O",
    "KVK": "K V K",
    "SHC": "Soil Health Card",
    "PKVY": "P K V Y",
    "ICAR": "I C A R",
    "FYM": "farmyard manure",
    "EC": "E C",
    "OC": "organic carbon",
}


def _hectare_word(num_str: str | None, use_hi: bool) -> str:
    if use_hi:
        return "हेक्टेयर"
    if num_str:
        try:
            if float(num_str) > 1.0 + 1e-6:
                return "hectares"
        except ValueError:
            pass
    return "hectare"


def prepare_spoken_text(text: str, lang: str = "hi") -> str:
    """
    Expand agricultural units, currency/weather symbols, and technical acronyms
    into natural spoken pronunciation so TTS never reads 'ha' as 'हा'.
    """
    cleaned = str(text or "").strip()
    if not cleaned:
        return ""

    base_lang = (lang or "hi").lower().split("-")[0]
    use_hi = (lang or "hi").lower() in _DEVANAGARI_VOICE_LANGS or base_lang in {"hi", "mr", "pa"}
    # Keep Devanagari expansions when Hindi characters dominate an unlisted lang parameter
    if base_lang == "en":
        use_hi = False

    # Strip raw Markdown symbols & turn visual bullets/arrows into gentle speech pauses
    cleaned = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"[*_`#]+", "", cleaned)
    cleaned = cleaned.replace("→", ", ").replace("->", ", ")
    cleaned = re.sub(r"\s*[·•|]\s*", ", ", cleaned)

    # Remove Indian/international grouping commas inside multi-digit numbers (2,425 -> 2425, 1,20,000 -> 120000)
    prev = None
    while prev != cleaned:
        prev = cleaned
        cleaned = re.sub(r"(?<=\d),(?=\d{2,3}(?:,|\b))", "", cleaned)

    # Smooth multi-group helpline / phone numbers like 1800-180-1551
    cleaned = re.sub(r"\b(\d{3,4})-(\d{3,4})-(\d{3,5})\b", r"\1, \2, \3", cleaned)

    # Compound agricultural rate units FIRST (before standalone components)
    cleaned = re.sub(
        r"\b(?:kg|kgs|kilo)\s*/\s*ha(?![A-Za-z])",
        " किलोग्राम प्रति हेक्टेयर" if use_hi else " kilograms per hectare",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"किग्रा\.?\s*/\s*(?:हे\.?|हेक्टेयर)",
        " किलोग्राम प्रति हेक्टेयर",
        cleaned,
    )
    cleaned = re.sub(
        r"\b(?:mt|t|tons?|tonnes?)\s*/\s*ha(?![A-Za-z])",
        " टन प्रति हेक्टेयर" if use_hi else " tonnes per hectare",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\b(?:q|qt|qtl)\s*/\s*ha(?![A-Za-z])",
        " क्विंटल प्रति हेक्टेयर" if use_hi else " quintals per hectare",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\bbags?\s*/\s*ha(?![A-Za-z])",
        " बोरी प्रति हेक्टेयर" if use_hi else " bags per hectare",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\b(?:gm?|grams?)\s*/\s*[Ll](?![A-Za-z])",
        " ग्राम प्रति लीटर" if use_hi else " grams per liter",
        cleaned,
    )
    cleaned = re.sub(r"ग्राम\s*/\s*ली(?:टर|\.)?", " ग्राम प्रति लीटर", cleaned)
    cleaned = re.sub(
        r"\b(?:ml|mL)\s*/\s*[Ll](?![A-Za-z])",
        " मिलीलीटर प्रति लीटर" if use_hi else " milliliters per liter",
        cleaned,
    )
    cleaned = re.sub(r"मिली\.?\s*/\s*ली(?:टर|\.)?", " मिलीलीटर प्रति लीटर", cleaned)
    cleaned = re.sub(
        r"\bmg\s*/\s*kg(?![A-Za-z])",
        " मिलीग्राम प्रति किलोग्राम" if use_hi else " milligrams per kilogram",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\bmg\s*/\s*[Ll](?![A-Za-z])",
        " मिलीग्राम प्रति लीटर" if use_hi else " milligrams per liter",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\bdS\s*/\s*m\b",
        " डेसी सीमेंस प्रति मीटर" if use_hi else " deci-Siemens per meter",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\bkm\s*/\s*h(?:r|rs)?\b|\bkmph\b",
        " किलोमीटर प्रति घंटा" if use_hi else " kilometers per hour",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"किमी\s*/\s*घंटा", " किलोमीटर प्रति घंटा", cleaned)

    # Generic per-unit slashes (/ha, /q, /qtl, /kg, /acre, /bigha, /L)
    per_map = {
        "ha": "हेक्टेयर" if use_hi else "hectare",
        "hectare": "हेक्टेयर" if use_hi else "hectare",
        "hectares": "हेक्टेयर" if use_hi else "hectare",
        "q": "क्विंटल" if use_hi else "quintal",
        "qt": "क्विंटल" if use_hi else "quintal",
        "qtl": "क्विंटल" if use_hi else "quintal",
        "kg": "किलोग्राम" if use_hi else "kilogram",
        "gm": "ग्राम" if use_hi else "gram",
        "g": "ग्राम" if use_hi else "gram",
        "ml": "मिलीलीटर" if use_hi else "milliliter",
        "l": "लीटर" if use_hi else "liter",
        "ltr": "लीटर" if use_hi else "liter",
        "acre": "एकड़" if use_hi else "acre",
        "bigha": "बीघा" if use_hi else "bigha",
        "bag": "बोरी" if use_hi else "bag",
        "day": "दिन" if use_hi else "day",
        "month": "महीना" if use_hi else "month",
        "yr": "वर्ष" if use_hi else "year",
        "year": "वर्ष" if use_hi else "year",
    }
    per_prefix = " प्रति " if use_hi else " per "

    def _replace_slash_unit(match: re.Match[str]) -> str:
        unit_key = match.group(1).lower().rstrip(".")
        return f"{per_prefix}{per_map.get(unit_key, unit_key)}"

    cleaned = re.sub(
        r"\s*/\s*(ha|hectares?|qtl|qt|q|kg|gm|g|ml|ltr|l|acre|bigha|bag|day|month|yr|year)(?![A-Za-z])",
        _replace_slash_unit,
        cleaned,
        flags=re.IGNORECASE,
    )

    # Currency: move rupee symbol after numeric amount so neural voices read "2425 rupees" / "2425 रुपये"
    cleaned = re.sub(
        r"(?:₹|\bRs\.?|\bINR)\s*(\d+(?:\.\d+)?)",
        lambda m: f"{m.group(1)} रुपये" if use_hi else f"{m.group(1)} rupees",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = cleaned.replace("₹", " रुपये " if use_hi else " rupees ")

    # Temperature, percent, and Hindi period abbreviations
    cleaned = re.sub(
        r"°\s*[Cc]\b|℃",
        " डिग्री सेल्सियस" if use_hi else " degrees Celsius",
        cleaned,
    )
    cleaned = re.sub(
        r"(\d+(?:\.\d+)?)\s*%",
        lambda m: f"{m.group(1)} प्रतिशत" if use_hi else f"{m.group(1)} percent",
        cleaned,
    )
    cleaned = re.sub(r"किग्रा\.?", "किलोग्राम", cleaned)
    cleaned = re.sub(r"(?<![\u0900-\u097f])हे\.(?!\w)", "हेक्टेयर", cleaned)
    cleaned = re.sub(r"क्विं\.?", "क्विंटल", cleaned)
    cleaned = re.sub(r"मिमी\.?", "मिलीमीटर", cleaned)
    cleaned = re.sub(r"किमी\.?", "किलोमीटर", cleaned)

    # Standalone 'ha' after numbers, 'per ha', or standalone lowercase 'ha' (never touches 'has'/'had'/'bigha')
    cleaned = re.sub(
        r"(\d+(?:\.\d+)?)\s*[Hh][Aa](?![A-Za-z])",
        lambda m: f"{m.group(1)} {_hectare_word(m.group(1), use_hi)}",
        cleaned,
    )
    cleaned = re.sub(
        r"\bper\s+[Hh][Aa](?![A-Za-z])",
        "प्रति हेक्टेयर" if use_hi else "per hectare",
        cleaned,
    )
    cleaned = re.sub(
        r"(?<![A-Za-z])ha(?![A-Za-z])",
        "हेक्टेयर" if use_hi else "hectare",
        cleaned,
    )

    # Number-attached units (preserve trailing sentence punctuation and avoid collisions like '5G')
    cleaned = re.sub(
        r"(\d+(?:\.\d+)?)\s*(?:qtl|QTL|qt|q)(?![A-Za-z])",
        lambda m: f"{m.group(1)} क्विंटल" if use_hi else f"{m.group(1)} quintal",
        cleaned,
    )
    cleaned = re.sub(r"\bqtl(?![A-Za-z])", "क्विंटल" if use_hi else "quintal", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(
        r"(\d+(?:\.\d+)?)\s*kgs?(?![A-Za-z])",
        lambda m: f"{m.group(1)} किलोग्राम" if use_hi else f"{m.group(1)} kilograms",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"(\d+(?:\.\d+)?)\s*(?:gm|g)(?![A-Za-z])",
        lambda m: f"{m.group(1)} ग्राम" if use_hi else f"{m.group(1)} grams",
        cleaned,
    )
    cleaned = re.sub(
        r"(\d+(?:\.\d+)?)\s*ml(?![A-Za-z])",
        lambda m: f"{m.group(1)} मिलीलीटर" if use_hi else f"{m.group(1)} milliliters",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"(\d+(?:\.\d+)?)\s*(?:ltr|L)(?![A-Za-z])",
        lambda m: f"{m.group(1)} लीटर" if use_hi else f"{m.group(1)} liters",
        cleaned,
    )
    cleaned = re.sub(
        r"(\d+(?:\.\d+)?)\s*mm(?![A-Za-z])",
        lambda m: f"{m.group(1)} मिलीमीटर" if use_hi else f"{m.group(1)} millimeters",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"(\d+(?:\.\d+)?)\s*cm(?![A-Za-z])",
        lambda m: f"{m.group(1)} सेंटीमीटर" if use_hi else f"{m.group(1)} centimeters",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"(\d+(?:\.\d+)?)\s*km(?![A-Za-z])",
        lambda m: f"{m.group(1)} किलोमीटर" if use_hi else f"{m.group(1)} kilometers",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"(\d+(?:\.\d+)?)\s*ac(?![A-Za-z])",
        lambda m: f"{m.group(1)} एकड़" if use_hi else f"{m.group(1)} acre",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"(\d+(?:\.\d+)?)\s*ppm\b",
        lambda m: f"{m.group(1)} पार्ट्स पर मिलियन" if use_hi else f"{m.group(1)} parts per million",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"(\d+(?:\.\d+)?)\s*hrs?\b",
        lambda m: f"{m.group(1)} घंटे" if use_hi else f"{m.group(1)} hours",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\bapprox\.?(?![A-Za-z])",
        "लगभग" if use_hi else "approximately",
        cleaned,
        flags=re.IGNORECASE,
    )

    # Numeric ranges like 2-3 or 15–20 (safely excluding YYYY-MM-DD / hyphenated phones)
    cleaned = re.sub(
        r"(?<!-)\b(\d{1,3}(?:\.\d+)?)\s*[–—-]\s*(\d{1,3}(?:\.\d+)?)\b(?!-)",
        lambda m: f"{m.group(1)} से {m.group(2)}" if use_hi else f"{m.group(1)} to {m.group(2)}",
        cleaned,
    )

    # Chemical notations & brand stress
    cleaned = re.sub(r"(?<![A-Za-z])N[-\s]+P[-\s]+K(?![A-Za-z])", _HI_ACRONYMS["NPK"] if use_hi else "N P K", cleaned)
    cleaned = re.sub(r"(?<![A-Za-z])pH(?![A-Za-z])", "पी एच" if use_hi else "p H", cleaned)
    cleaned = re.sub(r"(?<![A-Za-z])ZnSO4(?![A-Za-z])", "जिंक सल्फेट" if use_hi else "Zinc Sulphate", cleaned)
    cleaned = re.sub(r"(?<![A-Za-z])CO2(?![A-Za-z])", "सी ओ 2" if use_hi else "C O 2", cleaned)
    cleaned = re.sub(
        r"(?<![A-Za-z])PM-KISAN(?![A-Za-z])", "पी एम किसान" if use_hi else "P M Kisan", cleaned, flags=re.I
    )

    acro_table = _HI_ACRONYMS if use_hi else _EN_ACRONYMS
    for acro, spoken_acro in acro_table.items():
        cleaned = re.sub(rf"(?<![A-Za-z]){re.escape(acro)}(?![A-Za-z])", spoken_acro, cleaned)

    cleaned = re.sub(
        r"(?<![A-Za-z])KhetMitra(?![A-Za-z])",
        "खेतमित्र" if use_hi else "Khet Mitra",
        cleaned,
    )

    # Collapse redundant spaces/commas for crisp cadence
    cleaned = re.sub(r"\s{2,}", " ", cleaned).replace(" ,", ",").strip()
    return cleaned


async def synthesize_neural_speech(text: str, lang: str = "hi", voice: str | None = None) -> bytes:
    """
    Synthesize spoken advisory text into MP3 audio bytes using edge-tts.
    Automatically normalizes abbreviated farming units and symbols before synthesis.
    """
    cleaned_text = prepare_spoken_text(text, lang=lang)
    if not cleaned_text:
        raise ValueError("Text for speech synthesis cannot be empty.")

    # Limit text length to prevent abuse (up to 2000 characters per request)
    cleaned_text = cleaned_text[:2000]

    selected_voice = voice or VOICE_MAP.get(lang.lower(), "hi-IN-SwaraNeural")

    try:
        import edge_tts

        communicate = edge_tts.Communicate(text=cleaned_text, voice=selected_voice, rate="+0%", volume="+0%")
        audio_buffer = io.BytesIO()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_buffer.write(chunk["data"])

        audio_bytes = audio_buffer.getvalue()
        if not audio_bytes:
            raise RuntimeError("Audio synthesis returned empty buffer.")
        return audio_bytes
    except Exception as e:
        logger.error("Neural TTS synthesis error with voice '%s': %s", selected_voice, e)
        raise RuntimeError(f"Speech synthesis failed: {e}") from e
