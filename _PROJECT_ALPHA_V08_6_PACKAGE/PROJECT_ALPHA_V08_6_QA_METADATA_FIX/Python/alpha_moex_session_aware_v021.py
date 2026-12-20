from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, time as dt_time, timedelta, timezone
from pathlib import Path
from typing import Any

# ============================================================
# PROJECT ALPHA
# MODULE: SESSION-AWARE DATA LAYER
# VERSION: 0.2
# BOARD: TQBR / MOEX EQUITIES
# MODE: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS
# ============================================================

VERSION = "0.2.1"
DEFAULT_SYMBOLS = ["GAZP", "LKOH", "SBER", "OZON", "T"]
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DATE_FORMAT = "%Y-%m-%d"
MSK = timezone(timedelta(hours=3))

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = PROJECT_ROOT / "TradingRobotData"
HISTORY_ROOT = DATA_ROOT / "alpha_multistock_history_v01"
LIQUIDITY_CALENDAR = DATA_ROOT / "alpha_moex_liquidity_calendar_v02.csv"
INSTRUMENT_MASTER = DATA_ROOT / "alpha_moex_instrument_master_v01.csv"

COVERAGE_DIRNAME = "coverage_audit_v01"
OUTPUT_DIRNAME = "session_aware_v021"

M5_COLUMNS = [
    "datetime", "symbol", "interval", "open", "high", "low", "close",
    "volume", "value", "m1_count", "first_m1", "last_m1", "bar_quality",
]
PARTIAL_COLUMNS = [
    "symbol", "datetime", "date", "weekday", "hour", "m1_count",
    "present_offsets", "missing_offsets", "edge_position", "bar_quality",
    "first_m1", "last_m1", "volume", "value",
]
GAP_COLUMNS = [
    "symbol", "previous_m1", "next_m1", "gap_minutes",
    "missing_minute_slots_observed", "gap_scope",
]
DAILY_COLUMNS = [
    "symbol", "date", "m1_rows", "m5_rows", "m5_complete", "m5_partial",
    "partial_first_edge", "partial_last_edge", "partial_interior", "first_m1", "last_m1",
]
SUMMARY_COLUMNS = [
    "symbol", "m1_rows", "m5_rows", "m5_complete", "m5_partial",
    "m5_partial_pct", "partial_first_edge", "partial_last_edge",
    "partial_interior", "m1_gap_count", "m1_same_day_gap_count",
    "m1_cross_date_gap_count", "m1_missing_minute_slots_observed",
    "m1_longest_same_day_gap_minutes", "m5_same_day_gap_count",
    "active_dates", "first_m1", "last_m1", "structural_status",
]

OUTPUT_FIELDS = {
    "calendar": [
        "date", "weekday", "session_type", "schedule_status", "open_time",
        "first_expected_m1", "opening_auction_end", "morning_continuous_start",
        "morning_continuous_end", "main_continuous_start", "main_continuous_end",
        "closing_auction_start", "closing_auction_end", "evening_continuous_start",
        "evening_continuous_end", "dswd_continuous_start", "dswd_continuous_end",
        "close_time", "observed_symbols", "first_observed_m1",
        "last_observed_m1", "liquidity_calendar_weekend_flag",
        "liquidity_calendar_crosscheck", "capture_state", "capture_asof_msk",
        "calendar_source",
    ],
    "overlay": [
        "symbol", "datetime", "session_date", "session_type", "session_phase",
        "bar_quality", "m1_count", "capture_state", "partial_class",
        "morning_session_flag", "evening_session_flag", "weekend_session_flag",
        "phase_permission", "quality_flag", "decision_eligible",
    ],
    "partials": PARTIAL_COLUMNS + [
        "session_type", "session_phase", "partial_class", "review_level",
        "decision_eligible", "capture_state",
    ],
    "gaps": GAP_COLUMNS + [
        "session_type", "gap_class", "review_level", "session_context",
        "feed_defect_confirmed",
    ],
    "daily": [
        "symbol", "date", "session_type", "capture_state", "m1_rows",
        "m5_rows", "m5_complete", "m5_partial", "partial_open_auction",
        "partial_close_auction", "partial_continuous", "m1_gaps_total",
        "m1_gaps_expected_session_pattern", "m1_gaps_unresolved_intraday",
        "decision_eligible_m5", "first_m1", "last_m1", "quality_status",
    ],
    "summary": [
        "symbol", "m1_rows", "m5_rows", "decision_eligible_m5",
        "morning_eligible_m5", "main_eligible_m5", "evening_eligible_m5",
        "dswd_eligible_m5", "opening_auction_m5", "closing_auction_m5", "partial_open_auction",
        "partial_close_auction", "partial_continuous", "m1_gaps_total",
        "known_auction_related_gaps", "unresolved_intraday_gaps",
        "longest_unresolved_gap_minutes", "active_dates", "latest_date",
        "latest_date_capture_state", "data_layer_status",
    ],
}

# Official MOEX 2025–2026 calendar rules for the target range.
MOEX_2025_DSWD_START = date(2025, 3, 1)
MOEX_2025_NO_TRADING_WEEKENDS = {
    "2025-03-08", "2025-03-09", "2025-03-22", "2025-03-23",
    "2025-04-19", "2025-04-20", "2025-05-24", "2025-05-25",
    "2025-06-21", "2025-06-22", "2025-08-02", "2025-08-03",
    "2025-09-20", "2025-09-21", "2025-10-25", "2025-10-26",
    "2025-11-02", "2025-11-22", "2025-11-23",
    "2025-12-06", "2025-12-07",
}
# 2025-11-01 was an official working Saturday with the normal schedule.
MOEX_2025_SPECIAL_TRADING_WEEKENDS = {"2025-11-01"}
MOEX_2025_NO_TRADING_DATES = {
    "2025-01-01", "2025-01-02", "2025-01-07", "2025-02-23",
    "2025-03-08", "2025-05-01", "2025-05-09", "2025-06-12",
    "2025-11-04", "2025-12-31",
}

# 2026 weekend list includes the MOEX revision published 2026-09-04:
# 2026-11-28/29 are closed; 2026-12-05/06 became DSWD.
MOEX_2026_NO_TRADING_WEEKENDS = {
    "2026-01-03", "2026-01-04", "2026-01-10", "2026-01-11",
    "2026-02-14", "2026-02-15", "2026-03-07", "2026-03-08",
    "2026-03-21", "2026-03-22", "2026-05-09", "2026-05-10",
    "2026-06-20", "2026-06-21", "2026-08-01", "2026-08-02",
    "2026-08-15", "2026-08-16", "2026-09-12", "2026-09-13",
    "2026-10-24", "2026-10-25", "2026-11-28", "2026-11-29",
}
MOEX_2026_HOLIDAY_DSWD = {
    "2026-02-23", "2026-05-01", "2026-06-12", "2026-11-04",
}
MOEX_2026_NO_TRADING_DATES = {
    "2026-01-01", "2026-01-02", "2026-01-07", "2026-03-08",
    "2026-05-09", "2026-12-31",
}
MOEX_2026_SPECIAL_TRADING_WEEKDAYS = {
    "2026-01-05", "2026-01-06", "2026-01-08", "2026-01-09",
    "2026-03-09", "2026-05-11",
}

SOURCE_SCHEDULE_URL = "https://www.moex.com/a1684"
SOURCE_2025_CALENDAR_URL = "https://www.moex.com/n77967"
SOURCE_2025_NOVEMBER_OVERRIDE_URL = "https://www.moex.com/n94472"
SOURCE_2025_HOLIDAY_CALENDAR_URL = "https://www.moex.com/n73701"
SOURCE_2026_CALENDAR_URL = "https://www.moex.com/n96571"
SOURCE_2026_WEEKEND_BASE_URL = "https://www.moex.com/n95564"
SOURCE_2026_WEEKEND_REVISION_URL = "https://www.moex.com/n103931"
SOURCE_2026_MAY_DETAIL_URL = "https://www.moex.com/n98720"


def log(message: str = "") -> None:
    print(message, flush=True)


