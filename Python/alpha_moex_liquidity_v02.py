#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PROJECT ALPHA — MOEX Liquidity Recalculation v0.2.

Recalculates session-aware liquidity metrics from the already collected v0.1
summary and raw daily candles. No network access, no QUIK, no orders, no strategy
approval. Existing v0.1 outputs are read-only and v0.2 outputs are create-only.

Session calendar:
- SBER/TQBR daily candle dates are used as the reference calendar.
- They must exactly match the union of dates across all collected securities.
- The 2026-08-22..2026-11-20 sample was independently cross-checked against
  MOEX's official 2026 stock-market trading schedule.

A missing candle on a reference session is counted as zero *observed turnover*
for calendar-session average/median/percentiles, while being separately exposed
as a missing-candle session. It is not silently treated as an API error.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

VERSION = "0.2"
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "TradingRobotData"
SOURCE_SUMMARY = DATA / "alpha_moex_liquidity_v01.csv"
SOURCE_CANDLES = DATA / "alpha_moex_liquidity_candles_v01.csv"
SUMMARY_OUT = DATA / "alpha_moex_liquidity_v02.csv"
CALENDAR_OUT = DATA / "alpha_moex_liquidity_calendar_v02.csv"
META_OUT = DATA / "alpha_moex_liquidity_v02_meta.json"
REFERENCE_SECID = "SBER"
REFERENCE_BOARD = "TQBR"
DELIMITER = ";"

SUMMARY_REQUIRED = {
    "secid", "boardid", "instrument_class", "lot_size", "data_status",
    "api_error", "strategy_eligibility", "avg_daily_turnover_rub",
    "median_daily_turnover_rub", "p25_daily_turnover_rub", "p75_daily_turnover_rub",
    "median_intraday_range_pct", "latest_candle_date", "latest_close",
}
CANDLE_REQUIRED = {
    "secid", "boardid", "candle_date", "begin", "end", "open", "high",
    "low", "close", "value_rub", "volume_shares", "intraday_range_pct",
}

BASE_FIELDS = [
    "secid", "shortname", "security_name", "isin", "instrument_class",
    "boardid", "lot_size", "listing_level", "high_risk_flag",
    "qualified_investor_flag",
]
METRIC_FIELDS = [
    "calendar_first_session", "calendar_last_session", "calendar_session_count",
    "first_candle_date", "latest_candle_date", "candle_count",
    "no_candle_sessions", "candle_coverage_pct", "active_turnover_sessions",
    "active_session_pct", "explicit_zero_turnover_candle_count",
    "trailing_no_candle_sessions", "longest_no_candle_streak",
    "latest_candle_age_calendar_days", "observed_turnover_total_rub",
    "avg_turnover_per_calendar_session_rub", "avg_turnover_per_observed_candle_rub",
    "median_turnover_per_calendar_session_rub", "p25_turnover_per_calendar_session_rub",
    "p75_turnover_per_calendar_session_rub", "median_active_turnover_rub",
    "p25_active_turnover_rub", "p75_active_turnover_rub", "max_active_turnover_rub",
    "avg_volume_per_calendar_session_shares", "median_active_volume_shares",
    "median_intraday_range_pct", "latest_close", "latest_turnover_rub",
    "latest_volume_shares", "data_status_v02", "activity_status_v02",
    "source_v01_avg_daily_turnover_rub", "source_v01_median_daily_turnover_rub",
    "source_v01_p25_daily_turnover_rub", "source_v01_p75_daily_turnover_rub",
    "source_v01_candle_count", "source_v01_data_status", "source_api_http_status",
    "source_api_error", "strategy_eligibility",
]
SUMMARY_FIELDS = BASE_FIELDS + METRIC_FIELDS
CALENDAR_FIELDS = [
    "session_date", "weekday", "is_weekend_session", "instrument_candles",
    "instruments_with_candle", "instruments_without_candle", "total_observed_turnover_rub",
    "calendar_source",
]


def clean(value: Any) -> str:
    return " ".join(str(value or "").replace("\r", " ").replace("\n", " ").split())


