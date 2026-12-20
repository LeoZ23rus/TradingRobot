"""Replay the D1 target at next opens, separate from intraday book simulation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import sources

from .model import LAB, SETTINGS, SOURCE, Signals, config, costs, portfolio


def summary(frame, start, end, initial):
    sample = frame.loc[start:end]
    if sample.empty:
        return None
    before = frame.loc[frame.index < sample.index[0], "equity"]
    base = before.iloc[-1] if len(before) else initial
    nav = np.r_[base, sample.equity.to_numpy()]
    return {
        "from": str(sample.index[0].date()),
        "to": str(sample.index[-1].date()),
        "net_pct": 100 * (nav[-1] / base - 1),
        "drawdown_pct": 100 * (nav / np.maximum.accumulate(nav) - 1).min(),
        "paid_rub": sample.paid.sum(),
        "impairments_rub": sample.writeoff.sum(),
        "invested_days": int((sample.names > 0).sum()),
        "sessions": len(sample),
        "stale_days": int((sample.stale > 0).sum()),
        "end_rub": nav[-1],
    }


def event_mask(m, path):
    # A publication-day archive cannot establish historical receipt times.
    events = pd.read_csv(path, parse_dates=["date"])
    mask = np.zeros_like(m.eligible)
    for row in events.itertuples():
        if row.symbol in m.symbols:
            start = m.dates.searchsorted(row.date, side="right")
            mask[start : start + 3, m.symbols.get_loc(row.symbol)] = True
    return mask


def run(path, output, settings=SETTINGS, events=None, source="project"):
    cfg = config(settings)
    if cfg["capital"] != portfolio.CAPITAL:
        raise ValueError("V0134 comparison uses 1,000,000 RUB")
    if output.exists() and any(output.iterdir()):
        raise ValueError("Use a new output directory")
    bars, meta = sources.load(path, source)
    signals = Signals(bars, cfg)
    m = signals.market
    if len(m.dates) < 252 or not m.eligible.any():
        raise ValueError("Insufficient D1 history")
    output.mkdir(exist_ok=True, parents=True)
    signals.ranking().to_csv(output / "ranking.csv")
    plans = [signals.plan(offset) for offset in range(5)]
    base = costs(cfg)
    models = [
        ("base", plans[0], base, 20),
        ("zero_cost", plans[0], (0.0, 0.0), 20),
        ("double_cost", plans[0], tuple(x * 2 for x in base), 20),
        ("carry_halts", plans[0], base, None),
    ]
    for i, plan in enumerate(plans[1:], 1):
        models.append((f"shift_{i}", plan, base, 20))
    if events:
        models.append(
            (
                "archive_news_proxy",
                signals.plan(blocked=event_mask(m, events)),
                base,
                20,
            )
        )
    metrics = []
    curves = {}
    for name, plan, tariff, limit in models:
        daily, fills, incidents = portfolio.simulate(
            m, plan, sum(tariff), record=True, stale_limit=limit, side_bps=tariff
        )
        curves[name] = daily.equity
        if name == "base":
            daily.to_csv(output / "daily.csv")
            fills.to_csv(output / "fills.csv", index=False)
            incidents.to_csv(output / "incidents.csv", index=False)
            if len(fills):
                fills["side"] = np.where(fills.units > 0, "buy", "sell")
                for item in cfg["buy"]:
                    fills[item] = (
                        fills.price
                        * fills.units.abs()
                        * fills.side.map({s: cfg[s][item] for s in ("buy", "sell")})
                        / 1e4
                    )
                parts = (
                    fills.groupby("side")[list(cfg["buy"])]
                    .sum()
                    .rename(columns=lambda s: s.replace("_bps", "_rub"))
                )
                if not np.isclose(parts.sum().sum(), daily.paid.sum()):
                    raise ValueError("Cost mismatch")
                parts.to_csv(output / "expenses.csv")
        for period, start, end in [
            ("all", None, None),
            ("before_2022", None, "2021-12-31"),
            ("since_2022", "2022-01-01", None),
            ("fund_window", "2022-01-03", "2026-01-30"),
            *((str(y), f"{y}-01-01", f"{y}-12-31") for y in sorted(set(m.dates.year))),
        ]:
            row = summary(daily, start, end, cfg["capital"])
            if row:
                metrics.append(
                    {"model": name, "period": period, "cost_bps": sum(tariff), **row}
                )
    pd.DataFrame(curves).to_csv(output / "equity.csv")
    result = pd.DataFrame(metrics)
    result.to_csv(output / "metrics.csv", index=False)
    meta.update(
        settings=cfg,
        live=False,
        model="V0135",
        independent_holdout=False,
        execution="next daily open proxy, no book or intraday circuit breakers",
        events="diagnostic only" if events else "unavailable",
    )
    (output / "study.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        result[result.period.isin(["all", "since_2022"])]
        .round(2)
        .to_string(index=False)
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--input", dest="path", type=Path, default=SOURCE)
    p.add_argument("--output", type=Path, default=LAB / "study")
    p.add_argument("--settings", type=Path, default=SETTINGS)
    p.add_argument("--events", type=Path)
    p.add_argument("--source", choices=["project", "candles"], default="project")
    run(**vars(p.parse_args()))