def parse_date(value: str, field: str = "date") -> date:
    try:
        return datetime.strptime(str(value).strip(), DATE_FORMAT).date()
    except ValueError as exc:
        raise ValueError(f"Invalid {field}: {value!r}; expected YYYY-MM-DD") from exc


def parse_dt(value: str, field: str) -> datetime:
    try:
        return datetime.strptime(str(value).strip(), TIME_FORMAT)
    except ValueError as exc:
        raise ValueError(f"Invalid {field}: {value!r}; expected {TIME_FORMAT}") from exc


def read_csv(path: Path, expected: list[str]) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(path)
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        if reader.fieldnames != expected:
            raise ValueError(
                f"Unexpected columns in {path.name}.\nExpected: {expected}\nFound: {reader.fieldnames}"
            )
        rows: list[dict[str, str]] = []
        for line_no, row in enumerate(reader, start=2):
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"Malformed CSV row in {path.name}, line {line_no}")
            rows.append({k: str(v).strip() for k, v in row.items()})
    return rows


def atomic_write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def parse_capture_asof(meta_path: Path, cli_value: str | None) -> tuple[datetime | None, str]:
    raw = cli_value
    source = "CLI_OVERRIDE" if cli_value else "HISTORY_META_GENERATED_AT"
    if raw is None and meta_path.exists():
        try:
            metadata = json.loads(meta_path.read_text(encoding="utf-8"))
            raw = metadata.get("generated_at")
        except Exception as exc:
            return None, f"META_READ_ERROR:{type(exc).__name__}"
    if not raw:
        return None, "CAPTURE_TIME_UNKNOWN"
    try:
        value = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
        if value.tzinfo is not None:
            value = value.astimezone(MSK).replace(tzinfo=None)
        return value, source
    except ValueError:
        return None, f"INVALID_CAPTURE_TIMESTAMP:{raw}"


def classify_session_date(day: date) -> tuple[str, str]:
    iso = day.isoformat()
    if day.year == 2025:
        if iso in MOEX_2025_NO_TRADING_DATES:
            return "NO_TRADING_EXPECTED", "MOEX_OFFICIAL_NO_TRADING_DATE"
        if iso in MOEX_2025_SPECIAL_TRADING_WEEKENDS:
            return "STANDARD_EXTENDED", "MOEX_OFFICIAL_SPECIAL_TRADING_WEEKEND_2025"
        if day.weekday() >= 5:
            if day < MOEX_2025_DSWD_START:
                return "NO_TRADING_EXPECTED", "BEFORE_MOEX_2025_DSWD_LAUNCH"
            if iso in MOEX_2025_NO_TRADING_WEEKENDS:
                return "NO_TRADING_EXPECTED", "MOEX_OFFICIAL_NO_TRADING_WEEKEND"
            return "WEEKEND_DSWD", "MOEX_OFFICIAL_2025_WEEKEND_SESSION_RULE"
        return "STANDARD_EXTENDED", "MOEX_STANDARD_WORKDAY_SCHEDULE_2025"

    if day.year == 2026:
        if iso in MOEX_2026_HOLIDAY_DSWD:
            return "HOLIDAY_DSWD", "MOEX_OFFICIAL_HOLIDAY_SESSION_2026"
        if iso in MOEX_2026_NO_TRADING_DATES:
            return "NO_TRADING_EXPECTED", "MOEX_OFFICIAL_NO_TRADING_DATE_2026"
        if day.weekday() >= 5:
            if iso in MOEX_2026_NO_TRADING_WEEKENDS:
                return "NO_TRADING_EXPECTED", "MOEX_OFFICIAL_NO_TRADING_WEEKEND_2026"
            return "WEEKEND_DSWD", "MOEX_OFFICIAL_WEEKEND_SESSION_RULE_2026"
        if iso in MOEX_2026_SPECIAL_TRADING_WEEKDAYS:
            return "STANDARD_EXTENDED", "MOEX_OFFICIAL_SPECIAL_TRADING_WORKDAY_2026"
        return "STANDARD_EXTENDED", "MOEX_STANDARD_WORKDAY_SCHEDULE_2026"

    return "UNVERIFIED_CALENDAR", "OUTSIDE_EMBEDDED_2025_2026_CALENDAR"


def schedule_for_session(session_type: str) -> dict[str, str]:
    blank = {
        "open_time": "", "first_expected_m1": "", "opening_auction_end": "",
        "morning_continuous_start": "", "morning_continuous_end": "",
        "main_continuous_start": "", "main_continuous_end": "",
        "closing_auction_start": "", "closing_auction_end": "",
        "evening_continuous_start": "", "evening_continuous_end": "",
        "dswd_continuous_start": "", "dswd_continuous_end": "", "close_time": "",
    }
    if session_type == "STANDARD_EXTENDED":
        return {
            **blank,
            "open_time": "06:50:00",
            "first_expected_m1": "06:59:00",
            "opening_auction_end": "06:59:59",
            "morning_continuous_start": "07:00:00",
            "morning_continuous_end": "09:49:59",
            "main_continuous_start": "09:50:00",
            "main_continuous_end": "18:54:59",
            "closing_auction_start": "18:55:00",
            "closing_auction_end": "18:59:30",
            "evening_continuous_start": "19:00:01",
            "evening_continuous_end": "23:49:59",
            "close_time": "23:50:00",
        }
    if session_type in {"WEEKEND_DSWD", "HOLIDAY_DSWD"}:
        return {
            **blank,
            "open_time": "09:50:00",
            "first_expected_m1": "09:59:00",
            "opening_auction_end": "09:59:59",
            "dswd_continuous_start": "10:00:00",
            "dswd_continuous_end": "18:59:59",
            "close_time": "19:00:00",
        }
    return blank


CONTINUOUS_PHASES = {
    "MORNING_CONTINUOUS_TRADING",
    "MAIN_CONTINUOUS_TRADING",
    "EVENING_CONTINUOUS_TRADING",
    "DSWD_CONTINUOUS_TRADING",
}


def classify_phase(session_type: str, stamp: datetime) -> str:
    hhmm = stamp.hour * 60 + stamp.minute
    if session_type == "STANDARD_EXTENDED":
        # Morning opening auction: 06:50 to a randomly determined time in 06:59.
        if 6 * 60 + 50 <= hhmm < 7 * 60:
            return "OPENING_AUCTION"
        if 7 * 60 <= hhmm < 9 * 60 + 50:
            return "MORNING_CONTINUOUS_TRADING"
        if 9 * 60 + 50 <= hhmm < 18 * 60 + 55:
            return "MAIN_CONTINUOUS_TRADING"
        # Closing auction: 18:55:00 to 18:59:30.
        if 18 * 60 + 55 <= hhmm < 19 * 60:
            return "CLOSING_AUCTION"
        # Evening additional session: 19:00:01 to 23:49:59.
        if 19 * 60 <= hhmm <= 23 * 60 + 49:
            return "EVENING_CONTINUOUS_TRADING"
        return "OUTSIDE_SCHEDULE"
    if session_type in {"WEEKEND_DSWD", "HOLIDAY_DSWD"}:
        if 9 * 60 + 50 <= hhmm < 10 * 60:
            return "OPENING_AUCTION"
        if 10 * 60 <= hhmm <= 18 * 60 + 59:
            return "DSWD_CONTINUOUS_TRADING"
        return "OUTSIDE_SCHEDULE"
    if session_type == "NO_TRADING_EXPECTED":
        return "OFFICIAL_NO_TRADING_DATE"
    return "UNVERIFIED_SESSION"


def capture_state_for_date(day: date, latest_date: date, capture_asof: datetime | None,
                           session_type: str) -> str:
    if day != latest_date:
        return "HISTORICAL_DATE_CLOSED_BY_DATASET_END"
    if capture_asof is None:
        return "LATEST_DATE_CAPTURE_TIME_UNKNOWN"
    if capture_asof.date() < day:
        return "CAPTURE_TIMESTAMP_PRECEDES_LATEST_DATA_DATE"
    if capture_asof.date() > day:
        return "SESSION_DATE_CLOSED_BEFORE_CAPTURE"
    schedule = schedule_for_session(session_type)
    close_text = schedule.get("close_time", "")
    if not close_text:
        return "LATEST_DATE_SESSION_UNVERIFIED"
    close_dt = datetime.combine(day, dt_time.fromisoformat(close_text))
    if capture_asof < close_dt:
        return "SESSION_OPEN_AT_CAPTURE"
    return "SESSION_CLOSED_AT_CAPTURE"


