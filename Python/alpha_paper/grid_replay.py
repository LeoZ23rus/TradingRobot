"""Vectorised long-only D1 simulator for an offline candidate grid."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .model import costs
from .reserve import FUND

SCENARIOS = {"base": (1, 1), "double": (2, 1), "delay": (1, 2)}


@dataclass
class Run:
    nav: np.ndarray
    turnover: np.ndarray
    paid: np.ndarray
    exit_cost: np.ndarray
    fills: np.ndarray
    writeoffs: np.ndarray
    stale_days: np.ndarray
    receipts: list


def value(qty, px):
    return np.einsum("ij,j->i", qty, px)


def rebalance(m, t, weights, held, cash, c, buy, sell, limited, fund):
    # Desired quantities are fixed using the previous close. The opening price
    # can only affect execution, including capacity and affordability checks.
    previous = m.mark[t - 1]
    nav = cash + value(held, previous)
    goal = np.floor(weights * nav[:, None] / np.where(previous > 0, previous, np.inf))
    opening = m.open[t]
    available = np.isfinite(opening) & (opening > 0) & ~m.scale_break[t]
    mark = np.where(available, opening, previous)
    px = np.where(available, opening, 0.0)
    liquid = m.adv[t - 1] >= c["min_adv"]
    budget = m.adv[t - 1] * c["max_adv_fraction"]
    if limited:
        budget = np.minimum(budget, c["max_order_rub"])
    cap = np.floor(budget / np.where(available, opening, np.inf))
    delta = goal - held
    if limited:
        small = (
            (held > 0) & (goal > 0) & (np.abs(delta) * previous < 0.02 * nav[:, None])
        )
        small &= (value(held, previous) <= 0.95 * nav)[:, None]
        delta[small] = 0
    sold = np.minimum(np.maximum(-delta, 0), cap)
    proceeds = value(sold, px)
    held -= sold
    cash += proceeds * (1 - sell)
    gap = np.abs(opening / np.where(previous > 0, previous, np.nan) - 1)
    can_buy = available & liquid & (gap < c["max_gap"]) & np.isfinite(m.close[t - 1])
    wanted = np.minimum(np.maximum(delta, 0), np.where(can_buy, cap, 0))
    gross = value(held, mark)
    equity = cash + gross
    max_name = np.full(len(px), c["max_name"], dtype=float)
    max_name[fund] = 0.95
    room = np.maximum(equity[:, None] * max_name - held * mark, 0) / (
        1 + max_name * buy
    )
    wanted = np.minimum(wanted, np.floor(room / np.where(available, opening, np.inf)))
    stock_px = px.copy()
    stock_px[fund] = 0
    stock = gross - held[:, fund] * mark[fund]
    headroom = np.maximum(c["max_exposure"] * equity - stock, 0)
    desired = value(wanted, stock_px)
    scale = np.minimum(
        1, headroom / np.maximum(desired * (1 + c["max_exposure"] * buy), 1e-12)
    )
    reserve = wanted[:, fund].copy()
    wanted = np.floor(wanted * scale[:, None])
    wanted[:, fund] = reserve
    ceiling = np.minimum(
        cash / (1 + buy), np.maximum(0, 0.95 * equity - gross) / (1 + 0.95 * buy)
    )
    scale = np.minimum(1, ceiling / np.maximum(value(wanted, px), 1e-12))
    bought = np.floor(wanted * scale[:, None])
    spent = value(bought, px)
    held += bought
    cash -= spent * (1 + buy)
    if (cash < -1e-6).any() or (held < 0).any():
        raise ArithmeticError("Unexpected borrowing")
    return bought - sold, spent + proceeds, spent * buy + proceeds * sell


def replay(m, plans, c, start, scenario, *, limited=False, stop=None, capture=True):
    multi, lag = SCENARIOS[scenario]
    n_assets = len(m.symbols)
    fund = m.symbols.get_loc(FUND)
    end = len(m.dates) if stop is None else stop
    if c["mode"] != "PAPER" or not 0 < start < end or start not in plans:
        raise ValueError("Invalid replay start")
    n = len(plans[start])
    cash = np.full(n, float(c["capital"]))
    held = np.zeros((n, n_assets))
    nav = np.empty((end - start, n))
    buy, sell = (multi * k / 10000 for k in costs(c))
    if max(buy, sell) >= 1:
        raise ValueError("Invalid fees")
    paid, turnover = np.zeros((2, n))
    fills, writeoffs, stale_days = np.zeros((3, n), dtype=int)
    stale = np.zeros(n_assets, dtype=int)
    receipts = []
    last = None

    def remove(mask):
        if mask.any():
            writeoffs[:] += np.count_nonzero(held[:, mask], axis=1)
            held[:, mask] = 0

    for t in range(start, end):
        missing = ~np.isfinite(m.open[t])
        stale = np.where(missing, stale + 1, 0)
        remove(m.scale_break[t] | (stale >= 20))
        if t - lag >= start and t - lag in plans:
            last = t - lag
        if last is not None and t - last - lag < (10 if limited else 1):
            w = plans[last]
            if (
                w.shape != held.shape
                or not np.isfinite(w).all()
                or (w < 0).any()
                or (w.sum(axis=1) > 0.93000001).any()
            ):
                raise ValueError("Invalid target")
            delta, gross, fee = rebalance(
                m, t, w, held, cash, c, buy, sell, limited, fund
            )
            paid += fee
            turnover += gross
            fills += np.count_nonzero(delta, axis=1)
            if limited and capture:
                for i, j in zip(*np.nonzero(delta), strict=True):
                    units = delta[i, j]
                    price = m.open[t, j]
                    receipts.append(
                        (
                            scenario,
                            i,
                            m.dates[last],
                            m.dates[t],
                            m.symbols[j],
                            units,
                            price,
                            abs(units) * price * (buy if units > 0 else sell),
                        )
                    )
        remove(m.intraday_break[t])
        if missing.any():
            stale_days += np.any(held[:, missing] > 0, axis=1)
        mark = value(held, m.mark[t])
        nav[t - start] = cash + mark * (1 - sell)
    if not np.isfinite(nav).all() or (nav <= 0).any():
        raise ArithmeticError("Invalid equity curve")
    return Run(nav, turnover, paid, mark * sell, fills, writeoffs, stale_days, receipts)


def metrics(nav):
    """Include the starting balance at row zero."""
    return (
        100 * (nav[-1] / nav[0] - 1),
        100 * np.min(nav / np.maximum.accumulate(nav, axis=0) - 1, axis=0),
    )


def adjusted_score(runs, left, right):
    results = []
    for name in SCENARIOS:
        total, dd = metrics(runs[name].nav[left : right + 1])
        results.append((total - total[0], np.maximum(0, dd[0] - dd)))
    return np.minimum.reduce([e for e, _ in results]) - 0.5 * np.maximum.reduce(
        [d for _, d in results]
    )


def select(runs, left, right, plans, first, asof, specs):
    """Only read through asof. One distinct trajectory and primary factor per pick."""
    score = adjusted_score(runs, left, right)
    order = np.argsort(-score[1:], kind="stable") + 1
    eligible = order[score[order] > 1e-8]
    periods = [t for t in plans if first <= t < asof]
    families = set()
    picked = []
    for i in eligible:
        family = specs[i - 1][0]
        if family in families or any(
            all(np.array_equal(plans[t][i], plans[t][j]) for t in periods)
            for j in picked
        ):
            continue
        picked.append(int(i))
        families.add(family)
        if len(picked) == 3:
            break
    return int(order[0]), picked or [0], score
