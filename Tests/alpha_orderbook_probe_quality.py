#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PROJECT ALPHA — QUIK Level II probe CSV quality validator v0.1.

Read-only validation of alpha_orderbook_sber_probe_v01.csv produced by
Quik/alpha_orderbook_probe.lua. No network, no QUIK connection, no orders.
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

VERSION = "0.1"
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "TradingRobotData"
INPUT_FILE = DATA_DIR / "alpha_orderbook_sber_probe_v01.csv"
DELIMITER = ";"
LEVELS = 5

REQUIRED_FIELDS = [
    "run_id", "sample_no", "local_timestamp", "server_date", "server_time",
    "class_code", "secid", "lot_size", "subscription_state", "book_status",
    "bid_count_reported", "offer_count_reported", "bid_levels_parsed",
    "offer_levels_parsed", "best_bid", "best_bid_lots", "best_ask",
    "best_ask_lots", "mid_price", "spread_abs", "spread_bps",
    "bid_top5_lots", "offer_top5_lots", "bid_top5_shares", "offer_top5_shares",
    "bid_top5_notional_rub", "offer_top5_notional_rub", "depth_imbalance_notional",
    "read_error",
]
for side in ("bid", "offer"):
    for i in range(1, LEVELS + 1):
        REQUIRED_FIELDS.extend([f"{side}{i}_price", f"{side}{i}_lots"])


def number(value: Any) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        result = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def level_values(row: dict[str, str], side: str) -> list[tuple[float, float]]:
    values: list[tuple[float, float]] = []
    for i in range(1, LEVELS + 1):
        price = number(row.get(f"{side}{i}_price"))
        lots = number(row.get(f"{side}{i}_lots"))
        if price is None and lots is None:
            continue
        if price is None or lots is None or price <= 0 or lots <= 0:
            raise ValueError(f"Incomplete/invalid {side} level {i}")
        values.append((price, lots))
    return values


def expected_metrics(row: dict[str, str]) -> dict[str, float | None]:
    bids = level_values(row, "bid")
    offers = level_values(row, "offer")
    lot_size = number(row.get("lot_size"))
    if lot_size is None or lot_size <= 0:
        raise ValueError("Invalid lot_size")

    bids.sort(key=lambda item: item[0], reverse=True)
    offers.sort(key=lambda item: item[0])
    best_bid = bids[0][0] if bids else None
    best_ask = offers[0][0] if offers else None
    best_bid_lots = bids[0][1] if bids else None
    best_ask_lots = offers[0][1] if offers else None

    mid = spread = spread_bps = None
    if best_bid is not None and best_ask is not None and best_ask >= best_bid:
        mid = (best_bid + best_ask) / 2.0
        spread = best_ask - best_bid
        spread_bps = spread / mid * 10000.0 if mid > 0 else None

    def sums(levels: list[tuple[float, float]]) -> tuple[float, float, float]:
        top = levels[:LEVELS]
        lots = sum(q for _, q in top)
        shares = lots * lot_size
        notional = sum(price * qty * lot_size for price, qty in top)
        return lots, shares, notional

    bid_lots, bid_shares, bid_notional = sums(bids)
    offer_lots, offer_shares, offer_notional = sums(offers)
    denominator = bid_notional + offer_notional
    imbalance = (bid_notional - offer_notional) / denominator if denominator > 0 else None

    return {
        "best_bid": best_bid,
        "best_bid_lots": best_bid_lots,
        "best_ask": best_ask,
        "best_ask_lots": best_ask_lots,
        "mid_price": mid,
        "spread_abs": spread,
        "spread_bps": spread_bps,
        "bid_top5_lots": bid_lots,
        "offer_top5_lots": offer_lots,
        "bid_top5_shares": bid_shares,
        "offer_top5_shares": offer_shares,
        "bid_top5_notional_rub": bid_notional,
        "offer_top5_notional_rub": offer_notional,
        "depth_imbalance_notional": imbalance,
    }


def expected_status(row: dict[str, str]) -> str:
    bids = level_values(row, "bid")
    offers = level_values(row, "offer")
    if not bids and not offers:
        return "EMPTY_BOOK"
    if not bids or not offers:
        return "ONE_SIDED"
    best_bid = max(p for p, _ in bids)
    best_ask = min(p for p, _ in offers)
    if best_ask < best_bid:
        return "CROSSED_BOOK"
    if best_ask == best_bid:
        return "LOCKED_BOOK"
    return "VALID"


def close_enough(actual: float | None, expected: float | None) -> bool:
    if actual is None or expected is None:
        return actual is None and expected is None
    return math.isclose(actual, expected, rel_tol=1e-7, abs_tol=1e-8)


