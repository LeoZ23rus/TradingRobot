#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent structural/reconciliation QA for PROJECT ALPHA v0.3."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

DEFAULT_HISTORY_DIR = Path(
    r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122"
)
OUTPUT_DIR_NAME = "coverage_session_aware_v03"

EXPECTED_GAP_CLASSES = {
    "ACTIVE_SESSION_NO_M1_BAR": 91078,
    "CLOSING_AUCTION_WINDOW": 3828,
    "CROSSES_CLOSING_AUCTION_AND_ACTIVE": 70,
    "CROSS_DATE_SESSION_TRANSITION": 3315,
}
EXPECTED_PARTIAL_CLASSES = {
    "WEEKDAY_ACTIVE_SESSION_PARTIAL": 43893,
    "DSVS_ACTIVE_SESSION_PARTIAL": 34485,
    "DSVS_FIRST_BAR_AFTER_OPENING_AUCTION_PARTIAL": 1,
    "WEEKDAY_CLOSING_AUCTION_PARTIAL": 2445,
    "WEEKDAY_MORNING_OPENING_AUCTION_PARTIAL": 2432,
    "DSVS_OPENING_AUCTION_PARTIAL": 894,
    "WEEKDAY_SESSION_END_PARTIAL": 432,
    "DSVS_SESSION_END_PARTIAL": 299,
    "WEEKDAY_FIRST_BAR_AFTER_OPENING_AUCTION_OR_LATE_FIRST_TRADE": 5,
}
EXPECTED_CLOSED = {
    "2026-09-12", "2026-09-13", "2026-10-24", "2026-10-25"
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_csv(path: Path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        return list(reader)


def check(name: str, condition: bool, detail: str = "") -> bool:
    print(f"{'PASS' if condition else 'FAIL'} | {name}" + (f" | {detail}" if detail else ""))
    return condition


def self_test():
    from alpha_multistock_session_aware_coverage_v03 import self_test as main_self_test
    main_self_test()
    print("QA SELF-TEST: PASSED")
    print("No files read or written.")


def run(history_dir: Path) -> int:
    output_dir = history_dir / OUTPUT_DIR_NAME
    meta_path = output_dir / "alpha_multistock_session_aware_coverage_meta_v03.json"
    required = [
        output_dir / "m1_gaps_session_aware_v03.csv",
        output_dir / "partial_m5_session_aware_v03.csv",
        output_dir / "moex_session_calendar_20260825_20261122_v03.csv",
        output_dir / "m1_gaps_by_session_class_v03.csv",
        output_dir / "partial_m5_by_session_class_v03.csv",
        output_dir / "symbol_session_aware_quality_v03.csv",
        output_dir / "m1_active_session_gap_review_top500_v03.csv",
    ]
    if not meta_path.exists():
        raise FileNotFoundError(f"Metadata not found: {meta_path}")
    for path in required:
        if not path.exists():
            raise FileNotFoundError(f"Required output not found: {path}")

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    gaps = read_csv(required[0])
    partials = read_csv(required[1])
    calendar = read_csv(required[2])
    gap_summary = read_csv(required[3])
    partial_summary = read_csv(required[4])
    symbols = read_csv(required[5])
    queue = read_csv(required[6])

    errors = 0
    errors += not check("metadata_version", meta.get("version") == "0.3", str(meta.get("version")))
    errors += not check("symbols_39", meta.get("symbol_count") == 39, str(meta.get("symbol_count")))
    errors += not check("partial_count", len(partials) == 84886, f"{len(partials)} vs 84886")
    errors += not check("gap_count", len(gaps) == 98291, f"{len(gaps)} vs 98291")
    errors += not check("calendar_rows", len(calendar) == 90, f"{len(calendar)} vs 90")
    errors += not check("active_dates_86", sum(r["calendar_type"] != "CLOSED_NO_SESSION" for r in calendar) == 86)
    closed_found = {r["calendar_date"] for r in calendar if r["calendar_type"] == "CLOSED_NO_SESSION"}
    errors += not check("four_off_weekend_dates", closed_found == EXPECTED_CLOSED, str(sorted(closed_found)))
    nov4 = [r for r in calendar if r["calendar_date"] == "2026-11-04"]
    errors += not check(
        "nov4_special_session_maps_to_nov5",
        len(nov4) == 1 and nov4[0]["calendar_type"] == "HOLIDAY_DSVS"
        and nov4[0]["exchange_trading_date"] == "2026-11-05"
    )

    gap_counts = Counter(r["session_aware_class"] for r in gaps)
    for cls, expected in EXPECTED_GAP_CLASSES.items():
        errors += not check(f"gap_class_{cls}", gap_counts.get(cls, 0) == expected,
                            f"{gap_counts.get(cls, 0)} vs {expected}")
    partial_counts = Counter(r["session_aware_class"] for r in partials)
    for cls, expected in EXPECTED_PARTIAL_CLASSES.items():
        errors += not check(f"partial_class_{cls}", partial_counts.get(cls, 0) == expected,
                            f"{partial_counts.get(cls, 0)} vs {expected}")

    errors += not check("review_queue_top500", len(queue) == 500, f"rows={len(queue)}")
    errors += not check("source_unchanged_metadata", meta.get("source_unchanged") is True)
    errors += not check("no_network_or_orders", meta.get("network_access") is False
                        and meta.get("quik_connection") is False
                        and meta.get("orders_sent") is False)
    errors += not check("causes_not_claimed_confirmed", meta.get("causes_confirmed") is False)

    # Independently recalculate input hashes and compare with metadata.
    input_dir = history_dir / "coverage_classification_v02"
    input_names = {
        "gaps": "m1_gaps_detail_classified_v02.csv",
        "partials": "partial_m5_detail_classified_v02.csv",
        "profile": "daily_session_edge_profile_v02.csv",
    }
    hashes_now = {k: sha256_file(input_dir / v) for k, v in input_names.items()}
    errors += not check("source_hashes_match_after_run",
                        hashes_now == meta.get("source_sha256_after"))
    errors += not check("source_hashes_before_after_equal",
                        meta.get("source_sha256_before") == meta.get("source_sha256_after"))

    errors += not check("symbol_summary_39", len(symbols) == 39, f"rows={len(symbols)}")
    errors += not check("all_gap_rows_have_unresolved_cause",
                        all(r["cause_status"] == "UNRESOLVED_FROM_CANDLE_ARCHIVE" for r in gaps))
    errors += not check("all_partial_rows_have_unresolved_cause",
                        all(r["cause_status"] == "INCOMPLETE_M1_BUCKET_CAUSE_UNRESOLVED" for r in partials))
    errors += not check("no_closed_date_partial_records",
                        not any(r["calendar_type"] == "CLOSED_NO_SESSION" for r in partials))
    errors += not check("cross_date_gap_rows_reconciled",
                        gap_counts.get("CROSS_DATE_SESSION_TRANSITION", 0) == 3315)

    print(f"\\nSTATUS: {'SESSION-AWARE COVERAGE V0.3 VALIDATION PASSED' if errors == 0 else 'FAILED'}")
    print("This QA validates session classification, counts, source integrity, and calendar mapping.")
    print("It does not establish why a minute candle is absent or approve trading eligibility.")
    return 0 if errors == 0 else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history-dir", type=Path, default=DEFAULT_HISTORY_DIR)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    try:
        if args.self_test:
            self_test()
            return 0
        return run(args.history_dir)
    except Exception as exc:
        print(f"QA FATAL ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
