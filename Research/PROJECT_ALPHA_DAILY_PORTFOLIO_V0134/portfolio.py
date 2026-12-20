"""Causal D1 cross-sectional lab. No broker interface or trading permissions."""

from __future__ import annotations

import math
from itertools import combinations

import numpy as np
import pandas as pd

CAPITAL = 1_000_000.0
PERIOD = 20
MIN_NAMES = 15
MIN_TURNOVER = 50_000_000
PARTICIPATION = 0.005
MAX_WEIGHT = 0.15
FACTORS = ("mom120", "reversal5", "breakout55", "low_vol60", "strength60", "liquidity20")
DEFENSIVE = ("trend_mom120", "trend_mom120_lowvol")
BENCH = "equal_weight"
ADAPTIVE = "walk_forward"


class Market:
    """All time windows run on a common weekday calendar. No price fills for signals."""

    def __init__(self, bars, min_turnover=MIN_TURNOVER):
        def panel(field):
            return bars.pivot(index="market_date", columns="symbol", values=field).astype(float)

        c, o, h, low = (panel(key) for key in ("close", "open", "high", "low"))
        self.dates, self.symbols = c.index, c.columns
        prev = c.ffill().shift()
        ret = c.pct_change(fill_method=None)
        gap = o / prev
        ratio = c / prev
        extreme = (ratio - 1).abs().ge(0.5) | (gap - 1).abs().ge(0.5) | ((h - low) / prev).ge(0.5)
        # No unverified split conversions. Treat a discontinuous mark on a held
        # position as an unresolved loss in the stress ledger, never a windfall.
        self.scale_break = ((gap > 3) | (gap < 1 / 3)).values
        self.intraday_break = ((c / o > 3) | (c / o < 1 / 3)).values
        self.extreme = extreme.values
        self.open = o.values
        self.close = c.values
        self.mark = c.ffill().fillna(0).values
        self.adv = panel("value").rolling(20, min_periods=18).median().fillna(0).values
        vol = ret.rolling(60, min_periods=55).std().replace(0, np.nan)
        factors = {
            "mom120": c / c.shift(120) - 1,
            "reversal5": 1 - c / c.shift(5),
            "breakout55": c / h.shift().rolling(55, min_periods=50).max() - 1,
            "low_vol60": -vol,
            "strength60": (c / c.shift(60) - 1) / vol,
            "liquidity20": pd.DataFrame(self.adv, index=c.index, columns=c.columns),
        }
        eligible = (
            c.notna().rolling(121).sum().ge(115)
            & extreme.rolling(121).max().eq(0)
            & (self.adv >= min_turnover)
        )
        for values in factors.values():
            eligible &= np.isfinite(values)
        self.eligible = eligible.values
        self.up = factors["mom120"].gt(0).values
        self.ranks = {
            k: v.where(eligible).rank(axis=1, pct=True).values for k, v in factors.items()
        }

    def targets(self, offset=0):
        """Generate 6 single factors, all 15 pairs and two fixed trend rules."""
        pairs = list(combinations(FACTORS, 2))
        keys = [BENCH, *FACTORS, *("+".join(pair) for pair in pairs), *DEFENSIVE]
        out = {key: {} for key in keys}
        for t in range(120 + offset, len(self.dates), PERIOD):
            pool = np.flatnonzero(self.eligible[t])
            if len(pool) < MIN_NAMES:
                for model in keys:
                    out[model][t] = np.zeros(len(self.symbols))
                continue
            n = math.ceil(len(pool) / 5)
            scores = {key: self.ranks[key][t] for key in FACTORS}
            for a, b in pairs:
                scores[a + "+" + b] = scores[a] + scores[b]
            scores[DEFENSIVE[0]] = scores["mom120"]
            scores[DEFENSIVE[1]] = scores["mom120+low_vol60"]
            out[BENCH][t] = self.eligible[t].astype(float) / len(pool)
            for key, score in scores.items():
                w = np.zeros(len(self.symbols))
                picks = pool[np.argsort(-score[pool], kind="stable")[:n]]
                if key in DEFENSIVE:
                    if self.up[t, pool].mean() < 0.5:
                        picks = []
                    else:
                        picks = picks[self.up[t, picks]]
                w[picks] = min(MAX_WEIGHT, 1 / n)
                out[key][t] = w
        return out


def execute(cash, shares, goal, opening, fee, capacity, lot, sell_fee=None):
    """Sell before buying. No missing-open substitutions, borrowing or shorting."""
    price = np.nan_to_num(opening, nan=0.0)
    bound = np.floor(capacity / np.where(price > 0, price, np.inf) / lot) * lot
    sell = np.minimum(np.maximum(shares - goal, 0), bound)
    buy = np.minimum(np.maximum(goal - shares, 0), bound)
    proceeds = np.dot(sell, price)
    cash += proceeds * (1 - (fee if sell_fee is None else sell_fee))
    cost = np.dot(buy, price) * (1 + fee)
    if cost > cash:
        buy = np.floor(buy * (cash / cost) / lot) * lot
    spent = np.dot(buy, price)
    cash -= spent * (1 + fee)
    if cash < -1e-6:
        raise ArithmeticError("Borrowing is disabled")
    return max(0.0, cash), buy - sell, spent + proceeds


