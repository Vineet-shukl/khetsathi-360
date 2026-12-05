"""
app/voice_features.py — Shared Text Normalization, Phonetic Keying, and Pure-NumPy TF-IDF Vectorizer.

Guarantees ZERO train-serve skew between ml_pipeline/ training scripts and runtime
NLU inference inside app/voice_nlu_service.py while keeping production dependencies
strictly pure stdlib + numpy.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

import numpy as np

# Spoken Hindi / Hinglish / Regional number tokens mapped to numeric floats
SPOKEN_NUMBER_WORDS: dict[str, float] = {
    "aadha": 0.5,
    "adha": 0.5,
    "half": 0.5,
    "आधा": 0.5,
    "dedh": 1.5,
    "डेढ़": 1.5,
    "dhai": 2.5,
    "ढाई": 2.5,
    "ek": 1.0,
    "one": 1.0,
    "एक": 1.0,
    "do": 2.0,
    "two": 2.0,
    "दो": 2.0,
    "teen": 3.0,
    "tin": 3.0,
    "three": 3.0,
    "तीन": 3.0,
    "char": 4.0,
    "chaar": 4.0,
    "four": 4.0,
    "चार": 4.0,
    "panch": 5.0,
    "paanch": 5.0,
    "five": 5.0,
    "पांच": 5.0,
    "पाँच": 5.0,
    "chhah": 6.0,
    "chhe": 6.0,
    "six": 6.0,
    "छह": 6.0,
    "साढ़े": 0.5,
    "saat": 7.0,
    "seven": 7.0,
    "सात": 7.0,
    "aath": 8.0,
    "eight": 8.0,
    "आठ": 8.0,
    "nau": 9.0,
    "nine": 9.0,
    "नौ": 9.0,
    "das": 10.0,
    "ten": 10.0,
    "दस": 10.0,
    "pandrah": 15.0,
    "पंद्रह": 15.0,
    "bees": 20.0,
    "बीस": 20.0,
}

# Rural conversational fillers to prune (Wispr Flow Stage-3 cleaning)
# Note: Use explicit whitespace/punctuation boundaries instead of \b because Python stdlib re
# treats Devanagari matra combining signs (ा, े, ी, ू) as non-\w characters.
FILLER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:^|(?<=\s))(?:uh+|um+|hmm+|err+|arre+|arre\s+bhaiya|haan\s+bhaiya|dekho\s+bhaiya|vo\s+kya\s+bolte\s+hain)(?=\s|$|[,.।!?])",
        re.I,
    ),
    re.compile(r"(?:^|(?<=\s))(?:अरे\s+भैया|हाँ\s+भैया|वो\s+क्या\s+बोलते\s+हैं|मतलब\s+कि|सुनो\s+भाई)(?=\s|$|[,.।!?])"),
)

# Mid-sentence self-correction markers ("teen nahi char bigha" -> keep later correction)
SELF_CORRECTION_RE = re.compile(
    r"(?:^|\s)([^\s,।!?]+(?:\s+[^\s,।!?]+){0,2})\s+(?:nahi|naa|nahin|sorry|wait|actually|नहीं|सॉरी|माफ\s+कीजिए)\s+([^\s,।!?]+)",
    re.IGNORECASE,
)

# Minimal Devanagari/Indic -> Latin phonetic transliteration for unified matching
_INDIC_TO_LATIN_MAP: dict[str, str] = {
    "अ": "a",
    "आ": "a",
    "इ": "i",
    "ई": "i",
    "उ": "u",
    "ऊ": "u",
    "ए": "e",
    "ऐ": "ai",
    "ओ": "o",
    "औ": "au",
    "क": "k",
    "ख": "kh",
    "ग": "g",
    "घ": "gh",
    "च": "ch",
    "छ": "ch",
    "ज": "j",
    "झ": "jh",
    "ट": "t",
    "ठ": "th",
    "ड": "d",
    "ढ": "dh",
    "ण": "n",
    "त": "t",
    "थ": "th",
    "द": "d",
    "ध": "dh",
    "न": "n",
    "प": "p",
    "फ": "ph",
    "ब": "b",
    "भ": "bh",
    "म": "m",
    "य": "y",
    "र": "r",
    "ल": "l",
    "व": "v",
    "श": "sh",
    "ष": "sh",
    "स": "s",
    "ह": "h",
    "ड़": "d",
    "ढ़": "dh",
    "ज़": "j",
    "फ़": "f",
    "ा": "a",
    "ि": "i",
    "ी": "i",
    "ु": "u",
    "ू": "u",
    "े": "e",
    "ै": "ai",
    "ो": "o",
    "ौ": "au",
    "ं": "n",
    "ँ": "n",
    "्": "",
    "ृ": "ri",
}


def normalize_digits_and_space(text: str) -> str:
    """Convert regional Unicode digits (e.g. ३) to ASCII and collapse whitespace."""
    norm = unicodedata.normalize("NFKC", str(text or ""))
    out = []
    for ch in norm:
        if ch.isdigit() and not ch.isascii():
            out.append(str(unicodedata.digit(ch)))
        else:
            out.append(ch)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def indic_phonetic_skeleton(token: str) -> str:
    """
    Compute consonant-centric Indic phonetic key (Wispr Flow Style Glossary Hashing).
    Maps Hinglish/Devanagari phonetic equivalents (`yuria`/`urea`, `beegha`/`bigha`, `gajipur`/`ghazipur`)
    to overlapping skeletons for high-recall fuzzy repair.
    """
    raw = normalize_digits_and_space(token).lower()
    latin_chars = [_INDIC_TO_LATIN_MAP.get(ch, ch) for ch in raw]
    s = "".join(latin_chars)
    s = re.sub(r"[^a-z0-9]", "", s)
    if not s:
        return ""
    # Fold common Indic ASR confusions
    s = (
        s.replace("ph", "f")
        .replace("bh", "b")
        .replace("dh", "d")
        .replace("gh", "g")
        .replace("kh", "k")
        .replace("th", "t")
        .replace("sh", "s")
        .replace("chh", "ch")
        .replace("z", "j")
        .replace("w", "v")
        .replace("ee", "i")
        .replace("oo", "u")
        .replace("aa", "a")
        .replace("q", "k")
    )
    # Collapse consecutive duplicate chars and retain leading vowel + consonant skeleton
    dedup = re.sub(r"(.)\1+", r"\1", s)
    if len(dedup) <= 2:
        return dedup
    head = dedup[0]
    tail = re.sub(r"[aeiou]", "", dedup[1:])
    return (head + tail)[:8]


def jaro_winkler(s1: str, s2: str) -> float:
    """Deterministic Jaro-Winkler string similarity [0.0, 1.0]."""
    if s1 == s2:
        return 1.0
    len1, len2 = len(s1), len(s2)
    if len1 == 0 or len2 == 0:
        return 0.0
    match_dist = max(0, max(len1, len2) // 2 - 1)
    s1_matches = [False] * len1
    s2_matches = [False] * len2
    matches = 0
    for i in range(len1):
        start = max(0, i - match_dist)
        end = min(i + match_dist + 1, len2)
        for j in range(start, end):
            if not s2_matches[j] and s1[i] == s2[j]:
                s1_matches[i] = True
                s2_matches[j] = True
                matches += 1
                break
    if matches == 0:
        return 0.0
    t = 0
    k = 0
    for i in range(len1):
        if s1_matches[i]:
            while not s2_matches[k]:
                k += 1
            if s1[i] != s2[k]:
                t += 1
            k += 1
    transpositions = t / 2.0
    jaro = ((matches / len1) + (matches / len2) + ((matches - transpositions) / matches)) / 3.0
    prefix = 0
    for i in range(min(4, len1, len2)):
        if s1[i] == s2[i]:
            prefix += 1
        else:
            break
    return jaro + (prefix * 0.1 * (1.0 - jaro))


def clean_self_corrections_and_fillers(raw_text: str) -> str:
    """
    Stage-3 Wispr Flow cleaner:
    - normalizes Unicode digits
    - strips rural verbal fillers
    - resolves 'X nahi Y' / 'X नहीं Y' mid-utterance self-corrections to Y
    """
    cleaned = normalize_digits_and_space(raw_text)
    for pat in FILLER_PATTERNS:
        cleaned = pat.sub(" ", cleaned)
    # Iteratively collapse explicit 'X nahi Y' using whitespace-safe Devanagari + Latin boundaries
    for _ in range(3):
        m = re.search(
            r"(?:^|(?<=\s))(\d+(?:\.\d+)?|ek|do|teen|char|chaar|paanch|panch|aadha|dedh|dhai|wheat|gehun|dhan|rice|sarso|sarson|mustard|makka|maize|chana|gram|ganna|sugarcane|धान|गेहूं|गेहूँ|सरसों|चना|मक्का|गन्ना)\s+(?:nahi|naa|nahin|sorry|नहीं|सॉरी)\s+([^\s,।!?]+)",
            cleaned,
            flags=re.IGNORECASE,
        )
        if not m:
            break
        cleaned = cleaned[: m.start()] + m.group(2) + cleaned[m.end() :]
    return re.sub(r"\s+", " ", cleaned).strip(" ,।")


def extract_ngrams(text: str) -> list[str]:
    """Extract word 1-2 grams + character 3-4 grams supporting mixed Devanagari + Latin Hinglish."""
    norm = normalize_digits_and_space(text).lower()
    norm = re.sub(r"[^\w\s\u0900-\u097f]", " ", norm)
    tokens = [t for t in norm.split() if t]
    feats: list[str] = []
    # Word 1-grams and 2-grams
    for i, tok in enumerate(tokens):
        feats.append(f"w:{tok}")
        skel = indic_phonetic_skeleton(tok)
        if skel:
            feats.append(f"p:{skel}")
        if i + 1 < len(tokens):
            feats.append(f"w2:{tok}_{tokens[i + 1]}")
    # Character 3-grams and 4-grams (crucial for Indic suffix variation & ASR noise resilience)
    for tok in tokens:
        padded = f"<{tok}>"
        for n in (3, 4):
            if len(padded) >= n:
                for i in range(len(padded) - n + 1):
                    feats.append(f"c{n}:{padded[i : i + n]}")
    return feats


def vectorize_texts_tfidf(
    texts: list[str],
    vocab: dict[str, int],
    idf: np.ndarray,
) -> np.ndarray:
    """Transform text samples into L2-normalized TF-IDF dense feature matrix matching bundle vocab."""
    mat = np.zeros((len(texts), len(vocab)), dtype=np.float64)
    for row_idx, txt in enumerate(texts):
        counts = Counter(extract_ngrams(txt))
        for feat, cnt in counts.items():
            col = vocab.get(feat)
            if col is not None:
                mat[row_idx, col] = (1.0 + math.log(cnt)) * idf[col]
        norm = float(np.linalg.norm(mat[row_idx]))
        if norm > 1e-12:
            mat[row_idx] /= norm
    return mat
