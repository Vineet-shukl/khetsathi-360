"""
app/voice_nlu_service.py — Pure-NumPy Voice NLU, Phonetic Entity Repair & Symptom Triage Service.

Loads lightweight JSON artifacts built by ml_pipeline/:
- artifacts/voice_intent_bundle.json (ML #1: 10-intent classifier)
- artifacts/voice_lexicon_trie.json  (ML #2: 724-district + agri glossary phonetic index)
- artifacts/symptom_triage_bundle.json + data/symptom_knowledge_base.json (ML #3: symptom + SHC triage)
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import numpy as np

from app.contracts import SoilTestInput, VoiceEntityRepair
from app.land_area import normalize_area
from app.voice_features import (
    SPOKEN_NUMBER_WORDS,
    clean_self_corrections_and_fillers,
    indic_phonetic_skeleton,
    jaro_winkler,
    normalize_digits_and_space,
    vectorize_texts_tfidf,
)

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS_DIR = ROOT / "artifacts"
KB_PATH = ROOT / "data" / "symptom_knowledge_base.json"

# Common conversational Hindi/Hinglish/English words that must never fuzzy-match districts or varieties
NON_ENTITY_STOPWORDS: frozenset[str] = frozenset(
    {
        "mere",
        "mera",
        "meri",
        "mein",
        "me",
        "mai",
        "main",
        "hum",
        "aap",
        "ka",
        "ki",
        "ke",
        "ko",
        "se",
        "par",
        "pe",
        "kya",
        "kab",
        "kahan",
        "kaun",
        "kaise",
        "kitna",
        "kitni",
        "kitne",
        "hai",
        "hain",
        "ho",
        "hogi",
        "hoga",
        "hun",
        "hoon",
        "tha",
        "the",
        "thi",
        "dal",
        "dalen",
        "dalni",
        "dalun",
        "dalo",
        "de",
        "den",
        "do",
        "kar",
        "karo",
        "karen",
        "karna",
        "bata",
        "batao",
        "bataiye",
        "dikhao",
        "chahiye",
        "lagega",
        "lagegi",
        "lag",
        "gaya",
        "gayi",
        "pad",
        "rahi",
        "raha",
        "rahe",
        "aaj",
        "kal",
        "abhi",
        "nahi",
        "naa",
        "aur",
        "ya",
        "bhi",
        "khad",
        "paani",
        "pani",
        "sinchai",
        "fasal",
        "khet",
        "kheti",
        "bhav",
        "rate",
        "mandi",
        "beej",
        "dawa",
        "spray",
        "buvai",
        "katai",
        "rogi",
        "rog",
        "patti",
        "patte",
        "paudha",
        "what",
        "when",
        "where",
        "which",
        "how",
        "much",
        "many",
        "for",
        "from",
        "with",
        "this",
        "that",
        "and",
        "crop",
        "farm",
        "field",
        "soil",
        "today",
        "price",
        "seed",
        "rain",
        "pale",
        "yellow",
        "brown",
        "white",
        "black",
        "green",
        "red",
        "lower",
        "upper",
        "leaf",
        "leaves",
        "stem",
        "root",
        "rot",
        "spots",
        "spot",
        "rust",
        "wilt",
        "turn",
        "turning",
        "needed",
        "need",
        "safe",
        "check",
        "show",
        "tell",
        "best",
        "good",
        "high",
        "low",
        "water",
        "dry",
        "wet",
        "pest",
        "worm",
        "hole",
        "holes",
        "curl",
        "curling",
        "मेरे",
        "मेरा",
        "मेरी",
        "में",
        "मैं",
        "क्या",
        "कब",
        "कहाँ",
        "कौन",
        "कैसे",
        "कितना",
        "कितनी",
        "कितने",
        "है",
        "हैं",
        "होगी",
        "होगा",
        "दें",
        "डालें",
        "बताओ",
        "बताइए",
        "चाहिए",
        "लगेगा",
        "आज",
        "कल",
    }
)


def _softmax_1d(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits)
    exp_x = np.exp(shifted)
    return exp_x / np.sum(exp_x)


def _parse_spoken_quantity(prefix_tokens: list[str]) -> float | None:
    """Resolve digits or Indian spoken fraction/integer phrases immediately before a unit."""
    if not prefix_tokens:
        return None
    last = prefix_tokens[-1].lower()
    # Direct numeric float/int
    if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", last):
        return float(last)

    # Check single spoken number word
    if last in SPOKEN_NUMBER_WORDS and last != "साढ़े":
        val = SPOKEN_NUMBER_WORDS[last]
        # Handle "saade teen" (3.5) / "saade do" (2.5)
        if len(prefix_tokens) >= 2 and prefix_tokens[-2].lower() in {"saade", "sadhe", "साढ़े"}:
            return val + 0.5
        return val
    return None


class VoiceNLUService:
    """Thread-safe stateless inference service for KhetMitra NLU."""

    def __init__(
        self,
        intent_path: Path | None = None,
        lexicon_path: Path | None = None,
        symptom_path: Path | None = None,
        kb_path: Path | None = None,
    ) -> None:
        self.intent_path = intent_path or (ARTIFACTS_DIR / "voice_intent_bundle.json")
        self.lexicon_path = lexicon_path or (ARTIFACTS_DIR / "voice_lexicon_trie.json")
        self.symptom_path = symptom_path or (ARTIFACTS_DIR / "symptom_triage_bundle.json")
        self.kb_path = kb_path or KB_PATH

        self.intent_bundle = json.loads(self.intent_path.read_text(encoding="utf-8"))
        self.intent_labels: list[str] = self.intent_bundle["labels"]
        self.intent_vocab: dict[str, int] = self.intent_bundle["vocab"]
        self.intent_idf = np.array(self.intent_bundle["idf"], dtype=np.float64)
        self.intent_W = np.array(self.intent_bundle["weights"], dtype=np.float64)
        self.intent_b = np.array(self.intent_bundle["bias"], dtype=np.float64)

        self.lexicon = json.loads(self.lexicon_path.read_text(encoding="utf-8"))
        self.phonetic_index: dict[str, list[dict[str, Any]]] = self.lexicon["phonetic_index"]
        self.units_meta: dict[str, dict[str, Any]] = self.lexicon.get("units", {})
        self.whisper_prompt: str = self.lexicon.get("whisper_bias_prompt", "")

        self.symptom_bundle = json.loads(self.symptom_path.read_text(encoding="utf-8"))
        self.sym_labels: list[str] = self.symptom_bundle["labels"]
        self.sym_vocab: dict[str, int] = self.symptom_bundle["vocab"]
        self.sym_idf = np.array(self.symptom_bundle["idf"], dtype=np.float64)
        self.sym_W = np.array(self.symptom_bundle["weights"], dtype=np.float64)
        self.sym_b = np.array(self.symptom_bundle["bias"], dtype=np.float64)
        self.sym_shc_scale = float(self.symptom_bundle.get("shc_feature_scale", 0.22))
        self.kvk_min_conf = float(self.symptom_bundle.get("kvk_escalation_confidence_min", 0.70))

        self.kb = json.loads(self.kb_path.read_text(encoding="utf-8"))
        self.syndromes_by_id: dict[str, dict[str, Any]] = {s["id"]: s for s in self.kb["syndromes"]}
        self.kvk_helpline: str = self.kb.get("kvk_helpline", "1800-180-1551")

        # Fast unit alias lookup -> canonical unit
        self._unit_alias_to_id: dict[str, str] = {}
        for uid, umeta in self.units_meta.items():
            for alias in umeta.get("aliases", []):
                self._unit_alias_to_id[alias.lower()] = uid

    def repair_tokens_and_extract_slots(self, cleaned_text: str) -> tuple[str, list[VoiceEntityRepair], dict[str, Any]]:
        """
        Stage-3B Wispr Phonetic Entity Repair + deterministic slot extraction.
        Matches tokens and bigrams against ML #2 glossary index via phonetic skeleton + Jaro-Winkler.
        """
        tokens = re.findall(r"[^\s,।!?]+", normalize_digits_and_space(cleaned_text))
        repairs: list[VoiceEntityRepair] = []
        slots: dict[str, Any] = {}
        seen_repairs: set[tuple[str, str]] = set()
        repaired_tokens = list(tokens)

        priority = {
            "crop": 5,
            "district": 4,
            "fertilizer": 3,
            "micronutrient": 3,
            "bio_input": 3,
            "unit": 2,
            "variety": 2,
            "symptom": 1,
        }

        for idx, tok in enumerate(tokens):
            tok_l = tok.lower()
            if tok_l in NON_ENTITY_STOPWORDS or tok_l in SPOKEN_NUMBER_WORDS:
                continue
            # Match bigrams first for compound names like "peela ratua" / "nano urea" / "chhatrapati sambhaji"
            candidates_spans: list[tuple[str, str]] = []
            if idx + 1 < len(tokens):
                candidates_spans.append(("bigram", f"{tok_l} {tokens[idx + 1].lower()}"))
            candidates_spans.append(("unigram", tok_l))

            matched_best = None
            matched_sim = (0.0, 0, 0)
            for span_kind, phrase in candidates_spans:
                skel = indic_phonetic_skeleton(phrase)
                cands = self.phonetic_index.get(skel, [])
                if not cands:
                    continue
                for c in cands:
                    sim = jaro_winkler(phrase, c["surface"])
                    # Devanagari exact aliases match strictly (`sim == 1.0`) even when Latin Jaro differs
                    if phrase == c["surface"]:
                        sim = 1.0
                    min_thresh = 0.90 if c["entity_type"] == "district" else (0.90 if len(phrase) <= 3 else 0.78)
                    if sim >= min_thresh:
                        score = (sim, priority.get(c["entity_type"], 0), 1 if span_kind == "bigram" else 0)
                        if matched_best is None or score > matched_sim:
                            matched_best = c
                            matched_sim = score
                if matched_best is not None and span_kind == "bigram":
                    break

            if not matched_best:
                continue

            etype = matched_best["entity_type"]
            canonical = matched_best["canonical"]
            sim_val = round(float(matched_sim[0]), 3)

            if etype == "crop" and "crop" not in slots:
                slots["crop"] = canonical
            elif etype == "district" and "district" not in slots:
                slots["district"] = canonical
                slots["district_meta"] = {
                    "region": matched_best.get("region", ""),
                    "lat": matched_best.get("lat"),
                    "lon": matched_best.get("lon"),
                }
            elif etype in {"fertilizer", "micronutrient", "bio_input", "variety"}:
                slots.setdefault("inputs_mentioned", [])
                if canonical not in slots["inputs_mentioned"]:
                    slots["inputs_mentioned"].append(canonical)
                # Normalize noisy spelling in visible repaired text for key fertilizers
                if (
                    etype in {"fertilizer", "micronutrient", "bio_input"}
                    and tok_l != canonical.lower()
                    and not any("\u0900" <= ch <= "\u097f" for ch in tok)
                ):
                    repaired_tokens[idx] = canonical
            elif etype == "unit":
                qty = _parse_spoken_quantity(tokens[max(0, idx - 2) : idx])
                # A local-unit token is not a conversion factor. Explicit and
                # bare bigha must both wait for a known metric/acre total.
                unit_id = canonical
                if canonical == "bigha_pucca" and matched_best["surface"].lower() in {
                    "bigha",
                    "bighe",
                    "beegha",
                    "beeghe",
                    "bega",
                    "vigha",
                    "बीघा",
                    "बीघे",
                    "बिघा",
                }:
                    unit_id = "bigha_unspecified"
                    canonical = unit_id
                area, error = normalize_area(qty, unit_id)
                # A local unit mentioned without an adjacent quantity still
                # cannot be treated as a confirmed area by the cloud agent.
                if (qty is not None or error == "local") and "area_error" not in slots:
                    slots.update(area_qty=qty, area_unit=unit_id)
                    if error:
                        slots.pop("area_ha", None)
                        slots["area_error"] = error
                    else:
                        slots["area_ha"] = area

            key = (tok_l, canonical)
            if tok_l != canonical.lower() and key not in seen_repairs:
                seen_repairs.add(key)
                repairs.append(
                    VoiceEntityRepair(
                        raw_token=tok,
                        repaired_token=canonical,
                        entity_type=etype,
                        similarity=sim_val,
                    )
                )

        # Fallback explicit "<number> bigha/acre/ha" regex if token adjacency had punctuation
        if "area_ha" not in slots and "area_error" not in slots:
            m = re.search(
                r"(?<![\w.])([-+]?\d+(?:\.\d+)?)\s*(ha|hectares?|acres?|(?:kaccha|kachcha|kacha|pakka|pucca)\s+bigha|bigha|beegha|bighe|beeghe|kattha|biswa|gunta|कच्चा\s+बीघा|पक्का\s+बीघा|एकड़|बीघा|हेक्टेयर)(?![\w])",
                cleaned_text,
                re.IGNORECASE,
            )
            if m:
                qty = float(m.group(1))
                unit_key = self._unit_alias_to_id.get(m.group(2).lower(), m.group(2).lower())
                if unit_key == "bigha_pucca" and m.group(2).lower() in {"bigha", "bighe", "beegha", "beeghe", "बीघा"}:
                    unit_key = "bigha_unspecified"
                area, error = normalize_area(qty, unit_key)
                slots.update(area_qty=qty, area_unit=unit_key)
                if error:
                    slots["area_error"] = error
                else:
                    slots["area_ha"] = area

        return " ".join(repaired_tokens), repairs, slots

    def classify_intent(self, text: str) -> tuple[str, float, dict[str, float]]:
        """Run ML #1 pure-NumPy TF-IDF multinomial classifier (< 2 ms)."""
        cleaned = clean_self_corrections_and_fillers(text)
        x = vectorize_texts_tfidf([cleaned], self.intent_vocab, self.intent_idf)
        probs = _softmax_1d((x @ self.intent_W + self.intent_b)[0])
        top_idx = int(np.argmax(probs))
        score_map = {self.intent_labels[i]: round(float(probs[i]), 4) for i in range(len(self.intent_labels))}
        return self.intent_labels[top_idx], round(float(probs[top_idx]), 4), score_map

    def diagnose_symptom(
        self,
        text: str,
        crop: str | None = None,
        soil: SoilTestInput | None = None,
        rain_mm: float = 0.0,
        humidity_pct: float = 55.0,
        et0_mm: float = 3.2,
    ) -> dict[str, Any]:
        """Run ML #3 multimodal Symptom + SHC Soil Triage scorer with KVK escalation guardrail."""
        n = soil.n_kg_ha if soil and soil.n_kg_ha is not None else 240.0
        ph = soil.ph if soil and soil.ph is not None else 7.2
        zn = soil.zn_ppm if soil and soil.zn_ppm is not None else 0.65

        shc_vec = np.array(
            [
                1.0 if n < 280.0 else 0.0,
                1.0 if zn < 0.6 else 0.0,
                1.0 if ph > 7.8 else 0.0,
                1.0 if ph < 6.0 else 0.0,
                1.0 if (rain_mm > 25.0 or humidity_pct > 75.0) else 0.0,
                1.0 if (rain_mm < 5.0 and et0_mm >= 4.5) else 0.0,
            ],
            dtype=np.float64,
        )
        x_txt = vectorize_texts_tfidf([clean_self_corrections_and_fillers(text)], self.sym_vocab, self.sym_idf)
        x = np.hstack([x_txt, self.sym_shc_scale * shc_vec.reshape(1, -1)])
        logits = (x @ self.sym_W + self.sym_b)[0]

        # Crop biological feasibility mask / mild prior adjustment
        if crop:
            for i, sid in enumerate(self.sym_labels):
                syn = self.syndromes_by_id.get(sid, {})
                if crop not in syn.get("crops", []):
                    logits[i] -= 1.2

        probs = _softmax_1d(logits)
        ranked = np.argsort(-probs)
        top_id = self.sym_labels[int(ranked[0])]
        top_score = round(float(probs[int(ranked[0])]), 4)
        second_id = self.sym_labels[int(ranked[1])]
        second_score = round(float(probs[int(ranked[1])]), 4)

        top_syn = self.syndromes_by_id[top_id]
        second_syn = self.syndromes_by_id[second_id]
        escalate = bool(top_syn.get("escalate_kvk", False) or top_score < self.kvk_min_conf)

        return {
            "top_syndrome": top_syn,
            "top_confidence": top_score,
            "second_syndrome": second_syn,
            "second_confidence": second_score,
            "escalate_kvk": escalate,
            "kvk_helpline": self.kvk_helpline,
        }

    def analyze(self, raw_text: str) -> dict[str, Any]:
        """Full Wispr cleaning -> Phonetic entity repair -> Intent classification pipeline."""
        cleaned = clean_self_corrections_and_fillers(raw_text)
        repaired_text, repairs, slots = self.repair_tokens_and_extract_slots(cleaned)
        intent, conf, scores = self.classify_intent(cleaned)
        return {
            "raw_transcript": raw_text,
            "cleaned_transcript": cleaned,
            "repaired_transcript": repaired_text,
            "repairs": repairs,
            "slots": slots,
            "intent": intent,
            "intent_confidence": conf,
            "intent_scores": scores,
        }
