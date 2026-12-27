"""Read only completed MOEX days and the QLua public-book heartbeat."""

from __future__ import annotations

import json
import math
import re
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode

import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import sources

from .clock import check_clock
from .model import Signals
from .news import MSK, download

ONLINE = {"NUMBER_1", "TRUE", "STRING_1"}
OFFLINE = {"NUMBER_0", "FALSE", "STRING_0", "TRANSITION", "ERROR", "UNKNOWN"}
BOOK_STATES = {"OK", "STALE", "WAIT_QUOTE", "NO_DEPTH", "NO_LOT", "NO_SUB", "OFF"}


def _index_report(tick, details, change):
    fund, idx, funds, indices, pair, current, close, state, stamp = details
    classes = {
        "SBMM": funds.split(",") if funds else [],
        "IMOEX": indices.split(",") if indices else [],
    }
    if fund not in {"TQTF", "TQIF", "TQBR"} or not ("IND" in idx or "NDX" in idx):
        raise ValueError("Unexpected market class")
    for name in (idx, *classes["SBMM"], *classes["IMOEX"]):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", name):
            raise ValueError("Invalid instrument class")
    if not tick["connected"]:
        if state != "OFF" or any((pair, current, close, stamp, change)):
            raise ValueError("Offline index data")
    else:
        if pair not in {"CURRENTVALUE/LASTVALUE", "LAST/PREVPRICE"}:
            raise ValueError("Unexpected IMOEX parameter pair")
        for v in (current, close):
            if v and not 0 < float(v) < math.inf:
                raise ValueError("Invalid IMOEX level")
        if not current or not close:
            expected = "NO_CLOSE" if current else "NO_CURRENT" if close else "NO_VALUES"
        elif not stamp:
            expected = "WAIT_PARAM"
        elif not 0 <= tick["at"] - int(stamp) <= 15:
            expected = "STALE"
        else:
            expected = "OK"
        if state != expected or bool(change) != (state == "OK"):
            raise ValueError("Inconsistent IMOEX status")
        if change:
            move = float(current) / float(close) - 1
            if not math.isfinite(move) or not math.isclose(
                float(change), move, abs_tol=1e-11
            ):
                raise ValueError("Inconsistent IMOEX change")
    tick.update(
        fund_class=fund,
        index_class=idx,
        matched_classes=classes,
        index_pair=pair or None,
        index_current=float(current) if current else None,
        index_close=float(close) if close else None,
        index_at=int(stamp) if stamp else None,
        index_status=state,
    )


SLOTS = ("snapshot.1.txt", "snapshot.2.txt", "snapshot.3.txt")


def _publication(path):
    """Order committed slots by the producer clock. Never reuse an older
    connected book when the newest record is offline or fails validation.
    """
    slots = {}
    if path.name == "snapshot.txt":
        for name in SLOTS:
            candidate = path.with_name(name)
            try:
                raw = candidate.read_bytes()
            except FileNotFoundError:
                continue
            header = raw.partition(b"\n")[0].split(b";", 2)
            if (
                len(header) != 3
                or header[0] != b"ALPHA_V0147"
                or not header[1].isdigit()
            ):
                raise ValueError("Invalid snapshot header in " + name)
            slots[name] = (int(header[1]), raw)
    if not slots:
        return path.name, path.read_text(encoding="ascii")
    newest = max(stamp for stamp, _ in slots.values())
    names = [name for name, (stamp, _) in slots.items() if stamp == newest]
    if len(names) != 1:
        raise ValueError("Conflicting QUIK snapshots. Run one Lua script only.")
    name = names[0]
    return name, slots[name][1].decode("ascii")


