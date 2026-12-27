"""V0148. Offline MOEX search, prequential ranking, and a separate execution replay."""

from __future__ import annotations

import argparse
import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import sources

from .event_lab import ARCHIVE, read_features
from .evidence import comparison
from .grid_challenge import CHALLENGER, CUT, followup
from .grid_replay import SCENARIOS, metrics, replay, select
from .grid_signals import SPEC_NAMES, SPECS, TEST, label, make_grid
from .model import LAB, SOURCE, config, costs
from .news import MSK
from .reserve import combined
from .strategy_lab import BUNDLE, save_report

FINAL = ("sbmm93", "frozen", "adaptive", "posthoc_1603")
FOLDER = LAB / "reserve_v0136"
OUTPUT = LAB / "grid_v0148"


def maximum_test(nav, dates, repeats=1999):
    """Centered circular three-month blocks under the joint zero-excess null."""
    last = np.flatnonzero(~dates.to_period("M").duplicated(keep="last"))
    if len(last) < 6:
        return None
    changes = np.diff(np.log(nav[np.r_[0, last]]), axis=0)
    diff = changes[:, 1:] - changes[:, [0]]
    n = len(diff)
    best = float(diff.mean(axis=0).max())
    rng = np.random.default_rng(148)
    starts = rng.integers(n, size=(repeats, (n + 2) // 3))
    draws = ((starts[:, :, None] + np.arange(3)) % n).reshape(repeats, -1)[:, :n]
    weights = np.stack([(draws == i).sum(axis=1) for i in range(n)], axis=1) / n
    centered = diff - diff.mean(axis=0)
    exceed = 0
    for batch in np.array_split(weights, 10):
        exceed += int(np.sum((batch @ centered).max(axis=1) >= best - 1e-12))
    return {
        "months": n,
        "replicates": repeats,
        "blocks_months": 3,
        "seed": 148,
        "max_monthly_log_excess_pct": 100 * best,
        "family_p": (exceed + 1) / (repeats + 1),
    }


def unique_paths(plans):
    """Assign exact equivalence classes incrementally, without rounding weights."""
    code = np.zeros(len(next(iter(plans.values()))), dtype=np.int64)
    for weights in plans.values():
        _, rows = np.unique(weights, return_inverse=True, axis=0)
        _, code = np.unique(code * len(code) + rows.reshape(-1), return_inverse=True)
        code = code.reshape(-1)
    return code


def select_plans(m, plans, c, test):
    first = next(iter(plans))
    runs = {k: replay(m, plans, c, first, k) for k in SCENARIOS}
    log = []
    finalists = {}
    dates = list(plans)
    frozen = None
    for d, t in enumerate(dates):
        if t < test:
            continue
        if d < 15:
            raise ValueError("Too few calibration months")
        if (m.dates[t].month - 1) % 3 == 0:
            left = dates[d - 15]
            leader, picks, score = select(
                runs, left - first, t - first, plans, left, t, SPECS
            )
            if frozen is None:
                frozen = leader
                table = pd.DataFrame(
                    SPECS, columns=SPEC_NAMES, index=np.arange(1, len(SPECS) + 1)
                )
                table.index.name = "id"
                table["calibration_score_pp"] = score[1:]
                for k, r in runs.items():
                    total, dd = metrics(r.nav[: test - first + 1])
                    table[f"cal_{k}_net_pct"] = total[1:]
                    table[f"cal_{k}_dd_pct"] = dd[1:]
                    table[f"cal_{k}_edge_pp"] = total[1:] - total[0]
            log.append(
                {
                    "asof": str(m.dates[t].date()),
                    "from": str(m.dates[left].date()),
                    "ids": picks,
                    "rules": [label(i) for i in picks],
                    "scores_pp": [float(score[i]) for i in picks],
                }
            )
        if frozen is None:
            raise ValueError("Expected January evaluation")
        w = plans[t]
        finalists[t] = np.stack((w[0], w[frozen], w[picks].mean(axis=0), w[CHALLENGER]))
    return frozen, table, log, finalists


def screen(m, plans, c, test, table):
    """Compare every candidate after the reset. Results never drive the selector."""
    results = {}
    sub = {k: w for k, w in plans.items() if k >= test and k + 1 < len(m.dates)}
    cls = unique_paths(sub)
    table["test_path_id"] = cls[1:]
    for name in SCENARIOS:
        r = replay(m, plans, c, test, name)
        total, dd = metrics(r.nav)
        table[name + "_net_pct"] = total[1:]
        table[name + "_dd_pct"] = dd[1:]
        table[name + "_edge_pp"] = total[1:] - total[0]
        table[name + "_turnover_rub"] = r.turnover[1:]
        table[name + "_paid_rub"] = r.paid[1:]
        table[name + "_exit_rub"] = r.exit_cost[1:]
        table[name + "_receipts"] = r.fills[1:]
        table[name + "_writeoffs"] = r.writeoffs[1:]
        table[name + "_stale_days"] = r.stale_days[1:]
        best = int(np.argmax(total[1:]) + 1)
        results[name] = {
            "reference_pct": float(total[0]),
            "beat": int((total[1:] > total[0] + 1e-8).sum()),
            "median_pct": float(np.median(total[1:])),
            "worst_pct": float(total[1:].min()),
            "best_after_the_fact": {
                "id": best,
                "rule": label(best),
                "net_pct": float(total[best]),
                "dd_pct": float(dd[best]),
            },
        }
        if name == "base":
            results["multiple_testing"] = maximum_test(r.nav, m.dates[test:])
        del r
    table["all_positive_edges"] = (
        table[[k + "_edge_pp" for k in SCENARIOS]].min(axis=1) > 1e-8
    )
    results["beat_all_scenarios"] = int(table.all_positive_edges.sum())
    results["unique_test_paths"] = int(table.test_path_id.nunique())
    results["same_as_reference"] = int(np.sum(cls[1:] == cls[0]))
    return results


def constrained(m, plans, c, test, names=FINAL):
    output = {}
    curves = pd.DataFrame(index=m.dates[test:])
    records = []
    for name in SCENARIOS:
        r = replay(m, plans, c, test, name, limited=True)
        total, dd = metrics(r.nav)
        data = pd.DataFrame(r.nav, columns=names, index=curves.index)
        curves[data.add_prefix(name + "_").columns] = data
        yearly = data.groupby(data.index.year).last()
        ann = 100 * (yearly / yearly.shift().fillna(c["capital"]) - 1)
        case = {}
        for i, key in enumerate(names):
            case[key] = {
                "net_pct": float(total[i]),
                "net_rub": float(r.nav[-1, i] - c["capital"]),
                "edge_pp": float(total[i] - total[0]),
                "dd_pct": float(dd[i]),
                "paid_rub": float(r.paid[i]),
                "exit_rub": float(r.exit_cost[i]),
                "turnover_rub": float(r.turnover[i]),
                "fills": int(r.fills[i]),
                "stale_days": int(r.stale_days[i]),
                "writeoffs": int(r.writeoffs[i]),
                "calendar_pct": {str(k): float(v) for k, v in ann[key].items()},
            }
            if i and len(data) >= 60:
                case[key]["paired_20d_pp"] = comparison(data, "sbmm93", key)[
                    "paired_20_session_p025_p50_p975_pp"
                ]
        records.extend(r.receipts)
        output[name] = case
    trades = pd.DataFrame(
        records,
        columns=[
            "scenario",
            "strategy",
            "signal",
            "execution",
            "symbol",
            "units",
            "price",
            "cost",
        ],
    )
    trades["strategy"] = trades.strategy.map(dict(enumerate(names)))
    return output, curves, trades


def concentration(m, finalists, c, test):
    """Remove each selected stock separately. Transfer its weight to SBMM."""
    j = m.symbols.get_loc("SBMM")
    stocks = [
        i
        for i in range(len(m.symbols))
        if i != j and any(w[3, i] > 0 for w in finalists.values())
    ]
    if not stocks:
        return {}
    targets = {}
    for t, w in finalists.items():
        x = np.tile(w[3], (len(stocks) + 1, 1))
        x[0] = w[0]
        for k, i in enumerate(stocks, 1):
            x[k, j] += x[k, i]
            x[k, i] = 0
        targets[t] = x
    report = {}
    for name in SCENARIOS:
        run = replay(m, targets, c, test, name, limited=True, capture=False)
        total, dd = metrics(run.nav)
        report[name] = {
            str(m.symbols[i]): {
                "edge_pp": float(total[k] - total[0]),
                "net_pct": float(total[k]),
                "dd_pct": float(dd[k]),
            }
            for k, i in enumerate(stocks, 1)
        }
    return report


def post_archive(m, plans, finalists, c):
    if CUT not in m.dates or m.dates[-1] <= CUT:
        return {"state": "WAITING_FOR_NEW_DATA", "cut": str(CUT.date())}, None, None
    split = int(m.dates.get_loc(CUT))
    selected = {
        t: np.stack([w[0], w[CHALLENGER], finalists[t][2]])
        for t, w in plans.items()
        if t in finalists
    }
    selected[split] = selected[max(t for t in selected if t <= split)]
    stats, nav, trades = constrained(
        m, selected, c, split, ("sbmm93", "challenger", "adaptive")
    )
    return (
        {
            "state": "HISTORICAL_EXTENSION",
            "first_open": str(m.dates[split + 1].date()),
            "sessions": len(m.dates) - split - 1,
            "scenarios": stats,
        },
        nav,
        trades,
    )


def evaluate(data, events, c, *, extended=False, output=None):
    if c["capital"] != 1e6:
        raise ValueError("Registered PAPER experiment uses 1,000,000 RUB")
    m, plans, training = make_grid(data, events, c)
    test = next((t for t in plans if m.dates[t] >= TEST), None)
    if test is None or test + 3 >= len(m.dates) or m.dates[test].month != 1:
        raise ValueError("Insufficient evaluation history")
    frozen, table, choices, finalists = select_plans(m, plans, c, test)
    print(
        "Калибровка завершена. Зафиксирована модель", frozen, label(frozen), flush=True
    )
    direct, nav, trades = constrained(m, finalists, c, test)
    results = screen(m, plans, c, test, table)
    extra, post_nav, post_trades = post_archive(m, plans, finalists, c)
    if post_nav is not None and output is not None:
        write_csv(output / "extension_nav.csv", post_nav, True)
        write_csv(output / "extension_trades.csv", post_trades, False)
    challenge = None
    if extended:
        lookup, challenge = followup(m, plans, c)
        if output is not None:
            write_csv(output / "execution_grid.csv", lookup, True)
    weights = []
    for t, book in finalists.items():
        for i, row in enumerate(book):
            weights.append(
                {
                    "date": str(m.dates[t].date()),
                    "strategy": FINAL[i],
                    "targets": {
                        str(m.symbols[j]): float(row[j]) for j in np.flatnonzero(row)
                    },
                }
            )
    report = {
        "version": 148,
        "mode": "RESEARCH_ONLY",
        "deployment_allowed": False,
        "rules": len(SPECS),
        "equity_symbols": len(m.symbols) - 1,
        "history_from": str(m.dates[0].date()),
        "train_start": str(m.dates[next(iter(plans))].date()),
        "train_last_close": str(m.dates[test].date()),
        "test_first_open": str(m.dates[test + 1].date()),
        "through": str(m.dates[-1].date()),
        "test_sessions": int(len(m.dates) - test - 1),
        "cost_bps": costs(c),
        "tariff": c.get("tariff_status", "UNKNOWN"),
        "frozen_id": frozen,
        "frozen_rule": label(frozen),
        "selection_log": choices,
        "screen": results,
        "without_symbol": concentration(m, finalists, c, test),
        "followup": challenge,
        "locked_challenger": {
            "id": CHALLENGER,
            "rule": label(CHALLENGER),
            "selected_after_test": True,
        },
        "extension": extra,
        "constrained": direct,
        "training": training,
        "weights": weights,
        "last_candidate": weights[-2],
    }
    return report, table, nav, trades


def read_inputs(path, fund, archive, folder=None):
    bars, meta = combined(path, fund)
    events, received = read_features(archive, folder)
    meta.update(
        event_sha256=sources.digest(archive),
        archive_end=events.attrs["archive_end"],
        paper_event_rows=received,
        archive_rows=len(events) - received,
        archive_gap="2024-12-17..2025-10-31",
    )
    return bars, events, meta


def write_csv(path, frame, index):
    tmp = path.with_suffix(".tmp")
    frame.to_csv(tmp, index=index)
    tmp.replace(path)


def join_fund(seed, live, end):
    if set(live.symbol) != {"SBMM"} or seed.market_date.max() != CUT:
        raise ValueError("Unexpected SBMM source")
    if live.market_date.max() != end or end <= CUT:
        raise ValueError(
            "Дождитесь согласованных закрытий SBMM и акций после 07.07.2026"
        )
    old = seed.set_index("market_date").close.tail(5)
    check = live.set_index("market_date").close.reindex(old.index)
    if not np.allclose(check, old, rtol=1e-6, atol=1e-8):
        raise ValueError("Не совпали пять контрольных закрытий SBMM на стыке архивов")
    return pd.concat([seed, live[live.market_date > CUT]], ignore_index=True)


def cached_inputs(path, fund, archive, folder):
    cache = folder / "extended.csv"
    if cache.is_file():
        if (folder / "source.sha256").read_text().strip() != sources.digest(path):
            raise ValueError("Cached equity history belongs to another archive")
        path = cache
    stocks, meta = sources.load(path)
    seed, _ = sources.load(fund)
    local, info = sources.load(folder / "sbmm_d1.csv")
    ref = join_fund(seed, local, stocks.market_date.max())
    events, received = read_features(archive, folder)
    meta.update(
        fund_sha256=sources.digest(fund),
        extended_fund_sha256=info["sha256"],
        event_sha256=sources.digest(archive),
        archive_end=events.attrs["archive_end"],
        paper_event_rows=received,
        archive_rows=len(events) - received,
        archive_gap="2024-12-17..2025-10-31",
    )
    return (
        pd.concat(
            [stocks, ref[ref.market_date.isin(stocks.market_date)]], ignore_index=True
        ),
        events,
        meta,
    )


def log_first(output, report, now):
    # One immutable prospective snapshot per input day. No backdating.
    if report["deployment_allowed"] is not False or now.tzinfo is None:
        raise ValueError("Invalid research clock or permissions")
    through = report["through"]
    if not 1 <= (now.date() - datetime.fromisoformat(through).date()).days <= 5:
        return "STALE"
    snapshot = {
        k: report[k]
        for k in (
            "inputs",
            "last_candidate",
            "locked_challenger",
            "extension",
            "deployment_allowed",
        )
    }
    with closing(sqlite3.connect(output / "research.sqlite")) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS decisions(day TEXT PRIMARY KEY, recorded TEXT, data TEXT)"
        )
        db.execute("BEGIN IMMEDIATE")
        if db.execute(
            "SELECT 1 FROM decisions WHERE day>? OR recorded>? LIMIT 1",
            (through, now.isoformat()),
        ).fetchone():
            raise ValueError("Clock or input rollback")
        n = db.execute(
            "INSERT OR IGNORE INTO decisions VALUES(?,?,?)",
            (
                through,
                now.isoformat(),
                json.dumps(snapshot, sort_keys=True, allow_nan=False),
            ),
        ).rowcount
    return "RECORDED" if n else "ALREADY_RECORDED"


def run(path, fund, archive, output, folder=None, *, extended=False):
    output.mkdir(parents=True, exist_ok=True)
    data, events, meta = (
        cached_inputs(path, fund, archive, folder)
        if folder
        else read_inputs(path, fund, archive)
    )
    if data.market_date.max().date() >= datetime.now(MSK).date():
        raise ValueError("Incomplete candle")
    print(
        "V0148 · только исследование",
        len(SPECS),
        "комбинаций · данные до",
        data.market_date.max().date(),
        flush=True,
    )
    report, table, nav, trades = evaluate(
        data, events, config(), extended=extended, output=output
    )
    report["inputs"] = meta
    if folder:
        report["journal"] = log_first(output, report, datetime.now(MSK))
    for filename, frame, index in [
        ("grid", table, True),
        ("nav", nav, True),
        ("receipts", trades, False),
    ]:
        write_csv(output / (filename + ".csv"), frame, index)
    save_report(output / "report.json", report)
    print("Проверка", report["test_first_open"], "—", report["through"])
    print(
        "Различных траекторий целей",
        report["screen"]["unique_test_paths"],
        "· обошли SBMM во всех сценариях первичного теста",
        report["screen"]["beat_all_scenarios"],
    )
    for case, stats in report["constrained"].items():
        for key, v in stats.items():
            print(
                case,
                key,
                f"итог {v['net_pct']:+.2f}% · к SBMM {v['edge_pp']:+.2f} п.п. · просадка {v['dd_pct']:.2f}%",
            )
    print(
        "Ретроспективный максимум не выбирает стратегию. Допуск к заявкам закрыт.",
        output,
    )
    print(
        "№1603 выбран после просмотра обоих периодов. Результат требует новой проверки."
    )
    if report["followup"]:
        candidate = report["followup"]
        print(
            "Дополнительный отбор после просмотра истории · кандидат",
            candidate["id"],
            "· прошли",
            candidate["qualified"],
        )
    ext = report["extension"]
    if ext.get("scenarios"):
        print(
            "Проверка на продолжении истории с",
            ext["first_open"],
            "· отдельный старт из денег ·",
            report["journal"],
        )
        for scenario, case in ext["scenarios"].items():
            print(
                scenario,
                f"№{CHALLENGER} {case['challenger']['net_pct']:+.2f}% · к SBMM {case['challenger']['edge_pp']:+.2f} п.п. · адаптивная к SBMM {case['adaptive']['edge_pp']:+.2f} п.п.",
            )
    return report


def update_once(mode, output, previous=None):
    local = mode in {"paper", "watch"}
    folder = FOLDER if local else None
    if local:
        source = FOLDER / "extended.csv"
        signature = tuple(
            (p.stat().st_mtime_ns, p.stat().st_size)
            for p in (source if source.exists() else SOURCE, FOLDER / "sbmm_d1.csv")
        )
        if signature == previous:
            return previous
    else:
        signature = None
    run(SOURCE, BUNDLE, ARCHIVE, output, folder, extended=mode == "full")
    return signature


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode", choices=("archive", "full", "paper", "watch"), default="archive"
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    previous = None
    while True:
        try:
            previous = update_once(
                args.mode, args.output or OUTPUT / args.mode, previous
            )
        except (
            OSError,
            ValueError,
            TypeError,
            ArithmeticError,
            KeyError,
            sqlite3.Error,
            np.linalg.LinAlgError,
        ) as exc:
            if args.mode != "watch":
                raise SystemExit(
                    f"Расчёт прерван. Проверьте исходные файлы. {exc}"
                ) from exc
            print(
                "Ожидание согласованной истории PAPER. Старые отчёты не обновлены.",
                exc,
                flush=True,
            )
        if args.mode != "watch":
            return
        time.sleep(300)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Исследование остановлено.")
