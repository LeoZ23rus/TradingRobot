#!/usr/bin/env python3
"""PROJECT ALPHA — quality audit for QUIK orderbook universe v0.3.

Read-only. Validates prepared weekend watchlist, subscription status and Level II
snapshots. No QUIK connection; no order execution.
"""
from __future__ import annotations
import argparse
import csv
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

VERSION = "0.3"
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "TradingRobotData"
WATCHLIST_FILE = DATA / "alpha_orderbook_universe_v03_watchlist.csv"
SNAPSHOT_FILE = DATA / "alpha_orderbook_universe_v03.csv"
STATUS_FILE = DATA / "alpha_orderbook_universe_v03_subscription_status.csv"
DELIMITER = ";"

SNAPSHOT_FIELDS = [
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
        SNAPSHOT_FIELDS.extend([f"{side}{i}_price", f"{side}{i}_lots"])
STATUS_FIELDS = [
    "run_id", "local_timestamp", "priority_rank", "class_code", "secid",
    "official_lot_size", "quik_lot_size", "weekend_session_flag", "subscription_state", "error",
]
WATCHLIST_FIELDS = [
    "priority_rank", "class_code", "sec_code", "lot_size", "weekend_session_flag",
    "instrument_class", "listing_level", "p25_turnover_per_calendar_session_rub",
    "latest_close", "listing_session_date",
]
ALLOWED_BOOK_STATUSES = {
    "VALID", "EMPTY_BOOK", "ONE_SIDED", "LOCKED_BOOK", "CROSSED_BOOK",
    "READ_ERROR", "BOOK_NOT_READY", "INVALID_LEVELS",
}
SUCCESS_SUBSCRIPTIONS = {"SUBSCRIBED_BY_SCRIPT", "ALREADY_SUBSCRIBED"}
FAILED_SUBSCRIPTIONS = {
    "LOTSIZE_QUERY_FAILED", "LOTSIZE_MISMATCH", "SUBSCRIBE_FUNCTION_UNAVAILABLE", "SUBSCRIBE_FAILED",
}
TRUE_FLAGS = {"1", "Y", "YES", "TRUE", "ДА"}


def number(value):
    if value is None or str(value).strip() == "":
        return None
    try:
        x = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def close(a, b, tol=1e-7):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def read_strict_csv(path: Path, expected_fields: list[str]):
    if not path.exists():
        raise FileNotFoundError(path)
    rows, malformed = [], []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=DELIMITER)
        try:
            header = next(reader)
        except StopIteration:
            return [], [], []
        if header != expected_fields:
            raise ValueError(
                f"{path.name}: exact header mismatch; expected {len(expected_fields)} columns, "
                f"received {len(header)}. Header order and width must match v0.3."
            )
        for line_no, values in enumerate(reader, start=2):
            if not values or all(v == "" for v in values):
                continue
            if len(values) != len(header):
                malformed.append((line_no, len(header), len(values)))
                continue
            rows.append(dict(zip(header, values)))
    return rows, malformed, header


def levels(row, side):
    out = []
    for i in range(1, 6):
        p = number(row.get(f"{side}{i}_price"))
        q = number(row.get(f"{side}{i}_lots"))
        if p is None and q is None:
            continue
        out.append((p, q))
    return out


