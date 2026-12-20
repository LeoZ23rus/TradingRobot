"""PROJECT ALPHA — MULTI-INSTRUMENT ORDERBOOK QUALITY AUDIT v0.2
Read-only validation for alpha_orderbook_watchlist_v02.csv.
No QUIK connection. No order execution.
"""
from __future__ import annotations

import csv
import io
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

VERSION = "0.2"
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT_DIR / "TradingRobotData" / "alpha_orderbook_watchlist_v02.csv"
DELIMITER = ";"

REQUIRED_FIELDS = [
    "run_id", "sample_no", "local_timestamp", "server_date", "server_time",
    "class_code", "secid", "lot_size", "subscription_state", "book_status",
    "bid_count_reported", "offer_count_reported", "bid_levels_parsed", "offer_levels_parsed",
    "best_bid", "best_bid_lots", "best_ask", "best_ask_lots", "mid_price",
    "spread_abs", "spread_bps", "bid_top5_lots", "offer_top5_lots",
    "bid_top5_shares", "offer_top5_shares", "bid_top5_notional_rub",
    "offer_top5_notional_rub", "depth_imbalance_notional", "read_error",
]
for side in ("bid", "offer"):
    for i in range(1, 6):
        REQUIRED_FIELDS.extend([f"{side}{i}_price", f"{side}{i}_lots"])

ALLOWED_STATUSES = {
    "VALID", "EMPTY_BOOK", "ONE_SIDED", "LOCKED_BOOK", "CROSSED_BOOK",
    "READ_ERROR", "BOOK_NOT_READY", "INVALID_LEVELS",
}


def number(value):
    if value is None or str(value).strip() == "":
        return None
    try:
        result = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def close(a, b, tol=1e-7):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def synthetic_valid_row(secid="SBER", sample_no="1"):
    row = {field: "" for field in REQUIRED_FIELDS}
    row.update({
        "run_id": "TEST_RUN", "sample_no": sample_no,
        "local_timestamp": "2026-11-21 10:05:00", "server_date": "21.11.2026",
        "server_time": "10:05:00", "class_code": "TQBR", "secid": secid,
        "lot_size": "1", "subscription_state": "SUBSCRIBED", "book_status": "VALID",
        "bid_count_reported": "2", "offer_count_reported": "2",
        "bid_levels_parsed": "2", "offer_levels_parsed": "2",
        "best_bid": "100", "best_bid_lots": "10", "best_ask": "100.1", "best_ask_lots": "20",
        "mid_price": "100.05", "spread_abs": "0.1", "spread_bps": str(0.1 / 100.05 * 10000),
        "bid_top5_lots": "15", "offer_top5_lots": "25",
        "bid_top5_shares": "15", "offer_top5_shares": "25",
        "bid_top5_notional_rub": "1499.5", "offer_top5_notional_rub": "2503",
        "depth_imbalance_notional": str((1499.5 - 2503) / (1499.5 + 2503)),
    })
    row.update({
        "bid1_price": "100", "bid1_lots": "10", "bid2_price": "99.9", "bid2_lots": "5",
        "offer1_price": "100.1", "offer1_lots": "20", "offer2_price": "100.2", "offer2_lots": "5",
    })
    return row


def synthetic_empty_row(secid="SBER", sample_no="1"):
    row = {field: "" for field in REQUIRED_FIELDS}
    row.update({
        "run_id": "TEST_RUN", "sample_no": sample_no,
        "local_timestamp": "2026-11-21 00:05:00", "server_date": "20.11.2026",
        "server_time": "00:05:00", "class_code": "TQBR", "secid": secid,
        "lot_size": "1", "subscription_state": "SUBSCRIBED", "book_status": "EMPTY_BOOK",
        "bid_count_reported": "0", "offer_count_reported": "0",
        "bid_levels_parsed": "0", "offer_levels_parsed": "0",
        "bid_top5_lots": "0", "offer_top5_lots": "0",
        "bid_top5_shares": "0", "offer_top5_shares": "0",
        "bid_top5_notional_rub": "0", "offer_top5_notional_rub": "0",
    })
    return row


