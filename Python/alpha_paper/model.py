"""One close-time signal for D1 research and prospective virtual trading."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import portfolio

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "TradingRobotData"
SOURCE = DATA / "market_data_sources_v01" / "moex_iss_d1.csv"
SETTINGS = Path(__file__).with_name("settings.json")
LAB = DATA / "paper_v0135"


def config(path=SETTINGS):
    c = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if any(k in c for k in ("_reserve", "_size_fund_only", "_paced_v144")):
        raise ValueError("Reserve rules require a dedicated paper account")
    if c["mode"] != "PAPER":
        raise ValueError("Only PAPER is supported")
    for key in ("buy", "sell"):
        if set(c[key]) != {
            "broker_bps",
            "exchange_bps",
            "other_bps",
            "slippage_bps",
            "half_spread_bps",
        }:
            raise ValueError("Incomplete tariff")
        if not all(0 <= n < 1000 for n in c[key].values()):
            raise ValueError("Invalid tariff")
    for key in (
        "capital",
        "max_book_age_seconds",
        "news_ttl_seconds",
        "max_spread_bps",
        "order_ttl_seconds",
        "max_order_rub",
        "min_adv",
        "recovery_ticks",
    ):
        if not math.isfinite(c[key]) or c[key] <= 0:
            raise ValueError(key)
    for key in (
        "max_gap",
        "max_index_move",
        "daily_loss",
        "max_drawdown",
        "max_name",
        "max_exposure",
        "max_book_fraction",
        "max_adv_fraction",
    ):
        if not 0 < c[key] <= 1:
            raise ValueError(key)
    if not 0 <= c["rebalance_band"] < c["max_name"]:
        raise ValueError("Invalid rebalance band")
    symbols = c["symbols"]
    if len(set(symbols)) != len(symbols) or not all(
        re.fullmatch("[A-Z0-9][A-Z0-9-]{0,11}", s) for s in symbols
    ):
        raise ValueError("Invalid universe")
    return c


def costs(c):
    return tuple(sum(c[side].values()) for side in ("buy", "sell"))


def wilders(values, n=14):
    """Initial n-observation SMA, followed by Wilder smoothing. Reset after gaps."""
    x = values.to_numpy(dtype=float)
    out = np.full_like(x, np.nan)
    value = np.zeros(x.shape[1])
    count = np.zeros(x.shape[1], int)
    for t, row in enumerate(x):
        valid = np.isfinite(row)
        count = np.where(valid, count + 1, 0)
        value = np.where(
            valid, np.where(count <= n, value + row / n, value + (row - value) / n), 0.0
        )
        out[t] = np.where(count >= n, value, np.nan)
    return pd.DataFrame(out, index=values.index, columns=values.columns)


class Signals:
    def __init__(self, bars, cfg):
        self.cfg = cfg
        d = bars[bars.symbol.isin(cfg["symbols"])]
        m = self.market = portfolio.Market(d, min_turnover=cfg["min_adv"])

        def panel(k):
            return d.pivot(index="market_date", columns="symbol", values=k)

        c = panel("close")
        h, l = panel("high"), panel("low")
        v = panel("volume")
        fast = c.ewm(span=20, adjust=False, min_periods=20).mean()
        slow = c.ewm(span=50, adjust=False, min_periods=50).mean()
        up = wilders(c.diff().clip(lower=0))
        down = wilders((-c.diff()).clip(lower=0))
        rsi = (100 * up / (up + down)).mask((up + down) == 0, 50)
        tr = np.maximum(h - l, np.maximum((h - c.shift()).abs(), (l - c.shift()).abs()))
        atr = wilders(tr)
        risk = atr / c
        mom = c / c.shift(120) - 1
        volume = v / v.rolling(20, min_periods=18).median()
        # A historical breadth/volatility proxy, not an official index.
        eligible = pd.DataFrame(
            m.eligible & (m.adv >= cfg["min_adv"]), index=c.index, columns=c.columns
        )
        breadth = (mom > 0).where(eligible).mean(axis=1)
        basket = (
            c.pct_change(fill_method=None)
            .where(eligible.shift(1, fill_value=False))
            .median(axis=1)
        )
        sigma = basket.rolling(20, min_periods=16).std() * np.sqrt(252)
        self.defensive = (
            (breadth < 0.5)
            | (eligible.sum(axis=1) < 15)
            | (sigma > 0.35)
            | sigma.isna()
            | (basket.abs() > 0.035)
        ).to_numpy()
        self.vol_scale = (
            (0.15 / sigma.clip(lower=0.01)).clip(upper=1).fillna(0).to_numpy()
        )
        # A trend extrapolation hurdle, not a calibrated expected return.
        edge = (1 + mom) ** (20 / 120) - 1 - sum(costs(cfg)) / 10000
        score = (edge / risk + (fast / slow - 1) / risk).where(eligible)
        ok = (
            eligible
            & (c > slow)
            & (fast > slow)
            & (rsi >= 50)
            & (rsi <= 80)
            & (edge > 0)
            & (risk > 0)
            & (risk <= 0.06)
            & (volume >= 0.25)
        )
        self.features = {
            "close": c,
            "ema20": fast,
            "ema50": slow,
            "rsi14": rsi,
            "atr14": atr,
            "momentum120": mom,
            "volume_ratio20": volume,
            "median_turnover": pd.DataFrame(m.adv, index=c.index, columns=c.columns),
            "trend_after_cost_proxy": edge,
            "score": score,
            "eligible": ok,
        }
        self.score = score.where(ok).to_numpy()
        self.risk = risk.to_numpy()

    def plan(self, offset=0, blocked=None):
        """Refresh a quarter of the target every five sessions. No future observations."""
        m, c = self.market, self.cfg
        n = len(m.symbols)
        sleeves = np.zeros((4, n))
        last = np.zeros(n)
        decisions = {}
        for t in range(120 + offset, len(m.dates)):
            if self.defensive[t]:
                sleeves[:] = 0
                if last.any():
                    last = np.zeros(n)
                    decisions[t] = last
                continue
            if (t - 120 - offset) % 5:
                continue
            k = ((t - 120 - offset) // 5) % 4
            scores = self.score[t].copy()
            if blocked is not None:
                scores[blocked[t]] = np.nan
            order = np.argsort(-scores, kind="stable")
            picks = order[np.isfinite(scores[order])][:6]
            sleeves[k] = 0
            # A 2 ATR adverse move risks at most 0.5% of NAV per full target.
            sleeves[k, picks] = np.minimum(
                c["max_name"], 0.005 / (2 * self.risk[t, picks])
            )
            w = sleeves.mean(axis=0) * self.vol_scale[t]
            w *= min(1, c["max_exposure"] / max(w.sum(), 1e-12))
            if not np.allclose(last, w, atol=1e-8):
                decisions[t] = w.copy()
                last = w
        return decisions

    def ranking(self):
        frames = {key: value.iloc[-1] for key, value in self.features.items()}
        result = pd.DataFrame(frames)
        plan = self.plan()
        result["weight"] = plan[max(plan)] if plan else 0.0
        result["asof"] = self.market.dates[-1].date().isoformat()
        result["defensive"] = bool(self.defensive[-1])
        return result.sort_values(["eligible", "score"], ascending=False)
