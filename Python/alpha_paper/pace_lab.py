"""Matched D1 execution scenarios through the actual PAPER order state machine."""

from __future__ import annotations

from copy import deepcopy

import numpy as np
import pandas as pd

from .engine import advance, fill_rate, initial
from .model import wilders
from .news import MSK
from .reserve import FUND, reserve_config


def make_days(bars):
    fund = bars.loc[bars.symbol == FUND].sort_values("market_date").copy()
    prior = fund.close.shift()
    tr = pd.concat(
        [fund.high - fund.low, (fund.high - prior).abs(), (fund.low - prior).abs()],
        axis=1,
    ).max(axis=1)
    fund["atr"] = wilders(tr.to_frame("tr"))["tr"].shift()
    fund["adv"] = fund.value.rolling(20).median().shift()
    fund["previous"] = prior
    fund["signal_day"] = fund.market_date.shift().dt.strftime("%Y-%m-%d")
    fund = fund[fund.market_date >= "2024-01-01"]
    if fund.empty or fund.isna().any().any():
        raise ValueError("Missing fund warm-up")
    return list(fund.itertuples(index=False))


def session(day, state, c, adverse):
    goal = {
        "weight": 0.93,
        "close": day.previous,
        "atr14": day.atr,
        "median_turnover": day.adv,
    }
    signals = {"asof": day.signal_day, "defensive": False, "rows": {FUND: goal}}
    start = int(day.market_date.tz_localize(MSK).timestamp()) + 10 * 3600 + 600
    # Multiple distinct, hypothetical liquid snapshots, no news veto or index shock.
    # The adverse price is a stress assumption for all buys, never a signal feature.
    px = day.high if adverse else day.open

    def snapshot(at):
        book = {
            "at": at,
            "bid": px * (1 - c["sell"]["half_spread_bps"] / 1e4),
            "ask": px * (1 + c["buy"]["half_spread_bps"] / 1e4),
            "lot": 1,
            "bid_lots": 1000000,
            "ask_lots": 1000000,
        }
        tick = {"at": at, "connected": True, "index": 0.0, "books": {FUND: book}}
        feed = {
            "asof": at,
            "counts": {"ISS": 1, "CBR": 1, "CBR_PRESS": 1},
            "events": [],
        }
        return advance(state, tick, signals, feed, c, at)

    for i in range(int(c["recovery_ticks"]) - 1):
        snapshot(start + i)
    at = start + int(c["recovery_ticks"])
    for _ in range(10):
        snapshot(at)
        fills = snapshot(at + 1)
        if not fills or not c.get("_paced_v144"):
            break
        at += 301
    if any(
        o["status"] in {"PENDING", "PARTIAL", "UNKNOWN"}
        for o in state["orders"].values()
    ):
        raise ValueError("Liquid D1 assumption failed")
    # Mark to the estimated liquidation bid. Do not place orders after seeing the close.
    marked = (
        state["positions"].get(FUND, 0)
        * day.close
        * (1 - c["sell"]["half_spread_bps"] / 1e4)
    )
    state["equity"] = state["cash"] + marked
    state["peak"] = max(state["peak"], state["equity"])
    return state["equity"] - marked * fill_rate(c, "sell")


def simulate(days, c, adverse=False):
    s = initial(c["capital"])
    return np.array([session(d, s, c, adverse) for d in days])


def first_positive(values, capital):
    hits = np.flatnonzero(values > capital)
    return int(hits[0] + 1) if len(hits) else None


def after_archive(days, c):
    # Historical extension, reset to cash with all charges. This is not a forward test.
    later = [d for d in days if d.market_date > pd.Timestamp("2026-07-07")]
    if not later:
        return None
    report = {
        "start": str(later[0].market_date.date()),
        "end": str(later[-1].market_date.date()),
        "sessions": len(later),
    }
    for name in ("single", "paced"):
        value = simulate(later, {**reserve_config(c), "_paced_v144": name == "paced"})
        report[name + "_rub"] = float(value[-1] - c["capital"])
    return report


def matched(bars, c):
    days = make_days(bars)
    dates = pd.DatetimeIndex([d.market_date for d in days])
    starts = np.where(~dates.to_period("M").duplicated())[0]
    rows = []
    full = pd.DataFrame(index=dates)
    for scenario in ["base", "double", "high"]:
        rules = deepcopy(reserve_config(c))
        if scenario == "double":
            for side in ["buy", "sell"]:
                for field in rules[side]:
                    rules[side][field] *= 2
        for start in starts:
            span = days if start == 0 else days[start : start + 252]
            pair = {}
            for name in ("single", "paced"):
                values = simulate(
                    span, {**rules, "_paced_v144": name == "paced"}, scenario == "high"
                )
                pair[name] = values
                if start == 0:
                    full[f"{scenario}_{name}"] = values
            for n in (21, 63, 252):
                if len(span) < n:
                    continue
                row = {
                    "scenario": scenario,
                    "start": str(dates[start].date()),
                    "sessions": n,
                    "end": str(dates[start + n - 1].date()),
                }
                for name, v in pair.items():
                    row[name + "_net_rub"] = v[n - 1] - rules["capital"]
                    row[name + "_first_positive"] = first_positive(
                        v[:n], rules["capital"]
                    )
                row["delta_rub"] = pair["paced"][n - 1] - pair["single"][n - 1]
                rows.append(row)
    return pd.DataFrame(rows), full
