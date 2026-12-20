#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PROJECT ALPHA — CORE39 Session-Aware Coverage v0.3

Reads Coverage Classification v0.2 outputs and adds an exchange-session layer
using the MOEX 2026 calendar applicable to 2026-08-25 .. 2026-11-22.

Read-only with respect to v0.2 inputs. No network, QUIK, or orders.
Uses only Python standard library.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

VERSION = "0.3"
DEFAULT_HISTORY_DIR = Path(
    r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122"
)
INPUT_DIR_NAME = "coverage_classification_v02"
OUTPUT_DIR_NAME = "coverage_session_aware_v03"

DATE_FROM = date(2026, 8, 25)
DATE_TILL = date(2026, 11, 22)

# MOEX 2026 stock-market calendar exceptions in this data window.
# These are official MOEX dates, not inferred from the user's candle series.
NO_WEEKEND_SESSION_DATES = {
    date(2026, 9, 12), date(2026, 9, 13),
    date(2026, 10, 24), date(2026, 10, 25),
}
HOLIDAY_DSVS_DATES = {
    date(2026, 11, 4),
}
MOEX_SOURCES = {
    "equity_schedule": "https://www.moex.com/a1684",
    "weekend_2026_calendar": "https://www.moex.com/n95564",
    "weekend_calendar_update_2026": "https://www.moex.com/n103931",
    "november_2026_schedule": "https://www.moex.com/n104837",
    "november_4_2026_special_session": "https://www.moex.com/n105655",
    "weekend_session_schedule": "https://www.moex.com/a8920",
}

