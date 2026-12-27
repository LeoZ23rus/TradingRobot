"""Locked candidate and same-start reference. Both are isolated PAPER accounts."""

from __future__ import annotations

import time

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import portfolio

from .clock import in_window, link_error
from .engine import fill_rate, valid_book
from .reserve import FUND

TRIAL = "grid_1603"
CONTROL = "grid_148_passive"


def monthly(data, c):
    """Compute only rule 1603 from already closed bars, never read a lab report."""
    names = set(c["symbols"])
    if c["mode"] != "PAPER" or not c.get("_reserve") or set(data.symbol) != names:
        raise ValueError("Wrong shadow universe")
    days = data.market_date.drop_duplicates().sort_values()
    bars = data[data.market_date >= days.iloc[-min(360, len(days))]]
    m = portfolio.Market(bars[bars.symbol != FUND], c["min_adv"])
    fund = bars[bars.symbol == FUND].set_index("market_date").close
    if fund.empty or m.dates[-1] != fund.index.max():
        raise ValueError("Mismatched shadow calendar")
    ref = fund.reindex(m.dates).to_numpy()
    t = int(np.flatnonzero(~m.dates.to_period("M").duplicated())[-1])
    pool = m.eligible[t]
    if (
        t < 170
        or not np.isfinite(ref[t - 63 : t + 1]).all()
        or pool.sum() < portfolio.MIN_NAMES
    ):
        raise ValueError("Insufficient monthly data")
    ret = m.close[t] / m.close[t - 63] - 1
    carry = ref[t] / ref[t - 63] - 1
    median = np.median(ret[pool])
    names = []
    if median > carry:
        speed = np.divide(
            m.adv[t],
            m.adv[t - 42],
            out=np.full(len(pool), np.nan),
            where=m.adv[t - 42] > 0,
        )
        ranks = [
            pd.Series(x).where(pool).rank(pct=True).to_numpy() for x in (ret, speed)
        ]
        score = ranks[0] + ranks[1]
        available = np.flatnonzero(np.isfinite(score))
        ids = available[np.argsort(-score[available], kind="stable")[:2]]
        names = m.symbols[ids].tolist()
    return {
        "decision": str(m.dates[t].date()),
        "asof": str(m.dates[-1].date()),
        "symbols": names,
        "median63": float(median),
        "fund63": float(carry),
        "deployment_allowed": False,
    }


def view(signals, c):
    plan = (signals or {}).get("grid148")
    if (
        not plan
        or plan.get("deployment_allowed") is not False
        or plan.get("asof") != signals["asof"]
    ):
        return None
    names = plan["symbols"]
    if (
        len(names) > 2
        or len(set(names)) != len(names)
        or FUND in names
        or not set(names) <= set(signals["rows"])
        or not set(names) <= set(c["symbols"])
    ):
        return None
    cap = min(0.10, c["max_name"], c["max_exposure"] / 2)
    goals = {**dict.fromkeys(names, cap), FUND: 0.93 - cap * len(names)}
    return {
        "asof": signals["asof"],
        "defensive": signals["defensive"],
        "rows": {
            s: {**r, "weight": goals.get(s, 0.0)} for s, r in signals["rows"].items()
        },
    }


def matched(items):
    handles = [items[name] for name in (TRIAL, CONTROL)]
    starts = []
    for account in handles:
        with account.db as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS experiment(started REAL PRIMARY KEY)"
            )
            starts.append(db.execute("SELECT started FROM experiment").fetchone())
    if starts == [None, None] and all(not a.read()["last"] for a in handles):
        stamp = time.time()
        for account in handles:
            with account.db as db:
                db.execute("INSERT INTO experiment VALUES (?)", (stamp,))
        return True
    return starts[0] is not None and starts[0] == starts[1]


def mark(s, tick, now, c, reconcile):
    if (
        reconcile
        or s["mode"] == "EMERGENCY"
        or s["halt"]
        or not in_window(now)
        or not in_window(tick["at"])
        or link_error(tick, now, c)
        or s["last"] != tick["at"]
    ):
        return None
    amount = s["cash"]
    for name, qty in s["positions"].items():
        b = tick.get("books", {}).get(name)
        if not valid_book(b, now, c) or qty % b["lot"]:
            return None
        amount += qty * b["bid"] * (1 - fill_rate(c, "sell"))
    return amount
