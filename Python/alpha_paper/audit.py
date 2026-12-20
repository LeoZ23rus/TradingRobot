"""Rebuild the simulated daily balances from receipts, input candles and side fees."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import sources

from .model import SETTINGS, SOURCE, config
from .news import MSK
from .reserve import combined, reserve_config


def inspect(folder, path=SOURCE, settings=SETTINGS, fund=None):
    terms = config(settings)
    info = json.loads((folder / "replay.json").read_text())
    if fund is None:
        bars, meta = sources.load(path)
    else:
        bars, meta = combined(path, fund)
        terms = reserve_config(terms)
    if info.get("fund_sha256") != meta.get("fund_sha256"):
        raise ValueError("Fund input mismatch")
    if meta["sha256"] != info["source_sha256"] or terms["capital"] != info["capital"]:
        raise ValueError("Source or capital mismatch")
    ticks = pd.read_csv(folder / "replay_fills.csv")
    daily = pd.read_csv(folder / "replay_days.csv", parse_dates=["date"]).set_index(
        "date"
    )
    if len(ticks) != info["fill_events"] or ticks.duplicated(["id", "time"]).any():
        raise ValueError("Missing or duplicate receipt")
    d = bars[bars.symbol.isin(terms["symbols"])]
    opening = d.pivot(index="market_date", columns="symbol", values="open")
    closing = d.pivot(index="market_date", columns="symbol", values="close").ffill()
    if not opening.loc["2022":].index.equals(daily.index):
        raise ValueError("Missing dates")
    if ticks.empty:
        if (
            daily.positions.ne(0).any()
            or daily.closing_equity.ne(info["capital"]).any()
        ):
            raise ValueError("Balance changed without fills")
        return {
            "sessions": len(daily),
            "receipts": 0,
            "max_error_rub": 0.0,
            "min_cash_rub": info["capital"],
            "final_rub": info["capital"],
        }
    ticks["day"] = (
        pd.to_datetime(ticks.time, unit="s", utc=True)
        .dt.tz_convert(MSK)
        .dt.tz_localize(None)
        .dt.normalize()
    )
    dates = opening.index.get_indexer(ticks.day)
    cols = opening.columns.get_indexer(ticks.symbol)
    if (dates < 1).any() or (cols < 0).any() or not ticks.day.isin(daily.index).all():
        raise ValueError("Unexpected market or date")
    expected = opening.index[dates - 1].strftime("%Y-%m-%d")
    if not (ticks.id.str.split("|", regex=False).str[0] == expected).all():
        raise ValueError("Unexpected signal day")
    if (
        not ((ticks.units > 0) == ticks.side.eq("buy")).all()
        or (ticks.units == 0).any()
    ):
        raise ValueError("Incorrect direction")
    mid = opening.to_numpy()[dates, cols]
    sides = ["buy", "sell"]
    half = {side: terms[side]["half_spread_bps"] for side in sides}
    bps = {side: sum(terms[side].values()) - half[side] for side in sides}
    execution = mid * (1 + np.sign(ticks.units) * ticks.side.map(half) / 10000)
    cost = execution * ticks.units.abs() * ticks.side.map(bps) / 10000
    if not np.allclose(
        execution, ticks.price, rtol=1e-10, atol=1e-9
    ) or not np.allclose(cost, ticks.cost, rtol=1e-10, atol=1e-7):
        raise ValueError("Unexpected fill or cost")
    cash = (
        info["capital"]
        - (execution * ticks.units + cost)
        .groupby(ticks.day)
        .sum()
        .reindex(daily.index, fill_value=0)
        .cumsum()
    )
    units = (
        ticks.pivot_table(index="day", columns="symbol", values="units", aggfunc="sum")
        .reindex(daily.index)
        .fillna(0)
        .cumsum()
    )
    if (
        cash.min() < -0.001
        or units.lt(0).any().any()
        or not (units.gt(0).sum(axis=1) == daily.positions).all()
    ):
        raise ValueError("Invalid positions or negative cash")
    equity = cash + (units * closing.loc[daily.index, units.columns]).sum(axis=1) * (
        1 - sum(terms["sell"].values()) / 10000
    )
    delta = (daily.closing_equity - equity).abs()
    if not np.isfinite(delta).all() or delta.max() > 0.005:
        raise ValueError("Daily balance mismatch")
    return {
        "sessions": len(daily),
        "receipts": len(ticks),
        "max_error_rub": delta.max(),
        "min_cash_rub": cash.min(),
        "final_rub": equity.iloc[-1],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--input", type=Path, default=SOURCE, dest="path")
    p.add_argument("--settings", type=Path, default=SETTINGS)
    p.add_argument("--fund", type=Path)
    args = p.parse_args()
    result = json.dumps(inspect(**vars(args)), indent=2)
    (args.folder / "audit.json").write_text(result, encoding="utf-8")
    print(result)
