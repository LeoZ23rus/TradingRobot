"""Monthly V0148 hypotheses. No prices past the decision close enter the fit."""

from __future__ import annotations

from collections import deque
from itertools import product

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import portfolio

from .event_features import FIELDS
from .event_lab import timeline
from .reserve import FUND

PRIMARY = (
    "mom21",
    "mom63",
    "mom126",
    "skip21",
    "efficiency",
    "near_high",
    "residual",
    "ridge",
)
SECONDARY = (
    "dip5",
    "dip21",
    "low_vol",
    "low_downside",
    "turnover",
    "gap_resilience",
    "hit_rate",
    "news",
)
MARKET = ("open", "breadth", "carry", "calm")
FILTER = ("eligible", "positive", "beat63", "beat21_126")
SPECS = list(product(PRIMARY, SECONDARY, MARKET, FILTER, (2, 5), (0.05, 0.10), (1, 3)))
SPEC_NAMES = ("primary", "secondary", "market", "filter", "names", "weight", "months")
START = pd.Timestamp("2023-10-01")
TEST = pd.Timestamp("2025-01-01")


def label(i):
    return "/".join(map(str, SPECS[i - 1])) if i else "sbmm93"


def percentile(raw, eligible):
    return raw.where(eligible).rank(axis=1, pct=True).to_numpy()


def training_return(m, t, ids, known):
    end = t + 22
    if end > known or known >= len(m.dates):
        raise ValueError("Unsettled forward return")
    a, b = m.open[t + 1, ids], m.open[end, ids]
    broken = m.scale_break[t + 2 : end + 1, ids].any(axis=0) | m.intraday_break[
        t + 1 : end, ids
    ].any(axis=0)
    return np.clip(
        np.where(
            ~np.isfinite(a), 0, np.where(broken | ~np.isfinite(b), -0.4, b / a - 1)
        ),
        -0.4,
        0.4,
    )


def features(m, events):
    eligible = m.eligible
    cl = pd.DataFrame(m.close, index=m.dates, columns=m.symbols)
    op = pd.DataFrame(m.open, index=m.dates, columns=m.symbols)
    adv = pd.DataFrame(m.adv, index=m.dates, columns=m.symbols)
    daily = cl.pct_change(fill_method=None)
    returns = {k: cl / cl.shift(k) - 1 for k in (21, 63, 126)}
    market = daily.where(eligible).median(axis=1)
    sigma = market.rolling(21, min_periods=18).std()
    calm = (sigma <= sigma.rolling(252, min_periods=200).median()).to_numpy()
    beta = (
        daily.rolling(126, min_periods=110)
        .cov(market)
        .div(market.rolling(126, min_periods=110).var().replace(0, np.nan), axis=0)
        .clip(-3, 3)
    )
    residual = daily - beta.mul(market, axis=0)
    gap = op / cl.shift() - 1
    raw = {
        "mom21": returns[21],
        "mom63": returns[63],
        "mom126": returns[126],
        "skip21": (cl.shift(21) / cl.shift(252) - 1).where(
            pd.DataFrame(m.extreme, index=cl.index, columns=cl.columns)
            .rolling(253)
            .max()
            == 0
        ),
        "efficiency": (cl - cl.shift(63))
        / cl.diff().abs().rolling(63, min_periods=60).sum().replace(0, np.nan),
        "near_high": cl / cl.rolling(126, min_periods=120).max(),
        "residual": residual.rolling(63, min_periods=58).sum(),
        "dip5": 1 - cl / cl.shift(5),
        "dip21": 1 - cl / cl.rolling(21, min_periods=19).mean(),
        "low_vol": -daily.rolling(63, min_periods=58).std(),
        "low_downside": -daily.clip(upper=0).pow(2).rolling(63, min_periods=58).mean(),
        "turnover": adv / adv.shift(42).replace(0, np.nan),
        "gap_resilience": gap.clip(upper=0).rolling(42, min_periods=38).mean(),
        "hit_rate": daily.gt(0).where(daily.notna()).rolling(42, min_periods=38).mean(),
    }
    ranks = {k: percentile(v, eligible) for k, v in raw.items()}
    return (
        ranks,
        {k: x.to_numpy() for k, x in returns.items()},
        calm,
        timeline(m, events),
    )


