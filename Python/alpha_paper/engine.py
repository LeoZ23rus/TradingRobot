"""An isolated virtual exchange. No path from here to broker orders."""

from __future__ import annotations

import json
import math
import sqlite3
import time
from datetime import datetime

from .clock import in_window, link_error
from .news import MSK, effects

ACTIVE = {"PENDING", "PARTIAL", "UNKNOWN"}


def initial(capital):
    return {
        "capital": capital,
        "cash": capital,
        "positions": {},
        "basis": {},
        "peak": capital,
        "session_start": capital,
        "equity": capital,
        "day": "",
        "last": 0,
        "good": 0,
        "mode": "UNKNOWN",
        "reason": "STARTUP",
        "orders": {},
        "halt": False,
        "drawdown_stop": False,
        "loss_day": None,
        "net_realized": 0.0,
    }


def valid_book(b, now, c):
    fields = ("bid", "ask", "bid_lots", "ask_lots", "lot", "at")
    if not b or not all(
        isinstance(b.get(k), (int, float)) and math.isfinite(b[k]) and b[k] > 0
        for k in fields
    ):
        return False
    return (
        b["ask"] >= b["bid"]
        and all(int(b[k]) == b[k] for k in ("lot", "bid_lots", "ask_lots"))
        and 0 <= now - b["at"] <= c["max_book_age_seconds"]
    )


def valid_index(tick, now, c):
    move = tick.get("index")
    if not isinstance(move, (float, int)) or not math.isfinite(move):
        return False
    if tick.get("bridge") not in ("ALPHA_V0139", "ALPHA_V0147"):
        return True
    stamp = tick.get("index_at")
    return (
        tick.get("index_status") == "OK"
        and isinstance(stamp, int)
        and 0 <= now - stamp <= min(15, c["max_book_age_seconds"])
    )


def risk(state, tick, signals, news, c, now):
    """Fail closed on bad state. News classification may veto, never authorize."""
    issue = link_error(tick, now, c)
    if issue:
        return "EMERGENCY", issue, set()
    if state["halt"] or any(o["status"] == "UNKNOWN" for o in state["orders"].values()):
        return "EMERGENCY", "RECONCILE_REQUIRED", set()
    dt = datetime.fromtimestamp(tick["at"], MSK)
    if not in_window(tick["at"]) or not in_window(now):
        return "UNKNOWN", "OUTSIDE_MAIN_SESSION", set()
    if not any(valid_book(b, now, c) for b in tick.get("books", {}).values()):
        return "EMERGENCY", "NO_FRESH_BOOKS", set()
    if c.get("_reserve") and not valid_book(tick.get("books", {}).get("SBMM"), now, c):
        return "UNKNOWN", "NO_SBMM_BOOK", set()
    if not signals:
        return "UNKNOWN", "NO_D1", set()
    asof = datetime.strptime(signals["asof"], "%Y-%m-%d").date()
    yesterday = dt.date().toordinal() - 1
    while datetime.fromordinal(yesterday).weekday() >= 5:
        yesterday -= 1
    if asof.toordinal() != yesterday:
        return "UNKNOWN", "STALE_OR_INCOMPLETE_D1", set()
    if not valid_index(tick, now, c):
        return "UNKNOWN", "NO_IMOEX", set()
    if abs(tick["index"]) >= 2 * c["max_index_move"]:
        return "EMERGENCY", "INDEX_CRASH", set()
    if state["equity"] <= state["peak"] * (1 - c["max_drawdown"]):
        state["drawdown_stop"] = True
    if state["equity"] <= state["session_start"] * (1 - c["daily_loss"]):
        state["loss_day"] = state["day"]
    if (
        not news
        or news.get("errors")
        or not all(
            news.get("counts", {}).get(k, 0) > 0 for k in ("ISS", "CBR", "CBR_PRESS")
        )
        or not 0 <= now - news["asof"] <= c["news_ttl_seconds"]
        or (news.get("version") == 140 and not now <= news.get("valid_until", 0))
    ):
        return "UNKNOWN", "NEWS_UNAVAILABLE", set()
    limits = effects(news, now)
    blocked = set(limits["blocked"])
    if limits["market_halt"]:
        return "UNKNOWN", "TRADING_HALT", blocked
    if state["drawdown_stop"] or state["loss_day"] == state["day"]:
        return "CAUTION", "REDUCE_ONLY", blocked
    if limits["market"]:
        return "CAUTION", "MARKET_NEWS_OR_REVIEW", blocked
    if abs(tick["index"]) >= c["max_index_move"]:
        return "CAUTION", "INDEX_MOVE", blocked
    if signals["defensive"]:
        return "CAUTION", "D1_DEFENSIVE", blocked
    return "NORMAL", "OK", blocked


