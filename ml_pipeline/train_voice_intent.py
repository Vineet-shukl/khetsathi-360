"""
ml_pipeline/train_voice_intent.py — ML #1: Pure-NumPy Multilingual Agri Intent Classifier Trainer.

Reads data/voice_intents_dataset.csv, fits TF-IDF vocabulary strictly on `split == "train"`,
trains a pure-NumPy L2-regularized Multinomial Logistic Regression classifier (no sklearn/torch),
evaluates Macro-F1 and per-utterance p95 latency on unseen phrasing templates (`split == "test"`),
and exports artifacts/voice_intent_bundle.json.
"""

from __future__ import annotations

import csv
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.voice_features import (
    clean_self_corrections_and_fillers,
    extract_ngrams,
    vectorize_texts_tfidf,
)


def load_intent_dataset(csv_path: Path) -> tuple[list[str], list[str], list[str], list[str]]:
    """Return (train_texts, train_labels, test_texts, test_labels)."""
    tr_x, tr_y, te_x, te_y = [], [], [], []
    with csv_path.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            txt = clean_self_corrections_and_fillers(row["text"])
            lbl = row["intent"].strip()
            if row["split"] == "test":
                te_x.append(txt)
                te_y.append(lbl)
            else:
                tr_x.append(txt)
                tr_y.append(lbl)
    return tr_x, tr_y, te_x, te_y


def build_tfidf_vocab(texts: list[str], min_df: int = 2, max_features: int = 4800) -> tuple[dict[str, int], np.ndarray]:
    """Fit document-frequency pruned TF-IDF vocabulary strictly on training corpus."""
    df_counts: Counter[str] = Counter()
    for txt in texts:
        df_counts.update(set(extract_ngrams(txt)))

    # Keep word/phonetic unigrams slightly prioritized if tie, capped at max_features
    candidates = [(feat, df) for feat, df in df_counts.items() if df >= min_df]
    candidates.sort(key=lambda item: (-item[1], item[0]))
    selected = candidates[:max_features]

    vocab = {feat: idx for idx, (feat, _) in enumerate(selected)}
    n_docs = len(texts)
    idf = np.array([math.log((1.0 + n_docs) / (1.0 + df)) + 1.0 for _, df in selected], dtype=np.float64)
    return vocab, idf


def softmax(logits: np.ndarray) -> np.ndarray:
    """Numerically stable row-wise softmax."""
    shifted = logits - np.max(logits, axis=1, keepdims=True)
    exp_x = np.exp(shifted)
    return exp_x / np.sum(exp_x, axis=1, keepdims=True)


def fit_multinomial_logreg(
    X: np.ndarray,
    y_idx: np.ndarray,
    num_classes: int,
    l2_reg: float = 1e-4,
    epochs: int = 420,
    lr: float = 1.6,
) -> tuple[np.ndarray, np.ndarray]:
    """Fit multinomial logistic regression with Nesterov momentum in pure NumPy."""
    n_samples, n_features = X.shape
    W = np.zeros((n_features, num_classes), dtype=np.float64)
    b = np.zeros(num_classes, dtype=np.float64)
    Y_onehot = np.eye(num_classes, dtype=np.float64)[y_idx]

    v_W = np.zeros_like(W)
    v_b = np.zeros_like(b)
    momentum = 0.85

    for epoch in range(epochs):
        step_lr = lr * (0.985 ** (epoch // 15))
        logits = X @ W + b
        probs = softmax(logits)
        diff = (probs - Y_onehot) / n_samples

        grad_W = (X.T @ diff) + (l2_reg * W)
        grad_b = np.sum(diff, axis=0)

        v_W = momentum * v_W - step_lr * grad_W
        v_b = momentum * v_b - step_lr * grad_b
        W += v_W
        b += v_b

    return W, b


def compute_macro_f1(y_true: np.ndarray, y_pred: np.ndarray, num_classes: int) -> tuple[float, dict[int, float]]:
    """Compute exact macro-F1 and per-class F1 scores without external packages."""
    f1s: dict[int, float] = {}
    for c in range(num_classes):
        tp = int(np.sum((y_true == c) & (y_pred == c)))
        fp = int(np.sum((y_true != c) & (y_pred == c)))
        fn = int(np.sum((y_true == c) & (y_pred != c)))
        denom = (2 * tp) + fp + fn
        f1s[c] = round((2.0 * tp / denom) if denom > 0 else 0.0, 4)
    macro = sum(f1s.values()) / max(1, len(f1s))
    return macro, f1s


def train_and_save() -> dict:
    csv_path = ROOT / "data" / "voice_intents_dataset.csv"
    tr_x, tr_y, te_x, te_y = load_intent_dataset(csv_path)

    labels = sorted(set(tr_y))
    label_to_id = {lbl: idx for idx, lbl in enumerate(labels)}

    vocab, idf = build_tfidf_vocab(tr_x, min_df=2, max_features=4800)
    X_train = vectorize_texts_tfidf(tr_x, vocab, idf)
    y_train = np.array([label_to_id[lbl] for lbl in tr_y], dtype=np.int64)

    W, b = fit_multinomial_logreg(X_train, y_train, num_classes=len(labels))

    # Strict holdout evaluation on unseen phrasings
    X_test = vectorize_texts_tfidf(te_x, vocab, idf)
    y_test = np.array([label_to_id[lbl] for lbl in te_y], dtype=np.int64)

    # Measure per-utterance inference latency across test corpus
    latencies_ms: list[float] = []
    for i in range(len(te_x)):
        t0 = time.perf_counter()
        v = vectorize_texts_tfidf([te_x[i]], vocab, idf)
        _ = softmax(v @ W + b)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    test_probs = softmax(X_test @ W + b)
    test_preds = np.argmax(test_probs, axis=1)
    macro_f1, class_f1s = compute_macro_f1(y_test, test_preds, len(labels))
    accuracy = float(np.mean(test_preds == y_test))
    p95_ms = float(np.percentile(latencies_ms, 95))

    bundle = {
        "version": "1.0.0",
        "model_type": "pure_numpy_tfidf_multinomial_logreg",
        "labels": labels,
        "vocab": vocab,
        "idf": [round(float(v), 6) for v in idf.tolist()],
        "weights": [[round(float(x), 6) for x in row] for row in W.tolist()],
        "bias": [round(float(v), 6) for v in b.tolist()],
        "metrics": {
            "train_samples": len(tr_x),
            "test_samples": len(te_x),
            "vocab_size": len(vocab),
            "holdout_accuracy": round(accuracy, 4),
            "holdout_macro_f1": round(macro_f1, 4),
            "p95_inference_ms": round(p95_ms, 4),
            "per_class_f1": {labels[idx]: val for idx, val in class_f1s.items()},
        },
    }

    out_path = ROOT / "artifacts" / "voice_intent_bundle.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
    print(
        f"Saved {out_path} -> macro_f1={bundle['metrics']['holdout_macro_f1']:.4f}, "
        f"acc={bundle['metrics']['holdout_accuracy']:.4f}, "
        f"p95={bundle['metrics']['p95_inference_ms']:.3f}ms, vocab={len(vocab)}"
    )
    return bundle["metrics"]


if __name__ == "__main__":
    train_and_save()