def snapshot(path, now):
    # Retry short Windows sharing violations and the legacy replace gap.
    for attempt in range(3):
        try:
            filename, raw = _publication(path)
            lines = raw.splitlines()
            break
        except (FileNotFoundError, PermissionError):
            if attempt == 2:
                return {"connected": False, "at": now, "error": "NO_SNAPSHOT"}
            time.sleep(0.025)
    if len(lines) < 2 or lines[-1] != "END":
        raise ValueError("Incomplete QLua snapshot")
    version, stamp, online, day, clock, change, *details = lines[0].split(";")
    if online not in ("0", "1") or version not in (
        "ALPHA_V0135",
        "ALPHA_V0138",
        "ALPHA_V0139",
        "ALPHA_V0147",
    ):
        raise ValueError("Unexpected format")
    tick = {
        "at": int(stamp),
        "connected": online == "1",
        "books": {},
        "index": None,
        "bridge": version,
        "snapshot_file": filename,
    }
    if version in ("ALPHA_V0138", "ALPHA_V0139", "ALPHA_V0147"):
        raw, sber, sbmm, subscribed, total, *extra = details
        if version in ("ALPHA_V0139", "ALPHA_V0147"):
            _index_report(tick, extra, change)
        elif extra:
            raise ValueError("Unexpected bridge fields")
        if raw not in (ONLINE if tick["connected"] else OFFLINE):
            raise ValueError("Inconsistent connection state")
        if {sber, sbmm} - BOOK_STATES or not 0 <= int(subscribed) <= int(total) <= 101:
            raise ValueError("Invalid subscription report")
        tick.update(
            connection_result=raw,
            book_status={"SBER": sber, "SBMM": sbmm},
            subscribed=int(subscribed),
            requested=int(total),
        )
        if raw in {"ERROR", "UNKNOWN"}:
            tick["error"] = "CONNECTION_QUERY_FAILED"
        if raw == "TRANSITION":
            tick["error"] = "RECONNECTING"
    elif details:
        raise ValueError("Unexpected legacy fields")
    if not tick["connected"]:
        if len(lines) != 2 or day or clock or change or tick.get("subscribed"):
            raise ValueError("Disconnected snapshot contains quotes")
        tick["heartbeat_msk"] = datetime.fromtimestamp(tick["at"], MSK).isoformat()
        return tick
    tick.update(check_clock(tick["at"], day, clock))
    if change:
        tick["index"] = float(change.replace(",", "."))
    for line in lines[1:-1]:
        sym, at, lot, bid, bq, ask, aq = line.split(";")
        if not float(lot).is_integer():
            raise ValueError("Non-integer lot")
        if sym in tick["books"]:
            raise ValueError("Duplicate symbol in snapshot")
        tick["books"][sym] = {
            "at": int(at),
            "lot": float(lot),
            "bid": float(bid),
            "bid_lots": float(bq),
            "ask": float(ask),
            "ask_lots": float(aq),
        }
    if version in ("ALPHA_V0138", "ALPHA_V0139", "ALPHA_V0147") and (
        len(tick["books"]) > tick["subscribed"]
        or any(
            (key in tick["books"]) != (value == "OK")
            for key, value in tick["book_status"].items()
        )
    ):
        raise ValueError("Book status mismatch")
    return tick


def candles(symbol, start, end, fetch=None):
    """Request a bounded interval, verifying the echoed time range."""
    url = f"https://iss.moex.com/iss/engines/stock/markets/shares/securities/{symbol}/candles.json?"
    start_row = 0
    parts = []
    while True:
        query = urlencode(
            {
                "interval": 24,
                "from": start,
                "till": end,
                "start": start_row,
                "iss.meta": "off",
            }
        )
        if fetch is None:
            block = json.loads(download(url + query))["candles"]
        else:
            with fetch(url + query, timeout=10) as f:
                block = json.load(f)["candles"]
        page = pd.DataFrame(block["data"], columns=block["columns"])
        if page.empty:
            break
        page["market_date"] = pd.to_datetime(page["begin"]).dt.normalize()
        if not page.market_date.between(pd.Timestamp(start), pd.Timestamp(end)).all():
            raise ValueError("Wrong date range")
        if parts and page.market_date.min() <= parts[-1].market_date.max():
            raise ValueError("Non-increasing candle pages")
        parts.append(page)
        start_row += len(page)
        if page.market_date.max() >= pd.Timestamp(end):
            break
        time.sleep(0.25)
    if not parts:
        raise ValueError(f"No candles for {symbol}")
    result = pd.concat(parts)
    result["symbol"] = symbol
    return result[sources.KEY + sources.BAR]


def update_d1(base, cfg, folder, today):
    """An overlap disagreement never rewrites the owner's data."""
    cache = folder / "extended.csv"
    bars, meta = sources.load(base)
    if cache.exists():
        if (folder / "source.sha256").read_text().strip() != meta["sha256"]:
            raise ValueError("Source changed. Review the existing local cache first")
        bars, _ = sources.load(cache)
    if bars.market_date.max() >= pd.Timestamp(today):
        raise ValueError("Uncompleted session in local data")
    last = bars.market_date.max()
    if (today - last.date()).days > 120:
        raise ValueError("Manual D1 archive refresh required for gap over 120 days")
    additions = []
    for sym in cfg["symbols"]:
        prior = bars[bars.symbol == sym].iloc[-1]
        pages = candles(sym, prior.market_date.date(), today - timedelta(days=1))
        match = pages[pages.market_date == prior.market_date]
        if len(match) != 1 or not math.isclose(
            float(match.close.iloc[0]), prior.close, rel_tol=1e-6
        ):
            raise ValueError(f"Review corporate action or revised history for {sym}")
        additions.append(pages[pages.market_date > prior.market_date])
        time.sleep(0.2)
    merged = pd.concat([bars, *additions], ignore_index=True)
    tmp = folder / "extended.tmp"
    merged.to_csv(tmp, index=False)
    checked, _ = sources.load(tmp)
    if len(checked[checked.market_date == checked.market_date.max()]) < 0.8 * len(
        cfg["symbols"]
    ):
        raise ValueError("Insufficient coverage at end of history")
    (folder / "source.sha256").write_text(meta["sha256"], encoding="ascii")
    tmp.replace(cache)
    return checked


def build_signals(bars, cfg, folder):
    model = Signals(bars, cfg)
    rank = model.ranking()
    rank.to_csv(folder / "ranking.csv")
    return {
        "asof": rank["asof"].iloc[0],
        "defensive": bool(rank.defensive.iloc[0]),
        "rows": rank.to_dict("index"),
    }