def name_limit(c, symbol):
    return 0.95 if c.get("_reserve") and symbol == "SBMM" else c["max_name"]


def gross_limit(c):
    return 0.95 if c.get("_reserve") else c["max_exposure"]


def stock_room(c, symbol, s, books, exposure):
    if not c.get("_reserve") or symbol == "SBMM":
        return math.inf
    fund = s["positions"].get("SBMM", 0) * books.get("SBMM", {}).get("bid", 0)
    return c["max_exposure"] * s["equity"] - (exposure - fund)


def fill_rate(c, side):
    """Execution already crosses the book. Do not charge a second spread."""
    terms = c[side]
    return (
        terms["broker_bps"]
        + terms["exchange_bps"]
        + terms["other_bps"]
        + terms["slippage_bps"]
    ) / 1e4


def apply_fill(s, o, b, c, now, exposure, goal, room):
    symbol = o["symbol"]
    side = o["side"]
    direction = 1 if side == "buy" else -1
    price = b["ask"] if side == "buy" else b["bid"]
    lot = b["lot"]
    if direction * (price - o["limit"]) > 0 or lot != o["lot"]:
        return None
    charge = fill_rate(c, side)
    depth = b["ask_lots"] if side == "buy" else b["bid_lots"]
    qty = min(o["remaining"], int(depth * c["max_book_fraction"]) * lot)
    held = s["positions"].get(symbol, 0)
    if side == "buy":
        # Recheck limits on every partial fill. A different holding may have moved.
        free = min(
            s["cash"] / (1 + charge),
            o["budget"] - o["spent"] + 1e-7,
            name_limit(c, symbol) * s["equity"] - held * price,
            room,
            gross_limit(c) * s["equity"] - exposure,
        )
        qty = min(qty, goal - held, math.floor(free / (price * lot)) * lot)
    else:
        qty = min(qty, held - goal)
    if qty <= 0:
        return None
    value = price * qty
    fee = value * charge
    realized = 0.0
    if side == "buy":
        s["basis"][symbol] = s["basis"].get(symbol, 0) + value + fee
    else:
        release = s["basis"][symbol] * qty / held
        realized = value - fee - release
        s["basis"][symbol] -= release
        s["net_realized"] += realized
    s["cash"] -= direction * value + fee
    s["positions"][symbol] = held + direction * qty
    if s["positions"][symbol] == 0:
        del s["positions"][symbol], s["basis"][symbol]
    o["spent"] += value
    o["remaining"] -= qty
    o["status"] = "PARTIAL" if o["remaining"] else "FILLED"
    if s["cash"] < -1e-6:
        raise ArithmeticError("Negative cash")
    return {
        "id": o["id"],
        "time": now,
        "symbol": symbol,
        "side": side,
        "units": direction * qty,
        "price": price,
        "cost": fee,
        "spread_in_price": qty * (b["ask"] - b["bid"]) / 2,
        "net_realized": realized,
        "status": o["status"],
        "atr_fraction": o["atr_fraction"],
    }


def next_clip(orders, asof, now, capacity):
    """Only fully filled previous buys permit another clip on the same signal."""
    group = [o for o in orders.values() if o["symbol"] == "SBMM" and o["asof"] == asof]
    if len(group) >= 10 or any(
        o["side"] != "buy"
        or o["status"] != "FILLED"
        or now - o.get("filled_at", now) < 300
        for o in group
    ):
        return None, 0.0
    left = capacity - sum(o["spent"] for o in group)
    return f"{asof}|SBMM|PACE{len(group) + 1}", left


