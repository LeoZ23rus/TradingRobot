"""Foreground virtual account. Does not send messages or orders to QUIK."""

from __future__ import annotations

import argparse
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
from http.client import HTTPException
from pathlib import Path

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import sources

from . import grid_shadow
from .adaptive_lab import update_challenger
from .diagnose import describe, display, paper_result, read_tick
from .engine import Account, valid_book
from .event_lab import refresh as refresh_events
from .feeds import build_signals, update_d1
from .forward import Comparisons, log_observation
from .forward_study import refresh as record_study
from .model import LAB, SETTINGS, SOURCE, config
from .news import MSK, effects, read_cache
from .news_monitor import evaluate
from .news_stream import NewsStream
from .reserve import FUND, ReserveSignals, live_inputs, reserve_config
from .strategy_lab import refresh as refresh_strategies


def refresh_lab(bars, folder, c, today):
    try:
        report = refresh_strategies(bars, folder, c, today)
    except Exception as exc:  # noqa: BLE001
        report = {
            "asof": str(today),
            "error": type(exc).__name__,
            "deployment_allowed": False,
        }
    try:
        report["events"] = refresh_events(bars, folder, c, today)
    except Exception as exc:  # noqa: BLE001
        report["events"] = {"error": type(exc).__name__, "deployment_allowed": False}
    if bars is not None:
        try:
            report["forward_v146"] = record_study(bars, folder, c, today)
        except Exception as exc:  # noqa: BLE001
            report["forward_v146"] = {
                "error": type(exc).__name__,
                "deployment_allowed": False,
            }
    return report


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )
    # A diagnostic reader can have status.json or news.json open on Windows.
    for delay in (0.025, 0.05, 0.1, None):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if delay is None:
                raise
            time.sleep(delay)


def daily_input(path, folder, c, today, offline):
    """Load the latest complete history without holding up the quote consumer."""
    research = None
    history_error = None
    signals = None
    try:
        bars, meta = sources.load(path)
        cache = folder / "extended.csv"
        if cache.exists():
            if (folder / "source.sha256").read_text().strip() != meta["sha256"]:
                raise ValueError("Cached source changed")
            bars, _ = sources.load(cache)
        last = bars.market_date.max().date()
        if last >= today:
            raise ValueError("Use only completed D1 bars")
        if not offline and (today - last).days > (3 if today.weekday() == 0 else 1):
            try:
                bars = update_d1(
                    path,
                    {**c, "symbols": [s for s in c["symbols"] if s != FUND]},
                    folder,
                    today,
                )
            except (
                OSError,
                HTTPException,
                IndexError,
                ValueError,
                KeyError,
                TypeError,
                OverflowError,
            ) as e:
                history_error = str(e)
        if not offline:
            try:
                evaluate(folder, bars, today)
            except (OSError, sqlite3.Error, ValueError, KeyError, OverflowError) as exc:
                print("News study unavailable", str(exc), flush=True)
            try:
                research = update_challenger(bars, folder)
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                OverflowError,
                ArithmeticError,
            ) as exc:
                print("Research challenger unavailable", str(exc), flush=True)
        if c.get("_reserve"):
            data = live_inputs(bars, folder, today, offline)
            model = ReserveSignals(data, c)
            rank = model.ranking()
            rank.to_csv(folder / "ranking.csv")
            signals = {
                "asof": rank["asof"].iloc[0],
                "defensive": False,
                "challenger": research,
                "_lab_input": data,
                "stock_defensive": bool(model.stock_defensive[-1]),
                "rows": rank.to_dict("index"),
            }
        else:
            signals = build_signals(bars, c, folder)
    except (
        OSError,
        HTTPException,
        IndexError,
        ValueError,
        KeyError,
        TypeError,
        OverflowError,
    ) as e:
        history_error = str(e)
    return signals, history_error


def run(
    path=SOURCE,
    folder=LAB,
    settings=SETTINGS,
    once=False,
    reconcile=False,
    offline=False,
    reserve=False,
    challenger=False,
    grid148=False,
):
    with ThreadPoolExecutor(10) as pool:
        return consume(
            path,
            folder,
            settings,
            once,
            reconcile,
            offline,
            pool,
            reserve,
            challenger,
            grid148,
        )


