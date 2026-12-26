"""Causal research comparing forecasts on identical issuer-week observations."""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter, deque
from contextlib import closing
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import portfolio, sources

from .event_features import FIELDS, MASK
from .model import LAB, ROOT, SOURCE, config, costs
from .news import MSK, TICKERS
from .reserve import FUND
from .strategy_lab import BUNDLE, REFERENCE, save_report, stats

ARCHIVE = ROOT / "ResearchInputs" / "news_features_v145.csv"
RULES = ("price", "events", "mixed")
SELECT = "selector"
ZERO = "zero"
STEP = 5
FIRST = "2024-01-01"


def read_features(path, folder=None):
    frame = pd.read_csv(path, dtype={"symbol": str, "bits": "int64"})
    if (
        list(frame) != ["day", "symbol", "bits"]
        or frame.empty
        or frame.duplicated(["day", "symbol"]).any()
    ):
        raise ValueError("Invalid archive schema")
    seed_end = str(frame.day.max())
    received = 0
    if folder is not None:
        journal = folder / "news_study.sqlite"
        if journal.is_file():
            with closing(
                sqlite3.connect(journal.resolve().as_uri() + "?mode=ro", uri=True)
            ) as db:
                if db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='features_v145'"
                ).fetchone():
                    items = db.execute(
                        "SELECT observed,symbol,bits FROM features_v145 ORDER BY observed"
                    ).fetchall()
                    received = len(items)
                    if items:
                        live = pd.DataFrame(
                            [
                                (str(datetime.fromtimestamp(t, MSK).date()), s, b)
                                for t, s, b in items
                            ],
                            columns=frame.columns,
                        )
                        frame = pd.concat([frame, live], ignore_index=True)
    frame["day"] = pd.to_datetime(frame.day, format="%Y-%m-%d", errors="raise")
    if (
        frame.day.isna().any()
        or not set(frame.symbol) <= TICKERS
        or not frame.bits.between(0, MASK).all()
    ):
        raise ValueError("Invalid symbol, day or features")
    frame.attrs["archive_end"] = seed_end
    return frame, received


def timeline(m, frame):
    # Event dated d first enters the feature set at the close of the next weekday bar.
    # It is still only a candidate for the following open.
    day = m.dates.searchsorted(frame.day, side="right")
    col = m.symbols.get_indexer(frame.symbol)
    ok = (day < len(m.dates)) & (col >= 0)
    tape = np.zeros(m.close.shape, dtype=np.int64)
    np.bitwise_or.at(
        tape, (day[ok], col[ok]), frame.bits.to_numpy(dtype=np.int64)[ok] | (MASK + 1)
    )
    return tape


def design(m, t, tape):
    bits = np.bitwise_or.reduce(tape[t - STEP + 1 : t + 1], axis=0)
    eligible = m.eligible[t]
    ids = np.flatnonzero((bits != 0) & eligible)
    px = np.column_stack([m.ranks[k][t, ids] for k in portfolio.FACTORS]) - 0.5
    events = ((bits[ids, None] >> np.arange(len(FIELDS))) & 1).astype(float)
    mixed = np.column_stack([px, events, *(events * px[:, [i]] for i in (0, 3, 5))])
    return ids, {"price": px, "events": events, "mixed": mixed}


