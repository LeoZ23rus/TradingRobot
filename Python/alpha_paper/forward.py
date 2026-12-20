"""Prospective paper comparisons. Identical feed, separate immutable account identities."""

from __future__ import annotations

import json

from .engine import Account, valid_book
from .reserve import FUND


def benchmark(signals):
    if not signals:
        return None
    row = signals["rows"][FUND]
    return {
        "asof": signals["asof"],
        "defensive": False,
        "rows": {FUND: {**row, "weight": 0.93}},
    }


class Comparisons:
    def __init__(self, folder, c):
        if not c.get("_reserve") or c["mode"] != "PAPER":
            raise ValueError("Isolated reserve accounts only")
        self.items = {}
        for name in ("passive", "scaled_relative", "scaled_passive"):
            rules = {**c, "_size_fund_only": name.startswith("scaled_")}
            account = Account(folder / f"{name}.sqlite", rules)
            account.audit(account.read())
            self.items[name] = account

    def process(self, tick, signals, news, now, reconcile):
        passive = benchmark(signals)
        result = {}
        for name, a in self.items.items():
            s, _ = a.process(
                tick,
                passive if name.endswith("passive") else signals,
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