def consume(
    path,
    folder,
    settings,
    once,
    reconcile,
    offline,
    pool,
    reserve=False,
    challenger=False,
    grid148=False,
):
    if grid148 and not reserve:
        raise ValueError("Grid comparison requires --reserve")
    if challenger and not reserve:
        raise ValueError("Challenger requires --reserve")
    c = config(settings)
    folder.mkdir(exist_ok=True, parents=True)
    (folder / "watchlist.txt").write_text(
        "\n".join(c["symbols"]) + "\n", encoding="ascii"
    )
    link = folder
    if reserve:
        folder = link / "reserve_v0136"
        folder.mkdir(exist_ok=True)
        c = reserve_config(c)
        print(
            "V0148 PAPER + ISS + FORWARD LAB | V0141 NET | V0147 QUIK | SEPARATE PAPER ACCOUNT | CORE39 + SBMM | Target <= 93%",
            flush=True,
        )
    account = Account(folder / "paper.sqlite", c)
    paid = account.audit(account.read())
    comparisons = (
        Comparisons(folder, c, challenger, paired=challenger, grid=grid148)
        if reserve
        else None
    )
    feed = folder / "news.json"
    previous = read_cache(feed)
    news = None
    stream = NewsStream(c)
    last_day = 0
    signals = None
    history_error = None
    current = None
    print("PROJECT ALPHA | VIRTUAL ACCOUNT ONLY | Ctrl+C stops the loop", flush=True)
    daily_task = news_task = None
    lab_task = lab_day = lab_status = None
    prior = None
    while True:
        now = int(time.time())
        today = datetime.fromtimestamp(now, MSK).date()
        if daily_task is None and (now >= last_day + 1800 or current != today):
            last_day = now
            current = today
            daily_task = pool.submit(daily_input, path, folder, c, today, offline)
        if lab_task is not None and lab_task.done():
            try:
                lab_status = lab_task.result()
            except Exception as exc:  # noqa: BLE001
                # A failed experiment cannot interrupt risk monitoring.
                lab_status = {"asof": lab_day, "error": type(exc).__name__}
                lab_day = None
            lab_task = None
        if daily_task is not None and (daily_task.done() or once or reconcile):
            signals, history_error = daily_task.result()
            daily_task = None
            if signals:
                inputs = signals.pop("_lab_input", None)
                if inputs is not None and grid148:
                    try:
                        signals["grid148"] = grid_shadow.monthly(inputs, c)
                    except (ValueError, IndexError, KeyError, ArithmeticError) as e:
                        print("GRID148 · нет сигнала для сравнения", str(e), flush=True)
                if (
                    reserve
                    and challenger
                    and not (offline or once or reconcile)
                    and inputs is not None
                    and lab_task is None
                    and lab_day != signals["asof"]
                ):
                    lab_day = signals["asof"]
                    lab_status = {"asof": lab_day, "running": True}
                    lab_task = pool.submit(refresh_lab, inputs, folder, c, today)
        if not offline and news_task is None:
            batch = stream.schedule(pool, time.time(), wait=once or reconcile)
            if batch:
                news_task = pool.submit(
                    stream.record, batch, news or previous, folder, c
                )
        if news_task is not None and not (once or reconcile):
            # These downloads have returned. Do not fill on the previous batch
            # while a possible halt is being classified or journalled.
            wait([news_task], timeout=0.25)
        if news_task is not None and (news_task.done() or once or reconcile):
            try:
                news = news_task.result()
                save(feed, news)
            except Exception as exc:  # noqa: BLE001
                # Isolate feed/parser failures. Preserve prior vetoes and disable fills.
                news = {
                    **(news or previous or {}),
                    "asof": now,
                    "errors": {"PIPELINE": str(exc) or type(exc).__name__},
                }
                news.setdefault("events", [])
                news.setdefault("counts", {})
                print("NEWS_UNAVAILABLE", news["errors"], flush=True)
            news_task = None
        if offline:
            news = None
        elif news_task is not None and news:
            news = {
                **news,
                "errors": {
                    **news["errors"],
                    "PROCESSING": "Проверка поступивших новостей",
                },
            }
        # Event timestamps have sub-second precision. A completed poll must
        # not appear to be from the future because the consumer rounded down.
        now = time.time()
        tick, problem = read_tick(link, now)
        if not reserve:
            tick.get("books", {}).pop(FUND, None)
        quik = describe(tick, now, c)
        s, fills = account.process(
            tick, None if offline else signals, news, now, reconcile
        )
        summary = {
            k: s[k]
            for k in (
                "mode",
                "reason",
                "cash",
                "equity",
                "positions",
                "net_realized",
                "halt",
                "loss_day",
                "drawdown_stop",
                "last",
            )
        }
        paid += sum(f["cost"] for f in fills)
        summary.update(
            account="PAPER",
            result=paper_result(s, tick, c, now, paid),
            comparison=comparisons.process(
                tick, None if offline else signals, news, now, reconcile
            )
            if comparisons
            else {},
            model="V0136_RESERVE" if reserve else "V0135_EQUITY",
            equity_defensive=signals.get("stock_defensive", signals["defensive"])
            if signals
            else None,
            quik=quik,
            broker_orders=0,
            clock=datetime.fromtimestamp(now, MSK).isoformat(timespec="seconds"),
            d1=signals["asof"] if signals else None,
            d1_refresh_error=history_error,
            feed_error=problem,
            updating_d1=daily_task is not None,
            updating_news=news_task is not None or bool(stream.jobs),
            news_errors=news["errors"]
            if news
            else ["OFFLINE" if offline else "WAITING"],
            strategy_lab=lab_status,
            paper_version=148,
            grid148=(signals or {}).get("grid148") if grid148 else None,
            execution_watch=comparisons.experiment if comparisons else None,
            iss_version=143,
            network_version=141,
            news_version=140,
            news_context_version=142,
            news_valid_until=(news or {}).get("valid_until"),
            news_warnings=(news or {}).get("warnings", {}),
            news_health=(news or {}).get("health", {}),
            news_limits=effects(news, now),
            news_review=[
                r
                for r in (news or {}).get("events", [])
                if (r["review"] or r["system"]) and r["expires"] > now
            ],
            news_entries=[
                r
                for r in (news or {}).get("events", [])
                if not (r["review"] or r["system"])
                and r.get("risk_symbols")
                and r["expires"] > now
            ],
            fresh_books=sum(
                valid_book(b, now, c) for b in tick.get("books", {}).values()
            ),
            index_move=quik["index_move"],
            news_counts=news["counts"] if news else {},
            vetoes=s.get("vetoes", {}),
            open_orders=[
                o
                for o in s["orders"].values()
                if o["status"] in ("PENDING", "PARTIAL", "UNKNOWN")
            ],
            review=account.review(),
        )
        log_observation(account.db, tick, summary, now, bool(fills), c)
        try:
            save(folder / "status.json", summary)
        except PermissionError as exc:
            # The committed ledger remains authoritative. Don't kill the quote loop.
            print(
                "STATUS_NOT_SAVED · Закройте файл status.json. Старый отчёт неактуален.",
                exc,
                flush=True,
            )
        if fills or once or reconcile or now % 30 < 2 or prior != s["reason"]:
            display(summary)
            prior = s["reason"]
        if once or reconcile:
            break
        time.sleep(2)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--input", dest="path", type=Path, default=SOURCE)
    p.add_argument("--settings", type=Path, default=SETTINGS)
    p.add_argument("--folder", type=Path, default=LAB)
    p.add_argument("--once", action="store_true")
    p.add_argument(
        "--reserve",
        action="store_true",
        help="Use isolated V0136 SBMM research account",
    )
    p.add_argument(
        "--challenger",
        action="store_true",
        help="Additional isolated V0137 research paper account",
    )
    p.add_argument(
        "--grid148", action="store_true", help="Isolated 1603 vs SBMM PAPER comparison"
    )
    p.add_argument("--reconcile", action="store_true")
    p.add_argument(
        "--offline", action="store_true", help="Disable network, block paper fills"
    )
    try:
        run(**vars(p.parse_args()))
    except KeyboardInterrupt:
        print("Paper engine stopped")
