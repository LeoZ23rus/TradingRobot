"""Reproducible supervised weak-label benchmark. Training is offline and never auto-deploys."""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

from .tone import LABELS, infer, tokens


def read_labels(archive):
    base = "RussianFinancialNews/news_descriptions/"
    with ZipFile(archive) as z:
        old = pd.read_parquet(z.open(base + "news_collection_old.parquet"))
        labels = json.load(z.open(base + "news_descriptions_GPT4o.json"))
    if not old.index.equals(pd.RangeIndex(len(old))) or max(map(int, labels)) >= len(
        old
    ):
        raise ValueError("Labels and old article row IDs do not align")
    rows = []
    for key, label in labels.items():
        try:
            y = float(label.get("sentiment_score"))
        except (ValueError, TypeError):
            continue
        if not -1 <= y <= 1:
            continue
        r = old.iloc[int(key)]
        title = str(r.title).strip()
        if title.lower() == "no title":
            title = ""
        body = " ".join(str(r.body).split())
        text = (title + " " + body[:700]).strip()
        if len(tokens(text)) < 5:
            continue
        # A repeated headline is assigned only to its earliest publication.
        head = title if len(title) > 20 else body[:160]
        fingerprint = " ".join(head.lower().replace("ё", "е").split())
        rows.append(
            (
                str(r.date)[:10],
                fingerprint,
                text,
                0 if y <= -0.2 else 2 if y >= 0.2 else 1,
            )
        )
    return (
        pd.DataFrame(rows, columns=["date", "key", "text", "label"])
        .sort_values("date")
        .drop_duplicates("key")
    )


def run(archive, output):
    output.mkdir(exist_ok=True, parents=True)
    df = read_labels(archive)
    train = df[df.date < "2024-01-01"]
    test = df[df.date >= "2024-01-01"]
    if set(train.key) & set(test.key) or train.date.max() >= test.date.min():
        raise ValueError("Overlap")
    v = TfidfVectorizer(
        analyzer=tokens, sublinear_tf=True, min_df=4, max_features=16000
    )
    x = v.fit_transform(train.text)
    clf = LogisticRegression(
        C=3, random_state=137, class_weight="balanced", max_iter=500
    ).fit(x, train.label)
    m = {
        "labels": LABELS,
        "version": 137,
        "until": train.date.max(),
        "intercept": clf.intercept_.tolist(),
        "weights": {
            word: [float(v.idf_[j]), *clf.coef_[:, j].tolist()]
            for j, word in enumerate(v.get_feature_names_out())
        },
    }
    b = json.dumps(
        m, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()
    (output / "tone137.json.gz").write_bytes(gzip.compress(b, mtime=0))
    y = test.label.to_numpy()
    pred = clf.predict(v.transform(test.text))
    native = np.array(
        [
            LABELS.index(a["tone"]) if a["tone"] in LABELS else -1
            for a in (infer(t, m) for t in test.text)
        ]
    )
    use = native >= 0
    if not (native[use] == pred[use]).all():
        raise ValueError("Portable and training predictions differ")
    report = {
        "target": "GPT-4o archived tone labels, not human truth or future returns",
        "dates": [train.date.min(), train.date.max(), test.date.min(), test.date.max()],
        "train": len(train),
        "test": len(test),
        "features": len(m["weights"]),
        "labels": LABELS,
        "majority_accuracy": float((y == train.label.mode().iloc[0]).mean()),
        "all_top1_accuracy": accuracy_score(y, pred),
        "macro_f1": f1_score(y, pred, average="macro"),
        "confusion_matrix": confusion_matrix(y, pred).tolist(),
        "covered": int(use.sum()),
        "abstained": int((~use).sum()),
        "coverage": use.mean(),
        "covered_accuracy": accuracy_score(y[use], native[use]),
        "covered_macro_f1": f1_score(y[use], native[use], average="macro"),
    }
    (output / "tone.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("archive", type=Path)
    p.add_argument("output", type=Path)
    run(**vars(p.parse_args()))
