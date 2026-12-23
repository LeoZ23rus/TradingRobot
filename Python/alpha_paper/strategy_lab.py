"""Monthly causal strategy search. Output is never consumed by the order engine."""

from __future__ import annotations

import argparse
import json
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import portfolio, sources

from .evidence import comparison
from .model import LAB, ROOT, SOURCE, config, costs
from .reserve import FUND, combined

PAIRS = list(combinations(portfolio.FACTORS, 2))
RULES = (*portfolio.FACTORS, *("+".join(p) for p in PAIRS), "skip", "skip+low_vol60")
REFERENCE = "sbmm93"
SELECTOR = "adaptive"
BUNDLE = ROOT / "ResearchInputs" / "sbmm.csv"
CAPITAL = portfolio.CAPITAL
LOOKBACK = 252


def selection(nav, t):
    """No access to returns beyond the signal close, including for drawdowns."""
    if t < LOOKBACK:
        return [], {}
    path = nav.iloc[t - LOOKBACK : t + 1]
    total = path.iloc[-1] / path.iloc[0] - 1
    recent = path.iloc[-1] / path.iloc[-64] - 1
    dd = (path / path.cummax() - 1).min()
    excess = total - total[REFERENCE]
    score = excess - 0.5 * (dd[REFERENCE] - dd).clip(lower=0)
    scores = {k: round(float(100 * score[k]), 6) for k in RULES}
    winners = sorted(
        (k for k in RULES if score[k] > 0 and recent[k] > recent[REFERENCE]),
        key=lambda k: (-score[k], k),
    )
    return winners[:3], scores


def generate(bars, c):
    stocks = bars[bars.symbol != FUND]
    m = portfolio.Market(stocks, min_turnover=c["min_adv"])
    panel = portfolio.Market(bars)
    if not panel.dates.equals(m.dates) or not panel.symbols.drop(FUND).equals(
        m.symbols
    ):
        raise ValueError("Mismatched calendars")
    j = panel.symbols.get_loc(FUND)
    fund = panel.close[:, j]
    dates = m.dates
    valid = np.flatnonzero(
        (dates >= "2022-01-01") & (np.cumsum(np.isfinite(fund)) >= 21)
    )
    if len(valid) <= LOOKBACK + 1 or valid[0] < LOOKBACK + 1:
        raise ValueError("Insufficient calibration history")
    start = int(valid[0])
    test = max(
        int(dates.searchsorted(pd.Timestamp("2024-01-01"))), start + LOOKBACK + 1
    )
    if test >= len(dates):
        raise ValueError("No evaluation history")
    # Slice only after computing all rolling features, retaining the signal close.
    first = start - 1
    for field in (
        "open",
        "close",
        "mark",
        "adv",
        "scale_break",
        "intraday_break",
        "extreme",
    ):
        setattr(panel, field, getattr(panel, field)[first:])
    panel.dates = dates[first:]
    books = {k: {} for k in (*RULES, REFERENCE, "equal60", "sbmm100")}
    held = {k: [] for k in RULES}
    cap = min(c["max_name"], c["max_exposure"] / 6, 0.10)
    months = dates.to_period("M")
    for t in range(first, len(dates)):
        if t != first and months[t] == months[t - 1]:
            continue
        d = t - first

        def funded(stock, target=0.93, idx=j):
            return np.insert(stock, idx, max(0, target - stock.sum()))

        zero = np.zeros(len(m.symbols))
        books[REFERENCE][d] = funded(zero)
        books["sbmm100"][d] = funded(zero, 1.0)
        pool = np.flatnonzero(m.eligible[t])
        equal = zero.copy()
        if len(pool) >= portfolio.MIN_NAMES:
            equal[pool] = min(cap, min(0.60, c["max_exposure"]) / len(pool))
        books["equal60"][d] = funded(equal)
        eligible = np.zeros(len(zero), dtype=bool)
        scores = {k: v[t] for k, v in m.ranks.items()}
        scores.update({f"{a}+{b}": scores[a] + scores[b] for a, b in PAIRS})
        skip = np.full_like(zero, np.nan)
        if (
            len(pool) >= portfolio.MIN_NAMES
            and m.up[t, pool].mean() >= 0.50
            and np.isfinite(fund[[t, t - 120]]).all()
        ):
            eligible[pool] = (
                m.close[t, pool] / m.close[t - 120, pool] > fund[t] / fund[t - 120]
            )
            if np.isfinite(fund[[t - 21, t - 252]]).all():
                trend = (
                    m.close[t - 21] / m.close[t - 252] - fund[t - 21] / fund[t - 252]
                )
                safe = eligible & (trend > 0) & ~m.extreme[t - 251 : t + 1].any(axis=0)
                skip = pd.Series(trend).where(safe).rank(pct=True).to_numpy()
        scores["skip"] = skip
        scores["skip+low_vol60"] = skip + scores["low_vol60"]
        for k in RULES:
            ordered = np.flatnonzero(eligible & np.isfinite(scores[k]))
            order = ordered[np.argsort(-scores[k][ordered], kind="stable")].tolist()
            keep = [i for i in held[k] if i in order[:10]]
            held[k] = (keep + [i for i in order if i not in keep])[:6]
            w = zero.copy()
            w[held[k]] = cap
            books[k][d] = funded(w)
    return panel, books, test - first