def advance(s, tick, signals, news, c, now):
    """Only a subsequent distinct snapshot can fill a virtual limit order."""
    if c["mode"] != "PAPER" or c["capital"] != s["capital"]:
        raise ValueError("Virtual account/config mismatch")
    paced = c.get("_paced_v144", False)
    if paced and (
        not c.get("_reserve")
        or c.get("_size_fund_only")
        or (signals and set(signals["rows"]) != {"SBMM"})
    ):
        raise ValueError("Pacing is restricted to the SBMM-only PAPER comparison")
    at = tick["at"]
    if (
        s["last"]
        and at - s["last"] > c["max_book_age_seconds"]
        and any(order["status"] in ACTIVE for order in s["orders"].values())
    ):
        s["halt"] = True
    healthy = not link_error(tick, now, c)
    if healthy and at <= s["last"] and in_window(now) == in_window(at):
        return []
    if healthy:
        s["last"] = max(at, s["last"])
    can_mark = healthy and in_window(now) and in_window(at)
    books = tick.get("books", {})
    day = datetime.fromtimestamp(now, MSK).date().isoformat()
    if s["day"] != day:
        s.update(day=day, session_start=s["equity"], good=0)
    exposure = 0.0
    bad_mark = False
    for symbol, qty in s["positions"].items():
        b = books.get(symbol)
        if not valid_book(b, now, c) or qty % b["lot"] != 0:
            bad_mark = True
            break
        exposure += qty * b["bid"]
    if not bad_mark and can_mark:
        s["equity"] = s["cash"] + exposure
        s["peak"] = max(s["peak"], s["equity"])
    mode, reason, blocked = risk(s, tick, signals, news, c, now)
    if bad_mark and can_mark and mode != "EMERGENCY":
        mode, reason = "EMERGENCY", "UNPRICED_POSITION"
    if mode == "EMERGENCY":
        for o in s["orders"].values():
            if o["status"] in ACTIVE:
                o["status"] = "UNKNOWN"
                s["halt"] = True

    if mode == "NORMAL":
        s["good"] += 1
        if s["good"] < c["recovery_ticks"]:
            mode, reason = "CAUTION", "RECOVERY"
    else:
        s["good"] = 0
    s.update(mode=mode, reason=reason)
    s["vetoes"] = {}
    if mode == "EMERGENCY":
        return []
    if mode == "UNKNOWN":
        for o in s["orders"].values():
            if o["status"] in ("PENDING", "PARTIAL"):
                o["status"] = "CANCELLED"
        return []
    fills = []
    halted = set(effects(news, now)["halted"])
    targets = signals["rows"]
    active = {o["symbol"]: o for o in s["orders"].values() if o["status"] in ACTIVE}
    symbols = (
        set(s["positions"])
        | set(active)
        | {sym for sym, row in targets.items() if row["weight"] > 0}
    )
    reserved = sum(
        o["budget"] - o["spent"] for o in active.values() if o["side"] == "buy"
    )
    vetoes = {}
    for sym in sorted(symbols, key=lambda sym: (sym not in s["positions"], sym)):
        b = books.get(sym)
        target = targets.get(sym)
        held = s["positions"].get(sym, 0)
        o = active.get(sym)
        valid = valid_book(b, now, c)
        veto = None
        if not target or sym not in c["symbols"]:
            veto = "NOT_IN_UNIVERSE"
        elif not valid:
            veto = "NO_VALID_BOOK"
        elif (b["ask"] - b["bid"]) / ((b["ask"] + b["bid"]) / 2) * 1e4 > c[
            "max_spread_bps"
        ]:
            veto = "SPREAD"
        elif not all(
            math.isfinite(target[k]) and target[k] > 0
            for k in ("close", "median_turnover", "atr14")
        ):
            veto = "INVALID_SIGNAL"
        if veto:
            vetoes[sym] = veto
            if o:
                o["status"] = "CANCELLED"
            continue
        mid = (b["ask"] + b["bid"]) / 2
        lot = b["lot"]
        weight = (
            0.0
            if reason == "REDUCE_ONLY"
            else min(name_limit(c, sym), target["weight"])
        )
        if not math.isfinite(target["weight"]) or weight < 0:
            raise ValueError("Invalid weight")
        goal = math.floor(s["equity"] * weight / (mid * lot)) * lot
        side = "buy" if goal > held else "sell"
        if sym in halted:
            veto = "TRADING_HALT"
        elif sym in blocked and side == "buy":
            veto = "ISSUER_EVENT"
        elif abs(mid / target["close"] - 1) >= c["max_gap"]:
            veto = "GAP"
        elif target["median_turnover"] < c["min_adv"] and not (
            sym == "SBMM" and c.get("_reserve") and c.get("_size_fund_only")
        ):
            veto = "LOW_TURNOVER"
        elif side == "buy" and (
            mode != "NORMAL" or target["atr14"] / target["close"] > 0.06
        ):
            veto = "RISK"
        if veto:
            vetoes[sym] = veto
        if o:
            if now >= o["expires"]:
                o["status"] = "EXPIRED"
            elif (
                veto
                or side != o["side"]
                or goal == held
                or o["lot"] != lot
                or o["asof"] != signals["asof"]
            ):
                o["status"] = "CANCELLED"
            elif b["at"] > o["last_book"]:
                o["last_book"] = b["at"]
                fill = apply_fill(
                    s,
                    o,
                    b,
                    c,
                    now,
                    exposure,
                    goal,
                    stock_room(c, sym, s, books, exposure),
                )
                if fill:
                    if paced and o["status"] == "FILLED":
                        o["filled_at"] = now
                    fills.append(fill)
                    exposure += fill["units"] * b["bid"]
                    s["equity"] = s["cash"] + exposure
                    if o["side"] == "buy":
                        reserved -= fill["units"] * fill["price"]
            continue
        oid = f"{signals['asof']}|{sym}"
        capacity = target["median_turnover"] * c["max_adv_fraction"]
        if reason == "REDUCE_ONLY":
            oid += "|REDUCE"
        elif paced and side == "buy" and sym == "SBMM":
            oid, capacity = next_clip(s["orders"], signals["asof"], now, capacity)
            if oid is None or capacity <= 0:
                continue
        if oid in s["orders"] or goal == held or veto:
            continue
        # Skip small drift on existing holdings. Exits and hard limits take priority.
        if (
            held
            and goal
            and abs(goal - held) * mid
            < (0.02 if c.get("_reserve") else c["rebalance_band"]) * s["equity"]
            and held * mid <= name_limit(c, sym) * s["equity"]
            and exposure <= gross_limit(c) * s["equity"]
            and stock_room(c, sym, s, books, exposure) >= 0
        ):
            continue
        limit = b["ask"] if side == "buy" else b["bid"]
        budget = min(c["max_order_rub"], capacity)
        if side == "buy":
            budget = min(
                budget,
                gross_limit(c) * s["equity"] - exposure - reserved,
                stock_room(c, sym, s, books, exposure),
                name_limit(c, sym) * s["equity"] - held * limit,
                s["cash"] - reserved,
            )
        units = min(abs(goal - held), math.floor(budget / (limit * lot)) * lot)
        if units <= 0:
            continue
        budget = units * limit
        if side == "buy":
            reserved += budget
        s["orders"][oid] = {
            "id": oid,
            "symbol": sym,
            "asof": signals["asof"],
            "status": "PENDING",
            "side": side,
            "remaining": units,
            "units": units,
            "lot": lot,
            "limit": limit,
            "spent": 0.0,
            "budget": budget,
            "last_book": b["at"],
            "expires": now + c["order_ttl_seconds"],
            "atr_fraction": target["atr14"] / target["close"],
        }
    s["vetoes"] = vetoes
    s["equity"] = s["cash"] + sum(
        q * books[sym]["bid"] for sym, q in s["positions"].items()
    )
    return fills