def validate_rows(rows: list[dict[str, str]], fieldnames: list[str]) -> tuple[list[str], list[str], Counter[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    status_counts: Counter[str] = Counter()
    missing = sorted(set(REQUIRED_FIELDS) - set(fieldnames))
    if missing:
        errors.append("Missing columns: " + ", ".join(missing))
        return errors, warnings, status_counts
    if not rows:
        errors.append("Probe CSV contains no samples")
        return errors, warnings, status_counts

    seen_samples: set[tuple[str, int]] = set()
    last_sample_by_run: dict[str, int] = {}
    for row_no, row in enumerate(rows, start=2):
        run_id = (row.get("run_id") or "").strip()
        secid = (row.get("secid") or "").strip().upper()
        board = (row.get("class_code") or "").strip().upper()
        status = (row.get("book_status") or "").strip().upper()
        status_counts[status] += 1
        if not run_id:
            errors.append(f"Row {row_no}: empty run_id")
        if secid != "SBER" or board != "TQBR":
            errors.append(f"Row {row_no}: expected SBER/TQBR, got {secid}/{board}")
        try:
            sample_no = int((row.get("sample_no") or "").strip())
            if sample_no <= 0:
                raise ValueError
        except ValueError:
            errors.append(f"Row {row_no}: invalid sample_no")
            continue
        key = (run_id, sample_no)
        if key in seen_samples:
            errors.append(f"Row {row_no}: duplicate sample number in run {run_id}")
        seen_samples.add(key)
        previous = last_sample_by_run.get(run_id, 0)
        if sample_no <= previous:
            errors.append(f"Row {row_no}: non-increasing sample_no in run {run_id}")
        last_sample_by_run[run_id] = sample_no

        try:
            datetime.strptime(row.get("local_timestamp", ""), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            errors.append(f"Row {row_no}: invalid local_timestamp")

        if (row.get("subscription_state") or "").strip() not in {
            "SUBSCRIBED", "NOT_SUBSCRIBED", "UNKNOWN", "CHECK_ERROR", "CHECK_FUNCTION_UNAVAILABLE"
        }:
            errors.append(f"Row {row_no}: unknown subscription_state")

        if status == "READ_ERROR":
            if not (row.get("read_error") or "").strip():
                errors.append(f"Row {row_no}: READ_ERROR without diagnostic")
            warnings.append(f"Row {row_no}: QUIK getQuoteLevel2 read error")
            continue

        try:
            expected = expected_metrics(row)
            actual_status = expected_status(row)
            bid_levels = level_values(row, "bid")
            offer_levels = level_values(row, "offer")
        except ValueError as exc:
            errors.append(f"Row {row_no}: {exc}")
            continue

        for field, expected_count in (("bid_levels_parsed", len(bid_levels)), ("offer_levels_parsed", len(offer_levels))):
            try:
                actual_count = int((row.get(field) or "").strip())
            except ValueError:
                errors.append(f"Row {row_no}: invalid {field}")
                continue
            if actual_count != expected_count:
                errors.append(f"Row {row_no}: {field} mismatch")

        for field, parsed_count in (("bid_count_reported", len(bid_levels)), ("offer_count_reported", len(offer_levels))):
            reported = number(row.get(field))
            if reported is None or reported < parsed_count:
                errors.append(f"Row {row_no}: {field} smaller than parsed levels or invalid")

        if status not in {"VALID", "LOCKED_BOOK", "CROSSED_BOOK", "ONE_SIDED", "EMPTY_BOOK", "BOOK_NOT_READY", "INVALID_LEVELS", "READ_ERROR"}:
            errors.append(f"Row {row_no}: unknown book_status {status}")
        elif status in {"VALID", "LOCKED_BOOK", "CROSSED_BOOK", "ONE_SIDED", "EMPTY_BOOK"} and status != actual_status:
            errors.append(f"Row {row_no}: book_status mismatch: {status} vs {actual_status}")

        for field, expected_value in expected.items():
            actual_value = number(row.get(field))
            if not close_enough(actual_value, expected_value):
                errors.append(f"Row {row_no}: {field} mismatch")

        if status in {"EMPTY_BOOK", "ONE_SIDED", "BOOK_NOT_READY", "INVALID_LEVELS"}:
            warnings.append(f"Row {row_no}: {status}")
        if row.get("subscription_state") != "SUBSCRIBED":
            warnings.append(f"Row {row_no}: subscription state is {row.get('subscription_state')}")
        if status == "CROSSED_BOOK":
            warnings.append(f"Row {row_no}: crossed book snapshot")

    return errors, warnings, status_counts


def make_sample_row(status: str = "VALID") -> dict[str, str]:
    row = {field: "" for field in REQUIRED_FIELDS}
    row.update({
        "run_id": "TEST_RUN", "sample_no": "1", "local_timestamp": "2026-11-20 10:00:00",
        "server_date": "20261120", "server_time": "10:00:00", "class_code": "TQBR",
        "secid": "SBER", "lot_size": "1", "subscription_state": "SUBSCRIBED",
        "book_status": status, "bid_count_reported": "2", "offer_count_reported": "2",
        "bid_levels_parsed": "2", "offer_levels_parsed": "2", "read_error": "",
        "bid1_price": "100", "bid1_lots": "10", "bid2_price": "99.9", "bid2_lots": "20",
        "offer1_price": "100.1", "offer1_lots": "8", "offer2_price": "100.2", "offer2_lots": "12",
    })
    return row


def self_test() -> int:
    tests: list[tuple[str, bool]] = []
    sample = make_sample_row()
    m = expected_metrics(sample)
    tests.append(("BEST_BID_ASK_FROM_LEVELS", m["best_bid"] == 100 and m["best_ask"] == 100.1))
    tests.append(("SPREAD_ABSOLUTE_AND_BPS", close_enough(m["spread_abs"], 0.1) and m["spread_bps"] is not None))
    tests.append(("TOP5_DEPTH_NOTIONAL", close_enough(m["bid_top5_notional_rub"], 100*10 + 99.9*20)))
    tests.append(("DEPTH_IMBALANCE", m["depth_imbalance_notional"] is not None))
    tests.append(("VALID_BOOK_CLASSIFIED", expected_status(sample) == "VALID"))
    empty = make_sample_row()
    for field in list(empty):
        if field.startswith("bid") or field.startswith("offer"):
            empty[field] = ""
    tests.append(("EMPTY_BOOK_CLASSIFIED", expected_status(empty) == "EMPTY_BOOK"))
    one_side = make_sample_row()
    for field in list(one_side):
        if field.startswith("offer"):
            one_side[field] = ""
    tests.append(("ONE_SIDED_BOOK_CLASSIFIED", expected_status(one_side) == "ONE_SIDED"))
    crossed = make_sample_row()
    crossed["offer1_price"] = "99.8"
    tests.append(("CROSSED_BOOK_DETECTED", expected_status(crossed) == "CROSSED_BOOK"))
    bad_qty = make_sample_row()
    bad_qty["bid1_lots"] = "-1"
    try:
        level_values(bad_qty, "bid")
        bad_detected = False
    except ValueError:
        bad_detected = True
    tests.append(("NEGATIVE_DEPTH_REJECTED", bad_detected))
    tests.append(("PARSED_LEVEL_COUNTS_MATCH", len(level_values(sample, "bid")) == 2 and len(level_values(sample, "offer")) == 2))
    bad_count = dict(sample)
    bad_count["bid_levels_parsed"] = "1"
    try:
        count_errors, _, _ = validate_rows([bad_count], REQUIRED_FIELDS)
        bad_count_detected = any("bid_levels_parsed mismatch" in error for error in count_errors)
    except Exception:
        bad_count_detected = False
    tests.append(("PARSED_LEVEL_COUNT_MISMATCH_DETECTED", bad_count_detected))
    tests.append(("NO_STRATEGY_APPROVAL_FIELD", "strategy_eligibility" not in REQUIRED_FIELDS))

    print("=" * 72)
    print("PROJECT ALPHA — ORDERBOOK PROBE QUALITY SELF-TEST")
    print("=" * 72)
    for name, passed in tests:
        print(f"{name}: {'PASS' if passed else 'FAIL'}")
    failures = sum(not passed for _, passed in tests)
    print(f"Total tests: {len(tests)}")
    print(f"Total test errors: {failures}")
    print("STATUS:", "SELF-TEST PASSED" if failures == 0 else "SELF-TEST FAILED")
    return 0 if failures == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate QUIK SBER Level II order-book probe output")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()

    print("=" * 72)
    print("PROJECT ALPHA — ORDERBOOK PROBE QUALITY AUDIT")
    print("Version:", VERSION)
    print("=" * 72)
    if not INPUT_FILE.exists():
        print("ERROR: orderbook probe CSV not found:", INPUT_FILE)
        print("Run Quik/alpha_orderbook_probe.lua in QUIK during an active session first.")
        return 1

    try:
        with INPUT_FILE.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, delimiter=DELIMITER)
            fieldnames = list(reader.fieldnames or [])
            rows = list(reader)
        errors, warnings, statuses = validate_rows(rows, fieldnames)
        print("Samples:", len(rows))
        print("Runs:", len({r.get("run_id", "") for r in rows}))
        print("Instrument:", "SBER/TQBR")
        print("\n--- BOOK STATUS COUNTS ---")
        for key, count in sorted(statuses.items()):
            print(f"{key}: {count}")
        print("\n--- VALIDATION RESULT ---")
        print("Errors:", len(errors))
        print("Warnings:", len(warnings))
        for item in errors[:30]:
            print("ERROR:", item)
        for item in warnings[:30]:
            print("WARNING:", item)
        print("No source files were modified. No QUIK connection from Python. No orders were sent.")
        print("STATUS:", "VALIDATION PASSED" if not errors else "VALIDATION FAILED")
        return 0 if not errors else 1
    except Exception as exc:
        print("AUDIT ERROR:", type(exc).__name__, str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
