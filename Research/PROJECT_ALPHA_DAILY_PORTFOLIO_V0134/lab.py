"""Reproducible D1 screen and annual walk-forward re-selection."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from portfolio import (
    ADAPTIVE,
    BENCH,
    CAPITAL,
    DEFENSIVE,
    MAX_WEIGHT,
    MIN_NAMES,
    MIN_TURNOVER,
    PARTICIPATION,
    PERIOD,
    Market,
    simulate,
)
from sources import load

CUT = pd.Timestamp("2022-01-01")
COSTS = (66, 76, 86)
BASE = 76
TRACK = (BENCH, "mom120", *DEFENSIVE, ADAPTIVE)
MAX_DD = 0.25


def stats(equity, start=CAPITAL):
    """Include the first loss and peak immediately before the measurement window."""
    values = np.r_[start, equity.to_numpy()]
    ret = values[1:] / values[:-1] - 1
    years = len(ret) / 252
    sigma = ret.std()
    return {
        "net": values[-1] / start - 1,
        "cagr": (values[-1] / start) ** (1 / years) - 1,
        "max_dd": (values / np.maximum.accumulate(values) - 1).min(),
        "sharpe_zero": np.sqrt(252) * ret.mean() / sigma if sigma > 1e-12 else 0.0,
    }


def select(frames, dates, decisions):
    """Use three trailing years and a 20-session embargo before each annual review."""
    picks, audit = {}, []
    last_year = None
    for t in decisions:
        if dates[t].year != last_year:
            last_year = dates[t].year
            stop = t - PERIOD + 1
            start = stop - 3 * 252
            winner = "cash"
            top = 0.0
            review = []
            if start >= 120:
                for name, data in frames.items():
                    window = data.iloc[start:stop]
                    metrics = stats(window.equity, data.equity.iloc[start - 1])
                    review.append(dict(strategy=name, **metrics, writeoff=window.writeoff.sum()))
                benchmark = next(row["net"] for row in review if row["strategy"] == BENCH)
                for row in review:
                    valid = (
                        row["strategy"] != BENCH
                        and row["net"] > max(0.0, benchmark)
                        and row["max_dd"] >= -MAX_DD
                        and row["writeoff"] == 0
                    )
                    if valid and row["sharpe_zero"] > top:
                        winner = row["strategy"]
                        top = row["sharpe_zero"]
            audit.append(
                {
                    "decision": dates[t],
                    "train_first": dates[start] if review else None,
                    "train_last": dates[stop - 1] if review else None,
                    "strategy": winner,
                    "train_sharpe": top,
                }
            )
        picks[t] = winner
    return picks, pd.DataFrame(audit)


def replay(m, offset, cost, directory, lot):
    weights = m.targets(offset)
    frames, incidents, trades = {}, [], []

    def run(name, plan):
        keep = offset == 0 and cost == BASE
        frame, fills, losses = simulate(m, plan, cost, record=keep, lot=lot)
        frames[name] = frame
        if keep:
            if len(fills):
                trades.append(fills.assign(strategy=name))
            if len(losses):
                incidents.append(losses.assign(strategy=name))

    for name, plan in weights.items():
        run(name, plan)
    picks, log = select(frames, m.dates, weights[BENCH])
    empty = np.zeros(len(m.symbols))
    run(ADAPTIVE, {t: empty if k == "cash" else weights[k][t] for t, k in picks.items()})
    if cost == BASE and offset == 0:
        log.to_csv(directory / "selection.csv", index=False)
        for tables, name in [(trades, "trades"), (incidents, "incidents")]:
            if tables:
                pd.concat(tables, ignore_index=True).to_csv(
                    directory / (name + ".csv"), index=False
                )
        pd.DataFrame({k: v.equity for k, v in frames.items()}).to_csv(directory / "equity.csv")
        for name in TRACK:
            frames[name].to_csv(directory / f"{name}.csv")
    return frames


def summarize(frames, offset, cost):
    rows = []
    for name, data in frames.items():
        idx = data.index
        periods = {
            "full": idx >= idx[120],
            "pre": (idx >= idx[120]) & (idx < CUT),
            "late": idx >= CUT,
        }
        if offset == 0 and cost == BASE:
            periods.update({str(year): idx.year == year for year in idx.year.unique()})
        for period, mask in periods.items():
            subset = data.loc[mask]
            if not len(subset):
                continue
            pos = idx.get_loc(subset.index[0])
            initial = data.equity.iloc[pos - 1] if pos else CAPITAL
            rows.append(
                dict(
                    strategy=name,
                    bps=cost,
                    offset=offset,
                    period=period,
                    start=subset.index[0],
                    end=subset.index[-1],
                    sessions=len(subset),
                    **stats(subset.equity, initial),
                    paid=subset.paid.sum(),
                    turnovers=(subset.turnover / subset.equity).sum(),
                    risk_days=int(subset.names.gt(0).sum()),
                    stale_days=int(subset.stale.gt(0).sum()),
                    extremes=int(subset.extreme.sum()),
                    loss_reserve=subset.writeoff.sum(),
                    end_rub=subset.equity.iloc[-1],
                )
            )
    return rows


def report(table, path):
    # Lock ordering before inspecting late-period outcomes. This remains a replay.
    base = table[(table.bps == BASE) & (table.offset == 0)]
    prior = base[base.period == "pre"].set_index("strategy")
    late = base[base.period == "late"].set_index("strategy")
    rank = prior[["sharpe_zero", "net", "max_dd", "loss_reserve"]].add_prefix("pre_")
    rank = rank.sort_values("pre_sharpe_zero", ascending=False)
    if len(prior) and len(late):
        rank["pre_pass"] = (
            (rank.pre_net > max(0, prior.loc[BENCH, "net"]))
            & (rank.pre_max_dd >= -MAX_DD)
            & (rank.pre_loss_reserve == 0)
        )
        rank = rank.join(late[["net", "max_dd", "sharpe_zero", "loss_reserve"]].add_prefix("late_"))
        rank["late_pass"] = (
            (rank.late_net > max(0, late.loc[BENCH, "net"]))
            & (rank.late_max_dd >= -MAX_DD)
            & (rank.late_loss_reserve == 0)
        )
        rank["degraded"] = (rank.late_sharpe_zero < rank.pre_sharpe_zero - 0.5) | (
            rank.late_net <= 0
        )
    rank.to_csv(path / "review.csv")
    print(
        base[base.strategy.isin(TRACK) & base.period.isin(["full", "late"])][
            ["strategy", "period", "net", "cagr", "max_dd", "paid", "loss_reserve"]
        ]
        .round(4)
        .to_string(index=False)
    )


def run(path, source, output, lot=1):
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose an empty output directory to preserve prior runs")
    bars, meta = load(path, source)
    m = Market(bars)
    if len(m.dates) <= 120 or m.eligible.sum(axis=1).max() < MIN_NAMES:
        raise ValueError("Insufficient eligible daily history")
    output.mkdir(parents=True, exist_ok=True)
    by_symbol = bars.groupby("symbol").market_date.agg(["min", "max", "count"])
    by_symbol["eligible_days"] = m.eligible.sum(axis=0)
    by_symbol["extreme_days"] = m.extreme.sum(axis=0)
    by_symbol.to_csv(output / "coverage.csv")
    pd.DataFrame(
        {"observed": np.isfinite(m.close).sum(axis=1), "eligible": m.eligible.sum(axis=1)},
        index=m.dates,
    ).to_csv(output / "availability.csv")
    rows = []
    scenarios = [(0, c) for c in COSTS] + [(s, BASE) for s in (5, 10, 15)]
    for offset, cost in scenarios:
        print(f"Cost {cost} bps round trip, offset {offset}", flush=True)
        result = replay(m, offset, cost, output, lot)
        rows.extend(summarize(result, offset, cost))
    table = pd.DataFrame(rows)
    table.to_csv(output / "metrics.csv", index=False)
    report(table, output)
    meta.update(
        eligible=int(m.eligible.any(axis=0).sum()),
        capital=CAPITAL,
        lot=lot,
        cost_bps=COSTS,
        min_turnover=MIN_TURNOVER,
        participation=PARTICIPATION,
        max_target_weight=MAX_WEIGHT,
        test_start=str(CUT.date()),
        period=PERIOD,
        hypotheses=len(result) - 2,
        status="RESEARCH_ONLY",
        orders_sent=False,
        paper_approved=False,
        live_approved=False,
        untouched_holdout=False,
        calendar="observed weekdays",
        price_only=True,
    )
    (output / "run.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--input", type=Path, required=True, dest="path")
    p.add_argument("--source", choices=["project", "candles", "history"], default="project")
    p.add_argument("--lot", type=int, default=1)
    p.add_argument("--output", type=Path, required=True)
    run(**vars(p.parse_args()))