def parse_csv_text(text):
    """Parse CSV while rejecting records whose field count differs from the header."""
    reader = csv.reader(io.StringIO(text), delimiter=DELIMITER)
    try:
        fieldnames = next(reader)
    except StopIteration:
        return [], [], [(1, 0, 0)]

    rows = []
    malformed = []
    for line_no, values in enumerate(reader, start=2):
        if not values or all(value == "" for value in values):
            continue
        if len(values) != len(fieldnames):
            malformed.append((line_no, len(fieldnames), len(values)))
            continue
        rows.append(dict(zip(fieldnames, values)))
    return fieldnames, rows, malformed


def validate_rows(rows, fieldnames):
    errors, warnings, infos = [], [], []
    if not rows:
        errors.append("CSV contains no data rows")
        return {"errors": errors, "warnings": warnings, "infos": infos, "status_counts": Counter(), "run_symbol_counts": {}}

    missing_columns = sorted(set(REQUIRED_FIELDS) - set(fieldnames or []))
    if missing_columns:
        errors.append("Missing columns: " + ", ".join(missing_columns))
        return {"errors": errors, "warnings": warnings, "infos": infos, "status_counts": Counter(), "run_symbol_counts": {}}

    status_counts = Counter()
    seen = set()
    run_symbol_counts = defaultdict(int)

    for idx, row in enumerate(rows, start=2):
        run_id = (row.get("run_id") or "").strip()
        secid = (row.get("secid") or "").strip().upper()
        class_code = (row.get("class_code") or "").strip().upper()
        status = (row.get("book_status") or "").strip().upper()
        key = (run_id, (row.get("sample_no") or "").strip(), secid)

        if not run_id or not secid or not class_code:
            errors.append(f"Row {idx}: missing run_id/secid/class_code")
        if key in seen:
            errors.append(f"Row {idx}: duplicate run/sample/secid key {key}")
        seen.add(key)
        run_symbol_counts[(run_id, secid)] += 1

        if status not in ALLOWED_STATUSES:
            errors.append(f"Row {idx}: invalid book_status {status!r}")
            continue
        status_counts[status] += 1

        if (row.get("subscription_state") or "").strip() != "SUBSCRIBED":
            errors.append(f"Row {idx}: subscription_state is not SUBSCRIBED")
        lot_size = number(row.get("lot_size"))
        if lot_size is None or lot_size <= 0:
            errors.append(f"Row {idx}: invalid lot_size")
            continue

        bid_reported = number(row.get("bid_count_reported"))
        ask_reported = number(row.get("offer_count_reported"))
        bid_parsed = number(row.get("bid_levels_parsed"))
        ask_parsed = number(row.get("offer_levels_parsed"))
        if None in (bid_reported, ask_reported, bid_parsed, ask_parsed):
            errors.append(f"Row {idx}: missing level counts")
            continue
        if bid_parsed > bid_reported or ask_parsed > ask_reported:
            errors.append(f"Row {idx}: parsed levels exceed reported counts")
        if bid_reported > 0 and bid_parsed == 0 and status != "INVALID_LEVELS":
            errors.append(f"Row {idx}: bids reported but none parsed")
        if ask_reported > 0 and ask_parsed == 0 and status != "INVALID_LEVELS":
            errors.append(f"Row {idx}: offers reported but none parsed")

        if status == "EMPTY_BOOK":
            if bid_reported != 0 or ask_reported != 0 or bid_parsed != 0 or ask_parsed != 0:
                errors.append(f"Row {idx}: EMPTY_BOOK has non-zero level counts")
            for field in ("best_bid", "best_ask", "spread_abs", "spread_bps", "mid_price", "depth_imbalance_notional"):
                if number(row.get(field)) is not None:
                    errors.append(f"Row {idx}: EMPTY_BOOK has populated {field}")
            warnings.append(f"Row {idx}: EMPTY_BOOK (may be outside active session; inspect timestamp/run)")
            continue

        if status in {"READ_ERROR", "BOOK_NOT_READY", "INVALID_LEVELS"}:
            warnings.append(f"Row {idx}: {status}: {row.get('read_error','')}")
            continue
        if status == "ONE_SIDED":
            warnings.append(f"Row {idx}: ONE_SIDED book")
            continue
        if status in {"LOCKED_BOOK", "CROSSED_BOOK"}:
            warnings.append(f"Row {idx}: {status}")
            continue

        # VALID snapshots must have a complete two-sided top of book.
        bid1p, bid1q = number(row.get("bid1_price")), number(row.get("bid1_lots"))
        ask1p, ask1q = number(row.get("offer1_price")), number(row.get("offer1_lots"))
        best_bid, best_ask = number(row.get("best_bid")), number(row.get("best_ask"))
        if None in (bid1p, bid1q, ask1p, ask1q, best_bid, best_ask):
            errors.append(f"Row {idx}: VALID book missing best level data")
            continue
        if min(bid1p, bid1q, ask1p, ask1q) <= 0:
            errors.append(f"Row {idx}: VALID book has non-positive first level")
        if not close(bid1p, best_bid) or not close(ask1p, best_ask):
            errors.append(f"Row {idx}: best bid/ask do not match level 1")
        if best_ask <= best_bid:
            errors.append(f"Row {idx}: VALID book is locked/crossed")

        mid = number(row.get("mid_price"))
        spread = number(row.get("spread_abs"))
        spread_bps = number(row.get("spread_bps"))
        if mid is None or spread is None or spread_bps is None:
            errors.append(f"Row {idx}: VALID book missing spread metrics")
        else:
            exp_mid = (best_bid + best_ask) / 2
            exp_spread = best_ask - best_bid
            exp_bps = exp_spread / exp_mid * 10000
            if not close(mid, exp_mid): errors.append(f"Row {idx}: mid_price mismatch")
            if not close(spread, exp_spread): errors.append(f"Row {idx}: spread_abs mismatch")
            if not close(spread_bps, exp_bps): errors.append(f"Row {idx}: spread_bps mismatch")

        # Validate the stored top-five ladder and independently recompute sums.
        sides = {}
        for side, descending in (("bid", True), ("offer", False)):
            levels = []
            for i in range(1, 6):
                price = number(row.get(f"{side}{i}_price"))
                qty = number(row.get(f"{side}{i}_lots"))
                if (price is None) != (qty is None):
                    errors.append(f"Row {idx}: incomplete {side} level {i}")
                if price is not None and qty is not None:
                    if price <= 0 or qty <= 0:
                        errors.append(f"Row {idx}: non-positive {side} level {i}")
                    levels.append((price, qty))
            for j in range(len(levels) - 1):
                if descending and levels[j][0] < levels[j + 1][0]:
                    errors.append(f"Row {idx}: bid levels not sorted descending")
                if not descending and levels[j][0] > levels[j + 1][0]:
                    errors.append(f"Row {idx}: offer levels not sorted ascending")
            sides[side] = levels

        for side in ("bid", "offer"):
            levels = sides[side]
            lots_calc = sum(q for _, q in levels)
            shares_calc = lots_calc * lot_size
            notional_calc = sum(p * q * lot_size for p, q in levels)
            for field, expected in (
                (f"{side}_top5_lots", lots_calc),
                (f"{side}_top5_shares", shares_calc),
                (f"{side}_top5_notional_rub", notional_calc),
            ):
                actual = number(row.get(field))
                if actual is None or not close(actual, expected, tol=1e-6):
                    errors.append(f"Row {idx}: {field} mismatch")

        bid_notional = number(row.get("bid_top5_notional_rub"))
        ask_notional = number(row.get("offer_top5_notional_rub"))
        imbalance = number(row.get("depth_imbalance_notional"))
        if bid_notional is not None and ask_notional is not None and bid_notional + ask_notional > 0:
            expected_imbalance = (bid_notional - ask_notional) / (bid_notional + ask_notional)
            if imbalance is None or not close(imbalance, expected_imbalance):
                errors.append(f"Row {idx}: depth imbalance mismatch")

    if not any(s == "VALID" for s in status_counts):
        warnings.append("No VALID order-book snapshots found")

    return {
        "errors": errors,
        "warnings": warnings,
        "infos": infos,
        "status_counts": status_counts,
        "run_symbol_counts": dict(run_symbol_counts),
    }


