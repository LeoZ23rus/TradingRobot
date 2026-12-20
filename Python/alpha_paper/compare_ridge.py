"""Audit the candidate against the priced fund, including cost and year sensitivity."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .evidence import comparison


def run(root, curves, fund):
    c = pd.read_csv(curves, parse_dates=["date"]).set_index("date")
    for f in sorted(root.glob("*/replay_days.csv")):
        t = pd.read_csv(f, parse_dates=["date"]).set_index("date")
        if not t.index.equals(c.index):
            raise ValueError("Non-matching dates")
        c[f.parent.name] = t.closing_equity
    prices = pd.read_csv(fund, index_col=0, parse_dates=[0]).reindex(c.index)
    for fee, k in ((0.0038, "hold"), (0.0076, "hold_double")):
        entry = prices.open.iloc[0] * (1 + fee)
        qty = np.floor(1e6 / entry)
        value = 1e6 - qty * entry + qty * prices.close.ffill() * (1 - fee)
        if k in c and not np.allclose(c[k], value, rtol=0, atol=0.01):
            raise ValueError("Fund mismatch")
        c[k] = value
    r = c.rolling_ridge
    a = c[
        [
            "relative",
            "scaled_relative",
            "scaled_passive",
            "hold",
            "equal60",
            "trend_band",
            "risk_band",
            "rolling_ridge",
            "ridge_double",
            "ridge_standard",
            "hold_double",
        ]
    ]
    if a.isna().any().any():
        raise ValueError("Missing daily returns")
    a.to_csv(root / "comparison.csv")
    stats = {
        k: comparison(c, k, "rolling_ridge")
        for k in ("hold", "scaled_passive", "scaled_relative", "relative")
    }
    stats["double"] = comparison(c, "hold_double", "ridge_double")
    stats["cagr_pct"] = 100 * (
        (r.iloc[-1] / 1e6) ** (365.25 / (r.index[-1] - r.index[0]).days) - 1
    )
    stats["totals_pct"] = (100 * (a.iloc[-1] / 1e6 - 1)).to_dict()
    stats["dd_pct"] = (100 * (a / a.cummax().clip(lower=1e6) - 1).min()).to_dict()
    ann = a.groupby(a.index.year).last()
    ann = 100 * (ann / ann.shift().fillna(1e6) - 1)
    ann.to_csv(root / "annual.csv")
    ticks = pd.read_csv(root / "rolling_ridge" / "replay_fills.csv")
    stock = ticks[ticks.symbol != "SBMM"]
    if stock.groupby("symbol").units.sum().ne(0).any():
        raise ValueError("Unrealized stock P&L")
    stats["stocks_rub"] = float(stock.net_realized.sum())
    stats["fund_rub"] = float(r.iloc[-1] - 1e6 - stats["stocks_rub"])
    (root / "robustness.json").write_text(json.dumps(stats, indent=2, allow_nan=False))
    print(stats["totals_pct"], stats["stocks_rub"], stats["fund_rub"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "curves", "fund"):
        p.add_argument(arg, type=Path)
    run(**vars(p.parse_args()))