GAP_INPUT = "m1_gaps_detail_classified_v02.csv"
PARTIAL_INPUT = "partial_m5_detail_classified_v02.csv"
PROFILE_INPUT = "daily_session_edge_profile_v02.csv"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_semicolon_csv(path: Path) -> Tuple[List[str], List[Dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        if not reader.fieldnames:
            raise ValueError(f"CSV header missing: {path}")
        rows = list(reader)
        return list(reader.fieldnames), rows


def write_semicolon_csv(path: Path, fieldnames: List[str], rows: Iterable[Dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def parse_dt(value: str) -> datetime:
    return datetime.strptime(value.strip(), "%Y-%m-%d %H:%M:%S")


def parse_date(value: str) -> date:
    return date.fromisoformat(value.strip())


def calendar_type(d: date) -> str:
    if d in HOLIDAY_DSVS_DATES:
        return "HOLIDAY_DSVS"
    if d.weekday() >= 5:
        if d in NO_WEEKEND_SESSION_DATES:
            return "CLOSED_NO_SESSION"
        return "WEEKEND_DSVS"
    return "WEEKDAY_NORMAL"


def next_monday(d: date) -> date:
    # Additional weekend sessions are assigned to the next Monday trading day.
    return d + timedelta(days=(7 - d.weekday()) % 7 or 7)


def exchange_trading_date(d: date) -> str:
    kind = calendar_type(d)
    if kind == "HOLIDAY_DSVS":
        return "2026-11-05"
    if kind == "WEEKEND_DSVS":
        return next_monday(d).isoformat()
    if kind == "CLOSED_NO_SESSION":
        return ""
    return d.isoformat()


def phase_for_minute(d: date, minute_of_day: int) -> str:
    kind = calendar_type(d)

    if kind in ("WEEKEND_DSVS", "HOLIDAY_DSVS"):
        if 9 * 60 + 50 <= minute_of_day <= 9 * 60 + 59:
            return "DSVS_OPENING_AUCTION"
        if 10 * 60 <= minute_of_day <= 18 * 60 + 59:
            return "DSVS_CONTINUOUS_TRADING"
        return "OUTSIDE_DSVS"

    if kind == "WEEKDAY_NORMAL":
        if 6 * 60 + 50 <= minute_of_day <= 6 * 60 + 59:
            return "WEEKDAY_MORNING_OPENING_AUCTION"
        if 7 * 60 <= minute_of_day <= 9 * 60 + 49:
            return "WEEKDAY_MORNING_TRADING_WINDOW"
        if 9 * 60 + 50 <= minute_of_day <= 18 * 60 + 54:
            return "WEEKDAY_MAIN_TRADING_WINDOW"
        if 18 * 60 + 55 <= minute_of_day <= 18 * 60 + 59:
            return "WEEKDAY_CLOSING_AUCTION"
        if 19 * 60 <= minute_of_day <= 23 * 60 + 49:
            return "WEEKDAY_EVENING_SESSION"
        return "OUTSIDE_WEEKDAY_SESSION"

    return "NO_SESSION"


ACTIVE_PHASES = {
    "WEEKDAY_MORNING_TRADING_WINDOW",
    "WEEKDAY_MAIN_TRADING_WINDOW",
    "WEEKDAY_EVENING_SESSION",
    "DSVS_CONTINUOUS_TRADING",
}


def missing_minutes_between(previous: datetime, following: datetime) -> List[int]:
    out: List[int] = []
    cursor = previous + timedelta(minutes=1)
    while cursor < following:
        out.append(cursor.hour * 60 + cursor.minute)
        cursor += timedelta(minutes=1)
    return out


def classify_gap(previous: datetime, following: datetime, scope: str) -> str:
    if scope != "SAME_DATE" or previous.date() != following.date():
        return "CROSS_DATE_SESSION_TRANSITION"

    d = previous.date()
    phases = [phase_for_minute(d, m) for m in missing_minutes_between(previous, following)]
    phase_set = set(phases)

    if phase_set == {"WEEKDAY_CLOSING_AUCTION"}:
        return "CLOSING_AUCTION_WINDOW"
    if phase_set == {"WEEKDAY_MORNING_OPENING_AUCTION"} or phase_set == {"DSVS_OPENING_AUCTION"}:
        return "OPENING_AUCTION_WINDOW"
    if "WEEKDAY_CLOSING_AUCTION" in phase_set and any(p in ACTIVE_PHASES for p in phase_set):
        return "CROSSES_CLOSING_AUCTION_AND_ACTIVE"
    if any(p in ACTIVE_PHASES for p in phase_set):
        return "ACTIVE_SESSION_NO_M1_BAR"
    return "OUTSIDE_SCHEDULED_SESSION_OR_UNCLASSIFIED"


def classify_partial(row: Dict[str, str]) -> Tuple[str, str, str]:
    d = parse_date(row["date"])
    dt_value = parse_dt(row["datetime"])
    minute = dt_value.hour * 60 + dt_value.minute
    kind = calendar_type(d)
    edge = row["edge_position"]

    if kind == "CLOSED_NO_SESSION":
        return kind, exchange_trading_date(d), "DATA_ON_CLOSED_DATE"

    if kind in ("WEEKEND_DSVS", "HOLIDAY_DSVS"):
        if 9 * 60 + 50 <= minute <= 9 * 60 + 59:
            label = "DSVS_OPENING_AUCTION_PARTIAL"
        elif edge == "LAST_M5_OF_DAY":
            label = "DSVS_SESSION_END_PARTIAL"
        elif edge == "FIRST_M5_OF_DAY":
            label = "DSVS_FIRST_BAR_AFTER_OPENING_AUCTION_PARTIAL"
        else:
            label = "DSVS_ACTIVE_SESSION_PARTIAL"
        return kind, exchange_trading_date(d), label

    if 6 * 60 + 50 <= minute <= 6 * 60 + 59:
        label = "WEEKDAY_MORNING_OPENING_AUCTION_PARTIAL"
    elif 18 * 60 + 55 <= minute <= 18 * 60 + 59:
        label = "WEEKDAY_CLOSING_AUCTION_PARTIAL"
    elif edge == "LAST_M5_OF_DAY":
        label = "WEEKDAY_SESSION_END_PARTIAL"
    elif edge == "FIRST_M5_OF_DAY":
        label = "WEEKDAY_FIRST_BAR_AFTER_OPENING_AUCTION_OR_LATE_FIRST_TRADE"
    else:
        label = "WEEKDAY_ACTIVE_SESSION_PARTIAL"
    return kind, exchange_trading_date(d), label


def build_calendar_rows() -> List[Dict[str, object]]:
    rows = []
    d = DATE_FROM
    while d <= DATE_TILL:
        kind = calendar_type(d)
        if kind == "WEEKDAY_NORMAL":
            schedule = "Weekday: morning session window; main session; closing auction; evening session"
        elif kind == "WEEKEND_DSVS":
            schedule = "DSVS: opening auction 09:50-09:59; continuous trading 10:00-18:59"
        elif kind == "HOLIDAY_DSVS":
            schedule = "Holiday DSVS 09:50-18:59; assigned to 2026-11-05 trading day"
        else:
            schedule = "No weekend additional session"
        rows.append({
            "calendar_date": d.isoformat(),
            "weekday": d.strftime("%A"),
            "calendar_type": kind,
            "exchange_trading_date": exchange_trading_date(d),
            "session_schedule": schedule,
        })
        d += timedelta(days=1)
    return rows


def pct(n: int, denom: int) -> float:
    return round(100.0 * n / denom, 4) if denom else 0.0


def run(history_dir: Path) -> Dict[str, object]:
    input_dir = history_dir / INPUT_DIR_NAME
    output_dir = history_dir / OUTPUT_DIR_NAME

    input_paths = {
        "gaps": input_dir / GAP_INPUT,
        "partials": input_dir / PARTIAL_INPUT,
        "profile": input_dir / PROFILE_INPUT,
    }
    for key, path in input_paths.items():
        if not path.exists():
            raise FileNotFoundError(f"Required v0.2 input not found ({key}): {path}")

    hashes_before = {key: sha256_file(path) for key, path in input_paths.items()}
    gap_fields, gap_rows = read_semicolon_csv(input_paths["gaps"])
    partial_fields, partial_rows = read_semicolon_csv(input_paths["partials"])
    profile_fields, profile_rows = read_semicolon_csv(input_paths["profile"])

    # Session-aware M1 gaps.
    gap_out_fields = gap_fields + [
        "calendar_type", "previous_exchange_trading_date", "next_exchange_trading_date",
        "previous_session_phase", "next_session_phase", "session_aware_class",
        "cause_status",
    ]
    gap_out: List[Dict[str, object]] = []
    gap_class_counts = Counter()
    gap_missing_by_class = Counter()
    gap_by_symbol: Dict[str, Counter] = defaultdict(Counter)
    review_candidates: List[Dict[str, object]] = []

    for row in gap_rows:
        previous = parse_dt(row["previous_m1"])
        following = parse_dt(row["next_m1"])
        prev_day, next_day = previous.date(), following.date()
        prev_kind, next_kind = calendar_type(prev_day), calendar_type(next_day)
        prev_phase = phase_for_minute(prev_day, previous.hour * 60 + previous.minute)
        next_phase = phase_for_minute(next_day, following.hour * 60 + following.minute)
        cls = classify_gap(previous, following, row["gap_scope"])

        item = dict(row)
        item.update({
            "calendar_type": prev_kind if prev_day == next_day else f"{prev_kind}->{next_kind}",
            "previous_exchange_trading_date": exchange_trading_date(prev_day),
            "next_exchange_trading_date": exchange_trading_date(next_day),
            "previous_session_phase": prev_phase,
            "next_session_phase": next_phase,
            "session_aware_class": cls,
            "cause_status": "UNRESOLVED_FROM_CANDLE_ARCHIVE",
        })
        gap_out.append(item)
        gap_class_counts[cls] += 1
        if cls != "CROSS_DATE_SESSION_TRANSITION":
            try:
                missing_n = int(float(row["missing_minute_slots_observed"]))
            except (TypeError, ValueError):
                missing_n = 0
            gap_missing_by_class[cls] += missing_n
            gap_by_symbol[row["symbol"]][f"gaps_{cls}"] += 1
            gap_by_symbol[row["symbol"]]["same_date_gaps"] += 1
            if missing_n >= 5:
                gap_by_symbol[row["symbol"]]["gaps_5plus"] += 1
            if missing_n >= 15:
                gap_by_symbol[row["symbol"]]["gaps_15plus"] += 1
                if cls == "ACTIVE_SESSION_NO_M1_BAR":
                    review_candidates.append(item)
            elif missing_n >= 5 and cls == "ACTIVE_SESSION_NO_M1_BAR":
                review_candidates.append(item)
        else:
            gap_by_symbol[row["symbol"]]["cross_date_gaps"] += 1

    gap_out.sort(key=lambda r: (r["symbol"], r["previous_m1"]))
    write_semicolon_csv(
        output_dir / "m1_gaps_session_aware_v03.csv",
        gap_out_fields,
        gap_out,
    )

    # Session-aware partial M5 bars.
    partial_out_fields = partial_fields + [
        "calendar_type", "exchange_trading_date", "session_aware_class",
        "cause_status",
    ]
    partial_out: List[Dict[str, object]] = []
    partial_class_counts = Counter()
    partial_by_symbol: Dict[str, Counter] = defaultdict(Counter)

    for row in partial_rows:
        kind, trading_date, cls = classify_partial(row)
        item = dict(row)
        item.update({
            "calendar_type": kind,
            "exchange_trading_date": trading_date,
            "session_aware_class": cls,
            "cause_status": "INCOMPLETE_M1_BUCKET_CAUSE_UNRESOLVED",
        })
        partial_out.append(item)
        partial_class_counts[cls] += 1
        partial_by_symbol[row["symbol"]][cls] += 1
        partial_by_symbol[row["symbol"]]["partial_total"] += 1

    partial_out.sort(key=lambda r: (r["symbol"], r["datetime"]))
    write_semicolon_csv(
        output_dir / "partial_m5_session_aware_v03.csv",
        partial_out_fields,
        partial_out,
    )

    # Exchange calendar covering the full requested data period.
    calendar_rows = build_calendar_rows()
    write_semicolon_csv(
        output_dir / "moex_session_calendar_20260825_20261122_v03.csv",
        list(calendar_rows[0].keys()),
        calendar_rows,
    )

    # Gap summary.
    gap_summary_rows = []
    gap_total = len(gap_out)
    for cls, n in sorted(gap_class_counts.items()):
        gap_summary_rows.append({
            "session_aware_class": cls,
            "records": n,
            "share_pct": pct(n, gap_total),
            "missing_minute_slots_total": gap_missing_by_class.get(cls, 0),
        })
    write_semicolon_csv(
        output_dir / "m1_gaps_by_session_class_v03.csv",
        ["session_aware_class", "records", "share_pct", "missing_minute_slots_total"],
        gap_summary_rows,
    )

    # Partial summary.
    partial_total = len(partial_out)
    partial_summary_rows = [
        {
            "session_aware_class": cls,
            "records": n,
            "share_pct": pct(n, partial_total),
        }
        for cls, n in sorted(partial_class_counts.items())
    ]
    write_semicolon_csv(
        output_dir / "partial_m5_by_session_class_v03.csv",
        ["session_aware_class", "records", "share_pct"],
        partial_summary_rows,
    )

    # Session-type summary by date class.
    date_class_counts = Counter(row["calendar_type"] for row in partial_out)
    gap_date_class_counts = Counter(row["calendar_type"] for row in gap_out)
    combined_types = sorted(set(date_class_counts) | set(gap_date_class_counts))
    session_type_rows = []
    for kind in combined_types:
        session_type_rows.append({
            "calendar_type": kind,
            "partial_m5_records": date_class_counts.get(kind, 0),
            "m1_gap_records": gap_date_class_counts.get(kind, 0),
        })
    write_semicolon_csv(
        output_dir / "coverage_by_calendar_type_v03.csv",
        ["calendar_type", "partial_m5_records", "m1_gap_records"],
        session_type_rows,
    )

    # Per-symbol quality table: includes baseline M5 rows from v0.2 edge profile.
    profile_by_symbol = {row["symbol"]: row for row in profile_rows}
    symbols = sorted(set(profile_by_symbol) | set(partial_by_symbol) | set(gap_by_symbol))
    symbol_summary = []
    for symbol in symbols:
        profile = profile_by_symbol.get(symbol, {})
        p = partial_by_symbol.get(symbol, Counter())
        g = gap_by_symbol.get(symbol, Counter())
        partial_count = int(p.get("partial_total", 0))
        total_m5 = int(float(profile.get("total_m5_rows", "0") or 0))
        symbol_summary.append({
            "symbol": symbol,
            "m5_rows": total_m5,
            "partial_m5": partial_count,
            "partial_m5_pct": pct(partial_count, total_m5),
            "weekday_open_auction_partial": p.get("WEEKDAY_MORNING_OPEN_AUCTION_PARTIAL", 0),
            "dsvs_open_auction_partial": p.get("DSVS_OPENING_AUCTION_PARTIAL", 0),
            "weekday_close_auction_partial": p.get("WEEKDAY_CLOSING_AUCTION_PARTIAL", 0),
            "weekday_active_session_partial": p.get("WEEKDAY_ACTIVE_SESSION_PARTIAL", 0),
            "dsvs_active_session_partial": p.get("DSVS_ACTIVE_SESSION_PARTIAL", 0),
            "weekday_session_end_partial": p.get("WEEKDAY_SESSION_END_PARTIAL", 0),
            "dsvs_session_end_partial": p.get("DSVS_SESSION_END_PARTIAL", 0),
            "same_date_gap_records": g.get("same_date_gaps", 0),
            "active_session_gap_records": g.get("gaps_ACTIVE_SESSION_NO_M1_BAR", 0),
            "same_date_gaps_5plus_missing_m1": g.get("gaps_5plus", 0),
            "same_date_gaps_15plus_missing_m1": g.get("gaps_15plus", 0),
            "cross_date_gap_records": g.get("cross_date_gaps", 0),
        })
    symbol_summary.sort(key=lambda r: (-float(r["partial_m5_pct"]), r["symbol"]))
    write_semicolon_csv(
        output_dir / "symbol_session_aware_quality_v03.csv",
        list(symbol_summary[0].keys()) if symbol_summary else [],
        symbol_summary,
    )

    # Long active-session gaps, sorted by missing slots then elapsed duration.
    review_candidates.sort(
        key=lambda r: (
            -int(float(r["missing_minute_slots_observed"])),
            -float(r["gap_minutes"]),
            r["symbol"],
            r["previous_m1"],
        )
    )
    review_queue = review_candidates[:500]
    if review_queue:
        review_fields = list(review_queue[0].keys())
    else:
        review_fields = gap_out_fields
    write_semicolon_csv(
        output_dir / "m1_active_session_gap_review_top500_v03.csv",
        review_fields,
        review_queue,
    )

    hashes_after = {key: sha256_file(path) for key, path in input_paths.items()}
    source_unchanged = hashes_before == hashes_after

    calendar_counts = Counter(row["calendar_type"] for row in calendar_rows)
    symbols_seen = sorted({row["symbol"] for row in gap_rows} | {row["symbol"] for row in partial_rows})
    meta = {
        "version": VERSION,
        "history_dir": str(history_dir),
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "date_from": DATE_FROM.isoformat(),
        "date_till": DATE_TILL.isoformat(),
        "calendar_days": len(calendar_rows),
        "calendar_type_counts": dict(calendar_counts),
        "symbol_count": len(symbols_seen),
        "symbols": symbols_seen,
        "partial_m5_rows": len(partial_out),
        "m1_gap_rows": len(gap_out),
        "m1_gap_session_class_counts": dict(gap_class_counts),
        "partial_m5_session_class_counts": dict(partial_class_counts),
        "active_session_gap_review_queue_rows": len(review_queue),
        "review_queue_filter": "ACTIVE_SESSION_NO_M1_BAR with >=5 absent M1 minute slots; top 500 sorted by absent slots then elapsed gap",
        "source_sha256_before": hashes_before,
        "source_sha256_after": hashes_after,
        "source_unchanged": source_unchanged,
        "network_access": False,
        "quik_connection": False,
        "orders_sent": False,
        "causes_confirmed": False,
        "official_sources": MOEX_SOURCES,
        "important_caveat": "A missing M1 candle does not establish a feed omission. It may reflect no trade, auction/session structure, instrument eligibility, halt, or a data issue. Verify with trades/quotes or another independent source.",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "alpha_multistock_session_aware_coverage_meta_v03.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    readme = f"""# CORE39 Session-Aware Coverage v0.3

## Result
- Symbols: {len(symbols_seen)}
- Partial M5 records: {len(partial_out):,}
- M1 gap records: {len(gap_out):,}
- Review queue: {len(review_queue):,}
- Source input SHA256 unchanged: {source_unchanged}

## Classification meaning
This stage overlays the official MOEX session/calendar structure on Coverage Classification v0.2.
It separates weekday opening/closing auction windows, ordinary weekday sessions, weekend DSVS
sessions and the 4 November 2026 holiday DSVS. It does **not** determine whether a missing candle
was caused by no trades or by a data-feed omission.

## Calendar assumptions
- 2026-09-12, 2026-09-13, 2026-10-24 and 2026-10-25: no weekend additional session.
- Other Saturdays/Sundays inside the target range: weekend DSVS.
- 2026-11-04: holiday DSVS, assigned to exchange trading date 2026-11-05.
- Weekend DSVS dates are assigned to the following Monday exchange trading date.
- Weekday opening auction: 06:50-06:59; weekday morning trading window: 07:00-09:49;
  main trading window: 09:50-18:54; closing auction: 18:55-18:59; evening: 19:00-23:49.
- Weekend/holiday DSVS opening auction: 09:50-09:59; continuous session: 10:00-18:59.

Morning-session eligibility can be instrument-specific. The session phase is a time-window
classification; per-instrument market-mode eligibility must be separately confirmed before a
final execution policy is adopted.

## Safety
- Inputs under `coverage_classification_v02` are read-only.
- No network, QUIK, or order calls.
- No candles are synthesized, forward-filled, or interpolated.
- `STATUS: PASS` is structural/session-calendar reconciliation only, not strategy validation.

## Official MOEX sources
"""
    for label, url in MOEX_SOURCES.items():
        readme += f"- {label}: {url}\\n"
    (output_dir / "README_SESSION_AWARE_V03.md").write_text(readme, encoding="utf-8")

    if not source_unchanged:
        raise RuntimeError("Source hash changed during processing.")

    print("\\n========== SESSION-AWARE COVERAGE V0.3 ==========")
    print(f"Symbols: {len(symbols_seen)}")
    print(f"Calendar dates: {len(calendar_rows)}; active: {len(calendar_rows) - calendar_counts.get('CLOSED_NO_SESSION', 0)}; closed: {calendar_counts.get('CLOSED_NO_SESSION', 0)}")
    print(f"Partial M5: {len(partial_out):,}")
    print(f"M1 gaps: {len(gap_out):,}")
    print("M1 gap classes:")
    for cls, n in sorted(gap_class_counts.items()):
        print(f"  {cls}: {n:,}")
    print("Partial M5 classes:")
    for cls, n in sorted(partial_class_counts.items()):
        print(f"  {cls}: {n:,}")
    print(f"Active-session review queue (>=5 missing M1): {len(review_queue):,} (saved top 500)")
    print(f"Source SHA256 unchanged: {source_unchanged}")
    print(f"Output: {output_dir}")
    print("STATUS: SESSION-AWARE COVERAGE V0.3 COMPLETED")
    print("No network/QUIK connection. No orders sent.")
    return meta


def self_test() -> None:
    # Calendar date/session checks grounded in MOEX's 2026 official calendar.
    assert calendar_type(date(2026, 9, 12)) == "CLOSED_NO_SESSION"
    assert calendar_type(date(2026, 10, 25)) == "CLOSED_NO_SESSION"
    assert calendar_type(date(2026, 10, 3)) == "WEEKEND_DSVS"
    assert calendar_type(date(2026, 11, 4)) == "HOLIDAY_DSVS"
    assert exchange_trading_date(date(2026, 11, 4)) == "2026-11-05"
    assert exchange_trading_date(date(2026, 9, 19)) == "2026-09-21"
    assert phase_for_minute(date(2026, 9, 1), 18 * 60 + 56) == "WEEKDAY_CLOSING_AUCTION"
    assert phase_for_minute(date(2026, 9, 19), 18 * 60 + 56) == "DSVS_CONTINUOUS_TRADING"
    assert phase_for_minute(date(2026, 11, 4), 9 * 60 + 55) == "DSVS_OPENING_AUCTION"
    assert phase_for_minute(date(2026, 9, 1), 6 * 60 + 59) == "WEEKDAY_MORNING_OPENING_AUCTION"
    assert classify_gap(
        datetime(2026, 9, 1, 18, 54), datetime(2026, 9, 1, 18, 57), "SAME_DATE"
    ) == "CLOSING_AUCTION_WINDOW"
    assert classify_gap(
        datetime(2026, 9, 19, 14, 17), datetime(2026, 9, 19, 14, 33), "SAME_DATE"
    ) == "ACTIVE_SESSION_NO_M1_BAR"
    assert classify_gap(
        datetime(2026, 9, 11, 23, 49), datetime(2026, 9, 14, 6, 59), "CROSS_DATE"
    ) == "CROSS_DATE_SESSION_TRANSITION"
    rows = build_calendar_rows()
    counts = Counter(r["calendar_type"] for r in rows)
    assert len(rows) == 90
    assert counts["CLOSED_NO_SESSION"] == 4
    assert sum(v for k, v in counts.items() if k != "CLOSED_NO_SESSION") == 86
    print("SELF-TEST: PASSED")
    print("No files read or written.")


def main() -> int:
    parser = argparse.ArgumentParser(description="PROJECT ALPHA Session-Aware Coverage v0.3")
    parser.add_argument("--history-dir", type=Path, default=DEFAULT_HISTORY_DIR)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    try:
        if args.self_test:
            self_test()
            return 0
        run(args.history_dir)
        return 0
    except Exception as exc:
        print(f"FATAL ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