def cohorts(m, events):
    ranks, ret, calm, tape = features(m, events)
    history = deque(maxlen=120)
    pending = deque()
    for t in np.flatnonzero(~m.dates.to_period("M").duplicated()):
        if t < 253:
            continue
        while pending and pending[0][0] + 22 <= t:
            u, ids, matrix = pending.popleft()
            y = training_return(m, u, ids, t)
            history.append((u, matrix, y - y.mean()))
        bits = np.bitwise_or.reduce(tape[t - 20 : t + 1], axis=0)
        news = ((bits[:, None] >> np.arange(len(FIELDS))) & 1).astype(float)
        tags = dict(zip(FIELDS, news.T, strict=True))
        balance = (
            tags["better"]
            + tags["growth"]
            - tags["worse"]
            - tags["decline"]
            - 2 * tags["risk"]
            - tags["placement"]
            - 0.5 * tags["uncertain"]
        )
        signal = {k: v[t] for k, v in ranks.items()}
        signal["news"] = (
            pd.Series(balance).where(m.eligible[t]).rank(pct=True).to_numpy()
        )
        price = np.nan_to_num(np.column_stack(list(signal.values())) - 0.5)
        x = np.column_stack((price, news, bits != 0, news * price[:, [1]]))
        ids = np.flatnonzero(m.eligible[t])
        if len(ids) >= portfolio.MIN_NAMES:
            pending.append((t, ids, x[ids]))
        if m.dates[t] < START:
            continue
        ridge = np.full(len(m.symbols), np.nan)
        if len(history) >= 12 and len(ids):
            train = np.concatenate([item[1] for item in history])
            train -= train.mean(axis=0)
            y = np.concatenate([item[2] for item in history])
            slope = np.linalg.solve(
                train.T @ train + 20 * np.eye(x.shape[1]), train.T @ y
            )
            ridge[ids] = pd.Series(x[ids] @ slope).rank(pct=True).to_numpy()
        signal["ridge"] = ridge
        audit = {
            "asof": str(m.dates[t].date()),
            "cohorts": len(history),
            "trained_through": str(m.dates[history[-1][0] + 22].date())
            if history
            else None,
            "observations": sum(len(item[2]) for item in history),
            "news_symbols_21": int((bits != 0).sum()),
            "liquid": len(ids),
        }
        yield t, signal, {k: r[t] for k, r in ret.items()}, calm[t], audit


def make_grid(data, events, c):
    if c["mode"] != "PAPER" or set(data.symbol) != {*c["symbols"], FUND}:
        raise ValueError("Expected PAPER equity universe plus SBMM")
    m = portfolio.Market(data[data.symbol != FUND], c["min_adv"])
    panel = portfolio.Market(data, c["min_adv"])
    j = panel.symbols.get_loc(FUND)
    ref = panel.close[:, j]
    if (
        not panel.dates.equals(m.dates)
        or not panel.symbols.drop(FUND).equals(m.symbols)
        or m.dates[0] >= pd.Timestamp("2022-01-01")
        or not np.isfinite(ref[m.dates >= pd.Timestamp("2023-01-01")]).all()
    ):
        raise ValueError("Missing history or misaligned SBMM calendar")
    idx = np.array(
        list(product(range(8), range(8), range(4), range(4), (2, 5), (5, 10), (1, 3)))
    )
    a, b, g, h, count, pct, period = idx.T
    cap = np.minimum(np.minimum(pct / 100, c["max_name"]), c["max_exposure"] / count)
    plans = {}
    audit = []
    last = None
    for t, signal, ret, calm, record in cohorts(m, events):
        pool = m.eligible[t]
        f = {k: ref[t] / ref[t - k] - 1 for k in ret}
        gates = np.array(
            [
                True,
                (ret[63][pool] > 0).mean() >= 0.5 if pool.any() else False,
                np.median(ret[63][pool]) > f[63] if pool.any() else False,
                calm,
            ]
        )
        filters = (
            np.stack(
                [
                    pool,
                    ret[63] > 0,
                    ret[63] > f[63],
                    (ret[21] > f[21]) & (ret[126] > f[126]),
                ]
            )
            & pool
        )
        # Sort only the 256 unique ranking/filter combinations. Stable ties by ticker.
        x = np.stack([signal[k] for k in PRIMARY])[:, None, None, :]
        y = np.stack([signal[k] for k in SECONDARY])[None, :, None, :]
        score = np.where(filters[None, None, :, :], x + y, np.nan)
        order = np.argsort(-score, axis=-1, kind="stable")[:, :, :, :5]
        good = np.isfinite(np.take_along_axis(score, order, axis=-1))
        active = (
            good[a, b, h]
            & (np.arange(order.shape[-1]) < count[:, None])
            & gates[g, None]
        )
        w = np.zeros((len(SPECS), len(m.symbols)))
        if pool.sum() >= portfolio.MIN_NAMES:
            w[np.arange(len(SPECS))[:, None], order[a, b, h]] = active * cap[:, None]
        if (m.dates[t].month - 1) % 3:
            if last is None:
                raise ValueError("Missing first quarter close")
            w[period == 3] = last[period == 3]
        last = w
        w = np.vstack([np.zeros(len(m.symbols)), w])
        plans[t] = np.insert(w, j, 0.93 - w.sum(axis=1), axis=1)
        audit.append(record)
    if not plans or m.dates[next(iter(plans))].to_period("M") != START.to_period("M"):
        raise ValueError("Missing calibration start")
    return panel, plans, audit