def validate_snapshot_row(row: dict[str, str]) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    secid = row.get("secid", "")
    status = (row.get("book_status") or "").strip().upper()
    if status not in ALLOWED_BOOK_STATUSES:
        errors.append(f"{secid}: invalid book_status {status}")
        return errors, warnings
    if row.get("subscription_state") != "SUBSCRIBED":
        errors.append(f"{secid}: snapshot row not marked SUBSCRIBED")
    lot = number(row.get("lot_size"))
    if lot is None or lot <= 0:
        errors.append(f"{secid}: invalid lot_size")
        return errors, warnings

    bid = levels(row, "bid")
    ask = levels(row, "offer")
    bid_count = number(row.get("bid_count_reported"))
    ask_count = number(row.get("offer_count_reported"))
    bid_parsed = number(row.get("bid_levels_parsed"))
    ask_parsed = number(row.get("offer_levels_parsed"))
    if bid_count is None or ask_count is None or bid_count < 0 or ask_count < 0:
        errors.append(f"{secid}: invalid reported level counts")
    if bid_parsed is None or ask_parsed is None or bid_parsed < 0 or ask_parsed < 0:
        errors.append(f"{secid}: invalid parsed level counts")
    if bid_count is not None and bid_parsed is not None and bid_parsed > bid_count:
        errors.append(f"{secid}: parsed BID levels exceed reported count")
    if ask_count is not None and ask_parsed is not None and ask_parsed > ask_count:
        errors.append(f"{secid}: parsed ASK levels exceed reported count")

    if status == "VALID":
        bb, ba = number(row.get("best_bid")), number(row.get("best_ask"))
        bbl, bal = number(row.get("best_bid_lots")), number(row.get("best_ask_lots"))
        if not bid or not ask or bb is None or ba is None or bb <= 0 or ba <= 0:
            errors.append(f"{secid}: VALID book has non-positive or missing first level")
            return errors, warnings
        if ba <= bb:
            errors.append(f"{secid}: VALID book is locked or crossed")
        if not close(bb, bid[0][0]) or not close(ba, ask[0][0]):
            errors.append(f"{secid}: best bid/ask do not match level 1")
        if bbl is None or bal is None or not close(bbl, bid[0][1]) or not close(bal, ask[0][1]):
            errors.append(f"{secid}: best bid/ask lot counts do not match level 1")
        if any(p is None or q is None or p <= 0 or q <= 0 for p, q in bid + ask):
            errors.append(f"{secid}: invalid saved order-book level")
        if any(bid[i][0] < bid[i + 1][0] for i in range(len(bid) - 1)):
            errors.append(f"{secid}: BID levels are not sorted descending")
        if any(ask[i][0] > ask[i + 1][0] for i in range(len(ask) - 1)):
            errors.append(f"{secid}: ASK levels are not sorted ascending")

        mid = number(row.get("mid_price"))
        spread = number(row.get("spread_abs"))
        spread_bps = number(row.get("spread_bps"))
        expected_mid = (bb + ba) / 2.0
        expected_spread = ba - bb
        expected_bps = expected_spread / expected_mid * 10000.0 if expected_mid > 0 else None
        if not close(mid, expected_mid): errors.append(f"{secid}: mid_price mismatch")
        if not close(spread, expected_spread): errors.append(f"{secid}: spread_abs mismatch")
        if not close(spread_bps, expected_bps): errors.append(f"{secid}: spread_bps mismatch")

        def recalc(side_levels):
            use = side_levels[:5]
            lots = sum(q for _, q in use)
            shares = lots * lot
            notional = sum(p * q * lot for p, q in use)
            return lots, shares, notional
        bid_lots, bid_shares, bid_notional = recalc(bid)
        ask_lots, ask_shares, ask_notional = recalc(ask)
        checks = [
            ("bid_top5_lots", bid_lots), ("offer_top5_lots", ask_lots),
            ("bid_top5_shares", bid_shares), ("offer_top5_shares", ask_shares),
            ("bid_top5_notional_rub", bid_notional), ("offer_top5_notional_rub", ask_notional),
        ]
        for field, expected in checks:
            if not close(number(row.get(field)), expected): errors.append(f"{secid}: {field} mismatch")
        imbalance = (bid_notional - ask_notional) / (bid_notional + ask_notional) if bid_notional + ask_notional > 0 else None
        if not close(number(row.get("depth_imbalance_notional")), imbalance):
            errors.append(f"{secid}: depth imbalance mismatch")
    else:
        if status == "ONE_SIDED":
            warnings.append(f"{secid}: ONE_SIDED book")
        elif status == "EMPTY_BOOK":
            warnings.append(f"{secid}: EMPTY_BOOK")
        elif status in {"LOCKED_BOOK", "CROSSED_BOOK", "INVALID_LEVELS", "READ_ERROR", "BOOK_NOT_READY"}:
            warnings.append(f"{secid}: {status}")
    return errors, warnings


