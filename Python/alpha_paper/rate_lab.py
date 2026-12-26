"""Monetary policy study. Independent research inputs only, no execution interface."""

from __future__ import annotations

import argparse
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import sources

from . import news
from .evidence import comparison
from .feeds import candles
from .fund_lab import BUNDLE, metrics, replay
from .model import LAB, ROOT, config, costs
from .strategy_lab import save_report

RATES = ROOT / "ResearchInputs" / "cbr_v146.csv"
SYMBOLS = ["SBMM", "TGLD", "SBMX"]
RULES = ("sbmm93", "gold", "equity", "hike_gold", "rotation", "confirmed")
CBR = "https://www.cbr.ru/hd_base/KeyRate/?UniDbQuery.Posted=True&UniDbQuery.From=01.01.2023&UniDbQuery.To="


def parse_cbr(content):
    html = content.decode("utf-8-sig")
    if "Ключевая ставка Банка России" not in html:
        raise ValueError("Unexpected CBR page")
    rows = re.findall(
        r"<tr>\s*<td>(\d{2}\.\d{2}\.\d{4})</td>\s*<td>(\d{1,3},\d\d)</td>\s*</tr>", html
    )
    if not rows:
        raise ValueError("No CBR records")
    df = pd.DataFrame(rows, columns=["date", "key_rate"])
    df.date = pd.to_datetime(df.date, format="%d.%m.%Y")
    df.key_rate = df.key_rate.str.replace(",", ".").astype(float)
    return df.sort_values("date").reset_index(drop=True)


def lagged_rate(days, rates):
    if (
        list(rates.columns) != ["date", "key_rate"]
        or rates.empty
        or rates.date.isna().any()
        or rates.date.duplicated().any()
        or not rates.date.is_monotonic_increasing
        or not rates.key_rate.between(0, 100).all()
    ):
        raise ValueError("Invalid CBR history")
    joined = pd.merge_asof(
        pd.DataFrame({"day": days}),
        rates,
        left_on="day",
        right_on="date",
        allow_exact_matches=False,
        direction="backward",
        tolerance=pd.Timedelta(days=14),
    )
    joined.index = days
    return joined


def plans(cl, adv, rates, c):
    start = cl.index.searchsorted("2024")
    first = np.flatnonzero(~cl.index.to_period("M").duplicated())
    if start < 180 or len(cl) <= start + 1:
        raise ValueError("Insufficient fund history")
    prior = first[first < start][-1]
    state = lagged_rate(cl.index, rates)
    choices = {
        k: pd.DataFrame(np.nan, index=cl.index, columns=cl.columns) for k in RULES
    }
    log = []
    share = min(0.1, c["max_name"])
    for t in first[first >= prior]:
        now, before = state.iloc[t], state.iloc[t - 126]
        if pd.isna(now.key_rate) or pd.isna(before.key_rate):
            raise ValueError(f"Missing prior key rate for {cl.index[t].date()}")
        up = now.key_rate > before.key_rate
        down = now.key_rate < before.key_rate
        satellite = "TGLD" if up else ("SBMX" if down else None)
        change = cl.iloc[t] / cl.iloc[t - 126]
        strong = satellite and change[satellite] > change.SBMM
        targets = (
            None,
            "TGLD",
            "SBMX",
            "TGLD" if up else None,
            satellite,
            satellite if strong else None,
        )
        point = {
            "date": str(cl.index[t].date()),
            "rate_asof": str(now.date.date()),
            "rate": float(now.key_rate),
            "previous": float(before.key_rate),
            "assignments": {},
        }
        for k, s in zip(RULES, targets, strict=True):
            p = choices[k]
            p.iloc[t] = 0.0
            ok = s and np.isfinite(cl[s].iat[t]) and adv[s].iat[t] >= c["min_adv"]
            if ok:
                p.at[cl.index[t], s] = share
            p.at[cl.index[t], "SBMM"] = 0.93 - (share if ok else 0)
            point["assignments"][k] = s if ok else None
        log.append(point)
    return {k: d.ffill() for k, d in choices.items()}, log


