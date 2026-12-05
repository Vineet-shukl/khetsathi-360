"""
ml_pipeline/train_symptom_triage.py — ML #3: Multimodal Crop Symptom + SHC Soil Triage Trainer.

Trains a pure-NumPy joint scorer combining verbal symptom n-gram TF-IDF features with
standardized Soil Health Card (SHC) + weather signal indicators from data/symptom_knowledge_base.json,
validates Top-2 recall on unseen symptom phrasing + field soil scenarios, and exports
artifacts/symptom_triage_bundle.json.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.voice_features import vectorize_texts_tfidf
from ml_pipeline.train_voice_intent import build_tfidf_vocab, fit_multinomial_logreg, softmax

# Extra unseen holdout paraphrases per syndrome for strict generalization verification
HOLDOUT_PARAPHRASES: dict[str, list[str]] = {
    "nitrogen_deficiency": [
        "nichli pattiya halka pila rang pakad rahi hai badhvar ruk gayi",
        "older bottom foliage showing pale yellowing v shaped from tip",
        "फसल की निचली पत्तियां पीली होकर कमजोर दिख रही हैं",
    ],
    "zinc_deficiency": [
        "dhan ki pattiyon par katthai rust dhabbe dikh rahe hain paudhe baune hain",
        "bleached midrib streaks and chocolate brown khaira spots on rice leaves",
        "पौधों की पत्तियों पर भूरे जंग जैसे धब्बे और छोटा आकार हो रहा है",
    ],
    "iron_chlorosis": [
        "nai upari pankhudi ekdam safed aur peeli pad rahi hai usar khet mein",
        "newly emerging top leaves losing green color between veins in high ph",
        "नई ऊपरी पत्तियां सफेद व हल्की पीली दिख रही हैं क्षारीय मिट्टी में",
    ],
    "yellow_rust_wheat": [
        "gehu ke patte chhune par hath par peela churan chipak raha hai",
        "yellow powder stripes parallel on wheat blade rubbing onto hands",
        "गेहूं की पत्ती पर हल्दी जैसा पीला पाउडर धारियों में जम गया है",
    ],
    "aphid_mahu_sucking": [
        "sarson ki phaliyon par kale hare mahu kide chipchipa ras chus rahe",
        "sticky honeydew aphids crowding mustard stem tops",
        "सरसों व गेहूं की बाली पर चिपचिपा काला माहू लगा है",
    ],
    "caterpillar_borer_pest": [
        "makke ke gobhe aur chane ki phali mein kide ne ched kar diya hai",
        "green caterpillar chewing holes inside whorl and boring pods",
        "सुंडी व इल्ली पत्तियां खा रही है तथा फली में छेद दिख रहा है",
    ],
    "wilt_root_rot": [
        "chana paudha achanak upar se murjha kar jad kali hokar sukh raha",
        "plants drooping suddenly root cortex discolored dark wilt patch",
        "खड़ी फसल में अचानक पौधे मुरझाकर जड़ सड़न से सूख रहे हैं",
    ],
    "waterlogging_stress": [
        "tez barish ke baad khet mein do din se paani bhara hai aur fasal pili",
        "standing water logged field oxygen root stress after heavy downpour",
        "खेत में अधिक पानी भर जाने से फसल पीली व कमजोर हो रही है",
    ],
    "drought_moisture_stress": [
        "khet mein darar pad rahi hai aur dopahar mein patti gol mud rahi",
        "soil moisture deficit causing daytime leaf rolling and wilting",
        "सिंचाई न मिलने से दोपहर में पत्तियां मुड़ रही हैं जमीन सूखी है",
    ],
    "red_rot_sugarcane": [
        "ganna phadne par andar lal rang aur khatti sharab jaisi badbu aati hai",
        "splitting sugarcane stalk reveals reddish pith with sour alcoholic smell",
        "गन्ना अंदर से लाल सड़ रहा है और खट्टी बदबू के साथ सूख रहा है",
    ],
}


def build_soil_signal_vector(
    n_kg_ha: float = 240.0,
    ph: float = 7.2,
    zn_ppm: float = 0.65,
    rain_mm: float = 0.0,
    humidity_pct: float = 55.0,
    et0_mm: float = 3.2,
) -> np.ndarray:
    """Encode SHC + weather context into 6 bounded binary/continuous agronomic priors."""
    return np.array(
        [
            1.0 if n_kg_ha < 280.0 else 0.0,
            1.0 if zn_ppm < 0.6 else 0.0,
            1.0 if ph > 7.8 else 0.0,
            1.0 if ph < 6.0 else 0.0,
            1.0 if (rain_mm > 25.0 or humidity_pct > 75.0) else 0.0,
            1.0 if (rain_mm < 5.0 and et0_mm >= 4.5) else 0.0,
        ],
        dtype=np.float64,
    )


def _sample_shc_for_syndrome(signals: dict, rng: random.Random, noisy: bool = False) -> np.ndarray:
    n = 260.0 if not noisy else rng.uniform(190.0, 290.0)
    ph = 7.2
    zn = 0.72
    rain = rng.uniform(0.0, 8.0)
    hum = rng.uniform(42.0, 68.0)
    et0 = rng.uniform(2.5, 4.0)

    if "low_n_below" in signals and (not noisy or rng.random() > 0.25):
        n = rng.uniform(140.0, 235.0)
    if "low_zn_below" in signals and (not noisy or rng.random() > 0.25):
        zn = rng.uniform(0.25, 0.55)
    if "high_ph_above" in signals and (not noisy or rng.random() > 0.25):
        ph = rng.uniform(7.9, 8.8)
    if "acidic_ph_below" in signals and (not noisy or rng.random() > 0.25):
        ph = rng.uniform(5.1, 5.9)
    if "high_humidity_above" in signals and (not noisy or rng.random() > 0.25):
        hum = rng.uniform(76.0, 92.0)
    if "high_rain_above" in signals and (not noisy or rng.random() > 0.25):
        rain = rng.uniform(26.0, 75.0)
    if "low_rain_high_et0" in signals and (not noisy or rng.random() > 0.25):
        rain = rng.uniform(0.0, 2.0)
        et0 = rng.uniform(4.6, 6.8)
    return build_soil_signal_vector(n, ph, zn, rain, hum, et0)


def train_and_save() -> dict:
    kb_path = ROOT / "data" / "symptom_knowledge_base.json"
    kb = json.loads(kb_path.read_text(encoding="utf-8"))
    syndromes = kb["syndromes"]
    rng = random.Random(42)

    train_texts: list[str] = []
    train_shc: list[np.ndarray] = []
    train_labels: list[str] = []

    test_texts: list[str] = []
    test_shc: list[np.ndarray] = []
    test_labels: list[str] = []

    frames = [
        "mere {crop} mein {kw} dikh raha hai",
        "{crop} crop has {kw}",
        "{kw} in my {crop} field",
        "मेरी {crop} फसल में {kw} की समस्या है",
        "{kw}",
    ]

    for syn in syndromes:
        sid = syn["id"]
        crops = syn["crops"]
        kws = syn["keywords"]
        signals = syn.get("shc_signals", {})

        # Generate diverse training examples: mix verbal-only (neutral SHC) + SHC-augmented cases
        for idx_ex in range(60):
            k1 = rng.choice(kws)
            k2 = rng.choice(kws)
            crop = rng.choice(crops)
            frame = rng.choice(frames)
            txt = frame.format(crop=crop, kw=f"{k1} {k2}" if k1 != k2 else k1)
            train_texts.append(txt)
            # 50% neutral verbal-only field readings so model never over-relies on missing SHC fields
            if idx_ex % 2 == 0:
                train_shc.append(build_soil_signal_vector())
            else:
                train_shc.append(_sample_shc_for_syndrome(signals, rng, noisy=False))
            train_labels.append(sid)

        # Holdout samples from unseen paraphrases + realistic mixed SHC signals
        for phrase in HOLDOUT_PARAPHRASES[sid]:
            for rep in range(3):
                test_texts.append(phrase)
                test_shc.append(_sample_shc_for_syndrome(signals, rng, noisy=(rep > 0)))
                test_labels.append(sid)

    labels = [s["id"] for s in syndromes]
    label_to_id = {lbl: idx for idx, lbl in enumerate(labels)}

    vocab, idf = build_tfidf_vocab(train_texts, min_df=1, max_features=2000)
    X_tr_txt = vectorize_texts_tfidf(train_texts, vocab, idf)
    X_tr_shc = np.vstack(train_shc)
    # Weight SHC soil signals mildly (0.22 scale) alongside L2-normalized text TF-IDF
    X_train = np.hstack([X_tr_txt, 0.22 * X_tr_shc])
    y_train = np.array([label_to_id[lbl] for lbl in train_labels], dtype=np.int64)

    W, b = fit_multinomial_logreg(X_train, y_train, num_classes=len(labels), l2_reg=1e-4, epochs=380, lr=1.4)

    # Evaluate Top-1 and Top-2 recall on unseen paraphrases
    X_te_txt = vectorize_texts_tfidf(test_texts, vocab, idf)
    X_te_shc = np.vstack(test_shc)
    X_test = np.hstack([X_te_txt, 0.22 * X_te_shc])
    y_test = np.array([label_to_id[lbl] for lbl in test_labels], dtype=np.int64)

    probs = softmax(X_test @ W + b)
    top1_preds = np.argmax(probs, axis=1)
    top2_indices = np.argsort(-probs, axis=1)[:, :2]
    top2_hits = [int(y_test[i] in top2_indices[i]) for i in range(len(y_test))]

    top1_acc = float(np.mean(top1_preds == y_test))
    top2_recall = float(np.mean(top2_hits))

    bundle = {
        "version": "1.0.0",
        "model_type": "pure_numpy_symptom_shc_logreg",
        "shc_feature_scale": 0.22,
        "kvk_escalation_confidence_min": 0.70,
        "labels": labels,
        "vocab": vocab,
        "idf": [round(float(v), 6) for v in idf.tolist()],
        "weights": [[round(float(x), 6) for x in row] for row in W.tolist()],
        "bias": [round(float(v), 6) for v in b.tolist()],
        "metrics": {
            "train_samples": len(train_texts),
            "test_samples": len(test_texts),
            "top1_accuracy": round(top1_acc, 4),
            "top2_recall": round(top2_recall, 4),
        },
    }

    out_path = ROOT / "artifacts" / "symptom_triage_bundle.json"
    out_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
    print(
        f"Saved {out_path} -> top1_acc={bundle['metrics']['top1_accuracy']:.4f}, "
        f"top2_recall={bundle['metrics']['top2_recall']:.4f}, test_n={len(test_texts)}"
    )
    return bundle["metrics"]


if __name__ == "__main__":
    train_and_save()
