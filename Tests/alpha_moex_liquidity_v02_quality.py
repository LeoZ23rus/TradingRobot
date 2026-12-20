#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent quality audit for PROJECT ALPHA Liquidity Recalculation v0.2."""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PYTHON_DIR = ROOT / "Python"
if str(PYTHON_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_DIR))
import alpha_moex_liquidity_v02 as calc  # noqa: E402

DATA = ROOT / "TradingRobotData"
SOURCE_SUMMARY = DATA / "alpha_moex_liquidity_v01.csv"
SOURCE_CANDLES = DATA / "alpha_moex_liquidity_candles_v01.csv"
SUMMARY_IN = DATA / "alpha_moex_liquidity_v02.csv"
CALENDAR_IN = DATA / "alpha_moex_liquidity_calendar_v02.csv"
META_IN = DATA / "alpha_moex_liquidity_v02_meta.json"


def read_csv(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        return list(reader), list(reader.fieldnames or [])


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def close_enough(a: Any, b: Any, rel: float = 1e-7, abs_tol: float = 1e-5) -> bool:
    aa, bb = calc.parse_number(a), calc.parse_number(b)
    if aa is None or bb is None:
        return aa is None and bb is None
    return math.isclose(aa, bb, rel_tol=rel, abs_tol=abs_tol)


def independently_metrics(secid: str, candles: list[dict[str, str]], session_dates: list[str], source_api_error: bool = False) -> dict[str, Any]:
    by_date = {r["candle_date"]: r for r in candles}
    vals = {d: float(r["value_rub"]) for d, r in by_date.items()}
    vols = {d: float(r["volume_shares"]) for d, r in by_date.items()}
    calendar_vals = [vals.get(d, 0.0) for d in session_dates]
    calendar_vols = [vols.get(d, 0.0) for d in session_dates]
    positive_vals = [v for v in vals.values() if v > 0]
    positive_vols = [vols[d] for d, v in vals.items() if v > 0 and vols[d] > 0]
    active_ranges = [float(r["intraday_range_pct"]) for r in candles if r.get("intraday_range_pct", "")]
    ordered_dates = sorted(by_date)
    trailing = 0
    for d in reversed(session_dates):
        if d in by_date:
            break
        trailing += 1
    longest = max_run = 0
    for d in session_dates:
        if d not in by_date:
            max_run += 1
            longest = max(longest, max_run)
        else:
            max_run = 0
    latest = by_date[ordered_dates[-1]] if ordered_dates else {}
    return {
        "candle_count": len(candles),
        "no_candle_sessions": len(session_dates) - len(candles),
        "candle_coverage_pct": len(candles) / len(session_dates) * 100,
        "active_turnover_sessions": len(positive_vals),
        "active_session_pct": (len(positive_vals) / len(session_dates) * 100) if not source_api_error else None,
        "explicit_zero_turnover_candle_count": sum(v == 0 for v in vals.values()),
        "trailing_no_candle_sessions": trailing,
        "longest_no_candle_streak": longest,
        "observed_turnover_total_rub": math.fsum(vals.values()),
        "avg_turnover_per_calendar_session_rub": (math.fsum(calendar_vals) / len(session_dates)) if not source_api_error else None,
        "avg_turnover_per_observed_candle_rub": math.fsum(vals.values()) / len(candles) if candles else None,
        "median_turnover_per_calendar_session_rub": statistics.median(calendar_vals) if not source_api_error else None,
        "p25_turnover_per_calendar_session_rub": calc.percentile(calendar_vals, .25) if not source_api_error else None,
        "p75_turnover_per_calendar_session_rub": calc.percentile(calendar_vals, .75) if not source_api_error else None,
        "median_active_turnover_rub": statistics.median(positive_vals) if positive_vals else None,
        "p25_active_turnover_rub": calc.percentile(positive_vals, .25),
        "p75_active_turnover_rub": calc.percentile(positive_vals, .75),
        "max_active_turnover_rub": max(positive_vals) if positive_vals else None,
        "avg_volume_per_calendar_session_shares": (math.fsum(calendar_vols) / len(session_dates)) if not source_api_error else None,
        "median_active_volume_shares": statistics.median(positive_vols) if positive_vols else None,
        "median_intraday_range_pct": statistics.median(active_ranges) if active_ranges else None,
        "latest_candle_date": ordered_dates[-1] if ordered_dates else "",
        "latest_close": latest.get("close") if latest else None,
        "latest_turnover_rub": latest.get("value_rub") if latest else None,
        "latest_volume_shares": latest.get("volume_shares") if latest else None,
    }


def validate(summary_source: list[dict[str, str]], candles_source: list[dict[str, str]],
             rows: list[dict[str, str]], calendar_rows: list[dict[str, str]],
             meta: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    expected_ids = {r["secid"].strip().upper() for r in summary_source}
    output_ids = [r.get("secid", "").strip().upper() for r in rows]
    if len(output_ids) != len(set(output_ids)):
        errors.append("Duplicate SECID in v0.2 summary")
    if set(output_ids) != expected_ids:
        errors.append(f"Candidate coverage mismatch: missing={len(expected_ids-set(output_ids))}, extra={len(set(output_ids)-expected_ids)}")

    raw_by_id: dict[str, list[dict[str, str]]] = defaultdict(list)
    raw_seen: set[tuple[str, str]] = set()
    union_dates: set[str] = set()
    for r in candles_source:
        sid = r.get("secid", "").strip().upper()
        d = r.get("candle_date", "").strip()
        if sid not in expected_ids:
            errors.append(f"Unexpected raw candle SECID: {sid}")
        if (sid, d) in raw_seen:
            errors.append(f"Duplicate raw candle: {sid}/{d}")
        raw_seen.add((sid, d)); raw_by_id[sid].append(r); union_dates.add(d)

    if calc.REFERENCE_SECID not in raw_by_id:
        errors.append("SBER reference candles absent")
        session_dates: list[str] = []
    else:
        session_dates = sorted({r["candle_date"] for r in raw_by_id[calc.REFERENCE_SECID]})
        if any(r.get("boardid", "").strip().upper() != calc.REFERENCE_BOARD for r in raw_by_id[calc.REFERENCE_SECID]):
            errors.append("SBER reference board is not consistently TQBR")
        if set(session_dates) != union_dates:
            errors.append("SBER session calendar does not match raw candle date union")
    calendar_dates = [r.get("session_date", "").strip() for r in calendar_rows]
    if calendar_dates != session_dates:
        errors.append("Calendar CSV dates differ from SBER reference dates")
    if len(calendar_dates) != len(set(calendar_dates)):
        errors.append("Duplicate session date in calendar CSV")
    if meta.get("reference_calendar", {}).get("session_count") != len(session_dates):
        errors.append("Metadata session count mismatch")
    if int(meta.get("candidate_count", -1)) != len(expected_ids):
        errors.append("Metadata candidate count mismatch")
    if int(meta.get("raw_candle_count", -1)) != len(candles_source):
        errors.append("Metadata raw candle count mismatch")

    by_id = {r.get("secid", "").strip().upper(): r for r in rows}
    for sid, row in by_id.items():
        raw = raw_by_id.get(sid, [])
        source_row = next((x for x in summary_source if x.get("secid", "").strip().upper() == sid), {})
        source_api_error = (source_row.get("data_status", "").upper() == "API_ERROR" or bool((source_row.get("api_error") or "").strip()))
        expected = independently_metrics(sid, raw, session_dates, source_api_error) if session_dates else {}
        for key, value in expected.items():
            if key in {"latest_candle_date"}:
                if (row.get(key) or "") != value:
                    errors.append(f"{sid}: {key} mismatch")
            elif not close_enough(row.get(key), value):
                errors.append(f"{sid}: {key} mismatch")
        if row.get("calendar_session_count") != str(len(session_dates)):
            errors.append(f"{sid}: calendar_session_count mismatch")
        if row.get("strategy_eligibility") != "NOT_APPROVED":
            errors.append(f"{sid}: strategy eligibility changed")
        source_status = (row.get("source_v01_data_status") or "").upper()
        if source_status == "API_ERROR":
            warnings.append(f"{sid}: API_ERROR inherited from v0.1 source")
        if len(raw) == 0:
            warnings.append(f"{sid}: NO_CANDLES_IN_WINDOW")
        elif len(raw) < len(session_dates):
            warnings.append(f"{sid}: {len(session_dates)-len(raw)} no-candle sessions")
        if row.get("activity_status_v02") == "NO_CANDLE_ON_LATEST_SESSION":
            warnings.append(f"{sid}: no candle on latest session")

    # Ensure daily counts never exceed candidates and summed daily rows equal raw file rows.
    total_calendar_rows = 0
    for r in calendar_rows:
        try:
            n = int(r.get("instruments_with_candle") or -1)
            missing = int(r.get("instruments_without_candle") or -1)
            candle_n = int(r.get("instrument_candles") or -1)
        except ValueError:
            errors.append(f"Invalid calendar counts for {r.get('session_date')}"); continue
        if n < 0 or missing < 0 or n + missing != len(expected_ids) or candle_n != n:
            errors.append(f"Calendar coverage count mismatch for {r.get('session_date')}")
        total_calendar_rows += candle_n
    if total_calendar_rows != len(candles_source):
        errors.append("Calendar row totals do not equal raw candle count")
    return {"errors": errors, "warnings": warnings, "candidate_count": len(expected_ids),
            "output_count": len(rows), "session_count": len(session_dates),
            "raw_candle_count": len(candles_source)}


def self_test() -> int:
    dates = ["2026-11-18", "2026-11-19", "2026-11-20"]
    sample = [
        {"secid": "SBER", "candle_date": dates[0], "value_rub": "100", "volume_shares": "10", "intraday_range_pct": "1"},
        {"secid": "SBER", "candle_date": dates[1], "value_rub": "200", "volume_shares": "20", "intraday_range_pct": "1"},
    ]
    m = independently_metrics("SBER", sample, dates)
    tests = [
        ("MISSING_SESSION_ZEROED_IN_CALENDAR_AVG", close_enough(m["avg_turnover_per_calendar_session_rub"], 100)),
        ("AVERAGE_PER_OBSERVED_CANDLE_SEPARATE", close_enough(m["avg_turnover_per_observed_candle_rub"], 150)),
        ("MISSING_SESSION_COUNTED", m["no_candle_sessions"] == 1),
        ("ACTIVE_SESSION_PCT", close_enough(m["active_session_pct"], 200/3*1)),
        ("TRAILING_NO_CANDLE_STREAK", m["trailing_no_candle_sessions"] == 1),
        ("ZERO_TURNOVER_CANDLE_DISTINCT_FROM_MISSING", m["explicit_zero_turnover_candle_count"] == 0),
    ]
    empty = independently_metrics("EMPTY", [], dates)
    tests.extend([
        ("EMPTY_SERIES_CALENDAR_AVG_ZERO", close_enough(empty["avg_turnover_per_calendar_session_rub"], 0)),
        ("EMPTY_SERIES_ALL_SESSIONS_MISSING", empty["no_candle_sessions"] == 3),
        ("EMPTY_SERIES_LONGEST_GAP", empty["longest_no_candle_streak"] == 3),
    ])
    print("=" * 72); print("PROJECT ALPHA — LIQUIDITY QUALITY SELF-TEST"); print("=" * 72)
    errors = 0
    for name, ok in tests:
        print(f"{name}: {'PASS' if ok else 'FAIL'}"); errors += 0 if ok else 1
    print("Total tests:", len(tests)); print("Total test errors:", errors)
    print("STATUS:", "SELF-TEST PASSED" if not errors else "SELF-TEST FAILED")
    return 0 if not errors else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Independent QA for MOEX Liquidity v0.2")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    for p in (SOURCE_SUMMARY, SOURCE_CANDLES, SUMMARY_IN, CALENDAR_IN, META_IN):
        if not p.exists():
            print("MISSING INPUT:", p); return 1
    source_summary, _ = read_csv(SOURCE_SUMMARY)
    candles_source, _ = read_csv(SOURCE_CANDLES)
    rows, fields = read_csv(SUMMARY_IN)
    calendar_rows, cal_fields = read_csv(CALENDAR_IN)
    meta = read_json(META_IN)
    required = set(calc.SUMMARY_FIELDS)
    if not required.issubset(fields):
        print("ERROR: Missing columns:", sorted(required-set(fields))); return 1
    if not set(calc.CALENDAR_FIELDS).issubset(cal_fields):
        print("ERROR: Calendar CSV has missing fields"); return 1
    report = validate(source_summary, candles_source, rows, calendar_rows, meta)
    print("=" * 72); print("PROJECT ALPHA — MOEX LIQUIDITY QUALITY AUDIT"); print("Version: 0.1"); print("=" * 72)
    print("Candidates:", report["candidate_count"]); print("Summary rows:", report["output_count"])
    print("Reference sessions:", report["session_count"]); print("Raw candle rows:", report["raw_candle_count"])
    statuses = Counter(r.get("data_status_v02", "") for r in rows)
    activity = Counter(r.get("activity_status_v02", "") for r in rows)
    print("\n--- DATA STATUS ---")
    for k, v in sorted(statuses.items()): print(f"{k}: {v}")
    print("\n--- ACTIVITY STATUS ---")
    for k, v in sorted(activity.items()): print(f"{k}: {v}")
    print("\n--- VALIDATION RESULT ---")
    print("Errors:", len(report["errors"])); print("Warnings:", len(report["warnings"]))
    for x in report["errors"][:50]: print("ERROR:", x)
    for x in report["warnings"][:50]: print("WARNING:", x)
    print("\nStrategy eligibility remains NOT_APPROVED for every instrument.")
    print("Source v0.1 files were not modified. No network. No QUIK. No orders.")
    status = "VALIDATION PASSED" if not report["errors"] else "VALIDATION FAILED"
    if report["warnings"] and not report["errors"]: status += " WITH REVIEW WARNINGS"
    print("STATUS:", status)
    return 0 if not report["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