def replay(m, book, rates):
    frame, _, incidents = portfolio.simulate(m, book, sum(rates), side_bps=rates)
    return frame, len(incidents)


def stats(frame, incidents):
    nav = frame.equity
    years = nav.groupby(nav.index.year).last()
    return {
        "net_pct": float(100 * (nav.iloc[-1] / CAPITAL - 1)),
        "drawdown_pct": float(100 * (nav / nav.cummax().clip(lower=CAPITAL) - 1).min()),
        "annual_pct": {
            str(y): float(x)
            for y, x in (100 * (years / years.shift().fillna(CAPITAL) - 1)).items()
        },
        "paid_rub": float(frame.paid.sum()),
        "turnover_rub": float(frame.turnover.sum()),
        "incidents": incidents,
        "stale_sessions": int((frame.stale > 0).sum()),
    }


def evaluate(bars, c, detailed=True):
    if c["mode"] != "PAPER" or bars[bars.symbol == FUND].empty:
        raise ValueError("Expected research inputs for PAPER")
    m, books, test = generate(bars, c)
    rates = costs(c)
    stressed = tuple(2 * v for v in rates)
    tracks = pd.DataFrame(
        {k: replay(m, books[k], stressed)[0].equity for k in (*RULES, REFERENCE)}
    )
    chosen = {}
    log = []
    for t in books[REFERENCE]:
        winners, scores = selection(tracks, t)
        chosen[t] = np.mean([books[k][t] for k in winners or [REFERENCE]], axis=0)
        if scores:
            log.append(
                {
                    "asof": str(m.dates[t].date()),
                    "selected": winners or [REFERENCE],
                    "scores_pp": scores,
                }
            )
    books[SELECTOR] = chosen
    curves = {}
    report = {
        "role": "RESEARCH_ONLY",
        "deployment_allowed": False,
        "rules": len(RULES),
        "calibration_from": str(m.dates[1].date()),
        "evaluation_from": str(m.dates[test].date()),
        "history_end": str(m.dates[-1].date()),
        "sessions": len(m.dates) - test,
        "buy_sell_bps": rates,
        "tariff": c.get("tariff_status", "UNVERIFIED"),
        "last_decision": log[-1] if log else None,
        "previous_decision": log[-2] if len(log) >= 2 else None,
        "selection_log": [{"asof": v["asof"], "selected": v["selected"]} for v in log],
        "scenarios": {},
    }
    for name, fee in [("base", rates), ("double", stressed)]:
        scores = {}
        nav = {}
        for k, book in books.items():
            if not detailed and k not in (SELECTOR, REFERENCE, "sbmm100", "equal60"):
                continue
            # Invest at the evaluation open using the last known target.
            plan = {t: w for t, w in book.items() if t >= test}
            plan[test - 1] = book[max(i for i in book if i < test)]
            frame, incidents = replay(m, plan, fee)
            frame = frame.iloc[test:]
            scores[k] = stats(frame, incidents)
            nav[k] = frame.equity
            curves[name + "_" + k] = frame.equity
        paired = pd.DataFrame(nav)
        info = {"metrics": scores}
        for ref in (REFERENCE, "sbmm100"):
            info["edge_" + ref + "_pp"] = (
                scores[SELECTOR]["net_pct"] - scores[ref]["net_pct"]
            )
        if detailed:
            info["best_in_hindsight"] = max(RULES, key=lambda k: scores[k]["net_pct"])
            info["paired_interval_pp"] = comparison(paired, REFERENCE, SELECTOR)[
                "paired_20_session_p025_p50_p975_pp"
            ]
        span = min(63, len(paired) - 1)
        ratio = paired.iloc[-1] / paired.iloc[-1 - span]
        info["recent_sessions"] = span
        info["recent_edge_pp"] = 100 * float(ratio[SELECTOR] - ratio[REFERENCE])
        report["scenarios"][name] = info
    report["underperforming"] = any(
        v["recent_edge_pp"] < 0 or v["edge_sbmm93_pp"] <= 0
        for v in report["scenarios"].values()
    )
    return report, pd.DataFrame(curves)