class Account:
    """Commit fill receipts, order changes and balance in one SQLite transaction."""

    def __init__(self, path, c):
        self.c = c
        self.db = sqlite3.connect(path, timeout=5)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS observations(stamp INTEGER PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS fills(oid TEXT, stamp INTEGER, body TEXT, PRIMARY KEY(oid,stamp));
            CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, stamp INTEGER, event TEXT, body TEXT);
        """)
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO state VALUES(1,?)",
                (json.dumps(initial(c["capital"])),),
            )

            last = self.db.execute(
                "SELECT body FROM history WHERE event='CONFIG' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            settings = json.dumps(c, allow_nan=False, sort_keys=True)
            if not last or last[0] != settings:
                self.db.execute(
                    "INSERT INTO history(stamp,event,body) VALUES(?,?,?)",
                    (int(time.time()), "CONFIG", settings),
                )

    def read(self):
        return json.loads(
            self.db.execute("SELECT body FROM state WHERE id=1").fetchone()[0]
        )

    def audit(self, s):
        positions = {}
        filled = {}
        cash = s["capital"]
        paid = 0.0
        for (row,) in self.db.execute("SELECT body FROM fills ORDER BY rowid"):
            f = json.loads(row)
            sym = f["symbol"]
            positions[sym] = positions.get(sym, 0) + f["units"]
            cash -= f["units"] * f["price"] + f["cost"]
            paid += f["cost"]
            filled[f["id"]] = filled.get(f["id"], 0) + abs(f["units"])
            if f["id"] not in s["orders"] or positions[sym] < 0:
                raise ValueError("Unmatched virtual receipt")
        if (
            {k: v for k, v in positions.items() if v} != s["positions"]
            or abs(cash - s["cash"]) > 0.005
            or any(
                o["units"] - o["remaining"] != filled.get(key, 0)
                for key, o in s["orders"].items()
            )
        ):
            raise ValueError("Virtual reconciliation mismatch")
        return paid

    def process(self, tick, signals, news, now, reconcile=False):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            s = self.read()
            before = {key: o["status"] for key, o in s["orders"].items()}
            prior = (s["mode"], s["reason"])
            if reconcile:
                if (
                    link_error(tick, now, self.c)
                    or tick.get("clock_error")
                    or tick["at"] < s["last"]
                ):
                    raise ValueError("A fresh connected snapshot is required")
                self.audit(s)
                # The transactional local ledger is the only source of virtual fills.
                # Explicitly cancel residual quantities after passing the audit.
                for o in s["orders"].values():
                    if o["status"] == "UNKNOWN":
                        o["status"] = "CANCELLED_AFTER_AUDIT"
                s.update(
                    halt=False, good=0, mode="UNKNOWN", reason="AUDITED_WAIT_NEXT_TICK"
                )
                s["last"] = max(s["last"], tick["at"])
                fills = []
            else:
                fills = advance(s, tick, signals, news, self.c, now)
            for f in fills:
                self.db.execute(
                    "INSERT INTO fills VALUES(?,?,?)",
                    (f["id"], tick["at"], json.dumps(f, allow_nan=False)),
                )
            if prior != (s["mode"], s["reason"]) or reconcile:
                self.db.execute(
                    "INSERT INTO history(stamp,event,body) VALUES(?,?,?)",
                    (now, s["mode"], s["reason"]),
                )
            for key, o in s["orders"].items():
                if before.get(key) != o["status"]:
                    self.db.execute(
                        "INSERT INTO history(stamp,event,body) VALUES(?,?,?)",
                        (now, o["status"], json.dumps(o, allow_nan=False)),
                    )
            self.db.execute(
                "UPDATE state SET body=? WHERE id=1", (json.dumps(s, allow_nan=False),)
            )
        return s, fills

    def review(self):
        """Diagnostics of realized exits. Never write parameters or authorize trading."""
        groups = {}
        for (row,) in self.db.execute("SELECT body FROM fills ORDER BY rowid"):
            f = json.loads(row)
            if f["side"] == "sell":
                key = "high_atr" if f["atr_fraction"] > 0.03 else "low_atr"
                totals = groups.setdefault(key, {})
                totals[f["id"]] = totals.get(f["id"], 0) + f["net_realized"]
        result = {}
        for key, totals in groups.items():
            x = list(totals.values())
            recent = sum(x[-10:])
            previous = sum(x[-20:-10])
            result[key] = {
                "sell_orders": len(x),
                "net_realized": sum(x),
                "last_10": recent,
                "prior_10": previous,
                "flag": "NEED_MORE_DATA"
                if len(x) < 20
                else "REVIEW_RISK"
                if recent < 0 or recent < previous
                else "MONITOR",
            }
        return result
