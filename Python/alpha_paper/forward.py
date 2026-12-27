"""Prospective paper comparisons. Identical feed, separate immutable account identities."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime

from . import grid_shadow
from .clock import in_window, link_error
from .engine import Account, fill_rate, valid_book
from .news import MSK
from .reserve import FUND

SINGLE = "single_v144_passive"
PACED = "paced_v144_passive"


def benchmark(signals):
    if not signals:
        return None
    row = signals["rows"][FUND]
    return {
        "asof": signals["asof"],
        "defensive": False,
        "rows": {FUND: {**row, "weight": 0.93}},
    }


def ridge_shadow(signals):
    if not signals or not signals.get("challenger"):
        return None
    r = signals["challenger"]
    if (
        r["history_end"] != signals["asof"]
        or r["asof"] > signals["asof"]
        or r["deployment_allowed"] is not False
    ):
        return None
    w = r["research_weights"]
    if (
        FUND in w
        or not set(w).issubset(signals["rows"])
        or len(w) > 6
        or not all(0 <= v <= 0.1 for v in w.values())
        or sum(w.values()) > 0.600001
    ):
        return None
    goals = {**w, FUND: 0.93 - sum(w.values())}
    return {
        "asof": signals["asof"],
        "defensive": False,
        "rows": {
            s: {**row, "weight": goals.get(s, 0.0)}
            for s, row in signals["rows"].items()
        },
    }


class Comparisons:
    def __init__(self, folder, c, challenger=False, *, paired=False, grid=False):
        if not c.get("_reserve") or c["mode"] != "PAPER":
            raise ValueError("Isolated reserve accounts only")
        self.items = {}
        self.experiment = None
        self.next_sample = 0
        self.sample_history = []
        names = ["passive", "scaled_relative", "scaled_passive"]
        if challenger:
            names.append("scaled_ridge_v137")
        if paired:
            names.extend([SINGLE, PACED])
        if grid:
            names.extend([grid_shadow.TRIAL, grid_shadow.CONTROL])
        for name in names:
            rules = {**c, "_size_fund_only": name.startswith("scaled_")}
            if name == PACED:
                rules["_paced_v144"] = True
            account = Account(folder / f"{name}.sqlite", rules)
            account.audit(account.read())
            self.items[name] = account
        self.grid_matched = grid and grid_shadow.matched(self.items)
        if paired:
            # A missing half of an existing pair invalidates the comparison.
            for name in (SINGLE, PACED):
                db = self.items[name].db
                with db:
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS experiment(started REAL PRIMARY KEY)"
                    )
            starts = [
                self.items[n].db.execute("SELECT started FROM experiment").fetchone()
                for n in (SINGLE, PACED)
            ]
            if starts == [None, None] and all(
                not self.items[n].read()["last"] for n in (SINGLE, PACED)
            ):
                stamp = time.time()
                for n in (SINGLE, PACED):
                    db = self.items[n].db
                    with db:
                        db.execute("INSERT INTO experiment VALUES (?)", (stamp,))
                starts = [(stamp,)] * 2
            self.matched = starts[0] is not None and starts[0] == starts[1]
            db = self.items[PACED].db
            with db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS paired(day TEXT PRIMARY KEY, stamp REAL, delta REAL)"
                )
            self.sample_history = db.execute(
                "SELECT day,stamp,delta FROM paired ORDER BY day"
            ).fetchall()

    def observe_pair(self, rows, tick, now):
        # At most one mark per minute, with one latest mark per observed MSK day.
        report = {
            "deployment_allowed": False,
            "current": False,
            "state": "WAITING_FOR_QUOTE",
        }
        if not self.matched:
            return {**report, "state": "UNMATCHED_ACCOUNTS"}
        if any(
            rows[n]["after_exit"] is None or rows[n]["working"] or rows[n]["halt"]
            for n in (SINGLE, PACED)
        ):
            return report
        if (
            not any(rows[n]["positions"] for n in (SINGLE, PACED))
            and not self.sample_history
        ):
            return {**report, "state": "WAITING_FOR_POSITION"}
        delta = rows[PACED]["after_exit"] - rows[SINGLE]["after_exit"]
        stamp = tick["at"]
        day = datetime.fromtimestamp(stamp, MSK).date().isoformat()
        history = self.sample_history
        if history and stamp < history[-1][1]:
            return {**report, "state": "CLOCK_ROLLBACK"}
        if now >= self.next_sample:
            db = self.items[PACED].db
            point = (day, stamp, delta)
            with db:
                db.execute("INSERT OR REPLACE INTO paired VALUES(?,?,?)", point)
            if history and history[-1][0] == day:
                history.pop()
            history.append(point)
            self.next_sample = now + 60
        recent = delta - history[-22][2] if len(history) >= 22 else None
        state = "COLLECTING"
        if recent is not None:
            state = "REVIEW_DECLINE" if recent < 0 or delta <= 0 else "MONITOR"
        return {
            **report,
            "state": state,
            "current": True,
            "days": len(history),
            "delta_rub": delta,
            "change_21_rub": recent,
            "first": history[0][0],
        }

    def process(self, tick, signals, news, now, reconcile):
        passive = benchmark(signals)
        result = {}
        trial = (
            grid_shadow.view(signals, self.items[grid_shadow.TRIAL].c)
            if self.grid_matched
            else None
        )
        for name, a in self.items.items():
            view = passive if name.endswith("passive") else signals
            if name == "scaled_ridge_v137":
                view = ridge_shadow(signals)
            if name == grid_shadow.TRIAL:
                view = trial
            if name == grid_shadow.CONTROL and not trial:
                view = None
            s, _ = a.process(
                tick,
                view,
                news,
                now,
                reconcile,
            )
            result[name] = {
                key: s[key]
                for key in (
                    "mode",
                    "reason",
                    "cash",
                    "equity",
                    "net_realized",
                    "halt",
                    "positions",
                    "last",
                )
            }
            if name in (grid_shadow.TRIAL, grid_shadow.CONTROL):
                result[name]["liquidation"] = grid_shadow.mark(
                    s, tick, now, a.c, reconcile
                )
                result[name]["vetoes"] = s.get("vetoes", {})
                result[name]["matched"] = self.grid_matched
                result[name]["targets_available"] = bool(trial)
            if name in (SINGLE, PACED):
                # Value at bid less estimated exit costs, even while positions remain open.
                b = tick.get("books", {}).get(FUND)
                qty = s["positions"].get(FUND, 0)
                current = (
                    in_window(now)
                    and in_window(tick["at"])
                    and not link_error(tick, now, a.c)
                    and s["last"] == tick["at"]
                    and valid_book(b, now, a.c)
                    and qty % b["lot"] == 0
                    and not reconcile
                    and s["mode"] != "EMERGENCY"
                )
                result[name]["after_exit"] = (
                    s["cash"] + qty * b["bid"] * (1 - fill_rate(a.c, "sell"))
                    if current
                    else None
                )
                result[name]["buy_veto"] = s.get("vetoes", {}).get(FUND)
                result[name]["working"] = sum(
                    o["status"] in {"PENDING", "PARTIAL", "UNKNOWN"}
                    for o in s["orders"].values()
                )
        if trial and not reconcile:
            left, right = (
                result[name]["liquidation"]
                for name in (grid_shadow.TRIAL, grid_shadow.CONTROL)
            )
            if left is not None and right is not None:
                result[grid_shadow.TRIAL]["delta_rub"] = left - right
        if PACED in result:
            try:
                self.experiment = self.observe_pair(result, tick, now)
            except sqlite3.Error:
                self.experiment = {
                    "current": False,
                    "state": "OBSERVATION_ERROR",
                    "deployment_allowed": False,
                }
        return result


def log_observation(db, tick, status, now, changed, cfg):
    """One observation per minute plus fills. No credentials, broker data or headlines."""
    if (
        not tick.get("connected")
        or tick.get("clock_error")
        or status["reason"] == "OUTSIDE_MAIN_SESSION"
    ):
        return
    if (
        status["quik"]["age_seconds"] is None
        or status["quik"]["link_status"] != "FEED_OK"
    ):
        return
    stamp = tick["at"]
    if not changed:
        previous = db.execute("SELECT MAX(stamp) FROM observations").fetchone()[0]
        if previous is not None and stamp < previous + 60:
            return
    body = {
        k: status[k]
        for k in (
            "model",
            "mode",
            "reason",
            "cash",
            "equity",
            "positions",
            "comparison",
            "d1",
            "vetoes",
        )
    }
    body["observed"] = now
    body["index"] = tick["index"]
    # Store only validated, finite top levels with their source timestamps.
    body["books"] = {
        sym: b for sym, b in tick.get("books", {}).items() if valid_book(b, now, cfg)
    }
    with db:
        db.execute(
            "INSERT OR IGNORE INTO observations VALUES (?,?)",
            (stamp, json.dumps(body, allow_nan=False, separators=(",", ":"))),
        )
