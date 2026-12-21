"""A QUIK trading day is a session label, not necessarily a calendar date."""

from __future__ import annotations

from datetime import datetime

from .news import MSK


def in_window(epoch):
    dt = datetime.fromtimestamp(epoch, MSK)
    return dt.weekday() < 5 and 1005 <= dt.hour * 100 + dt.minute < 1835


def check_clock(stamp, trade_date, server_time):
    local = datetime.fromtimestamp(stamp, MSK)
    result = {
        "heartbeat_msk": local.isoformat(),
        "trade_date": trade_date,
        "server_time": server_time,
        "skew_seconds": None,
        "clock_error": None,
    }
    try:
        when = datetime.strptime(server_time, "%H:%M:%S").time()
        gap = int(
            (
                local.replace(hour=when.hour, minute=when.minute, second=when.second)
                - local
            ).total_seconds()
        )
        result["skew_seconds"] = (gap + 43200) % 86400 - 43200
        label = datetime.strptime(trade_date, "%d.%m.%Y").date()
    except ValueError:
        result["clock_error"] = "QUIK_TIME_UNAVAILABLE"
        return result
    if label != local.date():
        result["clock_error"] = "TRADE_DATE_MISMATCH"
    elif abs(result["skew_seconds"]) > 10:
        result["clock_error"] = "SERVER_TIME_MISMATCH"
    return result


def link_error(tick, now, cfg):
    if tick.get("error") in ("INVALID_SNAPSHOT", "NO_SNAPSHOT"):
        return tick["error"]
    if not 0 <= now - tick["at"] <= cfg["max_book_age_seconds"]:
        return "STALE_FEED"
    if not tick.get("connected"):
        return tick.get("error", "DISCONNECTED")
    if in_window(now) or in_window(tick["at"]):
        return tick.get("clock_error")
    return None