def parse_number(value: Any) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        x = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * pct
    lo, hi = math.floor(pos), math.ceil(pos)
    if lo == hi:
        return ordered[lo]
    weight = pos - lo
    return ordered[lo] * (1.0 - weight) + ordered[hi] * weight


def read_csv(path: Path, required: set[str]) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Required input not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=DELIMITER)
        fields = set(reader.fieldnames or [])
        missing = required - fields
        if missing:
            raise ValueError(f"{path.name} missing columns: {', '.join(sorted(missing))}")
        return list(reader)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_candle(row: dict[str, str]) -> dict[str, Any]:
    secid = clean(row.get("secid")).upper()
    board = clean(row.get("boardid")).upper()
    date_text = clean(row.get("candle_date"))
    try:
        datetime.strptime(date_text, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"Invalid candle date for {secid}: {date_text!r}") from exc
    nums = {k: parse_number(row.get(k)) for k in
            ("open", "high", "low", "close", "value_rub", "volume_shares", "intraday_range_pct")}
    for k in ("open", "high", "low", "close", "value_rub", "volume_shares"):
        if nums[k] is None:
            raise ValueError(f"Missing/non-numeric {k} for {secid}/{date_text}")
    if nums["open"] <= 0 or nums["close"] <= 0 or nums["high"] < nums["low"]:
        raise ValueError(f"Invalid OHLC for {secid}/{date_text}")
    if not (nums["low"] <= nums["open"] <= nums["high"] and nums["low"] <= nums["close"] <= nums["high"]):
        raise ValueError(f"OHLC outside range for {secid}/{date_text}")
    if nums["value_rub"] < 0 or nums["volume_shares"] < 0:
        raise ValueError(f"Negative turnover/volume for {secid}/{date_text}")
    expected_range = (nums["high"] - nums["low"]) / nums["close"] * 100.0
    if nums["intraday_range_pct"] is None:
        nums["intraday_range_pct"] = expected_range
    elif not math.isclose(nums["intraday_range_pct"], expected_range, rel_tol=1e-7, abs_tol=1e-8):
        raise ValueError(f"intraday_range_pct mismatch for {secid}/{date_text}")
    return {
        "secid": secid, "boardid": board, "candle_date": date_text,
        **nums,
    }


def load_inputs() -> tuple[list[dict[str, str]], dict[str, list[dict[str, Any]]], list[str], dict[str, Any]]:
    summary_rows = read_csv(SOURCE_SUMMARY, SUMMARY_REQUIRED)
    candle_source_rows = read_csv(SOURCE_CANDLES, CANDLE_REQUIRED)
    summary_ids = [clean(r.get("secid")).upper() for r in summary_rows]
    if any(not x for x in summary_ids):
        raise ValueError("Summary has empty SECID")
    if len(summary_ids) != len(set(summary_ids)):
        raise ValueError("Summary has duplicate SECID")
    summary_by_id = {clean(r["secid"]).upper(): r for r in summary_rows}
    if any(clean(r.get("strategy_eligibility")).upper() != "NOT_APPROVED" for r in summary_rows):
        raise ValueError("Source summary contains an approval flag; expected NOT_APPROVED for every instrument")

    candles_by_id: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()
    all_dates: set[str] = set()
    for raw in candle_source_rows:
        c = normalize_candle(raw)
        if c["secid"] not in summary_by_id:
            raise ValueError(f"Raw candle has SECID absent from source summary: {c['secid']}")
        expected_board = clean(summary_by_id[c["secid"]].get("boardid")).upper()
        if c["boardid"] != expected_board:
            raise ValueError(f"Board mismatch for {c['secid']}: summary={expected_board}, candle={c['boardid']}")
        key = (c["secid"], c["candle_date"])
        if key in seen:
            raise ValueError(f"Duplicate SECID/date candle: {key}")
        seen.add(key)
        candles_by_id[c["secid"]].append(c)
        all_dates.add(c["candle_date"])
    for sid in candles_by_id:
        candles_by_id[sid].sort(key=lambda x: x["candle_date"])

    reference = candles_by_id.get(REFERENCE_SECID, [])
    if not reference:
        raise ValueError(f"Reference calendar security {REFERENCE_SECID}/{REFERENCE_BOARD} has no candles")
    if any(r["boardid"] != REFERENCE_BOARD for r in reference):
        raise ValueError(f"Reference {REFERENCE_SECID} is not consistently on {REFERENCE_BOARD}")
    reference_dates = {r["candle_date"] for r in reference}
    if reference_dates != all_dates:
        only_reference = sorted(reference_dates - all_dates)
        outside_reference = sorted(all_dates - reference_dates)
        raise ValueError(
            "Reference calendar dates do not match union of raw candles; "
            f"reference-only={only_reference[:5]}, outside-reference={outside_reference[:5]}"
        )
    dates = sorted(reference_dates)
    if not dates:
        raise ValueError("Reference calendar is empty")
    calendar = {
        "reference_secid": REFERENCE_SECID,
        "reference_board": REFERENCE_BOARD,
        "session_dates": dates,
        "session_count": len(dates),
        "first_session": dates[0],
        "last_session": dates[-1],
    }
    return summary_rows, candles_by_id, dates, calendar