def evaluate(bars, rates, c):
    if c["mode"] != "PAPER" or c["capital"] != 1e6:
        raise ValueError("Only 1M PAPER experiments")
    bars = bars[bars.symbol.isin(SYMBOLS)]
    if set(bars.symbol) != set(SYMBOLS):
        raise ValueError("Missing fund")
    op, cl, val = [
        bars.pivot(index="market_date", columns="symbol", values=k)[SYMBOLS]
        for k in ("open", "close", "value")
    ]
    if (
        cl.SBMM.isna().any()
        or cl.iloc[-1].isna().any()
        or cl.pct_change(fill_method=None).abs().max().max() >= 0.5
    ):
        raise ValueError("Incomplete or discontinuous price history")
    adv = val.rolling(20, min_periods=18).median()
    weights, log = plans(cl, adv, rates, c)
    report = {
        "mode": "RESEARCH_ONLY",
        "deployment_allowed": False,
        "tariff": c.get("tariff_status", "UNKNOWN"),
        "costs_bps": costs(c),
        "decisions": log,
        "through": str(op.index[-1].date()),
        "starts": {},
    }
    curves = {}
    for start in ("2024-01-01", "2026-07-08"):
        t = cl.index.searchsorted(start)
        if t + 1 >= len(cl):
            continue
        row = {"from": str(op.index[t].date()), "scenarios": {}}
        report["starts"][start] = row
        for scenario, mult, delay in (
            ("base", 1, 1),
            ("double", 2, 1),
            ("delay", 1, 2),
        ):
            case = {}
            series = {}
            for key, plan in weights.items():
                w = plan.copy()
                w.iloc[: t - 1] = 0
                nav, charges = replay(
                    op, cl, adv, w, c, mult, delay, evaluation_from=start
                )
                item = {**metrics(nav, c["capital"]), **charges}
                case[key] = item
                item["edge_pp"] = item["net_pct"] - case["sbmm93"]["net_pct"]
                item["target_sessions"] = int(
                    w.iloc[t - 1 : len(w) - delay].iloc[:, 1:].gt(0).any(axis=1).sum()
                )
                series[key] = nav
                curves[start[:4] + "_" + scenario + "_" + key] = nav
            if scenario == "base" and len(series["sbmm93"]) >= 60:
                paired = pd.DataFrame(series)
                for key in RULES[1:]:
                    case[key]["paired_20d_pp"] = comparison(paired, "sbmm93", key)[
                        "paired_20_session_p025_p50_p975_pp"
                    ]
            row["scenarios"][scenario] = case
    # Additional sensitivity after the initial study. Re-fund both sides from cash.
    windows = []
    starts = np.flatnonzero(~cl.index.to_period("M").duplicated())
    for i in starts:
        if cl.index[i] < pd.Timestamp("2024-01-01") or i + 252 > len(cl):
            continue
        until = i + 252
        row = {
            "start": str(cl.index[i].date()),
            "through": str(cl.index[until - 1].date()),
        }
        net = {}
        for name, w in weights.items():
            nav, _ = replay(
                op.iloc[:until],
                cl.iloc[:until],
                adv.iloc[:until],
                w.iloc[:until],
                c,
                1,
                1,
                evaluation_from=cl.index[i],
            )
            net[name] = float(100 * (nav.iloc[-1] / c["capital"] - 1))
        row["net_pct"] = net
        row["edge_pp"] = {name: v - net["sbmm93"] for name, v in net.items()}
        windows.append(row)
    report["sensitivity_252"] = windows
    return report, pd.DataFrame(curves)


def run(path, rate_path, online, output, cached=False):
    today = datetime.now(news.MSK).date()
    output.mkdir(parents=True, exist_ok=True)
    if cached:
        path = LAB / "research_v0144_iss" / "iss_funds.csv"
    if online:
        end = today - timedelta(days=1)
        rates = parse_cbr(news.python_download(CBR + end.strftime("%d.%m.%Y")))
        frame = pd.concat(
            [candles(s, date(2023, 1, 1), end) for s in SYMBOLS], ignore_index=True
        )
        path, rate_path = output / "funds.tmp", output / "rates.tmp"
        frame.to_csv(path, index=False)
        rates.to_csv(rate_path, index=False)
    bars, info = sources.load(path)
    last = bars.market_date.max().date()
    if info["invalid_bars"] or last >= today or (online and (today - last).days > 7):
        raise ValueError("Invalid or stale prices")
    rates = pd.read_csv(rate_path, parse_dates=["date"])
    report, curves = evaluate(bars, rates, config())
    report.update(
        fund_sha256=info["sha256"],
        rates_sha256=sources.digest(rate_path),
        source="ISS + CBR" if online else ("CACHED ISS + CSV" if cached else "CSV"),
    )
    if online:
        path.replace(output / "funds.csv")
        rate_path.replace(output / "rates.csv")
    curves.to_csv(output / "nav.csv")
    save_report(output / "report.json", report)
    for part in report["starts"].values():
        print(
            "Ключевая ставка · только исследование",
            part["from"],
            "—",
            report["through"],
        )
        cases = part["scenarios"]
        for rule, r in cases["base"].items():
            print(
                f"{rule} {r['net_pct']:+.2f}% | просадка {r['drawdown_pct']:.2f}% | к SBMM {r['edge_pp']:+.2f} п.п. | x2 {cases['double'][rule]['edge_pp']:+.2f} | задержка {cases['delay'][rule]['edge_pp']:+.2f}"
            )
    print(output / "report.json")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--path", type=Path, default=BUNDLE)
    p.add_argument("--rate-path", type=Path, default=RATES)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--online", action="store_true")
    mode.add_argument("--cached", action="store_true")
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    args.output = args.output or LAB / (
        "rates_v0146_iss"
        if args.online
        else ("rates_v0146_cached" if args.cached else "rates_v0146")
    )
    try:
        run(**vars(args))
    except news.FAILURES as exc:
        raise SystemExit(
            f"Исследование прервано. Проверьте доступ к ЦБ и ISS, данные и дату отчёта. {exc}"
        ) from exc