def save_report(path, report):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    tmp.replace(path)


def refresh(bars, folder, c, today):
    """Use the live D1 caches in memory, never the historical demonstration files."""
    end = bars.market_date.max()
    if end.date() >= today or bars.loc[bars.symbol == FUND, "market_date"].max() != end:
        raise ValueError("Incomplete or stale D1 history")
    report, _ = evaluate(bars, c, detailed=False)
    save_report(folder / "strategy_lab_v0143.json", report)
    return {
        "asof": report["history_end"],
        "rules": report["rules"],
        "deployment_allowed": False,
        "underperforming": report["underperforming"],
        "evaluation_from": report["evaluation_from"],
        "edge_pp": round(report["scenarios"]["base"]["edge_sbmm93_pp"], 2),
        "stress_edge_pp": round(report["scenarios"]["double"]["edge_sbmm93_pp"], 2),
    }


def run(path, fund, output, source="project"):
    if source == "project":
        bars, meta = combined(path, fund)
    else:
        stocks, meta = sources.load(path, source)
        prices, detail = sources.load(fund)
        stocks = stocks[
            (stocks.symbol != FUND) & (stocks.market_date <= prices.market_date.max())
        ]
        prices = prices[prices.market_date.isin(stocks.market_date.unique())]
        meta["fund_sha256"] = detail["sha256"]
        bars = pd.concat([stocks, prices], ignore_index=True)
    report, curves = evaluate(bars, config())
    report["input"] = meta
    output.mkdir(parents=True, exist_ok=True)
    save_report(output / "lab.json", report)
    curves.to_csv(output / "curves.csv")
    print(
        report["evaluation_from"],
        report["history_end"],
        report["rules"],
        "варианта · только исследование",
    )
    for key, case in report["scenarios"].items():
        print(key, "разница с 93% SBMM, п.п.", round(case["edge_sbmm93_pp"], 2))
        for k in [SELECTOR, REFERENCE, "sbmm100", "equal60", case["best_in_hindsight"]]:
            r = case["metrics"][k]
            print(k, f"итог {r['net_pct']:.2f}%, просадка {r['drawdown_pct']:.2f}%")
    print(output / "lab.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", type=Path, default=SOURCE)
    parser.add_argument("--fund", type=Path, default=BUNDLE)
    parser.add_argument("--output", type=Path, default=LAB / "research_v0143")
    parser.add_argument(
        "--source", choices=("project", "candles", "history"), default="project"
    )
    run(**vars(parser.parse_args()))