def outcome(m, t, ids, asof):
    if t + STEP + 1 > asof or asof >= len(m.dates):
        raise ValueError("Outcome has not matured")
    a = m.open[t + 1, ids]
    b = m.open[t + STEP + 1, ids]
    broken = m.scale_break[t + 2 : t + STEP + 2, ids].any(axis=0) | m.intraday_break[
        t + 1 : t + STEP + 1, ids
    ].any(axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        raw = np.where(
            ~np.isfinite(a), 0, np.where(~np.isfinite(b) | broken, -0.4, b / a - 1)
        )
    return np.clip(raw, -0.4, 0.4)


def predict(x, y, current):
    center = x.mean(axis=0)
    scaled = x - center
    slope = np.linalg.solve(
        scaled.T @ scaled + 20 * np.eye(x.shape[1]), scaled.T @ (y - y.mean())
    )
    return y.mean() + (current - center) @ slope


def choose(errors):
    if len(errors) < 12:
        return ZERO
    losses = {k: float(np.mean([e[k] for e in errors])) for k in (*RULES, ZERO)}
    best = min(RULES, key=losses.get)
    return best if losses[best] < losses[ZERO] else ZERO


def walk(m, events):
    start = int(m.dates.searchsorted("2022-01-01"))
    anchor = int(m.dates.searchsorted(FIRST)) - 1
    if start < STEP or start >= anchor or anchor + 1 >= len(m.dates):
        raise ValueError("Require 2022-23 calibration and later stock bars")
    start += (anchor - start) % STEP
    tape = timeline(m, events)
    pending = deque()
    train = deque()
    errors = deque(maxlen=26)
    decisions = {}
    scores = []

    def mature(now):
        while pending and pending[0][0] + STEP + 1 <= now:
            u, ids, x, forecast, chosen = pending.popleft()
            y = outcome(m, u, ids, now)
            train.append((u, x, y))
            if forecast is not None:
                loss = {
                    k: float(np.mean((y - forecast[k]) ** 2))
                    for k in (*RULES, SELECT, ZERO)
                }
                errors.append(loss)
                if u >= anchor:
                    scores.append(
                        {
                            "decision": str(m.dates[u].date()),
                            "outcome": str(m.dates[u + STEP + 1].date()),
                            "n": len(ids),
                            "selected": chosen,
                            **loss,
                        }
                    )
        while train and train[0][0] < now - 156 * STEP:
            train.popleft()

    for t in range(start, len(m.dates), STEP):
        mature(t)
        ids, x = design(m, t, tape)
        chosen = choose(errors)
        n = sum(len(y) for _, _, y in train)
        forecast = None
        if len(ids):
            if n >= 200 and len(train) >= 26:
                y = np.concatenate([block[2] for block in train])
                forecast = {
                    k: predict(np.vstack([block[1][k] for block in train]), y, x[k])
                    for k in RULES
                }
                forecast[ZERO] = np.zeros(len(ids))
                forecast[SELECT] = forecast[chosen]
            pending.append((t, ids, x, forecast, chosen))
        if t >= anchor:
            pool = m.eligible[t]
            decisions[t] = {
                "ids": ids,
                "risk": x["events"][:, 0].astype(bool),
                "pred": forecast,
                "choice": chosen,
                "n": n,
                "broad": bool(
                    pool.sum() >= portfolio.MIN_NAMES and m.up[t, pool].mean() >= 0.5
                ),
                "trained_through": str(m.dates[train[-1][0] + STEP + 1].date())
                if train
                else None,
            }
    mature(len(m.dates) - 1)
    return decisions, scores


def prediction_summary(scores):
    if not scores:
        return {"blocks": 0, "observations": 0, "state": "INSUFFICIENT_DATA"}

    def error(rows):
        return {
            name: float(np.sqrt(np.mean([r[name] for r in rows])) * 100)
            for name in (*RULES, SELECT, ZERO)
        }

    full = error(scores)
    recent = error(scores[-26:])
    previous = error(scores[-52:-26]) if len(scores) >= 52 else None
    return {
        "blocks": len(scores),
        "observations": sum(r["n"] for r in scores),
        "first": scores[0]["decision"],
        "last_outcome": scores[-1]["outcome"],
        "rmse_pp": full,
        "last26_rmse_pp": recent,
        "prior26_rmse_pp": previous,
        "choices": dict(Counter(x["selected"] for x in scores)),
        "state": "INSUFFICIENT_DATA"
        if len(scores) < 26
        else (
            "REVIEW_DECLINE"
            if recent[SELECT] >= recent[ZERO]
            or previous
            and recent[SELECT] > previous[SELECT]
            else "MONITOR"
        ),
    }


def targets(d, field, carry, hurdle, held):
    if not d["broad"] or d["pred"] is None or (field == SELECT and d["choice"] == ZERO):
        return []
    pred = d["pred"][field]
    order = np.argsort(-pred, kind="stable")
    return [
        int(d["ids"][i])
        for i in order
        if not d["risk"][i] and pred[i] > carry + (0 if d["ids"][i] in held else hurdle)
    ][:3]


def books(m, fund, decisions, c, fee, extra):
    total = {k: {} for k in (*RULES, SELECT, REFERENCE)}
    prior = {k: [] for k in total}
    j = m.symbols.get_loc(FUND)
    buy, sell = (v / 10000 for v in fee)
    if not 0 <= max(buy, sell) < 1:
        raise ValueError("Invalid rate")
    hurdle = ((1 + buy) / (1 - sell)) ** 2 - 1
    cap = min(0.1, c["max_name"], c["max_exposure"] / 3)
    for t, d in decisions.items():
        if t + extra + 1 >= len(m.dates):
            break
        # Do not assume a return on days prior to a local SBMM archive.
        if not np.isfinite(fund[t]):
            continue
        carry = (
            (fund[t] / fund[t - 20]) ** 0.25 - 1 if np.isfinite(fund[t - 20]) else None
        )
        for name, book in total.items():
            picks = (
                targets(d, name, carry, hurdle, prior[name])
                if name != REFERENCE and carry is not None
                else []
            )
            w = np.zeros(len(m.symbols) - 1)
            w[picks] = cap
            prior[name] = picks
            book[t + extra] = np.insert(w, j, 0.93 - w.sum())
    return total


def evaluate(bars, events, c):
    if c["mode"] != "PAPER" or c["capital"] != portfolio.CAPITAL:
        raise ValueError("Research replay uses a 1M PAPER account")
    stocks = bars[bars.symbol != FUND]
    m = portfolio.Market(stocks, min_turnover=c["min_adv"])
    decisions, scores = walk(m, events)
    fund = bars[bars.symbol == FUND].set_index("market_date").close.reindex(m.dates)
    if not fund.notna().any():
        raise ValueError("Missing SBMM")
    end = fund.last_valid_index()
    panel = portfolio.Market(bars[bars.market_date <= end])
    if not panel.dates.equals(m.dates[m.dates <= end]) or not panel.symbols.drop(
        FUND
    ).equals(m.symbols):
        raise ValueError("Mismatched calendars")
    if (
        fund.loc[max(fund.first_valid_index(), m.dates[min(decisions)]) : end]
        .isna()
        .any()
    ):
        raise ValueError("Missing fund sessions")
    rates = costs(c)
    scenarios = {}
    curves = {}
    for case, mult, delay in [("base", 1, 0), ("double", 2, 0), ("delay", 1, 1)]:
        fee = tuple(mult * v for v in rates)
        plans = books(panel, fund.to_numpy(), decisions, c, fee, delay)
        if not plans[REFERENCE]:
            raise ValueError("No common evaluation history")
        begin = int(panel.dates.searchsorted(FIRST))
        if case == "base":
            start_index = min(plans[REFERENCE]) + 1
        analysis = {}
        for name, plan in plans.items():
            frame, trades, issues = portfolio.simulate(
                panel, plan, sum(fee), side_bps=fee, record=True
            )
            frame = frame.iloc[max(begin, start_index) :]
            detail = stats(frame, len(issues))
            detail["equity_decisions"] = sum(
                int((w > 0).sum() > 1) for w in plan.values()
            )
            detail["trades"] = len(trades)
            analysis[name] = detail
            curves[case + "_" + name] = frame.equity
        for v in analysis.values():
            v["edge_pp"] = v["net_pct"] - analysis[REFERENCE]["net_pct"]
        scenarios[case] = analysis
    cutoff = events.attrs.get("archive_end")
    local = []
    if cutoff is not None:
        # A score qualifies only when the complete event window is after the seed.
        boundary = int(m.dates.searchsorted(cutoff, side="right")) + STEP
        local = [r for r in scores if m.dates.get_loc(r["decision"]) >= boundary]
    last = max(decisions)
    rule = decisions[last]
    report = {
        "mode": "RESEARCH_ONLY",
        "deployment_allowed": False,
        "tariff": c.get("tariff_status", "UNKNOWN"),
        "costs_bps": rates,
        "from": str(panel.dates[start_index].date()),
        "through": str(end.date()),
        "stocks_through": str(m.dates[-1].date()),
        "decision_blocks": len(decisions),
        "empty_blocks": sum(int(not len(d["ids"])) for d in decisions.values()),
        "predictions": prediction_summary(scores),
        "archive_end": cutoff,
        "post_archive_predictions": prediction_summary(local),
        "after_fund_history": prediction_summary(
            [r for r in scores if r["decision"] > str(end.date())]
        ),
        "last": {
            "date": str(m.dates[last].date()),
            "trained_through": rule["trained_through"],
            "training_rows": rule["n"],
            "eligible_mentions": len(rule["ids"]),
            "choice": rule["choice"] if rule["pred"] is not None else "WAIT",
        },
        "scenarios": scenarios,
    }
    return report, pd.DataFrame(curves), scores


def refresh(bars, folder, c, today, features=ARCHIVE):
    """Called by the background research task only. No signal or order files."""
    end = bars.market_date.max()
    if end.date() >= today or bars.loc[bars.symbol == FUND, "market_date"].max() != end:
        raise ValueError("Missing or unfinished last bar")
    events, received = read_features(features, folder)
    report, _, scores = evaluate(bars, events, c)
    report["live_stories"] = received
    report["seed_sha256"] = sources.digest(features)
    report["recent_scores"] = scores[-26:]
    save_report(folder / "event_lab_v0145.json", report)
    prediction = report["predictions"]
    case = report["scenarios"]["base"][SELECT]
    return {
        "deployment_allowed": False,
        "through": report["through"],
        "live_stories": received,
        "state": prediction["state"],
        "n": prediction["observations"],
        "local_n": report["post_archive_predictions"]["observations"],
        "latest": report["last"]["choice"],
        "equity_decisions": case["equity_decisions"],
        "edge_pp": round(case["edge_pp"], 2),
    }


def run(path, fund, features, output, paper=False):
    folder = None
    if paper:
        folder = LAB / "reserve_v0136"
        extended = folder / "extended.csv"
        if extended.is_file():
            if (folder / "source.sha256").read_text().strip() != sources.digest(path):
                raise ValueError("Cached source changed")
            path = extended
        fund = folder / "sbmm_d1.csv"
    stocks, meta = sources.load(path)
    sbmm, info = sources.load(fund)
    if set(sbmm.symbol) != {FUND} or FUND in set(stocks.symbol):
        raise ValueError("Expected separate equity and SBMM history")
    if paper and stocks.market_date.max() != sbmm.market_date.max():
        raise ValueError("Stocks and SBMM have different last sessions")
    sbmm = sbmm[sbmm.market_date.isin(stocks.market_date)]
    data = pd.concat([stocks, sbmm], ignore_index=True)
    if data.market_date.max().date() >= datetime.now(MSK).date():
        raise ValueError("Incomplete bar")
    events, received = read_features(features, folder)
    report, curve, scores = evaluate(data, events, config())
    report["live_stories"] = received
    report["inputs"] = {
        "source": "PAPER_CACHE" if paper else "CSV",
        "stock_bars_dropped_invalid": meta["invalid_bars"],
        "fund_bars_dropped_invalid": info["invalid_bars"],
        "stocks": meta["sha256"],
        "sbmm": info["sha256"],
        "events": sources.digest(features),
    }
    output.mkdir(parents=True, exist_ok=True)
    save_report(output / "report.json", report)
    curve.to_csv(output / "nav.csv")
    pd.DataFrame(scores).to_csv(output / "errors.csv", index=False)
    print(
        report["from"],
        "—",
        report["through"],
        "· только исследование · после модельных расходов",
    )
    for case, models in report["scenarios"].items():
        for k, r in models.items():
            print(
                f"{case} {k} {r['net_pct']:+.2f}% | просадка {r['drawdown_pct']:.2f}% | разница с 93% SBMM {r['edge_pp']:+.2f} п.п."
            )
    print("Прогнозы", json.dumps(report["predictions"], ensure_ascii=False))
    if paper:
        future = report["post_archive_predictions"]
        print(
            "Заголовков из журнала",
            received,
            "· прогнозов после архива",
            future["observations"],
            future["state"],
        )
    print(output / "report.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", type=Path, default=SOURCE)
    parser.add_argument("--fund", type=Path, default=BUNDLE)
    parser.add_argument("--features", type=Path, default=ARCHIVE)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--paper", action="store_true")
    args = parser.parse_args()
    if not args.output:
        args.output = LAB / ("research_v0145_paper" if args.paper else "research_v0145")
    try:
        run(**vars(args))
    except (OSError, sqlite3.Error, ValueError, KeyError, ArithmeticError) as exc:
        raise SystemExit(
            f"Расчёт остановлен. Проверьте файлы D1, SBMM и журнал PAPER. {exc}"
        ) from exc
