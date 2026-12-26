"""Deterministic, headline-only indicators. No fitted sentiment labels or broker inputs."""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

from .events import TICKERS, classify, clean
from .news import MSK

# The first bit is used separately as a veto in the research overlay.
FIELDS = (
    "risk",
    "report",
    "corporate",
    "better",
    "worse",
    "uncertain",
    "dividend",
    "growth",
    "decline",
    "debt_load",
    "production",
    "forecast",
    "deal",
    "placement",
    "macro",
    "operations",
    "official",
)
MASK = (1 << len(FIELDS)) - 1
KEYWORDS = tuple(
    re.compile(pattern)
    for pattern in (
        r"дивиденд|отсечк|дивдоход",
        r"вырос|увелич|повыс|рост\b|нарастил|подорож|прибав|выше",
        r"паден|сниз|сократ|убыт|потер|упал|подешев|ниже",
        r"долг|кредит|заем|займ",
        r"добыч|производств|поставк|экспорт|продаж",
        r"прогноз|ожида|таргет|планир|рекоменд|перспектив",
        r"сделк|контракт|приобрел|поглощ|слияни|выкуп",
    )
)
DANGER = {
    "HALT",
    "SANCTIONS",
    "DISTRESS",
    "OPERATIONS",
    "GEOPOLITICS",
    "MARGIN",
    "RESUME",
}


@lru_cache(maxsize=4096)
def encode(title, source):
    title = clean(title)[:400]
    if not title:
        return None
    is_iss = source in ("ISS", "moex")
    event = classify(title, source="ISS" if is_iss else "MANUAL", use_model=False)
    sym = set(event["symbols"]) & TICKERS
    for common in ("SBER", "SNGS", "TATN"):
        if common in sym:
            sym.discard(common + "P")
    if len(sym) != 1 or event["instrument"] == "DEBT":
        return None
    tags = set(event["flags"])
    text = title.casefold().replace("ё", "е")
    features = [
        bool(tags & DANGER) or event["system"] or event["action"] == "BLOCK_INSTRUMENT",
        "REPORT" in tags,
        "CORPORATE" in tags,
        event["fundamentals"] == "IMPROVEMENT",
        event["fundamentals"] == "DETERIORATION",
        event["claim"] != "REPORTED",
        *(bool(p.search(text)) for p in KEYWORDS),
        "PLACEMENT" in tags,
        bool(tags & {"MACRO", "REGULATOR"}),
        "OPERATIONS" in tags,
        is_iss,
    ]
    if len(features) != len(FIELDS):
        raise ValueError("Feature schema mismatch")
    return sym.pop(), sum(int(v) << n for n, v in enumerate(features))


def archives(parquet, folder):
    # pyarrow is only needed for regeneration from the original public archives.
    import pyarrow.parquet as pq

    for batch in pq.ParquetFile(parquet).iter_batches(batch_size=2048):
        for row in batch.to_pylist():
            title = (row.get("title") or "").strip()
            if not title or title.lower() == "no title":
                title = clean(row.get("body") or "")[:240]
            yield date.fromisoformat(row["date"][:10]), row["source"], title
    for path in sorted(folder.rglob("*.jsonl")):
        with path.open(encoding="utf-8") as f:
            for line in f:
                item = json.loads(line)
                dt = datetime.fromisoformat(item["published_at"].replace("Z", "+00:00"))  # noqa: FURB162
                if dt.tzinfo is None:
                    raise ValueError("Missing archive timezone")
                yield (
                    dt.astimezone(MSK).date(),
                    item["source"],
                    item["title"] or clean(item["text"])[:240],
                )


def prepare(items, output):
    seen = set()
    daily = {}
    total = Counter()
    used = Counter()
    dates = set()
    for day, source, title in items:
        total[source] += 1
        if source == "smartlab_signals" or day < date(2022, 1, 1):
            continue
        title = clean(title)[:400]
        key = day, title.casefold().replace("ё", "е")
        if key in seen or not title:
            continue
        seen.add(key)
        dates.add(day)
        item = encode(title, source)
        if item is None:
            continue
        sym, bits = item
        used[source] += 1
        daily[day, sym] = daily.get((day, sym), 0) | bits
    output.parent.mkdir(exist_ok=True, parents=True)
    with output.open("w", encoding="ascii", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["day", "symbol", "bits"])
        writer.writerows((day, sym, bits) for (day, sym), bits in sorted(daily.items()))
    spans = []
    for d in sorted(dates):
        if not spans or (d - spans[-1][1]).days > 14:
            spans.append([d, d])
        spans[-1][1] = d
    return {
        "input": dict(total),
        "used": dict(used),
        "raw": sum(total.values()),
        "distinct_headlines": len(seen),
        "kept": sum(used.values()),
        "symbol_days": len(daily),
        "coverage": [[str(a), str(b)] for a, b in spans],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("parquet", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(prepare(archives(args.parquet, args.folder), args.output), indent=2)
    )
