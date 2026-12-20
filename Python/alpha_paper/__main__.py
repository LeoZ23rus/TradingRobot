"""Foreground virtual account. Does not send messages or orders to QUIK."""

from __future__ import annotations

import argparse
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.client import HTTPException
from pathlib import Path

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import sources

from .diagnose import describe, display, read_tick
from .engine import Account, valid_book
from .feeds import build_signals, update_d1
from .forward import Comparisons, log_observation
from .model import LAB, SETTINGS, SOURCE, config
from .news import MSK, refresh
from .reserve import FUND, ReserveSignals, live_inputs, reserve_config


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )
    tmp.replace(path)


def daily_input(path, folder, c, today, offline):
    """Load the latest complete history without holding up the quote consumer."""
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
        if c.get("_reserve"):
            data = live_inputs(bars, folder, today, offline)
            model = ReserveSignals(data, c)
            rank = model.ranking()
            rank.to_csv(folder / "ranking.csv")
            signals = {
                "asof": rank["asof"].iloc[0],
                "defensive": False,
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
):
    with ThreadPoolExecutor(2) as pool:
        return consume(path, folder, settings, once, reconcile, offline, pool, reserve)


def consume(path, folder, settings, once, reconcile, offline, pool, reserve=False):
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
            "V0136 | SEPARATE PAPER ACCOUNT | CORE39 + SBMM | Target <= 93%", flush=True
        )
    account = Account(folder / "paper.sqlite", c)
    account.audit(account.read())
    comparisons = Comparisons(folder, c) if reserve else None
    feed = folder / "news.json"
    previous = json.loads(feed.read_text(encoding="utf-8")) if feed.exists() else None
    news = None
    last_news = last_day = 0
    signals = None
    history_error = None
    current = None
    print("PROJECT ALPHA | VIRTUAL ACCOUNT ONLY | Ctrl+C stops the loop", flush=True)
    daily_task = news_task = None
    prior = None
    while True:
        now = int(time.time())
        today = datetime.fromtimestamp(now, MSK).date()
        if daily_task is None and (now >= last_day + 1800 or current != today):
            last_day = now
            current = today
            daily_task = pool.submit(daily_input, path, folder, c, today, offline)
        if daily_task is not None and (daily_task.done() or once or reconcile):
            signals, history_error = daily_task.result()
            daily_task = None
        if not offline and news_task is None and now >= last_news + 90:
            last_news = now
            news_task = pool.submit(refresh, c, news or previous)
        if news_task is not None and (news_task.done() or once or reconcile):
            news = news_task.result()
            news_task = None
            save(feed, news)
        if offline:
            news = None
        now = int(time.time())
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
        summary.update(
            account="PAPER",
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
            clock=datetime.fromtimestamp(now, MSK).isoformat(),
            d1=signals["asof"] if signals else None,
            d1_refresh_error=history_error,
            feed_error=problem,
            updating_d1=daily_task is not None,
            updating_news=news_task is not None,
            news_errors=news["errors"]
            if news
            else ["OFFLINE" if offline else "WAITING"],
            news_review=[
                r
                for r in (news or {}).get("events", [])
                if r["review"] and r["expires"] > now
            ],
            fresh_books=sum(
                valid_book(b, now, c) for b in tick.get("books", {}).values()
            ),
            index_move=tick.get("index")
            if math.isfinite(tick.get("index") or 0)
            else None,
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
        save(folder / "status.json", summary)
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
    p.add_argument("--reconcile", action="store_true")
    p.add_argument(
        "--offline", action="store_true", help="Disable network, block paper fills"
    )
    try:
        run(**vars(p.parse_args()))
    except KeyboardInterrupt:
        print("Paper engine stopped")
