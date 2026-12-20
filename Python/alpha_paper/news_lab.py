"""Frozen block comparison. Archive publication time is only a proxy for availability."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import portfolio, sources

from .model import SOURCE

FACTORS = ("mom120", "reversal5", "breakout55", "low_vol60")
MODES = ("price", "issuer", "issuer_market", "tone")


def read_events(path):
    frame = pd.read_csv(path, keep_default_na=False)
    frame["date"] = frame.published_msk.str[:10]
    return (
        frame[(frame.source != "smartlab_signals") & (frame.date <= "2026-11-10")]
        .sort_values(["published_msk", "id"])
        .drop_duplicates(["date", "headline_key"])
    )


def masks(m, frame):
    result = {name: np.zeros_like(m.eligible, dtype=bool) for name in MODES}
    idx = dict(zip(m.symbols, range(len(m.symbols)), strict=True))
    for date, df in frame.groupby("date"):
        # A late release, weekend or holiday can never affect the next open.
        t = m.dates.searchsorted(pd.Timestamp(date), side="right")
        if t >= len(m.dates):
            continue

        def select(s):
            return [idx[a] for a in set(" ".join(s).split()) if a in idx]

        result["issuer"][t, select(df.risk_symbols)] = True
        result["issuer_market"][t] = (
            result["issuer"][t] | df.action.eq("MARKET_CAUTION").any()
        )
        result["tone"][t, select(df.loc[df.tone == "NEGATIVE", "symbols"])] = True
    return result


def evaluate(m, first, last, k, mode, mask, bps, curves):
    i0 = m.dates.searchsorted(pd.Timestamp(first))
    i1 = m.dates.searchsorted(pd.Timestamp(last), side="right")
    if i0 < 121 or i1 <= i0:
        raise ValueError("Missing signal history")
    weights = {}
    vetoes = 0
    for t in range(i0 - 1, i1 - 1, 20):
        w = np.zeros(len(m.symbols))
        pool = np.flatnonzero(m.eligible[t])
        if len(pool) >= 15:
            chosen = pool[np.argsort(-m.ranks[k][t, pool], kind="stable")[:6]]
            w[chosen] = 0.1
            if mask is not None:
                vetoes += int(mask[t, chosen].sum())
                w[mask[t]] = 0
                if mode.endswith("_size"):
                    # Same total target on the same date, spread over all six picks.
                    w[chosen] = w.sum() / len(chosen)
        weights[t] = w
    daily, trades, incidents = portfolio.simulate(m, weights, bps, record=True)
    daily = daily.iloc[i0:i1]
    trades = trades[trades["fill"] <= daily.index[-1]]
    curve = daily.equity
    if curves is not None:
        curves[f"{k}_{mode}_{bps}"] = curve
    net = 100 * (curve.iloc[-1] / portfolio.CAPITAL - 1)
    dd = 100 * (curve / curve.cummax().clip(lower=portfolio.CAPITAL) - 1).min()
    return {
        "model": k,
        "filter": mode,
        "bps": bps,
        "first": str(daily.index[0].date()),
        "last": str(daily.index[-1].date()),
        "sessions": len(curve),
        "signals": len(weights),
        "vetoed_targets": vetoes,
        "net_pct": float(net),
        "dd_pct": float(dd),
        "score": float(net + dd),
        "fills": len(trades),
        "paid": float(daily.paid.sum()),
        "incidents": len(incidents[incidents.date <= daily.index[-1]]),
    }


def run(folder, prices):
    data, meta = sources.load(prices)
    m = portfolio.Market(data[data.market_date <= "2026-11-10"])
    past = [
        evaluate(m, "2022-01-01", "2025-11-30", k, "price", None, 76, None)
        for k in FACTORS
    ]
    selected = max(past, key=lambda x: x["score"])["model"]
    frame = read_events(folder / "events.csv")
    filters = masks(m, frame)
    curves = {}
    test = [
        evaluate(m, "2026-01-01", "2026-11-10", k, mode, filters[mode], bps, curves)
        for bps in (76, 152)
        for k in FACTORS
        for mode in MODES
    ]
    controls = [
        evaluate(
            m, "2026-01-01", "2026-11-10", k, mode + "_size", filters[mode], bps, curves
        )
        for bps in (76, 152)
        for k in FACTORS
        for mode in MODES[1:]
    ]
    pd.DataFrame(controls).to_csv(folder / "matched.csv", index=False)
    report = {
        "size_controls": controls,
        "input": meta,
        "selected": selected,
        "train": past,
        "test": test,
        "test_articles": int((frame.date >= "2026-01-01").sum()),
    }
    (folder / "comparison.json").write_text(json.dumps(report, indent=2, default=str))
    pd.DataFrame(curves).to_csv(folder / "curves.csv")
    pd.DataFrame(test).to_csv(folder / "comparison.csv", index=False)
    print("Selected", selected)
    print(
        pd.DataFrame(test)
        .query("bps==76")[
            ["model", "filter", "net_pct", "dd_pct", "vetoed_targets", "fills"]
        ]
        .round(2)
        .to_string(index=False)
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--prices", type=Path, default=SOURCE)
    run(**vars(p.parse_args()))
