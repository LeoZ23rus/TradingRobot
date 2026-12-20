"""Trade and return diagnostics, strictly read-only with respect to settings and orders."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


def diagnose(days, receipts, capital):
    curve = pd.Series(days.closing_equity.to_numpy(), index=pd.to_datetime(days.date))
    returns = curve.pct_change(fill_method=None)
    returns.iloc[0] = curve.iloc[0] / capital - 1
    # A circular moving-block bootstrap preserves some within-month dependence.
    # It is not corrected for selection or for model revisions after the replay.
    rng = np.random.default_rng(135)
    n = len(returns)
    starts = rng.integers(n, size=(4000, (n + 19) // 20))
    idx = ((starts[:, :, None] + np.arange(20)) % n).reshape(len(starts), -1)[:, :n]
    sample = 100 * np.expm1(np.log1p(returns.to_numpy())[idx].sum(axis=1))
    q = np.quantile(sample, [0.025, 0.5, 0.975]).tolist()
    annual = (1 + returns).groupby(returns.index.year).prod() - 1
    best = int(annual.idxmax())
    by_symbol = (
        receipts.groupby("symbol")
        .agg(
            realized=("net_realized", "sum"),
            fills=("units", "size"),
            charges=("cost", "sum"),
            crossing=("spread_in_price", "sum"),
            remaining=("units", "sum"),
        )
        .sort_values("realized")
    )
    if (by_symbol.remaining < 0).any():
        raise ValueError("Short position")
    if (
        by_symbol.remaining.eq(0).all()
        and abs(by_symbol.realized.sum() - (curve.iloc[-1] - capital)) > 0.01
    ):
        raise ValueError("Realized P&L failed to reconcile")
    return {
        "annual_pct": {str(k): v * 100 for k, v in annual.items()},
        "best_year": best,
        "without_best_year_pct": 100 * ((1 + annual.drop(best)).prod() - 1),
        "net_pct": 100 * (curve.iloc[-1] / capital - 1),
        "cagr_pct": 100
        * (
            (curve.iloc[-1] / capital)
            ** (365.25 / ((curve.index[-1] - curve.index[0]).days + 1))
            - 1
        ),
        "bootstrap_total_pct_p025_p50_p975": q,
        "block_sessions": 20,
        "resamples": 4000,
        "charges_rub": float(receipts.cost.sum()),
        "spread_already_in_prices_rub": float(receipts.spread_in_price.sum()),
        "status": "RESEARCH_ONLY",
        "suggestion": "Check stability outside strongest year and after execution costs. Do not auto-promote.",
    }, by_symbol


def review(path):
    summary = json.loads((path / "replay.json").read_text(encoding="utf-8"))
    data, table = diagnose(
        pd.read_csv(path / "replay_days.csv"),
        pd.read_csv(path / "replay_fills.csv"),
        summary["capital"],
    )
    table.to_csv(path / "attribution.csv")
    (path / "diagnostics.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path", type=Path)
    print(json.dumps(review(p.parse_args().path), indent=2))
