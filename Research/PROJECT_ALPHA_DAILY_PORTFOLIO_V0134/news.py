"""Offline event diagnostics with the existing PROJECT ALPHA headline classifier."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from zipfile import ZipFile

import pandas as pd
from sources import load

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Python"))
from alpha_news_classify_v054 import classify_title, normalize_text


def classify(path):
    with ZipFile(path) as z:
        frame = pd.read_parquet(z.open("RussianFinancialNews/news_collection.parquet"))
    rows = []
    seen = set()
    for dt, title, body in frame[["date", "title", "body"]].itertuples(index=False, name=None):
        if not isinstance(title, str) or normalize_text(title) in ("", "no title"):
            title = str(body or "")[:180]
        key = dt, normalize_text(title)
        if key in seen or not key[1]:
            continue
        seen.add(key)
        result = classify_title({"title": title})
        if result["classified_scope"] == "SYMBOL":
            for symbol in result["classified_symbols"].split("|"):
                rows.append((dt, symbol, result["classified_category"]))
    print(f"{len(frame)} rows, {len(seen)} unique date/headline pairs")
    events = pd.DataFrame(rows, columns=["date", "symbol", "category"])
    return events.drop_duplicates().sort_values(["date", "symbol", "category"])


def measure(events, bars):
    # Publication only. Never assume same-session execution or receipt timestamps.
    op = bars.pivot(index="market_date", columns="symbol", values="open")
    cl = bars.pivot(index="market_date", columns="symbol", values="close")
    forward = cl.shift(-4).div(op).sub(1)
    result = []
    for day, symbol, category in events[["date", "symbol", "category"]].itertuples(index=False):
        t = op.index.searchsorted(pd.Timestamp(day), side="right")
        if symbol not in op or t == 0 or t >= len(op) - 4:
            continue
        ret = forward.iloc[t]
        if pd.isna(ret[symbol]) or ret.count() < 15:
            continue
        result.append((symbol, category, op.index[t], ret[symbol], ret[symbol] - ret.median()))
    rows = pd.DataFrame(result, columns=["symbol", "category", "entry", "return_5", "excess_5"])
    return rows.drop_duplicates(["symbol", "category", "entry"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--bars", type=Path, required=True)
    p.add_argument("--source", choices=["project", "candles"], default="project")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if args.output.exists() and any(args.output.iterdir()):
        raise ValueError("Use a new directory for the news study")
    bars, _ = load(args.bars, args.source)
    args.output.mkdir(parents=True, exist_ok=True)
    events = classify(args.archive)
    events.to_csv(args.output / "events.csv", index=False)
    sample = measure(events, bars)
    sample.to_csv(args.output / "event_returns.csv", index=False)
    for keys in [["category"], ["symbol", "category"]]:
        summary = sample.groupby(keys).agg(
            n=("entry", "size"), median=("return_5", "median"), median_excess=("excess_5", "median")
        )
        summary.to_csv(args.output / ("by_" + "_".join(keys) + ".csv"))
    print(len(events), len(sample))
