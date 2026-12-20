"""Portable linear classifier. Only data and arithmetic, no pickle or network."""

from __future__ import annotations

import gzip
import json
import math
import re
from collections import Counter
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

MODEL = Path(__file__).with_name("tone137.json.gz")
WORD = re.compile(r"[а-яa-z]{2,}")
LABELS = ("NEGATIVE", "NEUTRAL", "POSITIVE")


def tokens(text):
    words = [w[:6] for w in WORD.findall(text.lower().replace("ё", "е"))][:160]
    return words + [a + "_" + b for a, b in pairwise(words)]


@lru_cache(maxsize=1)
def load():
    with gzip.open(MODEL, "rt", encoding="utf-8") as f:
        model = json.load(f)
    if (
        model["labels"] != list(LABELS)
        or model["version"] != 137
        or not model["weights"]
    ):
        raise ValueError("Invalid tone model")
    return model


def infer(text, model=None):
    m = model or load()
    bag = Counter(tokens(text))
    values = [
        (m["weights"][w], 1 + math.log(n)) for w, n in bag.items() if w in m["weights"]
    ]
    norm = math.sqrt(sum((row[0] * tf) ** 2 for row, tf in values))
    scores = list(m["intercept"])
    if not norm or len(values) < 3:
        return {"tone": "UNKNOWN", "score": 0.0, "support": len(values), "margin": 0.0}
    for row, tf in values:
        v = row[0] * tf / norm
        for i in range(3):
            scores[i] += row[1 + i] * v
    p = [math.exp(x - max(scores)) for x in scores]
    prob = [v / sum(p) for v in p]
    top, second, _ = sorted(prob, reverse=True)
    margin = top - second
    return {
        "tone": LABELS[prob.index(top)]
        if top >= 0.55 and margin >= 0.15
        else "UNKNOWN",
        "score": round(prob[2] - prob[0], 4),
        "support": len(values),
        "margin": round(margin, 4),
    }