def validate_dataset(watchlist, status_rows, snapshot_rows, malformed):
    errors, warnings = [], []
    if malformed:
        errors.append(f"Snapshot CSV has {len(malformed)} malformed row(s)")
    if not watchlist:
        errors.append("Prepared watchlist is empty")
    if len(watchlist) > 50:
        errors.append("Watchlist exceeds hard cap of 50")

    watch_by_key = {}
    for row in watchlist:
        secid = (row.get("sec_code") or "").strip().upper()
        board = (row.get("class_code") or "").strip().upper()
        key = (board, secid)
        if not secid or not board:
            errors.append("Watchlist contains missing SECID/BOARDID")
        if key in watch_by_key:
            errors.append(f"Duplicate watchlist instrument {key}")
        watch_by_key[key] = row
        lot = number(row.get("lot_size"))
        if lot is None or lot <= 0:
            errors.append(f"{secid}: invalid watchlist lot size")
        if (row.get("weekend_session_flag") or "").strip().upper() not in TRUE_FLAGS:
            errors.append(f"{secid}: watchlist instrument lacks explicit weekend-session permission")
        if (row.get("instrument_class") or "").strip().upper() not in {"COMMON_SHARE", "PREFERRED_SHARE"}:
            errors.append(f"{secid}: non-share instrument in watchlist")

    status_by_pair = defaultdict(list)
    for row in status_rows:
        run_id = (row.get("run_id") or "").strip()
        board = (row.get("class_code") or "").strip().upper()
        secid = (row.get("secid") or "").strip().upper()
        key = (run_id, board, secid)
        status_by_pair[key].append(row)
        if (board, secid) not in watch_by_key:
            errors.append(f"Status report contains non-watchlist instrument {board}/{secid}")
        state = (row.get("subscription_state") or "").strip().upper()
        if state not in SUCCESS_SUBSCRIPTIONS | FAILED_SUBSCRIPTIONS:
            errors.append(f"{secid}: unknown subscription state {state!r}")
        official_lot = number(row.get("official_lot_size"))
        quik_lot = number(row.get("quik_lot_size"))
        if state in SUCCESS_SUBSCRIPTIONS and (official_lot is None or quik_lot is None or not close(official_lot, quik_lot)):
            errors.append(f"{secid}: successful subscription without matching lot sizes")

    duplicate_status = [key for key, rows in status_by_pair.items() if len(rows) != 1]
    for key in duplicate_status:
        errors.append(f"Duplicate subscription status rows for {key}")

    snapshot_by_pair = defaultdict(list)
    status_counts = Counter()
    run_sample_keys = set()
    for row in snapshot_rows:
        run_id = (row.get("run_id") or "").strip()
        board = (row.get("class_code") or "").strip().upper()
        secid = (row.get("secid") or "").strip().upper()
        pair = (run_id, board, secid)
        snapshot_by_pair[pair].append(row)
        if (board, secid) not in watch_by_key:
            errors.append(f"Snapshot contains non-watchlist instrument {board}/{secid}")
        sample_no = (row.get("sample_no") or "").strip()
        key = (run_id, sample_no, board, secid)
        if key in run_sample_keys:
            errors.append(f"Duplicate run/sample/instrument key {key}")
        run_sample_keys.add(key)
        state = (row.get("book_status") or "").strip().upper()
        status_counts[state] += 1
        row_errors, row_warnings = validate_snapshot_row(row)
        errors.extend([f"Row {row.get('sample_no')} {secid}: {x}" for x in row_errors])
        warnings.extend([f"Row {row.get('sample_no')} {secid}: {x}" for x in row_warnings])
        expected = watch_by_key.get((board, secid))
        if expected:
            if not close(number(row.get("lot_size")), number(expected.get("lot_size"))):
                errors.append(f"{secid}: snapshot lot size differs from prepared watchlist")

    # Every run should record a subscription outcome for each prepared security.
    run_ids = {key[0] for key in status_by_pair}
    for run_id in run_ids:
        for board, secid in watch_by_key:
            entries = status_by_pair.get((run_id, board, secid), [])
            if len(entries) != 1:
                errors.append(f"Run {run_id}: missing/duplicate subscription outcome for {secid}")

    for pair, rows in snapshot_by_pair.items():
        run_id, board, secid = pair
        if len(rows) != 60:
            warnings.append(f"Run {run_id} {secid}: {len(rows)} snapshots (expected 60)")
        sample_numbers = sorted(int(r["sample_no"]) for r in rows if (r.get("sample_no") or "").isdigit())
        if sample_numbers and sample_numbers != list(range(1, len(sample_numbers) + 1)):
            errors.append(f"Run {run_id} {secid}: sample numbers are not a contiguous sequence")
        status_entry = status_by_pair.get((run_id, board, secid), [])
        if status_entry and status_entry[0].get("subscription_state", "").strip().upper() in FAILED_SUBSCRIPTIONS:
            errors.append(f"{secid}: snapshots exist despite failed subscription status")
    for key, rows in status_by_pair.items():
        state = (rows[0].get("subscription_state") or "").strip().upper()
        has_snapshots = key in snapshot_by_pair
        if state in SUCCESS_SUBSCRIPTIONS and not has_snapshots:
            warnings.append(f"Run {key[0]} {key[2]}: subscribed but no snapshots found")
        if state in FAILED_SUBSCRIPTIONS:
            if has_snapshots:
                errors.append(f"Run {key[0]} {key[2]}: failed subscription has snapshots")
            warnings.append(f"Run {key[0]} {key[2]} {key[2]}: subscription not available ({state})")

    if not snapshot_rows:
        warnings.append("No order-book snapshots have been collected yet")
    return {"errors": errors, "warnings": warnings, "status_counts": status_counts,
            "snapshot_pairs": len(snapshot_by_pair), "status_pairs": len(status_by_pair)}


