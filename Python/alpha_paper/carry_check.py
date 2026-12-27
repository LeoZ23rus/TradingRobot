"""Research only. How long did a single SBMM purchase take to cover both sides?"""

from __future__ import annotations

import argparse
import math
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import sources

from .engine import fill_rate
from .model import LAB, ROOT, config
from .news import MSK
from .strategy_lab import save_report

BUNDLE = ROOT / "ResearchInputs" / "sbmm.csv"
CACHE = LAB / "reserve_v0136" / "sbmm_d1.csv"
WINDOWS = (5, 10, 21, 42, 63)


def factors(c, multiple):
    # The historical OHLC has no executable bid/ask. Simulate crossing once
    # per side and apply fill charges on the resulting price as in PAPER.
    if c["mode"] != "PAPER" or multiple not in (1, 2):
        raise ValueError("Unexpected study parameters")
    buy = (1 + multiple * c["buy"]["half_spread_bps"] / 1e4) * (
        1 + multiple * fill_rate(c, "buy")
    )
    sell = (1 - multiple * c["sell"]["half_spread_bps"] / 1e4) * (
        1 - multiple * fill_rate(c, "sell")
    )
    if not 0 < sell <= 1 <= buy or not math.isfinite(buy):
        raise ValueError("Invalid scenario")
    return buy, sell


def observations(bars, c):
    """All horizons for the same eligible starts, including negative outcomes."""
    if (
        set(bars.symbol) != {"SBMM"}
        or not bars.market_date.is_monotonic_increasing
        or bars.market_date.duplicated().any()
    ):
        raise ValueError("Expected ordered unique SBMM bars")
    adv = bars.value.rolling(20).median().to_numpy()
    op = bars.open.to_numpy()
    cl = bars.close.to_numpy()
    dates = bars.market_date
    rows = []
    for name, mult, lag in (("base", 1, 1), ("double", 2, 1), ("delay", 1, 2)):
        buy, sell = factors(c, mult)
        for d in range(21, len(bars) - max(WINDOWS) - 1):
            if not adv[d] >= c["min_adv"]:
                continue
            entry = d + lag
            price = op[entry] * buy
            budget = min(
                c["capital"] * 0.93, c["max_order_rub"], adv[d] * c["max_adv_fraction"]
            )
            units = math.floor(budget / price)
            if not units:
                continue
            marked = cl[entry : entry + max(WINDOWS)] * sell
            pnl = units * (marked - price)
            positive = np.flatnonzero(pnl > 0)
            row = {
                "scenario": name,
                "signal": str(dates.iloc[d].date()),
                "scheduled": str(dates.iloc[d + 1].date()),
                "entry": str(dates.iloc[entry].date()),
                "end": str(dates.iloc[entry + max(WINDOWS) - 1].date()),
                "exit_21": str(dates.iloc[entry + 20].date()),
                "units": units,
                "spent": price * units,
                "hurdle_pct": 100 * (buy / sell - 1),
                "momentum21_covers_costs": bool(cl[d] / cl[d - 21] > buy / sell),
                "first_positive_by_63": int(positive[0]) + 1 if positive.size else None,
            }
            for n in WINDOWS:
                row[f"net_{n}_rub"] = pnl[n - 1]
                row[f"net_{n}_pct"] = 100 * pnl[n - 1] / row["spent"]
            rows.append(row)
    if not rows:
        raise ValueError("Нет подходящих наблюдений с полным горизонтом 63 сессии")
    return pd.DataFrame(rows)