def run_self_tests():
    tests = []
    good = synthetic_valid_row()
    result = validate_rows([good], REQUIRED_FIELDS)
    tests.append(("VALID_MULTI_SYMBOL_SAMPLE_PASSES", len(result["errors"]) == 0))

    empty = synthetic_empty_row()
    result = validate_rows([empty], REQUIRED_FIELDS)
    tests.append(("EMPTY_BOOK_RECORDED_AS_WARNING", len(result["errors"]) == 0 and any("EMPTY_BOOK" in x for x in result["warnings"])))

    bad = synthetic_valid_row(); bad["spread_bps"] = "999"
    result = validate_rows([bad], REQUIRED_FIELDS)
    tests.append(("SPREAD_RECALCULATION_MISMATCH_REJECTED", any("spread_bps mismatch" in x for x in result["errors"])))

    bad = synthetic_valid_row(); bad["depth_imbalance_notional"] = "0.9"
    result = validate_rows([bad], REQUIRED_FIELDS)
    tests.append(("DEPTH_IMBALANCE_MISMATCH_REJECTED", any("depth imbalance mismatch" in x for x in result["errors"])))

    bad = synthetic_valid_row(); bad["best_ask"] = "99.9"
    result = validate_rows([bad], REQUIRED_FIELDS)
    tests.append(("CROSSED_BOOK_IN_VALID_STATUS_REJECTED", any("locked/crossed" in x for x in result["errors"])))

    bad = synthetic_valid_row(); bad["bid2_price"] = "101"
    result = validate_rows([bad], REQUIRED_FIELDS)
    tests.append(("BID_LEVEL_SORT_ORDER_CHECKED", any("bid levels not sorted" in x for x in result["errors"])))

    bad = synthetic_valid_row(); bad["offer1_lots"] = "-1"
    result = validate_rows([bad], REQUIRED_FIELDS)
    tests.append(("NEGATIVE_DEPTH_REJECTED", any("non-positive offer level" in x for x in result["errors"])))

    rows = [synthetic_valid_row("SBER", "1"), synthetic_valid_row("SBER", "1")]
    result = validate_rows(rows, REQUIRED_FIELDS)
    tests.append(("DUPLICATE_RUN_SAMPLE_SYMBOL_REJECTED", any("duplicate run/sample/secid" in x for x in result["errors"])))

    bad = synthetic_valid_row(); bad["subscription_state"] = "NOT_SUBSCRIBED"
    result = validate_rows([bad], REQUIRED_FIELDS)
    tests.append(("UNSUBSCRIBED_ROW_REJECTED", any("subscription_state" in x for x in result["errors"])))

    rows = [synthetic_valid_row("SBER", "1"), synthetic_valid_row("GAZP", "1")]
    result = validate_rows(rows, REQUIRED_FIELDS)
    tests.append(("MULTIPLE_SECURITIES_PER_CYCLE_ACCEPTED", len(result["errors"]) == 0 and len(result["run_symbol_counts"]) == 2))

    bad = synthetic_valid_row(); bad["bid_top5_notional_rub"] = "1"
    result = validate_rows([bad], REQUIRED_FIELDS)
    tests.append(("TOP5_NOTIONAL_RECALCULATION_CHECKED", any("bid_top5_notional_rub mismatch" in x for x in result["errors"])))

    bad = synthetic_valid_row(); bad["bid_levels_parsed"] = "0"
    result = validate_rows([bad], REQUIRED_FIELDS)
    tests.append(("REPORTED_VS_PARSED_LEVELS_CHECKED", any("bids reported but none parsed" in x for x in result["errors"])))

    bad = synthetic_valid_row(); del bad["secid"]
    result = validate_rows([bad], REQUIRED_FIELDS)
    tests.append(("MISSING_INSTRUMENT_ID_REJECTED", any("missing run_id/secid/class_code" in x for x in result["errors"])))

    valid_csv = "a;b\n1;2\n"
    fields, parsed_rows, malformed = parse_csv_text(valid_csv)
    tests.append(("EXACT_CSV_FIELD_COUNT_ACCEPTED", len(fields) == 2 and len(parsed_rows) == 1 and not malformed))

    extra_csv = "a;b\n1;2;0\n"
    fields, parsed_rows, malformed = parse_csv_text(extra_csv)
    tests.append(("EXTRA_CSV_FIELD_REJECTED", len(parsed_rows) == 0 and malformed == [(2, 2, 3)]))

    print("=" * 72)
    print("PROJECT ALPHA — MULTI-INSTRUMENT ORDERBOOK QUALITY SELF-TEST")
    print("=" * 72)
    errors = 0
    for name, passed in tests:
        print(f"{name}: {'PASS' if passed else 'FAIL'}")
        if not passed: errors += 1
    print(f"Total tests: {len(tests)}")
    print(f"Total test errors: {errors}")
    print("STATUS: SELF-TEST PASSED" if errors == 0 else "STATUS: SELF-TEST FAILED")
    return 0 if errors == 0 else 1