def simulate(m, weights, bps, *, record=False, lot=1, stale_limit=PERIOD, side_bps=None):
    """Close decision -> following market open. Unfilled buys expire after one open."""
    if not (0 <= bps < 10000) or lot < 1:
        raise ValueError("Invalid cost/lot")
    fee = sell_fee = bps / 20000
    if side_bps is not None:
        buy_bps, sell_bps = side_bps
        if min(side_bps) < 0 or not math.isclose(buy_bps + sell_bps, bps):
            raise ValueError("Invalid side costs")
        fee, sell_fee = buy_bps / 10000, sell_bps / 10000
    shares = np.zeros(len(m.symbols))
    stale = np.zeros_like(shares, dtype=int)
    cash = CAPITAL
    goal = shares.copy()
    daily, trades, incidents = [], [], []
    pending = False
    last_cap = shares.copy()
    decision = None
    for t, day in enumerate(m.dates):
        held = shares > 0
        missing = np.isnan(m.open[t])
        stale = np.where(held & missing, stale + 1, 0)
        broken = held & m.scale_break[t]
        problem = broken if stale_limit is None else broken | (stale >= stale_limit)
        impaired = 0.0
        if problem.any():
            # No sale proceeds for disappearances or unresolved changes of unit.
            for j in np.flatnonzero(problem):
                loss = shares[j] * m.mark[t - 1, j]
                impaired += loss
                incidents.append((day, m.symbols[j], "SCALE" if broken[j] else "STALE", loss))
            shares[problem] = 0
            goal[problem] = 0
        turnover = charged = 0.0
        if t - 1 in weights or pending:
            if t - 1 in weights:
                decision = m.dates[t - 1]
                old = m.mark[t - 1]
                nav = cash + np.dot(shares, old)
                budget = weights[t - 1] * nav
                goal = np.floor(budget / np.where(old > 0, old, np.inf) / lot) * lot
                # Never increase an unavailable position on an exit retry.
                goal[np.isnan(m.close[t - 1])] = 0
            cap = m.adv[t - 1] * PARTICIPATION
            # A sell retry after a long halt uses the last known active turnover.
            cap = np.where((shares > goal) & (cap == 0), last_cap, cap)
            cash, delta, turnover = execute(cash, shares, goal, m.open[t], fee, cap, lot, sell_fee)
            if turnover > 0:
                amount = np.nan_to_num(m.open[t]) * delta
                charged = np.maximum(amount, 0).sum() * fee - np.minimum(amount, 0).sum() * sell_fee
            shares += delta
            if record:
                for j in np.flatnonzero(delta):
                    price = m.open[t, j]
                    trades.append(
                        (
                            decision,
                            day,
                            m.symbols[j],
                            delta[j],
                            price,
                            (fee if delta[j] > 0 else sell_fee) * abs(delta[j]) * price,
                        )
                    )
            goal = np.minimum(goal, shares)
            pending = (shares > goal).any()
        last_cap = np.where(m.adv[t] > 0, m.adv[t] * PARTICIPATION, last_cap)
        for j in np.flatnonzero((shares > 0) & m.intraday_break[t]):
            loss = shares[j] * m.open[t, j]
            impaired += loss
            incidents.append((day, m.symbols[j], "INTRADAY_SCALE", loss))
            shares[j] = goal[j] = 0
        gross = np.dot(shares, m.mark[t])
        # Daily estimated liquidation value includes the unpaid exit cost.
        equity = cash + gross * (1 - sell_fee)
        if equity <= 0 or not np.isfinite(equity):
            raise ArithmeticError("Invalid portfolio equity")
        daily.append(
            (
                equity,
                cash,
                gross,
                turnover,
                charged,
                impaired,
                int((shares > 0).sum()),
                int((missing & (shares > 0)).sum()),
                int((m.extreme[t] & (held | (shares > 0))).sum()),
            )
        )
    frame = pd.DataFrame(
        daily,
        index=m.dates,
        columns=[
            "equity",
            "cash",
            "gross",
            "turnover",
            "paid",
            "writeoff",
            "names",
            "stale",
            "extreme",
        ],
    )
    return (
        frame,
        pd.DataFrame(trades, columns=["signal", "fill", "symbol", "units", "price", "cost"]),
        pd.DataFrame(incidents, columns=["date", "symbol", "reason", "rub"]),
    )
