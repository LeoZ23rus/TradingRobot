"""Forward event study on completed bars. No strategy settings are writable here."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime

import numpy as np
import pandas as pd

from .event_features import encode
from .model import costs
from .news import MSK


def connect(folder):
    db = sqlite3.connect(folder / "news_study.sqlite", timeout=3)
    db.execute("""CREATE TABLE IF NOT EXISTS observations(
        story TEXT, symbol TEXT, observed REAL, published REAL, source TEXT,
        tone TEXT, category TEXT, action TEXT, buy REAL, sell REAL,
        PRIMARY KEY(story,symbol))""")
    db.execute("""CREATE TABLE IF NOT EXISTS halts(
        uid TEXT PRIMARY KEY, payload TEXT NOT NULL, verified TEXT, evidence TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS pending_iss(
        uid TEXT PRIMARY KEY, payload TEXT NOT NULL, resolved_by TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS features_v145(
        story TEXT PRIMARY KEY, symbol TEXT NOT NULL, observed REAL NOT NULL, bits INTEGER NOT NULL)""")
    return db


def observe(folder, feed, c):
    buy, sell = costs(c)
    with closing(connect(folder)) as db, db:
        for record in sorted(feed["events"], key=lambda r: r["received"]):
            if (
                "story" not in record
                or record["received"] > feed["asof"]
                or record["published"] > record["received"]
            ):
                continue
            # One headline orientation per story, receipt time, and no stored article text.
            # No label fitted on future price data enters these indicators.
            item = (
                encode(record["title"], record["source"])
                if record.get("title")
                else None
            )
            if item is not None:
                symbol, bits = item
                db.execute(
                    "INSERT OR IGNORE INTO features_v145 VALUES(?,?,?,?)",
                    (record["story"], symbol, record["received"], bits),
                )
            for symbol in record["symbols"]:
                db.execute(
                    "INSERT OR IGNORE INTO observations VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (
                        record["story"],
                        symbol,
                        record["received"],
                        record["published"],
                        record["source"],
                        record["tone"],
                        " ".join(record["flags"]) or "OTHER",
                        record["action"],
                        buy,
                        sell,
                    ),
                )


def evaluate(folder, bars, today):
    """Observe after first receipt. Wait a session, then measure five complete sessions."""
    with closing(connect(folder)) as db:
        records = db.execute(
            "SELECT symbol,observed,tone,category,action,buy,sell FROM observations ORDER BY observed,story,symbol"
        ).fetchall()
    bars = bars[bars.market_date < pd.Timestamp(today)]
    op = bars.pivot(index="market_date", columns="symbol", values="open")
    cl = bars.pivot(index="market_date", columns="symbol", values="close")
    samples = []
    pending = invalid = 0
    for symbol, received, tone, category, action, buy, sell in records:
        day = datetime.fromtimestamp(received, MSK).date()
        start = op.index.searchsorted(pd.Timestamp(day), side="right") + 1
        end = start + 4
        if end >= len(op):
            pending += 1
            continue
        if symbol not in op or cl[symbol].iloc[start : end + 1].isna().any():
            invalid += 1
            continue
        ratio = cl[symbol].iloc[end] / op[symbol].iloc[start]
        path = cl[symbol].iloc[start : end + 1].pct_change(fill_method=None)
        if not np.isfinite(ratio) or not 0.5 < ratio < 1.5 or path.abs().max() >= 0.5:
            invalid += 1
            continue
        net = 100 * (ratio * (1 - sell / 10000) / (1 + buy / 10000) - 1)
        samples.append(
            (symbol, str(op.index[start].date()), tone, category, action, net)
        )
    data = pd.DataFrame(
        samples, columns=["symbol", "start", "tone", "category", "action", "net_pct"]
    )
    result = {
        "mode": "RESEARCH_ONLY",
        "asof": str(today),
        "observations": len(records),
        "pending": pending,
        "invalid": invalid,
        "matured": len(data),
    }
    for field in ("tone", "category", "action"):
        buckets = {}
        for name, group in data.groupby(field):
            # One instrument/start per bucket so syndication cannot inflate the sample.
            x = group.drop_duplicates(["symbol", "start"]).net_pct
            recent = x.tail(30)
            old = x.iloc[:-30]
            warning = bool(
                len(old) >= 30 and recent.mean() < 0 and recent.mean() < old.mean()
            )
            buckets[name] = {
                "n": len(x),
                "average_net_pct": round(float(x.mean()), 4),
                "last30_net_pct": round(float(recent.mean()), 4),
                "review_decline": warning,
            }
        result[field] = buckets
    tmp = folder / "news_learning.tmp"
    tmp.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(folder / "news_learning.json")
    return result


def reconcile_halts(folder, feed):
    """Retain unresolved suspensions separately from the transient feed cache."""
    with closing(connect(folder)) as db, db:
        regular = []
        index = {item["uid"]: item for item in feed["events"]}
        for item in feed["events"]:
            if item.get("pending_detail"):
                # Prior V0142 rows stay in their original review workflow.
                if db.execute(
                    "SELECT 1 FROM halts WHERE uid=?", (item["uid"],)
                ).fetchone():
                    continue
                db.execute(
                    "INSERT OR IGNORE INTO pending_iss(uid,payload) VALUES(?,?)",
                    (
                        item["uid"],
                        json.dumps(item, ensure_ascii=False, allow_nan=False),
                    ),
                )
            elif (
                item.get("market_halt")
                or item.get("halt_symbols")
                or item.get("action") == "BLOCK_INSTRUMENT"
            ):
                db.execute(
                    "INSERT OR IGNORE INTO halts(uid,payload) VALUES(?,?)",
                    (
                        item["uid"],
                        json.dumps(item, ensure_ascii=False, allow_nan=False),
                    ),
                )
            else:
                regular.append(item)
        active = [
            json.loads(r[0])
            for r in db.execute(
                "SELECT payload FROM halts WHERE verified IS NULL ORDER BY uid"
            )
        ]
        # A missing body is a data incident, not a confirmed exchange halt.
        # Never alter the verified flags of halts, including V0142 entries.
        completed = feed.pop("completed_details", {})
        pending = db.execute(
            "SELECT uid,payload FROM pending_iss WHERE resolved_by IS NULL"
        ).fetchall()
        for uid, payload in pending:
            old = json.loads(payload)
            full = index.get(completed.get(uid))
            if (
                full
                and full.get("source") == "ISS"
                and full.get("has_body")
                and full.get("iss_id") == old.get("iss_id")
                and full["published"] == old["published"]
                and full["title"] == old["title"]
                and (
                    full.get("instrument") == "DEBT"
                    or full.get("halt_symbols")
                    or full.get("market_halt")
                )
            ):
                db.execute(
                    "UPDATE pending_iss SET resolved_by=? WHERE uid=?",
                    (full["uid"], uid),
                )
            else:
                active.append(old)
    feed["events"] = regular + active
    return feed


def poll(folder, c, previous):
    from .news import refresh

    feed = refresh(c, previous)
    reconcile_halts(folder, feed)
    observe(folder, feed, c)
    return feed


def review(folder, uid=None, evidence=None):
    """An explicit local review resolves exactly one previously observed event."""
    if not (folder / "news_study.sqlite").is_file():
        raise ValueError("No paper news journal")
    with closing(connect(folder)) as db, db:
        if uid is not None:
            if not evidence or len(evidence.strip()) < 10:
                raise ValueError("Record the source and date of the resumption check")
            row = db.execute(
                "UPDATE halts SET verified=?,evidence=? WHERE uid=? AND verified IS NULL",
                (datetime.now(MSK).isoformat(), evidence.strip(), uid),
            )
            if not row.rowcount:
                row = db.execute(
                    "UPDATE pending_iss SET resolved_by=? WHERE uid=? AND resolved_by IS NULL",
                    (
                        "operator "
                        + datetime.now(MSK).isoformat()
                        + " "
                        + evidence.strip(),
                        uid,
                    ),
                )
            if row.rowcount != 1:
                raise ValueError("No matching unresolved halt")
        return [
            json.loads(r[0])
            for r in db.execute(
                "SELECT payload FROM halts WHERE verified IS NULL "
                "UNION ALL SELECT payload FROM pending_iss WHERE resolved_by IS NULL"
            )
        ]


if __name__ == "__main__":
    import argparse

    from .model import LAB

    parser = argparse.ArgumentParser()
    parser.add_argument("--reserve", action="store_true")
    parser.add_argument("--verified-uid")
    parser.add_argument("--evidence")
    args = parser.parse_args()
    path = LAB / "reserve_v0136" if args.reserve else LAB
    if not (path / "news_study.sqlite").is_file():
        parser.exit(
            1, "Журнал новостей PAPER ещё не создан. Проверьте рабочую папку.\n"
        )
    items = review(path, args.verified_uid, args.evidence)
    print("Нерешённых событий", len(items))
    for event in items:
        label = (
            "Ожидание карточки"
            if event.get("pending_detail")
            else "Нужна ручная сверка"
        )
        print(
            label,
            datetime.fromtimestamp(event["published"], MSK).isoformat(),
            event["source"],
            event.get("iss_id", ""),
        )
        print(
            event["title"],
            "· текст получен" if event.get("has_body") else "· только заголовок",
        )
        print("UID", event["uid"])
