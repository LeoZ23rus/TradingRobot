"""Read-only research. Liquidation-valued fund allocations and PAPER execution tests."""

from __future__ import annotations

import argparse
import math
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import sources

from .feeds import candles
from .model import LAB, ROOT, config, costs
from .news import FAILURES, MSK
from .pace_lab import after_archive, make_days, matched
from .strategy_lab import save_report

FUNDS = ["SBMM", "SBMX", "SBGB", "TGLD", "GOLD"]
REFERENCE = "sbmm93"
BUNDLE = ROOT / "ResearchInputs" / "funds_v0144.csv"
RULES = [REFERENCE, "fixed_TGLD", "trend_TGLD", "fixed_GOLD", "trend_GOLD"]


def panels(bars):
    if set(bars.symbol) != set(FUNDS):
        raise ValueError("Expected five fund series")
    op, cl, turn = [
        bars.pivot(index="market_date", columns="symbol", values=k)[FUNDS]
        for k in ["open", "close", "value"]
    ]
    if (
        cl.SBMM.isna().any()
        or cl.iloc[-1].isna().any()
        or cl.index[0] >= pd.Timestamp("2023-06-01")
        or cl.index[-1] < pd.Timestamp("2024-02-01")
        or cl.pct_change(fill_method=None).abs().max().max() >= 0.5
    ):
        raise ValueError("Check fund coverage, corporate actions and end dates")
    return op, cl, turn.rolling(20, min_periods=18).median()


def allocations(cl, adv, rule, c, multiplier):
    if rule not in RULES:
        raise ValueError("Unknown experiment")
    weight = pd.DataFrame(0.0, index=cl.index, columns=cl.columns)
    first = ~cl.index.to_period("M").duplicated()
    if rule != REFERENCE:
        companion = rule.split("_")[1]
        eligible = cl.notna() & adv.ge(c["min_adv"])
        if rule.startswith("trend"):
            rel = cl.div(cl.SBMM, axis=0)
            buy, sell = [x * multiplier / 10000 for x in costs(c)]
            hurdle = ((1 + buy) / (1 - sell)) ** 2 - 1
            eligible &= (rel / rel.shift(63) - 1 > hurdle) & (rel > rel.shift(126))
        for symbol in ["SBMX", "SBGB", companion]:
            weight[symbol] = min(0.10, c["max_name"]) * eligible[symbol].astype(float)
    weight["SBMM"] = 0.93 - weight.sum(axis=1)
    return weight.where(first[:, None].repeat(len(cl.columns), axis=1)).ffill()


def replay(op, cl, adv, plan, c, multiplier, delay, *, evaluation_from="2024-01-01"):
    # Prior information only. Missing opens cannot trade, missing marks carry forward.
    buy, sell = [v * multiplier / 1e4 for v in costs(c)]
    if max(buy, sell) >= 1 or delay < 1:
        raise ValueError("Invalid fee or delay")
    prices = op.to_numpy()
    close = cl.ffill().to_numpy()
    yesterday = cl.ffill().shift().to_numpy()
    turnover = adv.shift().to_numpy()
    weights = plan.shift(delay).to_numpy()
    held = np.zeros(len(op.columns), dtype=np.int64)
    cash = c["capital"]
    start = op.index.searchsorted(evaluation_from)
    path = []
    trades = 0
    paid = 0.0
    missing = 0
    for t in range(start, len(prices)):
        available = np.isfinite(prices[t])
        px = np.where(available, prices[t], yesterday[t])
        if not np.isfinite(px).all() or not np.isfinite(weights[t]).all():
            raise ValueError("Missing prices or target at evaluation")
        nav = cash + held @ px
        goals = np.floor(weights[t] * nav / px).astype(np.int64)
        delta = goals - held
        for i in np.argsort(delta, kind="stable"):
            if not delta[i] or not available[i] or not np.isfinite(turnover[t, i]):
                continue
            amount = abs(int(delta[i]))
            if (
                held[i]
                and goals[i]
                and amount * px[i] < 0.02 * nav
                and held @ px <= 0.95 * nav
            ):
                continue
            budget = min(c["max_order_rub"], c["max_adv_fraction"] * turnover[t, i])
            if delta[i] > 0:
                if turnover[t, i] < c["min_adv"]:
                    continue
                gross = held @ px
                room = (0.95 * (cash + gross) - gross) / (1 + 0.95 * buy)
                budget = min(budget, cash / (1 + buy), room)
            qty = min(amount, math.floor(budget / px[i]))
            if qty <= 0:
                continue
            change = qty if delta[i] > 0 else -qty
            fee = qty * px[i] * (buy if change > 0 else sell)
            cash -= change * px[i] + fee
            held[i] += change
            paid += fee
            trades += 1
            if cash < -1e-6 or held[i] < 0:
                raise ArithmeticError("Borrowing is prohibited")
        missing += int(((held > 0) & ~available).sum())
        path.append(float(cash + (held @ close[t]) * (1 - sell)))
    return pd.Series(path, index=op.index[start:]), {
        "trades": trades,
        "paid_rub": round(paid, 2),
        "estimated_exit_rub": round(float(held @ close[-1] * sell), 2),
        "stale_marks": missing,
    }