def bar_closed_by_capture(stamp: datetime, capture_state: str, capture_asof: datetime | None) -> bool:
    closed_states = {
        "HISTORICAL_DATE_CLOSED_BY_DATASET_END",
        "SESSION_CLOSED_BEFORE_CAPTURE",
        "SESSION_CLOSED_AT_CAPTURE",
        "SESSION_DATE_CLOSED_BEFORE_CAPTURE",
    }
    if capture_state in closed_states:
        return True
    if capture_state == "SESSION_OPEN_AT_CAPTURE" and capture_asof is not None:
        return stamp + timedelta(minutes=5) <= capture_asof
    return False


def classify_m5_partial(session_type: str, stamp: datetime, m1_count: int,
                        capture_state: str) -> tuple[str, str]:
    phase = classify_phase(session_type, stamp)
    if phase == "OPENING_AUCTION":
        return "EXPECTED_OPENING_AUCTION_BOUNDARY", "INFO"
    if phase == "CLOSING_AUCTION":
        return "EXPECTED_CLOSING_AUCTION_BOUNDARY", "INFO"
    if phase == "OFFICIAL_NO_TRADING_DATE":
        return "DATA_ON_OFFICIAL_NO_TRADING_DATE_REVIEW", "HIGH"
    if capture_state == "SESSION_OPEN_AT_CAPTURE":
        return "LATEST_SESSION_CAPTURE_NOT_CLOSED", "INFO"
    if phase in CONTINUOUS_PHASES:
        if m1_count == 4:
            return "CONTINUOUS_BAR_MISSING_ONE_M1_CANDLE", "LOW"
        return "CONTINUOUS_BAR_SPARSE_M1_ACTIVITY_OR_COVERAGE", "REVIEW"
    if phase == "UNVERIFIED_SESSION":
        return "SESSION_CALENDAR_UNVERIFIED", "REVIEW"
    return "PARTIAL_BAR_OUTSIDE_EXPECTED_SESSION", "REVIEW"


def classify_gap(row: dict[str, str], session_type: str) -> tuple[str, str, str]:
    prev = parse_dt(row["previous_m1"], "previous_m1")
    nxt = parse_dt(row["next_m1"], "next_m1")
    if prev.date() != nxt.date():
        return "CROSS_DATE_SESSION_BOUNDARY", "INFO", "BETWEEN_CALENDAR_DATES; SESSION_ACTIVITY_DEPENDS_ON_CALENDAR"
    prev_phase = classify_phase(session_type, prev)
    next_phase = classify_phase(session_type, nxt)
    prev_hm = prev.strftime("%H:%M")
    next_hm = nxt.strftime("%H:%M")
    if session_type == "STANDARD_EXTENDED":
        if prev_hm == "18:54" and next_hm == "18:57":
            return "OFFICIAL_CLOSING_AUCTION_START_GAP", "INFO", "CONTINUOUS_TRADING_TO_CLOSING_AUCTION"
        if prev_phase == "CLOSING_AUCTION" and next_phase == "EVENING_CONTINUOUS_TRADING":
            return "CLOSING_AUCTION_TO_EVENING_SESSION_TRANSITION", "INFO", "CLOSING_AUCTION_AND_EVENING_REOPEN"
        if prev_phase == next_phase == "CLOSING_AUCTION":
            return "NO_M1_CANDLE_REPORTED_DURING_CLOSING_AUCTION", "INFO", "OFFICIAL_CLOSING_AUCTION_WINDOW"
    if prev_phase == "OPENING_AUCTION" and next_phase in CONTINUOUS_PHASES:
        return "OPENING_AUCTION_TO_CONTINUOUS_SESSION_TRANSITION", "INFO", "OPENING_AUCTION_AND_CONTINUOUS_REOPEN"
    if prev_phase == next_phase == "CLOSING_AUCTION":
        return "NO_M1_CANDLE_REPORTED_DURING_CLOSING_AUCTION", "INFO", "OFFICIAL_CLOSING_AUCTION_WINDOW"
    if prev_phase in CONTINUOUS_PHASES and next_phase in CONTINUOUS_PHASES:
        minutes = float(row["gap_minutes"])
        level = "LOW" if minutes < 3 else ("MEDIUM" if minutes < 5 else "HIGH")
        if session_type in {"WEEKEND_DSWD", "HOLIDAY_DSWD"}:
            return "NO_M1_CANDLE_OBSERVED_INSIDE_DSWD_CONTINUOUS_SESSION", level, "TRADE_INACTIVITY_OR_FEED_COVERAGE_UNRESOLVED"
        return "NO_M1_CANDLE_OBSERVED_INSIDE_CONTINUOUS_SESSION", level, "TRADE_INACTIVITY_OR_FEED_COVERAGE_UNRESOLVED"
    return "SESSION_PHASE_TRANSITION_OR_UNCLASSIFIED_GAP", "REVIEW", f"{prev_phase}_TO_{next_phase}"


