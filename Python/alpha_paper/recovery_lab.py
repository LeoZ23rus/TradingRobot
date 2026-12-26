"""Study recovery after broad selloffs. Every learner uses completed episodes only."""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import portfolio, sources

from .evidence import comparison
from .model import LAB, SOURCE, config, costs
from .news import MSK
from .reserve import FUND
from .strategy_lab import BUNDLE, REFERENCE, save_report, stats

HOLD = 20
COOLDOWN = 5
SIZE = 6
RULES = ("liquid", "laggards", "resilient")
ADAPTIVE = "adaptive"
ALL = (REFERENCE, *RULES, ADAPTIVE)
STARTS = ("2024-01-01", "2022-01-01", "2026-07-08")


def candidates(m):
    """Return decision row numbers and issuer indices. No future stock filter."""
    cl = pd.DataFrame(m.close)
    r5, r20, r63 = [cl.pct_change(n, fill_method=None) for n in (5, 20, 63)]
    pool = (
        m.eligible
        & np.isfinite(r5.values)
        & np.isfinite(r20.values)
        & np.isfinite(r63.values)
    )
    liquid = pool.sum(axis=1) >= portfolio.MIN_NAMES
    stress = liquid & (
        (r63.where(pool).median(axis=1) <= -0.10)
        | (r20.where(pool).median(axis=1) <= -0.07)
    )
    bounce = ((r5.values > 0) & pool).sum(axis=1) >= 0.6 * pool.sum(axis=1)
    ready = liquid & bounce & stress.rolling(10, min_periods=1).max().eq(1).values
    next_time = 0
    picks = {}
    for t in np.flatnonzero(ready):
        if t < next_time:
            continue
        ids = np.flatnonzero(pool[t])
        scores = (
            m.adv[t],
            -r20.values[t],
            m.ranks["low_vol60"][t] + m.ranks["mom120"][t],
        )
        picks[int(t)] = {
            key: ids[np.argsort(-score[ids], kind="stable")[:SIZE]]
            for key, score in zip(RULES, scores, strict=True)
        }
        next_time = t + HOLD + COOLDOWN
    return picks


