"""Prospective headline forecasts and market-recovery decisions, outside all accounts."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime

import numpy as np
import pandas as pd

from . import event_lab, recovery_lab
from .model import costs
from .news import MSK
from .strategy_lab import save_report

METHODS = (*event_lab.RULES, event_lab.SELECT, event_lab.ZERO)


def latest(m, events):
    """Freeze only new five-session grid decisions. Never fill in missed calls."""
    end = m.dates[-1]
    cutoff = events.attrs.get("archive_end")
    if not cutoff or end <= pd.Timestamp(cutoff) or len(m.dates) < event_lab.STEP + 2:
        return None
    anchor = int(m.dates.searchsorted(event_lab.FIRST)) - 1
    if (len(m.dates) - 1 - anchor) % event_lab.STEP:
        return None
    if m.dates[-event_lab.STEP - 1] <= pd.Timestamp(cutoff):
        return None
    log, _ = event_lab.walk(m, events)
    d = log[len(m.dates) - 1]
    if d["pred"] is None:
        return None
    return {
        "symbols": m.symbols[d["ids"]].tolist(),
        "choice": d["choice"],
        "trained_through": d["trained_through"],
        "pred": {k: d["pred"][k].tolist() for k in METHODS},
    }


def score(m, record, today):
    """First stock open strictly after the recorded MSK day. Gross score, no trades."""
    first = m.dates.searchsorted(record["recorded"][:10], side="right")
    last = first + event_lab.STEP
    if last >= len(m.dates) or m.dates[last].date() >= today:
        return None
    ids = m.symbols.get_indexer(record["symbols"])
    if not len(ids) or (ids < 0).any():
        raise ValueError("Changed equity universe")
    y = event_lab.outcome(m, first - 1, ids, len(m.dates) - 1)
    return {
        "decision": record["asof"],
        "entry": str(m.dates[first].date()),
        "outcome": str(m.dates[last].date()),
        "selected": record["choice"],
        "n": len(ids),
        "actual": y.tolist(),
        **{k: float(np.mean((y - record["pred"][k]) ** 2)) for k in METHODS},
    }


def encode(v):
    return json.dumps(v, sort_keys=True, allow_nan=False, ensure_ascii=False)


def store(folder, m, now, signal, forecast):
    if now.tzinfo is None:
        raise ValueError("Require timezone")
    now = now.astimezone(MSK)
    end = m.dates[-1].date()
    if (
        end >= now.date()
        or str(end) != signal["asof"]
        or signal["deployment_allowed"] is not False
    ):
        raise ValueError("Unfinished or mismatched study")
    stamp = now.isoformat(timespec="seconds")
    with closing(sqlite3.connect(folder / "forward_v0146.sqlite", timeout=3)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS log(day TEXT PRIMARY KEY, recorded TEXT NOT NULL, reading TEXT NOT NULL, forecast TEXT)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS scores(day TEXT PRIMARY KEY, recorded TEXT NOT NULL, result TEXT NOT NULL)"
        )
        if db.execute(
            "SELECT 1 FROM log WHERE day>? OR recorded>? UNION ALL SELECT 1 FROM scores WHERE recorded>? LIMIT 1",
            (str(end), stamp, stamp),
        ).fetchone():
            raise ValueError("Clock or history rollback")
        fresh = (now.date() - end).days <= 5
        if fresh:
            item = (
                encode({**forecast, "asof": str(end), "recorded": stamp})
                if forecast
                else None
            )
            db.execute(
                "INSERT OR IGNORE INTO log VALUES(?,?,?,?)",
                (str(end), stamp, encode(signal), item),
            )
        for day, text in db.execute(
            "SELECT day,forecast FROM log WHERE forecast IS NOT NULL AND day NOT IN (SELECT day FROM scores)"
        ).fetchall():
            result = score(m, json.loads(text), now.date())
            if result:
                db.execute(
                    "INSERT INTO scores VALUES(?,?,?)", (day, stamp, encode(result))
                )
        readings, predictions = db.execute(
            "SELECT COUNT(*),COUNT(forecast) FROM log"
        ).fetchone()
        results = [
            json.loads(row[0])
            for row in db.execute("SELECT result FROM scores ORDER BY day")
        ]
        row = db.execute(
            "SELECT day,recorded,reading FROM log ORDER BY day DESC LIMIT 1"
        ).fetchone()
    latest_signal = json.loads(row[2]) if row else None
    report = {
        "mode": "RESEARCH_ONLY",
        "deployment_allowed": False,
        "checked": stamp,
        "status": "STALE" if not fresh else "RECORDED",
        "days": readings,
        "prediction_blocks": predictions,
        "pending_blocks": predictions - len(results),
        "predictions": event_lab.prediction_summary(results),
        "last_recovery": latest_signal,
        "last_recorded": row[1] if row else None,
        "recent": results[-26:],
    }
    save_report(folder / "forward_v0146.json", report)
    return {
        "days": readings,
        "pending": report["pending_blocks"],
        "verified": report["predictions"]["observations"],
        "state": report["predictions"]["state"] if fresh else "STALE",
        "recovery": latest_signal["choice"] if fresh and latest_signal else "WAIT",
        "deployment_allowed": False,
    }


def refresh(bars, folder, c, today):
    m, fund = recovery_lab.prepare(bars, c)
    if set(m.symbols) != set(c["symbols"]) - {recovery_lab.FUND}:
        raise ValueError("Changed equity universe")
    log = recovery_lab.decisions(m, fund.to_numpy(), costs(c))
    signal = recovery_lab.current(m, log, c)
    events, _ = event_lab.read_features(event_lab.ARCHIVE, folder)
    forecast = latest(m, events)
    now = datetime.now(MSK)
    if now.date() != today:
        raise ValueError("MSK day changed during calculation")
    return store(folder, m, now, signal, forecast)
