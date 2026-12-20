"""V0136 research-only model. Hold a priced fund instead of crediting imaginary interest."""

from __future__ import annotations

from datetime import timedelta

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import sources

from .model import Signals, costs, wilders

FUND = "SBMM"
MODES = ("relative", "passive", "legacy_reserve", "relative_cash")


def reserve_config(c):
    if FUND in c["symbols"] or c["mode"] != "PAPER":
        raise ValueError("Use an equity-only list for the paper comparison")
    return {**c, "symbols": [*c["symbols"], FUND], "_reserve": True}


def align(bars, fund):
    if set(fund.symbol) != {FUND} or fund.market_date.duplicated().any():
        raise ValueError("Expected one SBMM record per day")
    dates = bars.market_date.unique()
    matched = fund[fund.market_date.isin(dates)].copy()
    if matched.empty or matched.market_date.max() != bars.market_date.max():
        raise ValueError("Stale SBMM history")
    return matched


def combined(path, fund_path):
    stocks, meta = sources.load(path)
    fund, info = sources.load(fund_path)
    end = min(stocks.market_date.max(), fund.market_date.max())
    stocks = stocks[stocks.market_date <= end]
    fund = align(stocks, fund)
    meta["fund_sha256"] = info["sha256"]
    return pd.concat([stocks, fund], ignore_index=True), meta


def relative_targets(model, ref):
    """First observed close of the month. No lookahead to the month-end calendar."""
    m = model.market
    c = model.cfg
    f = model.features
    prices = f["close"]
    past = prices.shift(21)
    skip = ref.shift(21)
    premia = [
        past.div(prices.shift(n)).div(skip / ref.shift(n), axis=0) - 1
        for n in (126, 252)
    ]
    score = (premia[0] + premia[1]) / 2
    risk = f["atr14"] / prices
    ok = pd.DataFrame(m.eligible.copy(), index=m.dates, columns=m.symbols)
    ok &= (
        (f["ema20"] > f["ema50"]) & (prices > f["ema50"]) & (risk > 0) & (risk <= 0.06)
    )
    ok &= (f["rsi14"] >= 40) & (f["rsi14"] <= 80) & (f["volume_ratio20"] >= 0.25)
    ok &= prices.notna().rolling(253).sum().ge(240) & pd.DataFrame(
        m.extreme, index=m.dates, columns=m.symbols
    ).rolling(253).sum().eq(0)
    threshold = sum(costs(c)) / 1e4
    rank = (score / risk).where(ok & (premia[0] > 0) & (premia[1] > 0)).to_numpy()
    eligible = score.to_numpy() > threshold
    month = m.dates.to_period("M")
    weights = np.zeros_like(m.open)
    selected = []
    for t in range(252, len(m.dates)):
        if model.defensive[t]:
            selected = []
            continue
        if month[t] == month[t - 1]:
            weights[t] = weights[t - 1]
            continue
        order = [
            j for j in np.argsort(-rank[t], kind="stable") if np.isfinite(rank[t, j])
        ]
        # Avoid churn between neighbouring ranks. Add only names that clear the hurdle.
        keep = [j for j in selected if j in order[:12]]
        selected = (keep + [j for j in order if j not in keep and eligible[t, j]])[:6]
        if selected:
            w = (
                np.minimum(c["max_name"], 0.005 / (2 * model.risk[t, selected]))
                * model.vol_scale[t]
            )
            weights[t, selected] = w * min(1, c["max_exposure"] / w.sum())
    return weights, score, pd.DataFrame(rank, index=m.dates, columns=m.symbols)


class ReserveSignals:
    def __init__(self, bars, cfg, strategy="relative"):
        if strategy not in MODES or not cfg.get("_reserve"):
            raise ValueError("Missing reserve model selection")
        stocks = bars[bars.symbol != FUND]
        fund = align(stocks, bars[bars.symbol == FUND])
        model = Signals(stocks, cfg)
        m = self.market = model.market
        daily = fund.set_index("market_date").reindex(m.dates)
        price = daily.close
        self.features = {k: v.copy() for k, v in model.features.items()}
        if strategy == "legacy_reserve":
            plan = model.plan()
            weights = np.zeros_like(m.open)
            for t in range(1, len(m.dates)):
                weights[t] = plan.get(t, weights[t - 1])
        elif strategy == "passive":
            weights = np.zeros_like(m.open)
        else:
            weights, premium, rank = relative_targets(model, price)
            self.features["premium"] = premium
            self.features["score"] = rank
            self.features["eligible"] = rank.notna()
        # SBMM has its own price, costs, volume and execution checks.
        reserve = (
            np.zeros(len(m.dates))
            if strategy == "relative_cash"
            else np.maximum(0, 0.93 - weights.sum(axis=1))
        )
        self.weights = np.column_stack([weights, reserve])
        self.stock_defensive = model.defensive
        self.defensive = np.zeros(len(m.dates), dtype=bool)
        self.ref_valid = price.notna().to_numpy()
        atr = np.maximum(
            daily.high - daily.low,
            np.maximum(
                (daily.high - price.shift()).abs(), (daily.low - price.shift()).abs()
            ),
        )
        self.features["atr14"][FUND] = wilders(atr.to_frame("atr"))["atr"]
        self.features["close"][FUND] = price
        adv = daily.value.rolling(20, min_periods=18).median().fillna(0)
        self.features["median_turnover"][FUND] = adv
        m.symbols = m.symbols.append(pd.Index([FUND]))
        m.adv = np.column_stack([m.adv, adv.to_numpy()])
        m.mark = np.column_stack([m.mark, price.ffill().fillna(0).to_numpy()])
        m.open = np.column_stack([m.open, daily.open.to_numpy()])

    def plan(self):
        return dict(enumerate(self.weights))

    def ranking(self):
        rank = pd.DataFrame({k: v.iloc[-1] for k, v in self.features.items()}).reindex(
            self.market.symbols
        )
        rank["weight"] = self.weights[-1]
        rank["asof"] = str(self.market.dates[-1].date())
        rank["defensive"] = False
        rank["stock_defensive"] = bool(self.stock_defensive[-1])
        return rank.sort_values("weight", ascending=False)


def live_inputs(bars, folder, today, offline):
    from .feeds import candles

    cache = folder / "sbmm_d1.csv"
    if cache.exists():
        fund, _ = sources.load(cache)
        if fund.market_date.max() >= pd.Timestamp(today):
            raise ValueError("Unfinished SBMM candle")
        if fund.market_date.max() == bars.market_date.max():
            return pd.concat([bars, align(bars, fund)], ignore_index=True)
    if offline:
        raise ValueError("No matching offline fund history")
    # A single request series is independent of the stock cache and its checksum.
    data = candles(FUND, today - timedelta(days=1100), today - timedelta(days=1))
    tmp = folder / "sbmm.tmp"
    data.to_csv(tmp, index=False)
    fund, _ = sources.load(tmp)
    matched = align(bars, fund)
    if len(matched) < 253:
        raise ValueError("Insufficient SBMM history")
    tmp.replace(cache)
    return pd.concat([bars, matched], ignore_index=True)