def realised(m, t, selection, now):
    end = t + 1 + HOLD
    if end > now or now >= len(m.dates):
        raise ValueError("Unfinished observation")
    y = []
    for k in RULES:
        ids = selection[k]
        a = m.open[t + 1, ids]
        b = m.open[end, ids]
        broken = m.scale_break[t + 2 : end + 1, ids].any(axis=0) | m.intraday_break[
            t + 1 : end, ids
        ].any(axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            raw = np.where(
                ~np.isfinite(a), 0, np.where(~np.isfinite(b) | broken, -0.40, b / a - 1)
            )
        y.append(float(np.clip(raw, -0.40, 0.40).mean()))
    return y


def learn(history, carry, fee):
    if len(history) < 8 or not np.isfinite(carry):
        return REFERENCE, {}, None
    sample = np.asarray(history[-24:])
    score = sample.mean(axis=0) - 0.5 * sample.std(axis=0, ddof=1) / np.sqrt(
        len(sample)
    )
    buy, sell = [v / 10000 for v in fee]
    if min(buy, sell) < 0 or max(buy, sell) >= 1:
        raise ValueError("Invalid fees")
    threshold = (1 + carry) * ((1 + buy) / (1 - sell)) ** 2 - 1
    top = int(score.argmax())
    choice = RULES[top] if score[top] > threshold else REFERENCE
    return choice, dict(zip(RULES, score.tolist(), strict=True)), threshold


def decisions(m, fund, fee):
    last = None
    samples = []
    log = []
    for t, picks in candidates(m).items():
        if last is not None:
            u, previous = last
            samples.append(realised(m, u, previous, t))
        history = fund[t - HOLD : t + 1]
        carry = (
            history[-1] / history[0] - 1
            if len(history) == HOLD + 1 and np.isfinite(history).all()
            else np.nan
        )
        choice, scores, threshold = learn(samples, carry, fee)
        log.append(
            {
                "t": t,
                "date": str(m.dates[t].date()),
                "sample": min(24, len(samples)),
                "choice": choice,
                "matured_through": str(m.dates[last[0] + HOLD + 1].date())
                if last
                else None,
                "carry": float(carry) if np.isfinite(carry) else None,
                "required": threshold,
                "scores": scores,
                "baskets": {k: m.symbols[v].tolist() for k, v in picks.items()},
            }
        )
        last = t, picks
    return log


def allocations(c, picks):
    cap = min(0.05, c["max_name"], c["max_exposure"] / SIZE)
    return {**dict.fromkeys(picks, cap), FUND: 0.93 - len(picks) * cap}


def prepare(data, c):
    if c["mode"] != "PAPER" or c["capital"] != portfolio.CAPITAL:
        raise ValueError("Expected 1M PAPER")
    stocks = data[data.symbol != FUND]
    m = portfolio.Market(stocks, min_turnover=c["min_adv"])
    fund = data[data.symbol == FUND].set_index("market_date").close.reindex(m.dates)
    if (
        len(m.symbols) < portfolio.MIN_NAMES
        or not np.isfinite(fund.iloc[-1])
        or fund.count() < HOLD + 1
    ):
        raise ValueError("Missing SBMM or equity history")
    return m, fund


def current(m, log, c):
    t = len(m.dates) - 1
    last = log[-1] if log else None
    active = last and t < last["t"] + HOLD
    choice = last["choice"] if active else REFERENCE
    picks = last["baskets"].get(choice, []) if active else []
    return {
        "asof": str(m.dates[t].date()),
        "choice": choice,
        "weights": allocations(c, picks),
        "last_trigger": last["date"] if last else None,
        "sessions_left": last["t"] + HOLD - t if active else 0,
        "sample": last["sample"] if last else 0,
        "deployment_allowed": False,
    }


def refresh(data, c, today):
    m, fund = prepare(data, c)
    if m.dates[-1].date() >= today or set(m.symbols) != set(c["symbols"]) - {FUND}:
        raise ValueError("Unexpected symbols or unfinished bars")
    return current(m, decisions(m, fund.to_numpy(), costs(c)), c)


def orders(panel, log, c, start, delay):
    def vector(symbols):
        weights = allocations(c, symbols)
        return np.array([weights.get(s, 0.0) for s in panel.symbols])

    cash_fund = vector([])
    rebalance = {k: {start - 1 + delay: cash_fund} for k in ALL}
    events = 0
    for d in log:
        t = d["t"]
        # New cash starts do not inherit an earlier active position.
        if t < start - 1 or t + delay + 1 >= len(panel.dates):
            continue
        events += 1
        for k, book in rebalance.items():
            rule = d["choice"] if k == ADAPTIVE else k
            book[t + delay] = vector(d["baskets"].get(rule, []))
            if t + delay + HOLD + 1 < len(panel.dates):
                book[t + delay + HOLD] = cash_fund
    # Use the same scheduled rebalance dates in every account, even on abstention.
    return rebalance, events


def evaluate(data, c):
    m, fund = prepare(data, c)
    panel = portfolio.Market(data)
    if not panel.dates.equals(m.dates) or not panel.symbols.drop(FUND).equals(
        m.symbols
    ):
        raise ValueError("Misaligned markets")
    rates = costs(c)
    meta = {
        "mode": "RESEARCH_ONLY",
        "deployment_allowed": False,
        "costs_bps": rates,
        "tariff": c.get("tariff_status", "UNKNOWN"),
        "stocks": len(m.symbols),
        "history_from": str(m.dates[0].date()),
        "through": str(m.dates[-1].date()),
        "starts": {},
        "decisions": {},
    }
    curves = {}
    receipts = []
    for case, mult, delay in [("base", 1, 0), ("double", 2, 0), ("delay", 1, 1)]:
        fee = tuple(mult * v for v in rates)
        if case != "delay":
            log = decisions(m, fund.to_numpy(), fee)
            meta["decisions"][case] = log
        else:
            log = meta["decisions"]["base"]
        if case == "base":
            meta["latest"] = current(m, log, c)
        for epoch in STARTS:
            first = int(panel.dates.searchsorted(epoch))
            if (
                first < 1
                or first + delay >= len(panel.dates)
                or not np.isfinite(fund.iloc[first - 1])
            ):
                continue
            if fund.iloc[first - 1 :].isna().any() and epoch != "2022-01-01":
                raise ValueError("Incomplete common SBMM coverage")
            plans, n = orders(panel, log, c, first, delay)
            entry = meta["starts"].setdefault(
                epoch,
                {
                    "from": str(m.dates[first].date()),
                    "sessions": len(m.dates) - first,
                    "missing_fund_bars": int(fund.iloc[first:].isna().sum()),
                    "scenarios": {},
                },
            )
            scenario = {}
            nav = {}
            for key, plan in plans.items():
                frame, trades, problems = portfolio.simulate(
                    panel, plan, sum(fee), side_bps=fee, record=True
                )
                frame = frame.iloc[first:]
                detail = stats(frame, len(problems))
                detail["triggers"] = n
                detail["basket_entries"] = sum(
                    int(np.count_nonzero(v) > 1) for v in plan.values()
                )
                detail["trades"] = len(trades)
                scenario[key] = detail
                detail["edge_pp"] = detail["net_pct"] - scenario[REFERENCE]["net_pct"]
                nav[key] = frame.equity
                curves[epoch[:4] + "_" + case + "_" + key] = frame.equity
                if len(trades):
                    receipts.append(trades.assign(start=epoch, scenario=case, rule=key))
            paired = pd.DataFrame(nav)
            if len(paired) >= 60 and case == "base":
                for key in (*RULES, ADAPTIVE):
                    scenario[key]["paired_20d_pp"] = comparison(paired, REFERENCE, key)[
                        "paired_20_session_p025_p50_p975_pp"
                    ]
            entry["scenarios"][case] = scenario
    if not meta["starts"]:
        raise ValueError("No matched evaluation history")
    return (
        meta,
        pd.DataFrame(curves),
        pd.concat(receipts, ignore_index=True) if receipts else pd.DataFrame(),
    )


def run(path, fund, source, output):
    if source == "paper":
        folder = LAB / "reserve_v0136"
        cache = folder / "extended.csv"
        if cache.is_file():
            if (folder / "source.sha256").read_text().strip() != sources.digest(path):
                raise ValueError("Cached source changed")
            path = cache
        fund = folder / "sbmm_d1.csv"
    equity, info = sources.load(path, "project" if source == "paper" else source)
    sbmm, detail = sources.load(fund)
    if FUND in set(equity.symbol) or set(sbmm.symbol) != {FUND}:
        raise ValueError("Expected separate stock and fund history")
    last = equity.market_date.max()
    if source == "paper" and last != sbmm.market_date.max():
        raise ValueError("Mismatched last session")
    end = min(last, sbmm.market_date.max())
    if end.date() >= datetime.now(MSK).date():
        raise ValueError("Unfinished session")
    stock = equity[equity.market_date <= end]
    data = pd.concat(
        [stock, sbmm[sbmm.market_date.isin(stock.market_date)]], ignore_index=True
    )
    report, curves, receipts = evaluate(data, config())
    report.update(stock_input=info, fund_input=detail, source=source)
    output.mkdir(parents=True, exist_ok=True)
    curves.to_csv(output / "nav.csv")
    receipts.to_csv(output / "trades.csv", index=False)
    save_report(output / "report.json", report)
    print("V0146 · Восстановление рынка · только исследование")
    for item in report["starts"].values():
        print(
            item["from"],
            "—",
            report["through"],
            "| сессий",
            item["sessions"],
            "| пропуски SBMM",
            item["missing_fund_bars"],
        )
        cases = item["scenarios"]
        for k, v in cases["base"].items():
            print(
                f"{k} {v['net_pct']:+.2f}% | просадка {v['drawdown_pct']:.2f}% | входов {v['basket_entries']} | к SBMM {v['edge_pp']:+.2f} п.п. | x2 {cases['double'][k]['edge_pp']:+.2f} | задержка {cases['delay'][k]['edge_pp']:+.2f}"
            )
    print(output / "report.json")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--path", type=Path, default=SOURCE)
    p.add_argument("--fund", type=Path, default=BUNDLE)
    p.add_argument(
        "--source", choices=["project", "candles", "paper"], default="project"
    )
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    args.output = args.output or LAB / ("recovery_v0146_" + args.source)
    try:
        run(**vars(args))
    except (ValueError, OSError, KeyError, ArithmeticError) as exc:
        raise SystemExit(
            f"Расчёт прерван. Проверьте файлы и даты котировок. {exc}"
        ) from exc