def main():
    if "--self-test" in sys.argv:
        return run_self_tests()

    print("=" * 72)
    print("PROJECT ALPHA — MULTI-INSTRUMENT ORDERBOOK QUALITY AUDIT")
    print(f"Version: {VERSION}")
    print("=" * 72)

    if not DATA_FILE.exists():
        print("ERROR: orderbook watchlist CSV not found:", DATA_FILE)
        print("No source files modified. No QUIK connection. No orders.")
        return 1

    try:
        with DATA_FILE.open("r", newline="", encoding="utf-8-sig") as f:
            content = f.read()
        fieldnames, rows, malformed_rows = parse_csv_text(content)
        report = validate_rows(rows, fieldnames)
        for line_no, expected_fields, actual_fields in malformed_rows:
            report["errors"].append(
                f"CSV row {line_no}: expected {expected_fields} fields, got {actual_fields}"
            )

        print("File:", DATA_FILE)
        print("Samples:", len(rows) + len(malformed_rows))
        print("Structurally valid rows:", len(rows))
        print("Malformed row widths:", len(malformed_rows))
        print("Runs:", len({r.get('run_id','') for r in rows}))
        print("Instruments:", len({r.get('secid','') for r in rows}))
        print("Unique run/instrument pairs:", len(report["run_symbol_counts"]))
        print("\n--- BOOK STATUS COUNTS ---")
        for key, value in sorted(report["status_counts"].items()):
            print(f"{key}: {value}")

        print("\n--- RUN / INSTRUMENT SAMPLE COUNTS ---")
        for (run_id, secid), count in sorted(report["run_symbol_counts"].items()):
            print(f"{run_id} / {secid}: {count}")

        print("\n--- VALIDATION RESULT ---")
        print("Errors:", len(report["errors"]))
        print("Warnings:", len(report["warnings"]))
        for item in report["errors"][:30]: print("ERROR:", item)
        for item in report["warnings"][:30]: print("WARNING:", item)
        print("No source files were modified. No QUIK connection. No orders were sent.")
        if report["errors"]:
            print("STATUS: VALIDATION FAILED")
            return 1
        if report["warnings"]:
            print("STATUS: VALIDATION PASSED WITH REVIEW WARNINGS")
        else:
            print("STATUS: VALIDATION PASSED")
        return 0
    except Exception as exc:
        print("AUDIT ERROR:", type(exc).__name__, str(exc))
        print("No source files were modified. No QUIK connection. No orders were sent.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