def synthetic_valid_row(secid="SBER", sample_no="1"):
    row = {field: "" for field in SNAPSHOT_FIELDS}
    row.update({
        "run_id": "RUN", "sample_no": sample_no, "local_timestamp": "2026-11-21 10:05:00",
        "server_date": "23.11.2026", "server_time": "10:05:00", "class_code": "TQBR",
        "secid": secid, "lot_size": "1", "subscription_state": "SUBSCRIBED", "book_status": "VALID",
        "bid_count_reported": "2", "offer_count_reported": "2", "bid_levels_parsed": "2", "offer_levels_parsed": "2",
        "best_bid": "100", "best_bid_lots": "10", "best_ask": "100.1", "best_ask_lots": "20",
        "mid_price": "100.05", "spread_abs": "0.1", "spread_bps": str(0.1 / 100.05 * 10000),
        "bid_top5_lots": "15", "offer_top5_lots": "25", "bid_top5_shares": "15", "offer_top5_shares": "25",
        "bid_top5_notional_rub": "1499.5", "offer_top5_notional_rub": "2503",
        "depth_imbalance_notional": str((1499.5 - 2503) / (1499.5 + 2503)),
        "bid1_price": "100", "bid1_lots": "10", "bid2_price": "99.9", "bid2_lots": "5",
        "offer1_price": "100.1", "offer1_lots": "20", "offer2_price": "100.2", "offer2_lots": "5",
    })
    return row