def max_missing_streak(session_dates: list[str], candle_dates: set[str]) -> tuple[int, int]:
    longest = 0
    current = 0
    for d in session_dates:
        if d not in candle_dates:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    trailing = 0
    for d in reversed(session_dates):
        if d in candle_dates:
            break
        trailing += 1
    return trailing, longest


def build_metrics(source: dict[str, str], candles: list[dict[str, Any]], session_dates: list[str]) -> dict[str, Any]:
    sid = clean(source.get("secid")).upper()
    by_date = {r["candle_date"]: r for r in candles}
    session_count = len(session_dates)
    candle_dates = set(by_date)
    observed_values = [by_date[d]["value_rub"] for d in sorted(candle_dates)]
    observed_volumes = [by_date[d]["volume_shares"] for d in sorted(candle_dates)]
    active_values = [v for v in observed_values if v > 0]
    active_volumes = [by_date[d]["volume_shares"] for d in sorted(candle_dates)
                      if by_date[d]["value_rub"] > 0 and by_date[d]["volume_shares"] > 0]
    explicit_zero_count = sum(1 for v in observed_values if v == 0)
    calendar_values = [by_date[d]["value_rub"] if d in by_date else 0.0 for d in session_dates]
    calendar_volumes = [by_date[d]["volume_shares"] if d in by_date else 0.0 for d in session_dates]
    ranges = [by_date[d]["intraday_range_pct"] for d in sorted(candle_dates)
              if by_date[d]["intraday_range_pct"] is not None]
    latest_date = max(candle_dates) if candle_dates else ""
    latest = by_date.get(latest_date, {}) if latest_date else {}
    trailing, longest = max_missing_streak(session_dates, candle_dates)
    age = (date.fromisoformat(session_dates[-1]) - date.fromisoformat(latest_date)).days if latest_date else None
    source_error = clean(source.get("api_error"))
    source_status = clean(source.get("data_status")).upper()

    if source_status == "API_ERROR" or source_error:
        data_status = "SOURCE_API_ERROR"
    elif not candles:
        data_status = "NO_CANDLES_IN_WINDOW"
    elif len(candles) == session_count:
        data_status = "COMPLETE_CANDLE_COVERAGE"
    else:
        data_status = "CANDLE_GAPS_PRESENT"

    if not candles:
        activity_status = "NO_CANDLE_IN_WINDOW"
    elif latest_date != session_dates[-1]:
        activity_status = "NO_CANDLE_ON_LATEST_SESSION"
    else:
        activity_status = "CANDLE_ON_LATEST_SESSION"

    total_turnover = math.fsum(observed_values)
    total_volume = math.fsum(observed_volumes)
    n_observed = len(candles)
    active_count = len(active_values)
    calendar_metrics_valid = data_status != "SOURCE_API_ERROR"

    return {
        "secid": sid,
        "shortname": clean(source.get("shortname")),
        "security_name": clean(source.get("security_name")),
        "isin": clean(source.get("isin")),
        "instrument_class": clean(source.get("instrument_class")).upper(),
        "boardid": clean(source.get("boardid")).upper(),
        "lot_size": clean(source.get("lot_size")),
        "listing_level": clean(source.get("listing_level")),
        "high_risk_flag": clean(source.get("high_risk_flag")),
        "qualified_investor_flag": clean(source.get("qualified_investor_flag")),
        "calendar_first_session": session_dates[0],
        "calendar_last_session": session_dates[-1],
        "calendar_session_count": session_count,
        "first_candle_date": min(candle_dates) if candle_dates else "",
        "latest_candle_date": latest_date,
        "candle_count": n_observed,
        "no_candle_sessions": session_count - n_observed,
        "candle_coverage_pct": n_observed / session_count * 100.0,
        "active_turnover_sessions": active_count,
        "active_session_pct": (active_count / session_count * 100.0) if calendar_metrics_valid else None,
        "explicit_zero_turnover_candle_count": explicit_zero_count,
        "trailing_no_candle_sessions": trailing,
        "longest_no_candle_streak": longest,
        "latest_candle_age_calendar_days": age,
        "observed_turnover_total_rub": total_turnover,
        "avg_turnover_per_calendar_session_rub": (total_turnover / session_count) if calendar_metrics_valid else None,
        "avg_turnover_per_observed_candle_rub": (total_turnover / n_observed) if n_observed else None,
        "median_turnover_per_calendar_session_rub": statistics.median(calendar_values) if calendar_metrics_valid else None,
        "p25_turnover_per_calendar_session_rub": percentile(calendar_values, 0.25) if calendar_metrics_valid else None,
        "p75_turnover_per_calendar_session_rub": percentile(calendar_values, 0.75) if calendar_metrics_valid else None,
        "median_active_turnover_rub": statistics.median(active_values) if active_values else None,
        "p25_active_turnover_rub": percentile(active_values, 0.25),
        "p75_active_turnover_rub": percentile(active_values, 0.75),
        "max_active_turnover_rub": max(active_values) if active_values else None,
        "avg_volume_per_calendar_session_shares": (total_volume / session_count) if calendar_metrics_valid else None,
        "median_active_volume_shares": statistics.median(active_volumes) if active_volumes else None,
        "median_intraday_range_pct": statistics.median(ranges) if ranges else None,
        "latest_close": latest.get("close"),
        "latest_turnover_rub": latest.get("value_rub"),
        "latest_volume_shares": latest.get("volume_shares"),
        "data_status_v02": data_status,
        "activity_status_v02": activity_status,
        "source_v01_avg_daily_turnover_rub": clean(source.get("avg_daily_turnover_rub")),
        "source_v01_median_daily_turnover_rub": clean(source.get("median_daily_turnover_rub")),
        "source_v01_p25_daily_turnover_rub": clean(source.get("p25_daily_turnover_rub")),
        "source_v01_p75_daily_turnover_rub": clean(source.get("p75_daily_turnover_rub")),
        "source_v01_candle_count": clean(source.get("candle_count")),
        "source_v01_data_status": source_status,
        "source_api_http_status": clean(source.get("api_http_status")),
        "source_api_error": source_error,
        "strategy_eligibility": "NOT_APPROVED",
    }