def summary(df):
    n = len(df)
    hits = df.first_positive_by_63.dropna()
    stats = {
        "observations": n,
        "first_entry": df.entry.iloc[0],
        "last_entry": df.entry.iloc[-1],
        "hurdle_pct": float(df.hurdle_pct.iloc[0]),
        "first_positive_median_if_reached": float(hits.median()) if len(hits) else None,
        "never_positive_by_63": n - len(hits),
        "windows": {},
    }
    for h in WINDOWS:
        y = df[f"net_{h}_pct"]
        stats["windows"][str(h)] = {
            "positive": int((y > 0).sum()),
            "median_pct": float(y.median()),
            "worst_pct": float(y.min()),
            "best_pct": float(y.max()),
            "mean_rub": float(df[f"net_{h}_rub"].mean()),
        }
    # At the same 21-session horizon, a skipped trade leaves cash at zero yield.
    entered = df.momentum21_covers_costs
    net = df.net_21_rub
    stats["momentum21"] = {
        "accepted": int(entered.sum()),
        "mean_with_skips_rub": float(net.where(entered, 0).mean()),
        "mean_all_rub": float(net.mean()),
        "difference_rub": float((net.where(entered, 0) - net).mean()),
    }
    # Greedy calendar subsample, using only the fixed 21-session horizon.
    last = ""
    spaced = []
    for row in df.itertuples():
        if row.entry > last:
            spaced.append(row.net_21_pct)
            last = row.exit_21
    stats["nonoverlap_21"] = {
        "n": len(spaced),
        "positive": sum(x > 0 for x in spaced),
        "median_pct": float(np.median(spaced)),
    }
    return stats


def run(path, output):
    bars, info = sources.load(path)
    if (
        info["invalid_bars"]
        or bars.market_date.max().date() >= datetime.now(MSK).date()
    ):
        raise ValueError("Есть некорректные или незавершённые дневные свечи")
    c = config()
    samples = observations(bars, c)
    archive = path.resolve() == BUNDLE.resolve() or info["sha256"] == (
        "9a15c4c7fc951fb31b618ecac055a3e59f3ac31f5788f015293c62630454b70d"
    )
    if archive:
        info["turnover"] = "close times volume proxy"
    report = {
        "mode": "RESEARCH_ONLY",
        "deployment_allowed": False,
        "input": info,
        "tariff": c.get("tariff_status", "UNKNOWN"),
        "buy": c["buy"],
        "sell": c["sell"],
        "scenarios": {},
        "scheduled_from_2024": {},
        "max_order_rub": c["max_order_rub"],
        "min_adv": c["min_adv"],
        "max_adv_fraction": c["max_adv_fraction"],
    }
    print(
        "SBMM ·",
        "архив" if archive else "файл D1",
        info["first"],
        "—",
        info["last"],
        report["tariff"],
    )
    print("Одна покупка на расчёт. Даты пересекаются. Доходности не складываются.")
    for name, group in samples.groupby("scenario", sort=False):
        r = summary(group)
        report["scenarios"][name] = r
        later = group[group.scheduled >= "2024-01-01"]
        if not later.empty:
            report["scheduled_from_2024"][name] = summary(later)
        print(
            f"{name} · порог роста цены {r['hurdle_pct']:.3f}% · первый плюс, медиана среди достигших {r['first_positive_median_if_reached']} · не вышли в плюс за 63 сессии {r['never_positive_by_63']}"
        )
        fixed = r["nonoverlap_21"]
        print(
            f"  Стартовые даты {r['first_entry']} — {r['last_entry']} · без пересечений за 21 сессию в плюсе {fixed['positive']}/{fixed['n']}"
        )
        for n, v in r["windows"].items():
            print(
                f"  {n} сессий · в плюсе {v['positive']}/{len(group)} · медиана {v['median_pct']:+.3f}% · минимум {v['worst_pct']:+.3f}%"
            )
        print(
            f"  Фильтр импульса за 21 сессию · средняя разница на наблюдение {r['momentum21']['difference_rub']:+.2f} ₽"
        )
    output.mkdir(parents=True, exist_ok=True)
    samples.to_csv(output / "samples.csv", index=False)
    save_report(output / "report.json", report)
    print(
        "Модельная оценка после издержек, до налогов. Прогноза даты прибыли нет.",
        output,
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", type=Path)
    parser.add_argument("--output", type=Path, default=LAB / "carry_v0147")
    args = parser.parse_args()
    try:
        run(args.path or (CACHE if CACHE.is_file() else BUNDLE), args.output)
    except (OSError, KeyError, ValueError, ArithmeticError) as exc:
        raise SystemExit(f"Проверка не выполнена. {exc}") from exc
