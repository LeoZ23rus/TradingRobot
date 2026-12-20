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
    def __init__(self, folder, c, challenger=False):
        if not c.get("_reserve") or c["mode"] != "PAPER":
            raise ValueError("Isolated reserve accounts only")
        self.items = {}
        names = ["passive", "scaled_relative", "scaled_passive"]
        if challenger:
            names.append("scaled_ridge_v137")
        for name in names:
            rules = {**c, "_size_fund_only": name.startswith("scaled_")}
            account = Account(folder / f"{name}.sqlite", rules)
            account.audit(account.read())
            self.items[name] = account

    def process(self, tick, signals, news, now, reconcile):
        passive = benchmark(signals)
        result = {}
        for name, a in self.items.items():
            view = passive if name.endswith("passive") else signals
            if name == "scaled_ridge_v137":
                view = ridge_shadow(signals)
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