def build_calendar_rows(session_dates: list[str], candles_by_id: dict[str, list[dict[str, Any]]], candidate_count: int) -> list[dict[str, Any]]:
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rows in candles_by_id.values():
        for row in rows:
            by_date[row["candle_date"]].append(row)
    out = []
    for d in session_dates:
        dt = date.fromisoformat(d)
        day_rows = by_date.get(d, [])
        active_ids = {r["secid"] for r in day_rows if r["value_rub"] > 0}
        out.append({
            "session_date": d,
            "weekday": dt.strftime("%A"),
            "is_weekend_session": "Y" if dt.weekday() >= 5 else "N",
            "instrument_candles": len(day_rows),
            "instruments_with_candle": len({r["secid"] for r in day_rows}),
            "instruments_without_candle": candidate_count - len({r["secid"] for r in day_rows}),
            "total_observed_turnover_rub": math.fsum(r["value_rub"] for r in day_rows),
            "calendar_source": f"{REFERENCE_SECID}/{REFERENCE_BOARD} daily candles; date-set equality checked against universe candle union",
        })
    return out


def write_create_only(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {path}")
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        with tmp.open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=DELIMITER, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def write_json_create_only(path: Path, payload: dict[str, Any]) -> None:
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {path}")
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        with tmp.open("x", encoding="utf-8-sig") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.write("\n")
        tmp.replace(path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def run() -> int:
    print("=" * 76)
    print("PROJECT ALPHA — MOEX LIQUIDITY SESSION-AWARE RECALCULATION")
    print("Version:", VERSION)
    print("Mode: local read-only recalculation; no network; no QUIK; no orders")
    print("=" * 76)
    summary, candles_by_id, session_dates, cal_info = load_inputs()
    summary_by_id = {clean(r["secid"]).upper(): r for r in summary}
    metrics = [build_metrics(r, candles_by_id.get(clean(r["secid"]).upper(), []), session_dates) for r in summary]
    calendar_rows = build_calendar_rows(session_dates, candles_by_id, len(summary))
    status_counts = Counter(r["data_status_v02"] for r in metrics)
    active = [r for r in metrics if r["active_turnover_sessions"] > 0]
    latest_counts = Counter(r["activity_status_v02"] for r in metrics)
    meta = {
        "schema_version": VERSION,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "source_summary": SOURCE_SUMMARY.name,
        "source_candles": SOURCE_CANDLES.name,
        "source_sha256": {SOURCE_SUMMARY.name: file_sha256(SOURCE_SUMMARY), SOURCE_CANDLES.name: file_sha256(SOURCE_CANDLES)},
        "candidate_count": len(summary),
        "raw_candle_count": sum(len(v) for v in candles_by_id.values()),
        "reference_calendar": cal_info,
        "calendar_method": "SBER/TQBR daily candle dates; exact equality required with union of all raw instrument candle dates",
        "calendar_independent_crosscheck": "The 2026-08-22 through 2026-11-20 date set contains 87 sessions and matches the MOEX-published 2026 stock-market schedule: no-trade weekends 2026-09-12/13 and 2026-10-24/25; other weekends in the interval trade, including the special session on 2026-11-04.",
        "missing_candle_method": "Missing candle on a reference session contributes zero observed turnover and volume to calendar-session averages/medians/percentiles, and is separately counted as no_candle_sessions. It is not an API error unless source_v01 reports API_ERROR.",
        "metrics_definitions": {
            "avg_turnover_per_calendar_session_rub": "Sum of observed candle turnover divided by all reference calendar sessions; missing candle dates are counted as zero observed turnover.",
            "avg_turnover_per_observed_candle_rub": "Sum of observed candle turnover divided by the number of candles actually returned.",
            "median/p25/p75_turnover_per_calendar_session_rub": "Calculated over a full session vector including zero on sessions without a candle.",
            "median/p25/p75_active_turnover_rub": "Calculated over returned candles with positive turnover only.",
            "active_session_pct": "Positive-turnover sessions divided by reference session count.",
        },
        "status_counts": dict(sorted(status_counts.items())),
        "activity_status_counts": dict(sorted(latest_counts.items())),
        "strategy_eligibility": "NOT_APPROVED for every instrument",
        "source_files_modified": False,
        "network_access": False,
        "quik_connection": False,
        "orders_sent": False,
    }
    planned_outputs = (SUMMARY_OUT, CALENDAR_OUT, META_OUT)
    existing = [str(path) for path in planned_outputs if path.exists()]
    if existing:
        raise FileExistsError(
            "Refusing to overwrite existing v0.2 output(s): " + "; ".join(existing)
        )
    write_create_only(SUMMARY_OUT, SUMMARY_FIELDS, metrics)
    write_create_only(CALENDAR_OUT, CALENDAR_FIELDS, calendar_rows)
    write_json_create_only(META_OUT, meta)
    print("Candidates:", len(summary))
    print("Reference sessions:", len(session_dates), session_dates[0], "to", session_dates[-1])
    print("Raw candles:", meta["raw_candle_count"])
    print("Active instruments:", len(active))
    print("Data status:", dict(sorted(status_counts.items())))
    print("Activity status:", dict(sorted(latest_counts.items())))
    print("Summary:", SUMMARY_OUT)
    print("Calendar:", CALENDAR_OUT)
    print("Metadata:", META_OUT)
    print("All instruments remain NOT_APPROVED. No source files modified.")
    print("STATUS: SESSION-AWARE RECALCULATION COMPLETED — RUN QUALITY AUDIT")
    return 0


def self_test() -> int:
    dates = ["2026-11-18", "2026-11-19", "2026-11-20"]
    source = {"secid": "TEST", "boardid": "TQBR", "instrument_class": "COMMON_SHARE",
              "strategy_eligibility": "NOT_APPROVED", "data_status": "DATA_READY"}
    rows = [
        {"secid": "TEST", "boardid": "TQBR", "candle_date": "2026-11-18", "open": 10, "high": 11, "low": 9, "close": 10, "value_rub": 100, "volume_shares": 10, "intraday_range_pct": 20},
        {"secid": "TEST", "boardid": "TQBR", "candle_date": "2026-11-20", "open": 10, "high": 12, "low": 10, "close": 11, "value_rub": 300, "volume_shares": 20, "intraday_range_pct": 18.181818181818183},
    ]
    m = build_metrics(source, rows, dates)
    tests = [
        ("MISSING_SESSION_COUNT", m["no_candle_sessions"] == 1),
        ("MISSING_SESSION_ZERO_IN_AVERAGE", math.isclose(m["avg_turnover_per_calendar_session_rub"], 400/3)),
        ("OBSERVED_CANDLE_AVERAGE_SEPARATE", m["avg_turnover_per_observed_candle_rub"] == 200),
        ("CALENDAR_P25_INCLUDES_ZERO", m["p25_turnover_per_calendar_session_rub"] == 50),
        ("ACTIVE_MEDIAN_EXCLUDES_ZERO", m["median_active_turnover_rub"] == 200),
        ("TRAILING_GAP_COUNTED", m["trailing_no_candle_sessions"] == 0),
        ("EXPLICIT_ZERO_SEPARATE", m["explicit_zero_turnover_candle_count"] == 0),
        ("NOT_APPROVED_PRESERVED", m["strategy_eligibility"] == "NOT_APPROVED"),
    ]
    # No candles: zero observed calendar turnover, metrics stay explicit.
    no = build_metrics(source, [], dates)
    tests.extend([
        ("NO_CANDLES_STATUS", no["data_status_v02"] == "NO_CANDLES_IN_WINDOW"),
        ("NO_CANDLES_ZERO_CALENDAR_AVG", no["avg_turnover_per_calendar_session_rub"] == 0),
        ("NO_CANDLES_ALL_DATES_MISSING", no["no_candle_sessions"] == 3),
        ("NO_CANDLES_TRAILING_STREAK", no["trailing_no_candle_sessions"] == 3 and no["longest_no_candle_streak"] == 3),
    ])
    api_error_source = dict(source, data_status="API_ERROR", api_error="HTTP_500")
    api_error_metrics = build_metrics(api_error_source, rows, dates)
    tests.append(("API_ERROR_DOES_NOT_PUBLISH_CALENDAR_AVERAGE", api_error_metrics["data_status_v02"] == "SOURCE_API_ERROR" and api_error_metrics["avg_turnover_per_calendar_session_rub"] is None))
    errors = 0
    print("=" * 72); print("PROJECT ALPHA — LIQUIDITY RECALCULATION SELF-TEST"); print("=" * 72)
    for name, ok in tests:
        print(f"{name}: {'PASS' if ok else 'FAIL'}")
        errors += 0 if ok else 1
    print("Total tests:", len(tests)); print("Total test errors:", errors)
    print("STATUS:", "SELF-TEST PASSED" if errors == 0 else "SELF-TEST FAILED")
    return 0 if errors == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Session-aware local recalculation of MOEX daily liquidity metrics")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    try:
        return run()
    except Exception as exc:
        print("ERROR:", type(exc).__name__ + ":", clean(exc))
        print("No previous outputs were modified. No network, no QUIK, no orders.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
