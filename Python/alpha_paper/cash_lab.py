"""Research only. No imports from execution and no change to the allowed universe."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import sources

from .feeds import candles
from .fund_lab import metrics, replay
from .model import LAB, ROOT, config, costs
from .news import FAILURES, MSK
from .strategy_lab import save_report

SLEEVE = ("SBMM", "AKMM", "LQDT")
RULES = (*SLEEVE, "thirds", "shared_limit", "selector")
BUNDLE = ROOT / "ResearchInputs" / "cash_v145.csv"


def prepare(bars):
    if set(bars.symbol) != set(SLEEVE):
        raise ValueError("Missing or extra funds")
    op, cl, value = (
        bars.pivot(index="market_date", columns="symbol", values=k)[list(SLEEVE)]
        for k in ("open", "close", "value")
    )
    if op.isna().any().any() or cl.isna().any().any() or value.isna().any().any():
        raise ValueError("Incomplete series")
    if cl.index.searchsorted("2024-01-01") < 160 or cl.index[-1] < pd.Timestamp(
        "2024-02-01"
    ):
        raise ValueError("Insufficient history")
    if cl.pct_change(fill_method=None).abs().max().max() >= 0.5:
        raise ValueError("Check fund unit changes")
    return op, cl, value.rolling(20).median()


def plan(cl, adv, first, c):
    buy, sell = (2 * v / 10000 for v in costs(c))
    if sell >= 1:
        raise ValueError("Invalid fee")
    hurdle = (1 + buy) / (1 - sell)
    monthly = ~cl.index.to_period("M").duplicated()
    prior = np.flatnonzero(monthly[:first])
    if not len(prior) or prior[-1] < 126:
        raise ValueError("No ranking before first open")
    current = None
    out = pd.DataFrame(0.0, index=cl.index, columns=cl.columns)
    log = []
    px = cl.to_numpy()
    volume = adv.to_numpy()
    for i in np.flatnonzero(monthly):
        if i < prior[-1]:
            continue
        score = px[i] / px[i - 126]
        valid = [j for j in range(len(SLEEVE)) if volume[i, j] >= c["min_adv"]]
        if valid:
            top = max(valid, key=lambda j: (score[j], volume[i, j]))
            if current is None or (score[top] / score[current]) ** 2 > hurdle:
                current = top
        if current is not None:
            out.iat[i, current] = 0.93
        log.append(
            {
                "decision": str(cl.index[i].date()),
                "choice": SLEEVE[current] if current is not None else "CASH",
            }
        )
    out.loc[~monthly] = np.nan
    return out.ffill(), log


def evaluate(bars, c):
    if c["mode"] != "PAPER":
        raise ValueError("PAPER only")
    op, cl, adv = prepare(bars)
    first = int(cl.index.searchsorted("2024-01-01"))
    starts = np.flatnonzero(~cl.index.to_period("M").duplicated())
    plans = {}
    for k in RULES[:-1]:
        x = cl * 0.0
        if k in SLEEVE:
            x[k] = 0.93
        else:
            x[:] = 0.31
        plans[k] = x
    curves = {}
    rows = []
    stats = {}
    after = int(cl.index.searchsorted("2026-07-07", side="right"))
    later = {}
    starts_252 = [int(a) for a in starts if first <= a <= len(cl) - 252]
    periods = [("all", first, len(cl))]
    if after < len(cl):
        periods.append(("after_archive", after, len(cl)))
    periods.extend(("rolling", i, i + 252) for i in starts_252)
    for kind, start, end in periods:
        plans["selector"], log = plan(cl.iloc[:end], adv.iloc[:end], start, c)
        if kind == "all":
            decisions = log
        for case, scale, delay in (("base", 1, 1), ("double", 2, 1), ("delay", 1, 2)):
            results = {}
            for k, weights in plans.items():
                cfg = (
                    {**c, "max_order_rub": c["max_order_rub"] / 3}
                    if k == "shared_limit"
                    else c
                )
                # Delayed execution also applies to the initial funded order.
                w = weights.iloc[:end].copy()
                w.iloc[: start - 1] = 0
                nav, charges = replay(
                    op.iloc[:end],
                    cl.iloc[:end],
                    adv.iloc[:end],
                    w,
                    cfg,
                    scale,
                    delay,
                    evaluation_from=cl.index[start],
                )
                results[k] = {**metrics(nav, c["capital"]), **charges}
                results[k]["edge_pp"] = (
                    results[k]["net_pct"] - results["SBMM"]["net_pct"]
                )
                if kind == "all":
                    curves[case + "_" + k] = nav
                elif kind == "rolling":
                    rows.append(
                        {
                            "scenario": case,
                            "start": str(nav.index[0].date()),
                            "end": str(nav.index[-1].date()),
                            "rule": k,
                            "net_pct": results[k]["net_pct"],
                            "edge_pp": results[k]["edge_pp"],
                        }
                    )
            if kind == "all":
                stats[case] = results
            elif kind == "after_archive":
                later[case] = results
    windows = pd.DataFrame(rows)
    if len(windows):
        for (case, k), group in windows.groupby(["scenario", "rule"]):
            edge = group.edge_pp
            stats[case][k]["windows_252"] = {
                "count": len(edge),
                "ahead": int((edge > 0).sum()),
                "worst_pp": float(edge.min()),
                "median_pp": float(edge.median()),
                "best_pp": float(edge.max()),
            }
    report = {
        "mode": "RESEARCH_ONLY",
        "deployment_allowed": False,
        "cost_bps": costs(c),
        "tariff": c.get("tariff_status", "UNKNOWN"),
        "after_archive": {"from": str(cl.index[after].date()), "scenarios": later}
        if later
        else None,
        "capital": c["capital"],
        "from": str(cl.index[first].date()),
        "through": str(cl.index[-1].date()),
        "scenarios": stats,
        "decisions": decisions,
    }
    return report, pd.DataFrame(curves), windows


def run(path, output, online):
    output.mkdir(exist_ok=True, parents=True)
    today = datetime.now(MSK).date()
    if online:
        prices = pd.concat(
            [candles(k, date(2023, 1, 1), today - timedelta(days=1)) for k in SLEEVE]
        )
        path = output / "iss_cash.tmp"
        prices.to_csv(path, index=False)
    bars, info = sources.load(path)
    last = bars.market_date.max().date()
    if info["invalid_bars"] or last >= today or (online and (today - last).days > 7):
        raise ValueError("Invalid or unfinished bars")
    report, curves, windows = evaluate(bars, config())
    if online:
        path.replace(output / "iss_cash.csv")
    report["source"] = "MOEX ISS" if online else "CSV"
    report["sha256"] = info["sha256"]
    print(
        "Денежный рынок",
        report["from"],
        "—",
        report["through"],
        "· только исследование",
    )
    for k, metrics_ in report["scenarios"]["base"].items():
        stress = report["scenarios"]["double"][k]
        print(
            f"{k} {metrics_['net_pct']:+.2f}% | просадка {metrics_['drawdown_pct']:.2f}% | разница с SBMM {metrics_['edge_pp']:+.2f} п.п. | при двойных расходах {stress['edge_pp']:+.2f} п.п."
        )
    if report["after_archive"]:
        part = report["after_archive"]
        print("Отдельный старт после архива", part["from"], "—", report["through"])
        for k, r in part["scenarios"]["base"].items():
            print(f"{k} {r['net_pct']:+.2f}% | разница с SBMM {r['edge_pp']:+.2f} п.п.")
    curves.to_csv(output / "nav.csv")
    windows.to_csv(output / "windows.csv", index=False)
    save_report(output / "report.json", report)
    print(output / "report.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--path", type=Path, default=BUNDLE)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    dest = args.output or LAB / ("cash_v0145_iss" if args.online else "cash_v0145")
    try:
        run(args.path, dest, args.online)
    except FAILURES as e:
        raise SystemExit(
            f"Исследование прервано. Проверьте дату отчёта и доступ к ISS. {e}"
        ) from e