def metrics(path, capital):
    nav = path.to_numpy()
    peak = np.maximum.accumulate(np.r_[capital, nav])[1:]
    annual = {}
    previous = capital
    for year, group in path.groupby(path.index.year):
        annual[str(year)] = float(100 * (group.iloc[-1] / previous - 1))
        previous = group.iloc[-1]
    growth = float(nav[-1] / capital)
    return {
        "net_pct": 100 * (growth - 1),
        "cagr_pct": 100
        * (growth ** (365.25 / ((path.index[-1] - path.index[0]).days + 1)) - 1),
        "drawdown_pct": float(100 * (nav / peak - 1).min()),
        "by_year_pct": annual,
    }


def evaluate(bars, c):
    op, cl, adv = panels(bars)
    stats = {}
    curves = {}
    for scenario, multiplier, delay in [
        ("base", 1, 1),
        ("double", 2, 1),
        ("delay", 1, 2),
    ]:
        case = {}
        for name in RULES:
            plan = allocations(cl, adv, name, c, multiplier)
            nav, info = replay(op, cl, adv, plan, c, multiplier, delay)
            curves[scenario + "_" + name] = nav
            case[name] = {**info, **metrics(nav, c["capital"])}
            case[name]["vs_sbmm_pp"] = (
                case[name]["net_pct"] - case[REFERENCE]["net_pct"]
            )
            case[name]["end_targets"] = plan.iloc[-1].to_dict()
        stats[scenario] = case
    return stats, pd.DataFrame(curves)


def pace_summary(windows, full, capital):
    summary = {}
    for (scenario, n), group in windows.groupby(["scenario", "sessions"]):
        comparison = group.delta_rub
        case = summary.setdefault(
            scenario,
            {
                "full": {
                    k: metrics(full[scenario + "_" + k], capital)
                    for k in ["single", "paced"]
                }
            },
        )
        reached = group.paced_first_positive.dropna()
        case[str(n)] = {
            "paced_never_positive": int(len(group) - len(reached)),
            "paced_first_positive_median": float(reached.median())
            if len(reached)
            else None,
            "paced_first_positive_max": int(reached.max()) if len(reached) else None,
            "count": len(group),
            "paced_ahead": int((comparison > 0).sum()),
            "paced_losses": int((group.paced_net_rub < 0).sum()),
            "single_losses": int((group.single_net_rub < 0).sum()),
            "delta_min": float(comparison.min()),
            "delta_median": float(comparison.median()),
            "delta_max": float(comparison.max()),
            "min_paced_net_rub": float(group.paced_net_rub.min()),
        }
    return summary


def read_inputs(path, today):
    bars, metadata = sources.load(path)
    if metadata["invalid_bars"] or bars.market_date.max().date() >= today:
        raise ValueError("Invalid or unfinished data")
    panels(bars)
    return bars, metadata


def run(path, output, online=False):
    today = datetime.now(MSK).date()
    output.mkdir(parents=True, exist_ok=True)
    if online:
        prices = pd.concat(
            [candles(s, date(2023, 1, 1), today - timedelta(days=1)) for s in FUNDS]
        )
        tmp = output / "iss_funds.tmp"
        prices.to_csv(tmp, index=False)
        bars, info = read_inputs(tmp, today)
        if (today - bars.market_date.max().date()).days > 7:
            raise ValueError("Stale online data")
        tmp.replace(output / "iss_funds.csv")
    else:
        bars, info = read_inputs(path, today)
        info["turnover"] = (
            "close times volume proxy for bundled history"
            if path.resolve() == BUNDLE.resolve()
            else "from CSV"
        )
    c = config()
    stats, curves = evaluate(bars, c)
    print(
        "D1",
        curves.index[0].date(),
        "—",
        curves.index[-1].date(),
        "· только исследование",
        flush=True,
    )
    for label, case in stats.items():
        for rule, r in case.items():
            print(
                f"{label} {rule} {r['net_pct']:+.2f}% | просадка {r['drawdown_pct']:.2f}% | разница с SBMM {r['vs_sbmm_pp']:+.2f} п.п."
            )
    print("Сравнение двух способов исполнения, расчёт может занять минуту…", flush=True)
    windows, full = matched(bars, c)
    pace = pace_summary(windows, full, c["capital"])
    for label, case in pace.items():
        results = case["full"]
        print(
            f"{label} single {results['single']['net_pct']:+.2f}% | paced {results['paced']['net_pct']:+.2f}%"
        )
    extension = after_archive(make_days(bars), c)
    if extension:
        print(
            f"Отдельный старт {extension['start']} — {extension['end']} | single {extension['single_rub']:+.2f} ₽ | paced {extension['paced_rub']:+.2f} ₽"
        )
    report = {
        "after_archive": extension,
        "mode": "RESEARCH_ONLY",
        "deployment_allowed": False,
        "data": info,
        "evaluation_from": str(curves.index[0].date()),
        "capital": c["capital"],
        "tariff": c["tariff_status"],
        "costs_bps": costs(c),
        "scenarios": stats,
        "execution": pace,
    }
    for name, frame in [("windows", windows), ("paced", full), ("funds", curves)]:
        frame.to_csv(output / (name + ".csv"), index=name != "windows")
    save_report(output / "report.json", report)
    print(output / "report.json")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--path", type=Path, default=BUNDLE)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    dest = args.output or LAB / (
        "research_v0144_iss" if args.online else "research_v0144"
    )
    try:
        run(args.path, dest, args.online)
    except FAILURES as exc:
        raise SystemExit(
            f"Расчёт не завершён. Проверьте источник и дату предыдущего отчёта. {exc}"
        ) from exc
