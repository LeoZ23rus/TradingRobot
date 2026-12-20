"""Rebuild net liquidation values from the fill and incident logs."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from lab import BASE
from portfolio import CAPITAL
from sources import load


def verify(bars, output):
    equity = pd.read_csv(output / "equity.csv", index_col=0, parse_dates=[0])
    prices = bars.pivot(index="market_date", columns="symbol", values="close").ffill().fillna(0)
    opening = bars.pivot(index="market_date", columns="symbol", values="open")
    if not equity.index.equals(prices.index):
        raise ValueError("Market dates do not match the simulation")
    trades = pd.read_csv(output / "trades.csv", parse_dates=["fill", "signal"])
    errors = output / "incidents.csv"
    incidents = (
        pd.read_csv(errors, parse_dates=["date"])
        if errors.exists()
        else pd.DataFrame(columns=["date", "strategy", "symbol"])
    )
    fee = BASE / 20000
    report = {}
    for strategy in equity:
        t = trades[trades.strategy == strategy]
        losses = incidents[incidents.strategy == strategy]
        if not (t["fill"] > t.signal).all():
            raise ValueError(f"Premature fill for {strategy}")
        spent = (t.units * t.price + t.cost).groupby(t["fill"]).sum()
        cash = CAPITAL - spent.reindex(prices.index, fill_value=0).cumsum()
        if cash.min() < -0.0001 or not np.allclose(t.cost, t.price * t.units.abs() * fee):
            raise ValueError(f"Negative cash or invalid trading costs for {strategy}")
        row = opening.index.get_indexer(t["fill"])
        col = opening.columns.get_indexer(t.symbol)
        if (
            (row < 0).any()
            or (col < 0).any()
            or not np.allclose(t.price, opening.to_numpy()[row, col])
        ):
            raise ValueError(f"Unexpected execution price for {strategy}")
        amounts = (
            t.pivot(index="fill", columns="symbol", values="units")
            .reindex(index=prices.index)
            .fillna(0)
        )
        for lost in losses.itertuples():
            amounts.loc[lost.date, lost.symbol] -= amounts.loc[: lost.date, lost.symbol].sum()
        units = amounts.cumsum()
        calc = cash + (units * prices[units.columns]).sum(axis=1) * (1 - fee)
        delta = (calc - equity[strategy]).abs()
        if (units < 0).any().any() or not np.isfinite(delta).all() or delta.max() >= 0.01:
            raise ValueError(f"Unreconciled ledger for {strategy}")
        report[strategy] = {
            "fills": len(t),
            "incidents": len(losses),
            "max_error_rub": float(delta.max()),
        }
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--source", choices=["project", "candles", "history"], default="project")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    bars, meta = load(args.input, args.source)
    if (
        meta["sha256"]
        != json.loads((args.output / "run.json").read_text(encoding="utf-8"))["sha256"]
    ):
        raise ValueError("Wrong source for this run")
    data = verify(bars, args.output)
    (args.output / "reconciliation.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Reconciled {len(data)} portfolios")