def run_self_tests() -> int:
    tests = []
    base = synthetic_valid_row()
    e, w = validate_snapshot_row(base)
    tests.append(("VALID_SNAPSHOT_PASSES", not e and not w))
    row = synthetic_valid_row(); row["spread_bps"] = "999"
    e, _ = validate_snapshot_row(row); tests.append(("SPREAD_BPS_MISMATCH_REJECTED", bool(e)))
    row = synthetic_valid_row(); row["depth_imbalance_notional"] = "0"
    e, _ = validate_snapshot_row(row); tests.append(("DEPTH_IMBALANCE_MISMATCH_REJECTED", bool(e)))
    row = synthetic_valid_row(); row["bid1_price"] = "99"
    e, _ = validate_snapshot_row(row); tests.append(("BEST_BID_LEVEL_MISMATCH_REJECTED", bool(e)))
    row = synthetic_valid_row(); row["bid2_price"] = "100.2"
    e, _ = validate_snapshot_row(row); tests.append(("BID_SORT_ORDER_CHECKED", bool(e)))
    row = synthetic_valid_row(); row["offer1_price"] = "99"
    e, _ = validate_snapshot_row(row); tests.append(("CROSSED_BOOK_REJECTED", bool(e)))
    row = synthetic_valid_row(); row["bid1_lots"] = "-1"
    e, _ = validate_snapshot_row(row); tests.append(("NEGATIVE_DEPTH_REJECTED", bool(e)))
    row = synthetic_valid_row(); row["book_status"] = "ONE_SIDED"; row["best_ask"] = ""; row["offer1_price"] = ""
    e, w = validate_snapshot_row(row); tests.append(("ONE_SIDED_BOOK_WARNING_NOT_ERROR", not e and bool(w)))
    row = synthetic_valid_row(); row["book_status"] = "EMPTY_BOOK"; row["best_bid"] = ""; row["best_ask"] = ""
    e, w = validate_snapshot_row(row); tests.append(("EMPTY_BOOK_WARNING_NOT_ERROR", not e and bool(w)))
    row = synthetic_valid_row(); row["lot_size"] = "0"
    e, _ = validate_snapshot_row(row); tests.append(("NONPOSITIVE_LOT_REJECTED", bool(e)))
    row = synthetic_valid_row(); row["subscription_state"] = "NOT_SUBSCRIBED"
    e, _ = validate_snapshot_row(row); tests.append(("UNSUBSCRIBED_SNAPSHOT_REJECTED", bool(e)))

    watch = [{"class_code": "TQBR", "sec_code": "SBER", "lot_size": "1", "weekend_session_flag": "1", "instrument_class": "COMMON_SHARE"}]
    status = [{"run_id": "RUN", "class_code": "TQBR", "secid": "SBER", "official_lot_size": "1", "quik_lot_size": "1", "subscription_state": "SUBSCRIBED_BY_SCRIPT"}]
    snapshots = [synthetic_valid_row(sample_no=str(i)) for i in range(1, 61)]
    report = validate_dataset(watch, status, snapshots, [])
    tests.append(("60_SAMPLE_MULTIROW_DATASET_PASSES", not report["errors"]))
    bad_status = [dict(status[0], subscription_state="SUBSCRIBE_FAILED")]
    report = validate_dataset(watch, bad_status, snapshots, [])
    tests.append(("FAILED_SUBSCRIPTION_WITH_SNAPSHOTS_REJECTED", bool(report["errors"])))
    watch_bad = [dict(watch[0], weekend_session_flag="0")]
    report = validate_dataset(watch_bad, status, snapshots, [])
    tests.append(("WEEKEND_PERMISSION_REQUIRED", any("weekend-session" in e for e in report["errors"])))
    malformed = [(2, 49, 50)]
    report = validate_dataset(watch, status, snapshots, malformed)
    tests.append(("MALFORMED_ROW_WIDTH_REJECTED", any("malformed" in e for e in report["errors"])) )
    tests.append(("NO_STRATEGY_APPROVAL_FIELD", "strategy_eligibility" not in SNAPSHOT_FIELDS))

    failures = 0
    print("=" * 72)
    print("PROJECT ALPHA — ORDERBOOK UNIVERSE QUALITY SELF-TEST")
    print("=" * 72)
    for name, ok in tests:
        print(f"{name}: {'PASS' if ok else 'FAIL'}")
        failures += not ok
    print(f"Total tests: {len(tests)}")
    print(f"Total test errors: {failures}")
    print("STATUS:", "SELF-TEST PASSED" if failures == 0 else "SELF-TEST FAILED")
    return 0 if failures == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return run_self_tests()
    print("=" * 76)
    print("PROJECT ALPHA — ORDERBOOK UNIVERSE QUALITY AUDIT")
    print(f"Version: {VERSION}")
    print("=" * 76)
    watchlist, wm, _ = read_strict_csv(WATCHLIST_FILE, WATCHLIST_FIELDS)
    status_rows, sm, _ = read_strict_csv(STATUS_FILE, STATUS_FIELDS)
    snapshots, malformed, _ = read_strict_csv(SNAPSHOT_FILE, SNAPSHOT_FIELDS)
    if wm or sm:
        raise ValueError("Malformed prepared watchlist or status file row widths")
    report = validate_dataset(watchlist, status_rows, snapshots, malformed)
    run_ids = sorted({r.get("run_id", "") for r in status_rows})
    print("Prepared watchlist instruments:", len(watchlist))
    print("Subscription report rows:", len(status_rows))
    print("Snapshot rows:", len(snapshots))
    print("Malformed snapshot rows:", len(malformed))
    print("Runs:", len(run_ids))
    print("Unique run/instrument subscription outcomes:", report["status_pairs"])
    print("Unique run/instrument snapshot groups:", report["snapshot_pairs"])
    print("\n--- SUBSCRIPTION STATUS ---")
    for key, count in Counter(r.get("subscription_state", "") for r in status_rows).items():
        print(f"{key}: {count}")
    print("\n--- BOOK STATUS ---")
    for key, count in report["status_counts"].items():
        print(f"{key}: {count}")
    print("\n--- VALIDATION RESULT ---")
    print("Errors:", len(report["errors"]))
    print("Warnings:", len(report["warnings"]))
    for issue in report["errors"][:40]: print("ERROR:", issue)
    for issue in report["warnings"][:40]: print("WARNING:", issue)
    print("Strategy eligibility remains NOT_APPROVED for every instrument.")
    print("No QUIK connection from Python. No orders were sent.")
    print("STATUS:", "VALIDATION FAILED" if report["errors"] else ("VALIDATION PASSED WITH WARNINGS" if report["warnings"] else "VALIDATION PASSED"))
    return 1 if report["errors"] else 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"AUDIT ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
