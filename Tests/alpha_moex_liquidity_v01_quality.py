#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PROJECT ALPHA — MOEX Liquidity Quality Audit v0.3.

Independently validates Liquidity Engine outputs against the official
Instrument Master and the raw daily-candle file. Read-only; does not alter data.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

# The project keeps production modules in "Python\" and validators in "Tests".
# Add the project Python directory explicitly so this script works when launched
# from the project root (or any other current working directory).
PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROJECT_PYTHON_DIR = PROJECT_ROOT / "Python"
if not PROJECT_PYTHON_DIR.is_dir():
    raise FileNotFoundError(
        f"Project Python directory not found: {PROJECT_PYTHON_DIR}. "
        "Expected layout: <project>\\Python and <project>\\Tests."
    )

python_dir_string = str(PROJECT_PYTHON_DIR)
if python_dir_string not in sys.path:
    sys.path.insert(0, python_dir_string)

try:
    import alpha_moex_liquidity_v01 as collector
except ModuleNotFoundError as exc:
    if exc.name == "alpha_moex_liquidity_v01":
        raise ModuleNotFoundError(
            "Cannot import alpha_moex_liquidity_v01.py from project Python directory: "
            f"{PROJECT_PYTHON_DIR}"
        ) from exc
    raise

VERSION = "0.3"
ROOT = PROJECT_ROOT
DATA = ROOT / "TradingRobotData"
MASTER_IN = DATA / "alpha_moex_instrument_master_v01.csv"
SUMMARY_IN = DATA / "alpha_moex_liquidity_v01.csv"
CANDLES_IN = DATA / "alpha_moex_liquidity_candles_v01.csv"
META_IN = DATA / "alpha_moex_liquidity_v01_meta.json"
ALLOWED_STATUSES = {"API_ERROR", "NO_CANDLES", "INSUFFICIENT_HISTORY", "DATA_READY"}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Required file not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=";")
        return list(reader)


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Required metadata not found: {path}")
    with path.open("r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("Metadata JSON root must be an object")
    return data


def candidate_ids(master_rows: list[dict[str, str]]) -> set[str]:
    result = set()
    for row in master_rows:
        if (row.get("instrument_class_resolved", "").upper() in collector.CANDIDATE_CLASSES
                and row.get("join_status", "").upper() == "MATCHED_PRIMARY_BOARD"
                and row.get("listing_boardid", "").strip()
                and collector.parse_number(row.get("lot_size_official")) is not None
                and collector.parse_number(row.get("lot_size_official")) > 0):
            result.add(row.get("secid", "").strip().upper())
    return result


def is_missing_numeric(value: Any) -> bool:
    """Treat CSV blank cells and Python None as the same missing value.

    csv.DictWriter serializes Python None as an empty field. For an instrument
    with NO_CANDLES, the collector intentionally leaves numeric metrics as
    None; after a CSV round-trip those fields are read back as empty strings.
    They must compare equal to the independently recalculated None values,
    while a numeric zero must remain distinct from missing data.
    """
    return value is None or (isinstance(value, str) and not value.strip())


def close_enough(a: Any, b: Any, rel: float = 1e-7, abs_tol: float = 1e-6) -> bool:
    a_missing = is_missing_numeric(a)
    b_missing = is_missing_numeric(b)
    if a_missing or b_missing:
        return a_missing and b_missing
    try:
        return math.isclose(float(a), float(b), rel_tol=rel, abs_tol=abs_tol)
    except (TypeError, ValueError):
        return False


def validate_dataset(master_rows: list[dict[str, str]], summary_rows: list[dict[str, str]],
                     candle_rows: list[dict[str, str]], meta: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    expected = candidate_ids(master_rows)
    summary_ids = [row.get("secid", "").strip().upper() for row in summary_rows]
    if len(summary_ids) != len(set(summary_ids)):
        errors.append("Duplicate SECID in liquidity summary")
    actual = set(summary_ids)
    missing = sorted(expected - actual)
    extra = sorted(actual - expected)
    if missing:
        errors.append(f"Missing candidate SECIDs in summary: {len(missing)}")
    if extra:
        errors.append(f"Unexpected SECIDs in summary: {len(extra)}")
    if len(summary_rows) != len(expected):
        errors.append(f"Summary row count {len(summary_rows)} does not equal candidate count {len(expected)}")

    summary_by_id = {row.get("secid", "").strip().upper(): row for row in summary_rows}
    candles_by_id: dict[str, list[dict[str, str]]] = defaultdict(list)
    seen = set()
    for row in candle_rows:
        secid = row.get("secid", "").strip().upper()
        candle_date = row.get("candle_date", "").strip()
        if secid not in expected:
            errors.append(f"Raw candle contains unknown/non-candidate SECID: {secid}")
        key = (secid, candle_date)
        if key in seen:
            errors.append(f"Duplicate raw candle key: {secid}/{candle_date}")
        seen.add(key)
        candles_by_id[secid].append(row)
        high = collector.parse_number(row.get("high")); low = collector.parse_number(row.get("low"))
        close = collector.parse_number(row.get("close")); value = collector.parse_number(row.get("value_rub"))
        volume = collector.parse_number(row.get("volume_shares"))
        if high is None or low is None or close is None or high < low or close <= 0:
            errors.append(f"Invalid OHLC in raw candle: {secid}/{candle_date}")
        if value is not None and value < 0:
            errors.append(f"Negative value_rub in raw candle: {secid}/{candle_date}")
        if volume is not None and volume < 0:
            errors.append(f"Negative volume_shares in raw candle: {secid}/{candle_date}")

    status_counts = Counter()
    for secid, row in summary_by_id.items():
        status = row.get("data_status", "").strip().upper()
        status_counts[status] += 1
        if status not in ALLOWED_STATUSES:
            errors.append(f"Unknown data_status for {secid}: {status}")
        if row.get("strategy_eligibility", "").strip().upper() != "NOT_APPROVED":
            errors.append(f"Strategy approval flag is not NOT_APPROVED for {secid}")
        actual_candles = candles_by_id.get(secid, [])
        try:
            reported_count = int(row.get("candle_count") or 0)
        except ValueError:
            reported_count = -1
        if reported_count != len(actual_candles):
            errors.append(f"Candle count mismatch for {secid}: summary={reported_count}, raw={len(actual_candles)}")
        if status == "NO_CANDLES" and actual_candles:
            errors.append(f"NO_CANDLES status but raw rows exist for {secid}")
        if status == "DATA_READY" and reported_count < collector.MIN_CANDLES_FOR_METRICS:
            errors.append(f"DATA_READY below minimum candle count for {secid}")
        if status == "INSUFFICIENT_HISTORY" and not (0 < reported_count < collector.MIN_CANDLES_FOR_METRICS):
            errors.append(f"INSUFFICIENT_HISTORY inconsistent with candle count for {secid}")
        if status in {"API_ERROR", "NO_CANDLES", "INSUFFICIENT_HISTORY"}:
            warnings.append(f"{secid}: {status}")
        positive_values = []
        all_values = []
        positive_volumes = []
        for candle in actual_candles:
            value = collector.parse_number(candle.get("value_rub"))
            volume = collector.parse_number(candle.get("volume_shares"))
            if value is not None:
                all_values.append(value)
                if value > 0:
                    positive_values.append(value)
            if volume is not None and volume > 0:
                positive_volumes.append(volume)
        expected_avg = statistics.fmean(all_values) if all_values else None
        expected_median = statistics.median(positive_values) if positive_values else None
        if not close_enough(row.get("avg_daily_turnover_rub"), expected_avg):
            errors.append(f"Average turnover mismatch for {secid}")
        if not close_enough(row.get("median_daily_turnover_rub"), expected_median):
            errors.append(f"Median positive turnover mismatch for {secid}")
        try:
            reported_active = int(row.get("active_turnover_candles") or 0)
        except ValueError:
            reported_active = -1
        if reported_active != len(positive_values):
            errors.append(f"Active turnover candle count mismatch for {secid}")
        if status == "API_ERROR" and not row.get("api_error"):
            errors.append(f"API_ERROR missing diagnostic text for {secid}")

    if int(meta.get("candidate_count", -1)) != len(expected):
        errors.append("Metadata candidate_count does not match Instrument Master")
    if int(meta.get("candle_row_count", -1)) != len(candle_rows):
        errors.append("Metadata candle_row_count does not match raw candle CSV")
    if meta.get("strategy_eligibility") != "NOT_APPROVED for every instrument":
        errors.append("Metadata does not preserve NOT_APPROVED safety state")
    if meta.get("interval") != collector.INTERVAL_DAILY:
        errors.append("Metadata interval is not daily (24)")
    if not summary_rows:
        errors.append("Liquidity summary is empty")

    return {
        "errors": errors,
        "warnings": warnings,
        "expected_candidates": len(expected),
        "summary_rows": len(summary_rows),
        "raw_candle_rows": len(candle_rows),
        "status_counts": status_counts,
        "known_candidate_ids": expected,
    }


def self_test() -> int:
    master = [
        {"secid": "AAA", "instrument_class_resolved": "COMMON_SHARE", "join_status": "MATCHED_PRIMARY_BOARD", "listing_boardid": "TQBR", "lot_size_official": "10"},
        {"secid": "BBB", "instrument_class_resolved": "PREFERRED_SHARE", "join_status": "MATCHED_PRIMARY_BOARD", "listing_boardid": "TQBR", "lot_size_official": "1"},
        {"secid": "ETF1", "instrument_class_resolved": "EXCHANGE_TRADED_FUND_UNIT", "join_status": "MATCHED_PRIMARY_BOARD", "listing_boardid": "TQTF", "lot_size_official": "1"},
    ]
    summary = []
    candles = []
    for secid, cls, value in (("AAA", "COMMON_SHARE", 1_000_000.0), ("BBB", "PREFERRED_SHARE", 100_000.0)):
        candidate = {"secid": secid, "instrument_class_resolved": cls, "listing_boardid": "TQBR", "lot_size_official": "1"}
        rows = []
        for i in range(20):
            day = f"2026-10-{i+1:02d}"
            row = {"secid": secid, "boardid": "TQBR", "candle_date": day,
                   "open": "100", "high": "110", "low": "95", "close": "105",
                   "value_rub": str(value), "volume_shares": "1000", "intraday_range_pct": "14.2857142857"}
            candles.append(row); rows.append(row)
        metric_rows = [{"candle_date": r["candle_date"], "value_rub": float(r["value_rub"]), "volume_shares": float(r["volume_shares"]), "intraday_range_pct": 14.2857142857} for r in rows]
        metrics = collector.summarize_candidate(candidate, metric_rows, "OK", "200", "")
        summary.append(metrics)
    meta = {"candidate_count": 2, "candle_row_count": 40, "strategy_eligibility": "NOT_APPROVED for every instrument", "interval": 24}
    report = validate_dataset(master, summary, candles, meta)
    tests = [
        ("VALID_DATASET_PASSES", not report["errors"]),
        ("FUND_EXCLUDED_FROM_CANDIDATE_SET", report["expected_candidates"] == 2),
        ("ALL_CANDIDATES_REPORTED", report["summary_rows"] == 2),
        ("RAW_CANDLE_ROWS_MATCH_METADATA", report["raw_candle_rows"] == 40),
    ]
    duplicate_candles = candles + [dict(candles[0])]
    duplicate_report = validate_dataset(master, summary, duplicate_candles, dict(meta, candle_row_count=41))
    tests.append(("DUPLICATE_DAILY_CANDLE_REJECTED", any("Duplicate raw candle" in x for x in duplicate_report["errors"])))
    approved_summary = [dict(row) for row in summary]
    approved_summary[0]["strategy_eligibility"] = "APPROVED"
    approved_report = validate_dataset(master, approved_summary, candles, meta)
    tests.append(("APPROVED_FLAG_REJECTED", any("approval flag" in x for x in approved_report["errors"])))
    missing_report = validate_dataset(master, summary[:1], candles[:20], dict(meta, candidate_count=2, candle_row_count=20))
    tests.append(("MISSING_CANDIDATE_REJECTED", any("Missing candidate SECIDs" in x for x in missing_report["errors"])))
    bad_metrics = [dict(row) for row in summary]; bad_metrics[0]["avg_daily_turnover_rub"] = "42"
    bad_report = validate_dataset(master, bad_metrics, candles, meta)
    tests.append(("METRIC_RECALCULATION_MISMATCH_REJECTED", any("Average turnover mismatch" in x for x in bad_report["errors"])))
    api_summary = [dict(row) for row in summary]; api_summary[0]["data_status"] = "API_ERROR"; api_summary[0]["api_error"] = "HTTP_403"
    api_meta = dict(meta)
    api_report = validate_dataset(master, api_summary, candles, api_meta)
    tests.append(("API_ERROR_RECORDED_AS_WARNING", any("AAA: API_ERROR" in x for x in api_report["warnings"])))

    # Exercise the real NO_CANDLES contract and a CSV round-trip: None values
    # are serialized by DictWriter as blank strings, not numeric zeros.
    no_candle_master = [
        {"secid": "EMPTY", "instrument_class_resolved": "COMMON_SHARE",
         "join_status": "MATCHED_PRIMARY_BOARD", "listing_boardid": "TQBR",
         "lot_size_official": "1"}
    ]
    no_candle_candidate = {
        "secid": "EMPTY", "shortname": "Empty", "security_name": "Empty sample",
        "listing_boardid": "TQBR", "lot_size_official": "1",
        "instrument_class_resolved": "COMMON_SHARE",
    }
    no_candle_row = collector.summarize_candidate(no_candle_candidate, [], "OK", "200", "")
    # Mirror csv.DictWriter -> csv.DictReader behavior.
    no_candle_row = {key: ("" if value is None else value)
                     for key, value in no_candle_row.items()}
    no_candle_meta = {
        "candidate_count": 1, "candle_row_count": 0,
        "strategy_eligibility": "NOT_APPROVED for every instrument",
        "interval": collector.INTERVAL_DAILY,
    }
    no_candle_report = validate_dataset(
        no_candle_master, [no_candle_row], [], no_candle_meta
    )
    tests.append((
        "NO_CANDLES_BLANK_METRICS_ACCEPTED_AS_MISSING",
        not no_candle_report["errors"]
        and any("EMPTY: NO_CANDLES" in item for item in no_candle_report["warnings"])
        and no_candle_row["avg_daily_turnover_rub"] == ""
        and no_candle_row["median_daily_turnover_rub"] == "",
    ))
    tests.append((
        "NUMERIC_ZERO_NOT_TREATED_AS_MISSING",
        not close_enough("0", None) and close_enough("", None),
    ))
    tests.append((
        "BLANK_NOT_ACCEPTED_WHEN_METRIC_EXISTS",
        not close_enough("", "125.0"),
    ))

    errors = sum(not ok for _, ok in tests)
    print("=" * 72); print("PROJECT ALPHA — MOEX LIQUIDITY QUALITY SELF-TEST"); print("=" * 72)
    for name, ok in tests: print(f"{name}: {'PASS' if ok else 'FAIL'}")
    print("Total tests:", len(tests)); print("Total test errors:", errors)
    print("STATUS:", "SELF-TEST PASSED" if errors == 0 else "SELF-TEST FAILED")
    return 0 if errors == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    try:
        master = read_csv(MASTER_IN)
        summary = read_csv(SUMMARY_IN)
        candles = read_csv(CANDLES_IN)
        meta = read_json(META_IN)
        report = validate_dataset(master, summary, candles, meta)
        print("=" * 72); print("PROJECT ALPHA — MOEX LIQUIDITY QUALITY AUDIT"); print("Version:", VERSION); print("=" * 72)
        print("Instrument Master candidates:", report["expected_candidates"])
        print("Liquidity summary rows:", report["summary_rows"])
        print("Raw daily candle rows:", report["raw_candle_rows"])
        print("\n--- DATA STATUS COUNTS ---")
        for key, value in sorted(report["status_counts"].items()): print(f"{key}: {value}")
        print("\n--- VALIDATION RESULT ---")
        print("Errors:", len(report["errors"])); print("Warnings:", len(report["warnings"]))
        for item in report["errors"][:30]: print("ERROR:", item)
        for item in report["warnings"][:30]: print("WARNING:", item)
        print("\nStrategy eligibility remains NOT_APPROVED for every instrument.")
        print("Source Master and raw liquidity data were not modified.")
        print("No QUIK connection. No orders were sent.")
        if report["errors"]:
            print("STATUS: VALIDATION FAILED")
            return 1
        if report["warnings"]:
            print("STATUS: VALIDATION PASSED WITH WARNINGS")
            return 0
        print("STATUS: VALIDATION PASSED")
        return 0
    except Exception as exc:
        print("=" * 72); print("PROJECT ALPHA — MOEX LIQUIDITY QUALITY AUDIT"); print("Version:", VERSION)
        print("AUDIT ERROR:", type(exc).__name__ + ":", str(exc))
        print("No source files were modified. No QUIK. No orders.")
        print("STATUS: VALIDATION FAILED")
        return 1


if __name__ == "__main__":
    sys.exit(main())