def read_liquidity_calendar(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        required = {"session_date", "is_weekend_session"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise ValueError(f"Unexpected liquidity calendar schema: {reader.fieldnames}")
        result: dict[str, str] = {}
        for line_no, row in enumerate(reader, start=2):
            d = parse_date(row["session_date"], f"liquidity calendar line {line_no}")
            flag = (row.get("is_weekend_session") or "").strip().upper()
            if flag not in {"Y", "N"}:
                raise ValueError(f"Invalid is_weekend_session at line {line_no}: {flag!r}")
            if d.isoformat() in result:
                raise ValueError(f"Duplicate date in liquidity calendar: {d}")
            result[d.isoformat()] = flag
    return result


TRUE_FLAGS = {"1", "Y", "YES", "TRUE", "ДА"}
FALSE_FLAGS = {"0", "N", "NO", "FALSE", "НЕТ"}


def flag_state(value: str) -> str:
    token = str(value or "").strip().upper()
    if token in TRUE_FLAGS:
        return "YES"
    if token in FALSE_FLAGS:
        return "NO"
    return "UNKNOWN"


def instrument_master_snapshot_timestamp(path: Path) -> str:
    """Return the unique fetched_at_utc value; do not treat a snapshot as a timeline."""
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        values = {str(row.get("fetched_at_utc", "")).strip() for row in reader}
    values.discard("")
    if len(values) == 1:
        return next(iter(values))
    if not values:
        return "NOT_PROVIDED"
    return "INCONSISTENT:" + ",".join(sorted(values))


def read_instrument_session_flags(path: Path, symbols: list[str]) -> dict[str, dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(
            f"Official instrument master is required for per-security session permissions: {path}"
        )
    required = {
        "secid", "listing_boardid", "morning_session_flag",
        "evening_session_flag", "weekend_session_flag", "join_status",
    }
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(
                "Instrument master is missing required session fields: "
                + ", ".join(sorted(missing))
            )
        result: dict[str, dict[str, str]] = {}
        for line_no, row in enumerate(reader, start=2):
            secid = (row.get("secid") or "").strip().upper()
            board = (row.get("listing_boardid") or "").strip().upper()
            if secid not in symbols or board != "TQBR":
                continue
            if secid in result:
                raise ValueError(f"Duplicate instrument master entry for {secid}/TQBR at line {line_no}")
            if (row.get("join_status") or "").strip().upper() != "MATCHED_PRIMARY_BOARD":
                raise ValueError(f"Instrument master join is not validated for {secid}/TQBR")
            result[secid] = {
                "morning_session_flag": (row.get("morning_session_flag") or "").strip().upper(),
                "evening_session_flag": (row.get("evening_session_flag") or "").strip().upper(),
                "weekend_session_flag": (row.get("weekend_session_flag") or "").strip().upper(),
            }
    missing_symbols = sorted(set(symbols) - set(result))
    if missing_symbols:
        raise ValueError(
            "Symbols missing from official TQBR instrument master: " + ", ".join(missing_symbols)
        )
    return result


def phase_permission(phase: str, flags: dict[str, str], m1_count: int = 0) -> tuple[bool, str]:
    if phase == "MAIN_CONTINUOUS_TRADING":
        return True, "MAIN_SESSION_AVAILABLE"
    flag_by_phase = {
        "MORNING_CONTINUOUS_TRADING": "morning_session_flag",
        "EVENING_CONTINUOUS_TRADING": "evening_session_flag",
        "DSWD_CONTINUOUS_TRADING": "weekend_session_flag",
    }
    field = flag_by_phase.get(phase)
    if field:
        state = flag_state(flags.get(field, ""))
        label = {
            "morning_session_flag": "MORNING",
            "evening_session_flag": "EVENING",
            "weekend_session_flag": "WEEKEND_DSWD",
        }[field]
        if m1_count > 0:
            # The Master is a current snapshot, not a historical permission timeline.
            # Actual source M1 observations are direct evidence that the instrument traded
            # in the officially scheduled phase on the historical date.
            return True, f"HISTORICAL_M1_ACTIVITY_CONFIRMED;CURRENT_{label}_FLAG_{state}"
        return False, f"NO_HISTORICAL_M1_ACTIVITY;CURRENT_{label}_FLAG_{state}"
    if phase in {"OPENING_AUCTION", "CLOSING_AUCTION"}:
        return False, "AUCTION_NOT_SIGNAL_ELIGIBLE"
    if phase == "OFFICIAL_NO_TRADING_DATE":
        return False, "OFFICIAL_NO_TRADING_DATE"
    if phase == "UNVERIFIED_SESSION":
        return False, "SESSION_CALENDAR_UNVERIFIED"
    return False, "OUTSIDE_EXPECTED_SESSION"


def build_session_calendar(daily_rows: list[dict[str, str]], calendar_flags: dict[str, str],
                           latest_date: date, capture_asof: datetime | None) -> dict[str, dict[str, Any]]:
    by_date: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in daily_rows:
        day = parse_date(row["date"], "daily coverage date")
        by_date[day.isoformat()].append(row)

    result: dict[str, dict[str, Any]] = {}
    for day_key, rows in sorted(by_date.items()):
        day = parse_date(day_key)
        session_type, schedule_status = classify_session_date(day)
        schedule = schedule_for_session(session_type)
        capture_state = capture_state_for_date(day, latest_date, capture_asof, session_type)
        firsts = [parse_dt(r["first_m1"], "daily first_m1") for r in rows if r["first_m1"]]
        lasts = [parse_dt(r["last_m1"], "daily last_m1") for r in rows if r["last_m1"]]
        first_observed = min(firsts) if firsts else None
        last_observed = max(lasts) if lasts else None
        calendar_flag = calendar_flags.get(day_key, "NOT_IN_REFERENCE_RANGE")
        if session_type == "WEEKEND_DSWD":
            crosscheck = "MATCH" if calendar_flag == "Y" else "NO_REFERENCE_ROW" if calendar_flag == "NOT_IN_REFERENCE_RANGE" else "REVIEW_CALENDAR_FLAG_NOT_Y"
        elif session_type == "HOLIDAY_DSWD":
            crosscheck = "HOLIDAY_DSWD_OVERRIDE_CONFIRMED_BY_MOEX"
        elif session_type == "STANDARD_EXTENDED":
            crosscheck = "MATCH" if calendar_flag == "N" else "NO_REFERENCE_ROW" if calendar_flag == "NOT_IN_REFERENCE_RANGE" else "REVIEW_CALENDAR_FLAG_Y_ON_STANDARD_DAY"
        elif session_type == "NO_TRADING_EXPECTED":
            if day.weekday() >= 5:
                crosscheck = "MATCH" if calendar_flag == "N" else "NO_REFERENCE_ROW" if calendar_flag == "NOT_IN_REFERENCE_RANGE" else "REVIEW_CLOSED_WEEKEND_FLAG"
            else:
                crosscheck = "OFFICIAL_WEEKDAY_CLOSURE"
        else:
            crosscheck = "UNVERIFIED"
        result[day_key] = {
            "date": day_key,
            "weekday": day.strftime("%A"),
            "session_type": session_type,
            "schedule_status": schedule_status,
            **schedule,
            "observed_symbols": len({r["symbol"] for r in rows}),
            "first_observed_m1": first_observed.strftime(TIME_FORMAT) if first_observed else "",
            "last_observed_m1": last_observed.strftime(TIME_FORMAT) if last_observed else "",
            "liquidity_calendar_weekend_flag": calendar_flag,
            "liquidity_calendar_crosscheck": crosscheck,
            "capture_state": capture_state,
            "capture_asof_msk": capture_asof.strftime(TIME_FORMAT) if capture_asof else "",
            "calendar_source": "MOEX_2025_2026_OFFICIAL_SESSION_RULES",
        }
    return result


def process_dataset(root: Path, symbols: list[str], capture_asof_override: str | None = None) -> dict[str, Any]:
    coverage_dir = root / COVERAGE_DIRNAME
    partial_path = coverage_dir / "alpha_multistock_partial_m5_v01.csv"
    gap_path = coverage_dir / "alpha_multistock_m1_gaps_v01.csv"
    daily_path = coverage_dir / "alpha_multistock_daily_coverage_v01.csv"
    summary_path = coverage_dir / "alpha_multistock_coverage_summary_v01.csv"
    meta_path = root / "alpha_multistock_history_v01_meta.json"

    partials = read_csv(partial_path, PARTIAL_COLUMNS)
    gaps = read_csv(gap_path, GAP_COLUMNS)
    daily = read_csv(daily_path, DAILY_COLUMNS)
    summaries = read_csv(summary_path, SUMMARY_COLUMNS)

    latest_date = max(parse_date(r["date"], "daily date") for r in daily)
    capture_asof, capture_source = parse_capture_asof(meta_path, capture_asof_override)
    calendar_flags = read_liquidity_calendar(LIQUIDITY_CALENDAR)
    instrument_flags = read_instrument_session_flags(INSTRUMENT_MASTER, symbols)
    session_calendar = build_session_calendar(daily, calendar_flags, latest_date, capture_asof)

    # Index session dates and original daily rows.
    daily_by_key: dict[tuple[str, str], dict[str, str]] = {}
    for row in daily:
        key = (row["symbol"], row["date"])
        if key in daily_by_key:
            raise ValueError(f"Duplicate daily coverage row: {key}")
        daily_by_key[key] = row

    # Classify every partial M5 observation without changing its source row.
    partial_outputs: list[dict[str, Any]] = []
    partial_class_counts: Counter[str] = Counter()
    partial_index: dict[tuple[str, str], dict[str, Any]] = {}
    for row in partials:
        day_key = row["date"]
        if day_key not in session_calendar:
            raise ValueError(f"Partial M5 references a date absent from daily coverage: {day_key}")
        cal = session_calendar[day_key]
        stamp = parse_dt(row["datetime"], "partial M5 datetime")
        phase = classify_phase(cal["session_type"], stamp)
        partial_class, review_level = classify_m5_partial(
            cal["session_type"], stamp, int(row["m1_count"]), cal["capture_state"]
        )
        out = dict(row)
        out.update({
            "session_type": cal["session_type"],
            "session_phase": phase,
            "partial_class": partial_class,
            "review_level": review_level,
            "decision_eligible": "N",
            "capture_state": cal["capture_state"],
        })
        partial_outputs.append(out)
        partial_class_counts[partial_class] += 1
        partial_index[(row["symbol"], row["datetime"])] = out

    # Classify all observed M1 timestamp gaps.
    gap_outputs: list[dict[str, Any]] = []
    gap_class_counts: Counter[str] = Counter()
    gap_counts_by_day: Counter[tuple[str, str]] = Counter()
    known_gap_counts_by_day: Counter[tuple[str, str]] = Counter()
    unresolved_gap_counts_by_day: Counter[tuple[str, str]] = Counter()
    longest_unresolved_by_symbol: dict[str, float] = defaultdict(float)
    for row in gaps:
        prev = parse_dt(row["previous_m1"], "gap previous_m1")
        day_key = prev.date().isoformat()
        cal = session_calendar.get(day_key)
        session_type = cal["session_type"] if cal else "UNVERIFIED_CALENDAR"
        gap_class, review_level, context = classify_gap(row, session_type)
        feed_defect = "N"  # no candle alone does not prove a feed defect
        out = dict(row)
        out.update({
            "session_type": session_type,
            "gap_class": gap_class,
            "review_level": review_level,
            "session_context": context,
            "feed_defect_confirmed": feed_defect,
        })
        gap_outputs.append(out)
        gap_class_counts[gap_class] += 1
        key = (row["symbol"], day_key)
        if prev.date() == parse_dt(row["next_m1"], "gap next_m1").date():
            gap_counts_by_day[key] += 1
            if gap_class in {
                "OFFICIAL_CLOSING_AUCTION_START_GAP",
                "CLOSING_AUCTION_TO_EVENING_SESSION_TRANSITION",
                "NO_M1_CANDLE_REPORTED_DURING_CLOSING_AUCTION",
            }:
                known_gap_counts_by_day[key] += 1
            else:
                unresolved_gap_counts_by_day[key] += 1
                longest_unresolved_by_symbol[row["symbol"]] = max(
                    longest_unresolved_by_symbol[row["symbol"]], float(row["gap_minutes"])
                )

    # Read each original M5 archive and create a joinable session overlay.
    overlay: list[dict[str, Any]] = []
    overlay_counts: Counter[tuple[str, str]] = Counter()
    overlay_by_day: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    for symbol in symbols:
        m5_path = root / "m5" / f"{symbol}_m5.csv"
        m5_rows = read_csv(m5_path, M5_COLUMNS)
        expected_daily = {(symbol, row["date"]): row for row in daily if row["symbol"] == symbol}
        seen_by_day: Counter[str] = Counter()
        for row in m5_rows:
            stamp = parse_dt(row["datetime"], "M5 datetime")
            day_key = stamp.date().isoformat()
            cal = session_calendar.get(day_key)
            if cal is None:
                raise ValueError(f"M5 row {symbol} {stamp} has no session-calendar record")
            phase = classify_phase(cal["session_type"], stamp)
            m1_count = int(row["m1_count"])
            bar_quality = row["bar_quality"]
            partial = partial_index.get((symbol, row["datetime"]))
            capture_state = cal["capture_state"]
            is_complete = bar_quality == "COMPLETE_M1_5_OF_5" and m1_count == 5
            permission_ok, permission_label = phase_permission(phase, instrument_flags[symbol], m1_count)
            capture_closed = bar_closed_by_capture(stamp, capture_state, capture_asof)
            decision_eligible = is_complete and permission_ok and capture_closed
            if phase == "OPENING_AUCTION":
                quality_flag = "AUCTION_BAR_NOT_FOR_CONTINUOUS_SIGNAL"
                partial_class = partial["partial_class"] if partial else "AUCTION_BAR"
            elif phase == "CLOSING_AUCTION":
                quality_flag = "CLOSING_AUCTION_BAR_NOT_FOR_CONTINUOUS_SIGNAL"
                partial_class = partial["partial_class"] if partial else "AUCTION_BAR"
            elif capture_state == "SESSION_OPEN_AT_CAPTURE" and not capture_closed:
                quality_flag = "LATEST_SESSION_NOT_CLOSED_AT_CAPTURE"
                partial_class = partial["partial_class"] if partial else "LATEST_SESSION_BAR_CAPTURE_IN_PROGRESS"
            elif phase == "OFFICIAL_NO_TRADING_DATE":
                quality_flag = "DATA_ON_OFFICIAL_NO_TRADING_DATE_REVIEW"
                partial_class = partial["partial_class"] if partial else "OFFICIAL_NO_TRADING_DATE_REVIEW"
            elif phase == "UNVERIFIED_SESSION":
                quality_flag = "SESSION_CALENDAR_UNVERIFIED"
                partial_class = partial["partial_class"] if partial else "SESSION_CALENDAR_UNVERIFIED"
            elif not is_complete:
                quality_flag = "PARTIAL_CONTINUOUS_BAR_NO_SIGNAL"
                partial_class = partial["partial_class"] if partial else "PARTIAL_BAR_REVIEW"
            elif phase in CONTINUOUS_PHASES and not permission_ok:
                quality_flag = "SESSION_NOT_ENABLED_FOR_INSTRUMENT"
                partial_class = ""
            elif phase in CONTINUOUS_PHASES:
                quality_flag = "COMPLETE_CONTINUOUS_BAR"
                partial_class = ""
            else:
                quality_flag = "OUTSIDE_EXPECTED_SESSION"
                partial_class = "OUTSIDE_EXPECTED_SESSION"
            out = {
                "symbol": symbol,
                "datetime": row["datetime"],
                "session_date": day_key,
                "session_type": cal["session_type"],
                "session_phase": phase,
                "bar_quality": bar_quality,
                "m1_count": m1_count,
                "capture_state": capture_state,
                "partial_class": partial_class,
                "morning_session_flag": instrument_flags[symbol]["morning_session_flag"],
                "evening_session_flag": instrument_flags[symbol]["evening_session_flag"],
                "weekend_session_flag": instrument_flags[symbol]["weekend_session_flag"],
                "phase_permission": permission_label,
                "quality_flag": quality_flag,
                "decision_eligible": "Y" if decision_eligible else "N",
            }
            overlay.append(out)
            overlay_counts[(symbol, day_key)] += 1
            seen_by_day[day_key] += 1
            overlay_by_day[(symbol, day_key)]["m5_rows"] += 1
            if decision_eligible:
                overlay_by_day[(symbol, day_key)]["decision_eligible_m5"] += 1
            if phase == "OPENING_AUCTION":
                overlay_by_day[(symbol, day_key)]["opening_auction_m5"] += 1
            elif phase == "CLOSING_AUCTION":
                overlay_by_day[(symbol, day_key)]["closing_auction_m5"] += 1
            if partial:
                if phase == "OPENING_AUCTION":
                    overlay_by_day[(symbol, day_key)]["partial_open_auction"] += 1
                elif phase == "CLOSING_AUCTION":
                    overlay_by_day[(symbol, day_key)]["partial_close_auction"] += 1
                elif phase in CONTINUOUS_PHASES:
                    overlay_by_day[(symbol, day_key)]["partial_continuous"] += 1
        # Reconcile M5 count with daily coverage file, symbol by symbol.
        for (sym, day_key), daily_row in expected_daily.items():
            got = seen_by_day.get(day_key, 0)
            expected = int(daily_row["m5_rows"])
            if got != expected:
                raise ValueError(f"{symbol} {day_key}: overlay read {got} M5 rows, daily coverage says {expected}")

    # Per symbol/date daily layer.
    daily_outputs: list[dict[str, Any]] = []
    for row in daily:
        key = (row["symbol"], row["date"])
        cal = session_calendar[row["date"]]
        counts = overlay_by_day.get(key, Counter())
        m1_gap_count = gap_counts_by_day[key]
        unresolved = unresolved_gap_counts_by_day[key]
        capture_state = cal["capture_state"]
        if capture_state == "SESSION_OPEN_AT_CAPTURE":
            quality_status = "LATEST_SESSION_NOT_CLOSED_AT_CAPTURE"
        elif cal["session_type"] == "NO_TRADING_EXPECTED":
            quality_status = "DATA_ON_OFFICIAL_NO_TRADING_DATE_REVIEW"
        elif cal["session_type"] == "UNVERIFIED_CALENDAR":
            quality_status = "SESSION_CALENDAR_UNVERIFIED"
        elif unresolved or int(counts.get("partial_continuous", 0)):
            quality_status = "REVIEW_CONTINUOUS_NO_CANDLE_OBSERVATIONS"
        else:
            quality_status = "SESSION_STRUCTURE_OK"
        daily_outputs.append({
            "symbol": row["symbol"],
            "date": row["date"],
            "session_type": cal["session_type"],
            "capture_state": capture_state,
            "m1_rows": row["m1_rows"],
            "m5_rows": row["m5_rows"],
            "m5_complete": row["m5_complete"],
            "m5_partial": row["m5_partial"],
            "partial_open_auction": counts.get("partial_open_auction", 0),
            "partial_close_auction": counts.get("partial_close_auction", 0),
            "partial_continuous": counts.get("partial_continuous", 0),
            "m1_gaps_total": m1_gap_count,
            "m1_gaps_expected_session_pattern": known_gap_counts_by_day[key],
            "m1_gaps_unresolved_intraday": unresolved,
            "decision_eligible_m5": counts.get("decision_eligible_m5", 0),
            "first_m1": row["first_m1"],
            "last_m1": row["last_m1"],
            "quality_status": quality_status,
        })

    # Per-symbol summary and cross-checks.
    source_summary = {row["symbol"]: row for row in summaries}
    summary_outputs: list[dict[str, Any]] = []
    for symbol in symbols:
        symbol_overlay = [r for r in overlay if r["symbol"] == symbol]
        symbol_partials = [r for r in partial_outputs if r["symbol"] == symbol]
        symbol_gaps = [r for r in gap_outputs if r["symbol"] == symbol]
        day_keys = sorted({r["date"] for r in daily if r["symbol"] == symbol})
        latest_key = day_keys[-1]
        latest_state = session_calendar[latest_key]["capture_state"]
        s = source_summary[symbol]
        summary_outputs.append({
            "symbol": symbol,
            "m1_rows": s["m1_rows"],
            "m5_rows": s["m5_rows"],
            "decision_eligible_m5": sum(r["decision_eligible"] == "Y" for r in symbol_overlay),
            "morning_eligible_m5": sum(r["decision_eligible"] == "Y" and r["session_phase"] == "MORNING_CONTINUOUS_TRADING" for r in symbol_overlay),
            "main_eligible_m5": sum(r["decision_eligible"] == "Y" and r["session_phase"] == "MAIN_CONTINUOUS_TRADING" for r in symbol_overlay),
            "evening_eligible_m5": sum(r["decision_eligible"] == "Y" and r["session_phase"] == "EVENING_CONTINUOUS_TRADING" for r in symbol_overlay),
            "dswd_eligible_m5": sum(r["decision_eligible"] == "Y" and r["session_phase"] == "DSWD_CONTINUOUS_TRADING" for r in symbol_overlay),
            "opening_auction_m5": sum(r["session_phase"] == "OPENING_AUCTION" for r in symbol_overlay),
            "closing_auction_m5": sum(r["session_phase"] == "CLOSING_AUCTION" for r in symbol_overlay),
            "partial_open_auction": sum(r["partial_class"] == "EXPECTED_OPENING_AUCTION_BOUNDARY" for r in symbol_partials),
            "partial_close_auction": sum(r["partial_class"] == "EXPECTED_CLOSING_AUCTION_BOUNDARY" for r in symbol_partials),
            "partial_continuous": sum(r["session_phase"] in CONTINUOUS_PHASES for r in symbol_partials),
            "m1_gaps_total": len(symbol_gaps),
            "known_auction_related_gaps": sum(r["gap_class"] in {
                "OFFICIAL_CLOSING_AUCTION_START_GAP", "CLOSING_AUCTION_TO_EVENING_SESSION_TRANSITION",
                "NO_M1_CANDLE_REPORTED_DURING_CLOSING_AUCTION"
            } for r in symbol_gaps),
            "unresolved_intraday_gaps": sum(r["gap_class"].startswith("NO_M1_CANDLE_OBSERVED") for r in symbol_gaps),
            "longest_unresolved_gap_minutes": f"{longest_unresolved_by_symbol[symbol]:.2f}",
            "active_dates": len(day_keys),
            "latest_date": latest_key,
            "latest_date_capture_state": latest_state,
            "data_layer_status": "PASS_WITH_REVIEW_TAGS",
        })

    # Date-level calendar output.
    calendar_outputs = [session_calendar[k] for k in sorted(session_calendar)]

    # Global invariants: the known 2026 auction signatures are classified, never called feed defects.
    if any(r["feed_defect_confirmed"] != "N" for r in gap_outputs):
        raise ValueError("Unexpected feed-defect confirmation flag; this layer cannot prove feed defects")

    output_dir = coverage_dir / OUTPUT_DIRNAME
    output_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_csv(output_dir / "alpha_session_calendar_v02.csv", calendar_outputs, OUTPUT_FIELDS["calendar"])
    atomic_write_csv(output_dir / "alpha_multistock_session_m5_overlay_v02.csv", overlay, OUTPUT_FIELDS["overlay"])
    atomic_write_csv(output_dir / "alpha_multistock_session_partial_m5_v02.csv", partial_outputs, OUTPUT_FIELDS["partials"])
    atomic_write_csv(output_dir / "alpha_multistock_session_m1_gaps_v02.csv", gap_outputs, OUTPUT_FIELDS["gaps"])
    atomic_write_csv(output_dir / "alpha_multistock_session_daily_quality_v02.csv", daily_outputs, OUTPUT_FIELDS["daily"])
    atomic_write_csv(output_dir / "alpha_multistock_session_quality_summary_v02.csv", summary_outputs, OUTPUT_FIELDS["summary"])

    known_closing = gap_class_counts["OFFICIAL_CLOSING_AUCTION_START_GAP"]
    known_transition = gap_class_counts["CLOSING_AUCTION_TO_EVENING_SESSION_TRANSITION"]
    unexplained = sum(v for k, v in gap_class_counts.items() if k.startswith("NO_M1_CANDLE_OBSERVED"))
    output_meta = {
        "project": "PROJECT ALPHA",
        "module": "SESSION-AWARE DATA LAYER",
        "version": VERSION,
        "mode": "LOCAL_READ_ONLY_NO_NETWORK_NO_QUIK_NO_ORDERS",
        "dataset": root.name,
        "symbols": symbols,
        "instrument_session_flags": instrument_flags,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "capture_asof_msk": capture_asof.strftime(TIME_FORMAT) if capture_asof else None,
        "capture_asof_source": capture_source,
        "session_dates": len(calendar_outputs),
        "m5_overlay_rows": len(overlay),
        "partial_m5_rows": len(partial_outputs),
        "m1_gap_rows": len(gap_outputs),
        "partial_class_counts": dict(partial_class_counts),
        "gap_class_counts": dict(gap_class_counts),
        "instrument_master_file": str(INSTRUMENT_MASTER),
        "official_schedule_sources": [
            SOURCE_SCHEDULE_URL, SOURCE_2025_CALENDAR_URL,
            SOURCE_2025_NOVEMBER_OVERRIDE_URL, SOURCE_2025_HOLIDAY_CALENDAR_URL,
            SOURCE_2026_CALENDAR_URL, SOURCE_2026_WEEKEND_BASE_URL,
            SOURCE_2026_WEEKEND_REVISION_URL, SOURCE_2026_MAY_DETAIL_URL,
        ],
        "instrument_master_snapshot_fetched_at_utc": instrument_master_snapshot_timestamp(INSTRUMENT_MASTER),
        "instrument_master_is_historical_timeline": False,
        "historical_permission_basis": "ACTUAL_M1_SOURCE_OBSERVATION_IN_EACH_COMPLETE_M5_BAR_FOR_MORNING_EVENING_DSWD",

        "design_note": "No absent M1 candle is classified as a proven feed defect. No source rows are changed or synthesized.",
    }
    atomic_write_json(output_dir / "alpha_session_aware_meta_v021.json", output_meta)

    report_path = output_dir / "PROJECT_ALPHA_SESSION_AWARE_DATA_LAYER_V021.md"
    report = build_report(root, output_dir, summary_outputs, calendar_outputs,
                          partial_class_counts, gap_class_counts, len(overlay),
                          known_closing, known_transition, unexplained, capture_asof, capture_source)
    report_path.write_text(report, encoding="utf-8")

    return {
        "output_dir": output_dir,
        "calendar_rows": len(calendar_outputs),
        "overlay_rows": len(overlay),
        "partial_rows": len(partial_outputs),
        "gap_rows": len(gap_outputs),
        "partial_class_counts": partial_class_counts,
        "gap_class_counts": gap_class_counts,
        "capture_asof": capture_asof,
        "capture_source": capture_source,
        "summary": summary_outputs,
    }


def build_report(root: Path, output_dir: Path, summaries: list[dict[str, Any]],
                 calendar_rows: list[dict[str, Any]], partial_counts: Counter[str],
                 gap_counts: Counter[str], overlay_rows: int, known_closing: int,
                 known_transition: int, unexplained: int, capture_asof: datetime | None,
                 capture_source: str) -> str:
    total_partial = sum(partial_counts.values())
    total_m1 = sum(int(row["m1_rows"]) for row in summaries)
    total_m5 = sum(int(row["m5_rows"]) for row in summaries)
    eligible = sum(int(row["decision_eligible_m5"]) for row in summaries)
    lines = [
        "# PROJECT ALPHA — Session-Aware Data Layer v0.2.1",
        "",
        f"Dataset: `{root}`",
        f"Output: `{output_dir}`",
        "Mode: LOCAL READ ONLY. No network, no QUIK, no orders. Source M1/M5/indicator files were not modified.",
        "",
        "## Overall",
        "",
        f"- M1 records: **{total_m1:,}**",
        f"- M5 records / overlay rows: **{total_m5:,} / {overlay_rows:,}**",
        f"- Structural partial M5 records: **{total_partial:,}**",
        f"- Partial opening-auction buckets: **{partial_counts['EXPECTED_OPENING_AUCTION_BOUNDARY']:,}**",
        f"- Partial closing-auction buckets: **{partial_counts['EXPECTED_CLOSING_AUCTION_BOUNDARY']:,}**",
        f"- Partial continuous-session buckets: **{partial_counts['CONTINUOUS_BAR_MISSING_ONE_M1_CANDLE'] + partial_counts['CONTINUOUS_BAR_SPARSE_M1_ACTIVITY_OR_COVERAGE'] + partial_counts['LATEST_SESSION_CAPTURE_NOT_CLOSED']:,}**",
        f"- Known official closing-auction gaps: **{known_closing:,}**",
        f"- Closing-auction/evening transition gaps: **{known_transition:,}**",
        f"- No-M1 observations inside closing auction: **{gap_counts['NO_M1_CANDLE_REPORTED_DURING_CLOSING_AUCTION']:,}**",
        f"- Unresolved no-M1 observations inside continuous trading: **{unexplained:,}**",
        f"- M5 rows eligible as complete continuous-session historical bars: **{eligible:,}**",
        f"- Capture timestamp (MSK): **{capture_asof.strftime(TIME_FORMAT) if capture_asof else 'UNKNOWN'}** ({capture_source})",
        "",
        "## Session dates",
        "",
        f"- Standard extended-session dates: **{sum(r['session_type'] == 'STANDARD_EXTENDED' for r in calendar_rows)}**",
        f"- Weekend additional-session dates: **{sum(r['session_type'] == 'WEEKEND_DSWD' for r in calendar_rows)}**",
        f"- Holiday additional-session dates: **{sum(r['session_type'] == 'HOLIDAY_DSWD' for r in calendar_rows)}**",
        f"- Official no-trading dates observed in data: **{sum(r['session_type'] == 'NO_TRADING_EXPECTED' for r in calendar_rows)}**",
        f"- Unverified dates: **{sum(r['session_type'] == 'UNVERIFIED_CALENDAR' for r in calendar_rows)}**",
        f"- Latest date capture state: **{calendar_rows[-1]['capture_state'] if calendar_rows else 'NO_DATES'}**",
        "",
        "## Official source references",
        "",
        f"- MOEX trading schedule: {SOURCE_SCHEDULE_URL}",
        f"- MOEX 2025 weekend DSWD calendar: {SOURCE_2025_CALENDAR_URL}",
        f"- MOEX 2025 November trading override (including 1 Nov working Saturday and 22–23 Nov closure): {SOURCE_2025_NOVEMBER_OVERRIDE_URL}",
        f"- MOEX 2025 official holiday calendar: {SOURCE_2025_HOLIDAY_CALENDAR_URL}",
        f"- MOEX 2026 holiday/weekend calendar: {SOURCE_2026_CALENDAR_URL}",
        f"- MOEX 2026 initial weekend schedule: {SOURCE_2026_WEEKEND_BASE_URL}",
        f"- MOEX 2026 weekend schedule revision: {SOURCE_2026_WEEKEND_REVISION_URL}",
        f"- MOEX 2026 May schedule details: {SOURCE_2026_MAY_DETAIL_URL}",
        "",
        "## Per instrument",
        "",
        "| Symbol | M1 | M5 | Eligible total | Morning | Main | Evening | DSWD | Open-auction partial | Close-auction partial | Continuous partial | Known auction gaps | Unresolved intraday gaps |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summaries:
        lines.append(
            f"| {row['symbol']} | {int(row['m1_rows']):,} | {int(row['m5_rows']):,} | "
            f"{int(row['decision_eligible_m5']):,} | {int(row['morning_eligible_m5']):,} | "
            f"{int(row['main_eligible_m5']):,} | {int(row['evening_eligible_m5']):,} | "
            f"{int(row['dswd_eligible_m5']):,} | {int(row['partial_open_auction']):,} | "
            f"{int(row['partial_close_auction']):,} | {int(row['partial_continuous']):,} | "
            f"{int(row['known_auction_related_gaps']):,} | {int(row['unresolved_intraday_gaps']):,} |"
        )
    lines += [
        "",
        "## Rules applied",
        "",
        "**Standard TQBR extended day:** morning opening auction 06:50–06:59 (end determined by the exchange), morning continuous trading from 07:00, main continuous trading through 18:54:59, closing auction 18:55–18:59:30, evening session from 19:00:01 to 23:49:59.",
        "",
        "**Weekend / holiday additional session (ДСВД):** opening auction 09:50–09:59 (end determined by the exchange), continuous trading from 10:00 to 18:59:59. There is no evening session in this DСВД schedule.",
        "",
        "Auction-boundary M5 rows are retained but are marked as not eligible for continuous-session signals. Incomplete M5 bars inside continuous trading are also excluded from decision-eligible bars.",
        "The uploaded Instrument Master is a current snapshot fetched 2026-11-20, not a historical permission timeline. For morning, evening and DSWD phases, a historical M5 bar passes the permission gate only when it contains actual non-synthetic M1 source observations; current master flags are retained for audit but are not projected backwards. The main continuous TQBR session is available by default.",
        "",
        "An M1 timestamp gap within continuous trading is recorded as an absence of a candle. It may reflect no reported trades or a coverage problem; the layer does not call it a feed defect without independent evidence.",
        "",
        "The latest date is marked as open-at-capture when collection completed before the official session close. Complete five-minute bars whose interval ended by the capture timestamp may remain eligible; the in-progress interval and any interval ending after capture are blocked.",
        "",
        "## Output files",
        "",
        "- `alpha_session_calendar_v02.csv` — date-level session calendar and capture state.",
        "- `alpha_multistock_session_m5_overlay_v02.csv` — joinable session/quality overlay for every M5 row; join by `(symbol, datetime)`.",
        "- `alpha_multistock_session_partial_m5_v02.csv` — classified incomplete M5 buckets.",
        "- `alpha_multistock_session_m1_gaps_v02.csv` — classified timestamp gaps.",
        "- `alpha_multistock_session_daily_quality_v02.csv` — symbol/date quality metrics.",
        "- `alpha_multistock_session_quality_summary_v02.csv` — per-symbol summary for the scanner.",
        "- `alpha_session_aware_meta_v021.json` — sources, settings and counts.",
        "",
        "## Limitations",
        "",
        "- Embedded official calendar classification is limited to MOEX's published 2026 weekend and holiday schedule. Other years are marked unverified.",
        "- Security-level morning/evening eligibility can differ. This pilot is for GAZP, LKOH, SBER, OZON and T; expand only after cross-checking each instrument's session flags in the official instrument master.",
        "- `decision_eligible` is a data-quality/session filter, not a buy/sell signal and not an approval to trade.",
        "- Per-security morning/evening/DSWD permissions are read from `alpha_moex_instrument_master_v01.csv`; unknown or negative flags block that session from decision eligibility.",
        "- Existing indicator files were not recalculated with auction bars removed. The future scanner must use this overlay and build/validate its signal series on the intended continuous-session subset.",
        "",
        "No source data was modified. No candles were fabricated. No orders were sent.",
    ]
    return "\n".join(lines) + "\n"


def run_self_test() -> int:
    # 2025 calendar boundary and December exception.
    assert classify_session_date(date(2025, 11, 1))[0] == "STANDARD_EXTENDED"
    assert classify_session_date(date(2025, 11, 4))[0] == "NO_TRADING_EXPECTED"
    assert classify_session_date(date(2025, 11, 22))[0] == "NO_TRADING_EXPECTED"
    assert classify_session_date(date(2025, 11, 23))[0] == "NO_TRADING_EXPECTED"
    assert classify_session_date(date(2025, 11, 29))[0] == "WEEKEND_DSWD"
    assert classify_session_date(date(2025, 12, 6))[0] == "NO_TRADING_EXPECTED"
    assert classify_session_date(date(2025, 12, 13))[0] == "WEEKEND_DSWD"
    assert classify_session_date(date(2025, 12, 31))[0] == "NO_TRADING_EXPECTED"
    # 2026 special dates.
    assert classify_session_date(date(2026, 1, 3))[0] == "NO_TRADING_EXPECTED"
    assert classify_session_date(date(2026, 1, 5))[0] == "STANDARD_EXTENDED"
    assert classify_session_date(date(2026, 1, 8))[1] == "MOEX_OFFICIAL_SPECIAL_TRADING_WORKDAY_2026"
    assert classify_session_date(date(2026, 2, 23))[0] == "HOLIDAY_DSWD"
    assert classify_session_date(date(2026, 3, 9))[0] == "STANDARD_EXTENDED"
    assert classify_session_date(date(2026, 5, 1))[0] == "HOLIDAY_DSWD"
    assert classify_session_date(date(2026, 5, 2))[0] == "WEEKEND_DSWD"
    assert classify_session_date(date(2026, 5, 9))[0] == "NO_TRADING_EXPECTED"
    assert classify_session_date(date(2026, 11, 4))[0] == "HOLIDAY_DSWD"
    assert classify_session_date(date(2026, 11, 21))[0] == "WEEKEND_DSWD"
    assert classify_session_date(date(2026, 11, 22))[0] == "WEEKEND_DSWD"
    assert classify_session_date(date(2027, 1, 4))[0] == "UNVERIFIED_CALENDAR"
    assert classify_phase("NO_TRADING_EXPECTED", datetime(2025, 12, 31, 12, 0)) == "OFFICIAL_NO_TRADING_DATE"
    assert classify_phase("STANDARD_EXTENDED", datetime(2026, 11, 20, 6, 55)) == "OPENING_AUCTION"
    assert classify_phase("STANDARD_EXTENDED", datetime(2026, 11, 20, 18, 55)) == "CLOSING_AUCTION"
    assert classify_phase("STANDARD_EXTENDED", datetime(2026, 11, 20, 19, 0)) == "EVENING_CONTINUOUS_TRADING"
    assert classify_phase("WEEKEND_DSWD", datetime(2026, 11, 21, 9, 55)) == "OPENING_AUCTION"
    assert classify_phase("WEEKEND_DSWD", datetime(2026, 11, 21, 18, 55)) == "DSWD_CONTINUOUS_TRADING"
    assert phase_permission("MORNING_CONTINUOUS_TRADING", {"morning_session_flag": "Y"}, 5)[0] is True
    assert phase_permission("MORNING_CONTINUOUS_TRADING", {"morning_session_flag": "N"}, 0)[0] is False
    assert phase_permission("EVENING_CONTINUOUS_TRADING", {"evening_session_flag": ""}, 5)[0] is True
    assert phase_permission("DSWD_CONTINUOUS_TRADING", {"weekend_session_flag": "N"}, 5)[0] is True
    assert phase_permission("MAIN_CONTINUOUS_TRADING", {}, 0)[0] is True
    assert phase_permission("OFFICIAL_NO_TRADING_DATE", {}, 5)[0] is False
    assert bar_closed_by_capture(datetime(2026, 11, 21, 18, 20), "SESSION_OPEN_AT_CAPTURE", datetime(2026, 11, 21, 18, 28)) is True
    assert bar_closed_by_capture(datetime(2026, 11, 21, 18, 25), "SESSION_OPEN_AT_CAPTURE", datetime(2026, 11, 21, 18, 28)) is False
    gap = {"previous_m1": "2026-11-20 18:54:00", "next_m1": "2026-11-20 18:57:00", "gap_minutes": "3.00"}
    assert classify_gap(gap, "STANDARD_EXTENDED")[0] == "OFFICIAL_CLOSING_AUCTION_START_GAP"
    dswd_gap = {"previous_m1": "2026-11-21 18:56:00", "next_m1": "2026-11-21 18:58:00", "gap_minutes": "2.00"}
    assert classify_gap(dswd_gap, "WEEKEND_DSWD")[0] == "NO_M1_CANDLE_OBSERVED_INSIDE_DSWD_CONTINUOUS_SESSION"
    cross_gap = {"previous_m1": "2026-11-20 23:49:00", "next_m1": "2026-11-21 09:59:00", "gap_minutes": "610.00"}
    assert classify_gap(cross_gap, "STANDARD_EXTENDED")[0] == "CROSS_DATE_SESSION_BOUNDARY"
    print("SELF-TEST PASSED: 2025-2026 MOEX dates, holiday/weekend overrides, session phases, historical M1 permission evidence and gap classification")
    print("No project data was read or modified.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PROJECT ALPHA Session-Aware Data Layer v0.2.1")
    parser.add_argument("--self-test", action="store_true", help="run synthetic local tests only")
    parser.add_argument("--date-key", required=False, help="history dataset key, e.g. 20260825_20261122")
    parser.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS)
    parser.add_argument("--capture-asof", default=None, help="override capture time, ISO local time MSK, e.g. 2026-11-21T18:27:00")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()
    if not args.date_key or not re.fullmatch(r"\d{8}_\d{8}", args.date_key):
        print("ERROR: --date-key is required in YYYYMMDD_YYYYMMDD form")
        return 2
    root = HISTORY_ROOT / args.date_key
    if not root.exists():
        print("ERROR: dataset folder not found:", root)
        return 2

    print("=" * 76)
    print("PROJECT ALPHA — SESSION-AWARE DATA LAYER v0.2.1")
    print("Dataset:", root)
    print("Symbols:", ", ".join(s.upper() for s in args.symbols))
    print("Mode: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS")
    print("=" * 76)
    try:
        result = process_dataset(root, [s.upper() for s in args.symbols], args.capture_asof)
        log("\n--- RESULTS ---")
        log(f"Session dates: {result['calendar_rows']:,}")
        log(f"M5 overlay rows: {result['overlay_rows']:,}")
        log(f"Partial M5 rows classified: {result['partial_rows']:,}")
        log(f"M1 gaps classified: {result['gap_rows']:,}")
        log("Partial classes:")
        for key, value in sorted(result["partial_class_counts"].items()):
            log(f"  {key}: {value:,}")
        log("Gap classes:")
        for key, value in sorted(result["gap_class_counts"].items()):
            log(f"  {key}: {value:,}")
        log("\nPER SYMBOL SUMMARY")
        for row in result["summary"]:
            log(
                f"{row['symbol']}: M5={int(row['m5_rows']):,}; "
                f"decision-eligible={int(row['decision_eligible_m5']):,}; "
                f"opening-auction partial={int(row['partial_open_auction']):,}; "
                f"closing-auction partial={int(row['partial_close_auction']):,}; "
                f"continuous partial={int(row['partial_continuous']):,}; "
                f"unresolved intraday gaps={int(row['unresolved_intraday_gaps']):,}"
            )
        log("\nOUTPUT DIRECTORY: " + str(result["output_dir"]))
        log("STATUS: SESSION-AWARE DATA LAYER COMPLETED")
        log("Source M1/M5/indicator/coverage files were not modified.")
        log("No candles were fabricated. No network requests. No QUIK. No orders.")
        log("=" * 76)
        return 0
    except Exception as exc:
        print("\nSESSION-AWARE ERROR:", type(exc).__name__, str(exc))
        print("Source data was not modified. No network or trading operations were performed.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
