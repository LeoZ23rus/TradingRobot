"""Offline publication archive. Save event features only, no redistribution of articles."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .events import classify, clean

COLUMNS = [
    "published_msk",
    "id",
    "headline_key",
    "source",
    "symbols",
    "risk_symbols",
    "flags",
    "tone",
    "claim",
    "action",
    "review",
]


def process(path):
    out = []
    rejected = 0
    with path.open(encoding="utf-8") as f:
        for line in f:
            item = json.loads(line)
            dt = datetime.fromisoformat(item["published_at"].replace("Z", "+00:00"))  # noqa: FURB162
            if not dt.tzinfo:
                raise ValueError("Missing timezone")
            dt = dt.astimezone(timezone(timedelta(hours=3)))
            headline = clean(item.get("title") or "")
            if not headline:
                rejected += 1
                continue
            key = hashlib.sha256(
                headline.casefold().replace("ё", "е").encode()
            ).hexdigest()
            r = classify(headline, item.get("text") or "", item["source"])
            out.append(
                (
                    dt.isoformat(),
                    item["id"],
                    key,
                    item["source"],
                    " ".join(r["symbols"]),
                    " ".join(r["risk_symbols"]),
                    " ".join(r["flags"]),
                    r["tone"],
                    r["claim"],
                    r["action"],
                    int(r["review"]),
                )
            )
    return out, rejected


def run(folder, output):
    output.mkdir(exist_ok=True, parents=True)
    paths = sorted(folder.glob("data_*.jsonl"))
    if not paths:
        raise ValueError("No article files")
    rows = []
    invalid = 0
    with ProcessPoolExecutor(2) as pool:
        for i, (items, n) in enumerate(pool.map(process, paths)):
            rows.extend(items)
            invalid += n
            if i % 10 == 0:
                print(i, len(rows), flush=True)
    rows.sort()
    report = {
        "files": len(paths),
        "articles": len(rows),
        "empty": invalid,
        "start": rows[0][0],
        "end": rows[-1][0],
        "source": Counter(r[3] for r in rows),
        "actions": Counter(r[9] for r in rows),
        "tone": Counter(r[7] for r in rows),
        "review": sum(r[-1] for r in rows),
        "mapped": sum(bool(r[4]) for r in rows),
        "moex_mapped": sum(bool(r[4]) and r[3] == "moex" for r in rows),
    }
    with (output / "events.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        w.writerows(rows)
    (output / "corpus.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    run(**vars(p.parse_args()))
