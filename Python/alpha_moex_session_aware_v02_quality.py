from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

import alpha_moex_session_aware_v02 as layer

VERSION = "0.1"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
HISTORY_ROOT = PROJECT_ROOT / "TradingRobotData" / "alpha_multistock_history_v01"
COVERAGE_DIRNAME = "coverage_audit_v01"
OUTPUT_DIRNAME = "session_aware_v02"


def load_csv(path: Path, expected: list[str]) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(path)
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        if reader.fieldnames != expected:
            raise ValueError(
                f"Unexpected columns in {path.name}.\n"
                f"Expected: {expected}\nFound: {reader.fieldnames}"
            )
        rows = []
        for line_no, row in enumerate(reader, start=2):
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"Malformed row in {path.name}, line {line_no}")
            rows.append({k: str(v).strip() for k, v in row.items()})
    return rows


def check(condition: bool, message: str, errors: list[str]) -> None:
    if not condition:
        errors.append(message)


def run_self_test() -> int:
    errors: list[str] = []
    cases = [
        (date(2025, 11, 1), "STANDARD_EXTENDED"),
        (date(2025, 11, 4), "NO_TRADING_EXPECTED"),
        (date(2025, 11, 22), "NO_TRADING_EXPECTED"),
        (date(2025, 11, 23), "NO_TRADING_EXPECTED"),
        (date(2025, 11, 29), "WEEKEND_DSWD"),
        (date(2025, 12, 6), "NO_TRADING_EXPECTED"),
        (date(2025, 12, 13), "WEEKEND_DSWD"),
        (date(2025, 12, 31), "NO_TRADING_EXPECTED"),
        (date(2026, 1, 3), "NO_TRADING_EXPECTED"),
        (date(2026, 1, 5), "STANDARD_EXTENDED"),
        (date(2026, 2, 23), "HOLIDAY_DSWD"),
        (date(2026, 3, 9), "STANDARD_EXTENDED"),
        (date(2026, 5, 1), "HOLIDAY_DSWD"),
        (date(2026, 5, 2), "WEEKEND_DSWD"),
        (date(2026, 5, 9), "NO_TRADING_EXPECTED"),
        (date(2026, 11, 4), "HOLIDAY_DSWD"),
        (date(2026, 11, 21), "WEEKEND_DSWD"),
        (date(2027, 1, 4), "UNVERIFIED_CALENDAR"),
    ]
    for day, expected in cases:
        actual = layer.classify_session_date(day)[0]
        check(actual == expected, f"{day}: expected {expected}, found {actual}", errors)
    check(layer.classify_session_date(date(2025, 11, 1))[1] == "MOEX_OFFICIAL_SPECIAL_TRADING_WEEKEND_2025",
          "MOEX 2025-11-01 working Saturday must use the standard session schedule", errors)
    check(layer.classify_session_date(date(2025, 11, 22))[1] == "MOEX_OFFICIAL_NO_TRADING_WEEKEND",
          "MOEX 2025-11-22 technical closure override missing", errors)
    check(layer.classify_session_date(date(2025, 11, 23))[1] == "MOEX_OFFICIAL_NO_TRADING_WEEKEND",
          "MOEX 2025-11-23 technical closure override missing", errors)
    check(layer.classify_session_date(date(2026, 11, 28))[0] == "NO_TRADING_EXPECTED",
          "MOEX 2026-09-04 revision: 2026-11-28 must be closed", errors)
    check(layer.classify_session_date(date(2026, 12, 5))[0] == "WEEKEND_DSWD",
          "MOEX 2026-09-04 revision: 2026-12-05 must be DSWD", errors)
    check(layer.phase_permission("MORNING_CONTINUOUS_TRADING", {"morning_session_flag": "N"}, 0)[0] is False,
          "No observed historical M1 activity must block morning eligibility", errors)
    check(layer.phase_permission("MORNING_CONTINUOUS_TRADING", {"morning_session_flag": "N"}, 5)[0] is True,
          "Observed historical M1 activity must provide historical evidence", errors)
    check(layer.phase_permission("DSWD_CONTINUOUS_TRADING", {"weekend_session_flag": ""}, 5)[0] is True,
          "Observed DSWD M1 activity should confirm historical phase trading", errors)
    check(layer.phase_permission("OFFICIAL_NO_TRADING_DATE", {}, 5)[0] is False,
          "Official no-trading date must always be blocked", errors)
    check(layer.classify_phase("NO_TRADING_EXPECTED", datetime(2025, 12, 31, 12, 0)) == "OFFICIAL_NO_TRADING_DATE",
          "Official no-trading phase label mismatch", errors)

    if errors:
        print("SELF-TEST FAILED")
        for err in errors:
            print("ERROR:", err)
        return 1
    print("SELF-TEST PASSED: 2025-2026 official session dates, calendar revisions, historical M1 permission evidence and closed-date blocking")
    print("No project data was read or modified.")
    return 0


def audit_dataset(root: Path, symbols: list[str]) -> dict[str, Any]:
    coverage = root / COVERAGE_DIRNAME
    outdir = coverage / OUTPUT_DIRNAME

    source_partial = load_csv(coverage / "alpha_multistock_partial_m5_v01.csv", layer.PARTIAL_COLUMNS)
    source_gaps = load_csv(coverage / "alpha_multistock_m1_gaps_v01.csv", layer.GAP_COLUMNS)
    source_daily = load_csv(coverage / "alpha_multistock_daily_coverage_v01.csv", layer.DAILY_COLUMNS)
    source_summary = load_csv(coverage / "alpha_multistock_coverage_summary_v01.csv", layer.SUMMARY_COLUMNS)
    instrument_flags = layer.read_instrument_session_flags(layer.INSTRUMENT_MASTER, symbols)

    calendar = load_csv(outdir / "alpha_session_calendar_v02.csv", layer.OUTPUT_FIELDS["calendar"])
    overlay = load_csv(outdir / "alpha_multistock_session_m5_overlay_v02.csv", layer.OUTPUT_FIELDS["overlay"])
    partials = load_csv(outdir / "alpha_multistock_session_partial_m5_v02.csv", layer.OUTPUT_FIELDS["partials"])
    gaps = load_csv(outdir / "alpha_multistock_session_m1_gaps_v02.csv", layer.OUTPUT_FIELDS["gaps"])
    daily = load_csv(outdir / "alpha_multistock_session_daily_quality_v02.csv", layer.OUTPUT_FIELDS["daily"])
    summary = load_csv(outdir / "alpha_multistock_session_quality_summary_v02.csv", layer.OUTPUT_FIELDS["summary"])

    errors: list[str] = []
    meta_path = outdir / "alpha_session_aware_meta_v02.json"
    check(meta_path.exists(), "Session-Aware v0.2 metadata file is missing", errors)
    if meta_path.exists():
        import json
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        check(meta.get("instrument_master_is_historical_timeline") is False,
              "Instrument Master snapshot must not be treated as a historical timeline", errors)
        check(bool(meta.get("instrument_master_snapshot_fetched_at_utc")),
              "Instrument Master snapshot timestamp is missing from metadata", errors)
        check(meta.get("historical_permission_basis") ==
              "ACTUAL_M1_SOURCE_OBSERVATION_IN_EACH_COMPLETE_M5_BAR_FOR_MORNING_EVENING_DSWD",
              "Historical session permission basis metadata mismatch", errors)
    warnings: list[str] = []

    # Basic row-count preservation and date-calendar integrity.
    check(len(partials) == len(source_partial), "Partial M5 output count differs from coverage input", errors)
    check(len(gaps) == len(source_gaps), "M1 gap output count differs from coverage input", errors)
    check(len(daily) == len(source_daily), "Daily output count differs from coverage input", errors)
    check(len(overlay) == sum(int(r["m5_rows"]) for r in source_summary), "M5 overlay total differs from history summary", errors)

    calendar_by_date: dict[str, dict[str, str]] = {}
    for row in calendar:
        key = row["date"]
        check(key not in calendar_by_date, f"Duplicate session calendar date: {key}", errors)
        calendar_by_date[key] = row
        session_type, _ = layer.classify_session_date(layer.parse_date(key))
        check(row["session_type"] == session_type, f"Incorrect session type on {key}", errors)
        check(row["calendar_source"] == "MOEX_2025_2026_OFFICIAL_SESSION_RULES", f"Unexpected calendar source on {key}", errors)

    date_types = Counter(r["session_type"] for r in calendar)
    if root.name == "20260824_20261121":
        check(date_types["STANDARD_EXTENDED"] == 64, "Expected 64 standard extended dates in pilot calendar", errors)
        check(date_types["WEEKEND_DSWD"] == 21, "Expected 21 weekend DSWD dates in pilot calendar", errors)
        check(date_types["HOLIDAY_DSWD"] == 1, "Expected one holiday DSWD date in pilot calendar", errors)
        check("2026-11-04" in calendar_by_date and calendar_by_date["2026-11-04"]["session_type"] == "HOLIDAY_DSWD", "2026-11-04 holiday DSWD override missing", errors)
        check("2026-11-21" in calendar_by_date and calendar_by_date["2026-11-21"]["session_type"] == "WEEKEND_DSWD", "2026-11-21 weekend DSWD classification missing", errors)

    # M5 overlay must be a one-to-one annotation of every original M5 bar.
    overlay_by_key: dict[tuple[str, str], dict[str, str]] = {}
    overlay_by_symbol: Counter[str] = Counter()
    eligible_by_symbol: Counter[str] = Counter()
    eligible_by_phase: dict[str, Counter[str]] = defaultdict(Counter)
    open_auction_by_symbol: Counter[str] = Counter()
    close_auction_by_symbol: Counter[str] = Counter()
    for row in overlay:
        key = (row["symbol"], row["datetime"])
        check(key not in overlay_by_key, f"Duplicate M5 overlay key: {key}", errors)
        overlay_by_key[key] = row
        overlay_by_symbol[row["symbol"]] += 1
        cal = calendar_by_date.get(row["session_date"])
        check(cal is not None, f"Overlay row has no calendar date: {key}", errors)
        if cal is None:
            continue
        stamp = layer.parse_dt(row["datetime"], "overlay datetime")
        expected_phase = layer.classify_phase(cal["session_type"], stamp)
        check(row["session_phase"] == expected_phase, f"Wrong phase for {key}: {row['session_phase']} != {expected_phase}", errors)
        permission_ok, permission_label = layer.phase_permission(expected_phase, instrument_flags[row["symbol"]], int(row["m1_count"]))
        flags = instrument_flags[row["symbol"]]
        for field in ("morning_session_flag", "evening_session_flag", "weekend_session_flag"):
            check(row[field] == flags[field], f"Instrument-master {field} mismatch for {key}", errors)
        check(row["phase_permission"] == permission_label, f"Wrong phase permission for {key}", errors)
        if not permission_ok:
            check(row["decision_eligible"] == "N", f"Bar with denied/unknown instrument session flag became eligible: {key}", errors)
        if row["session_phase"] == "OPENING_AUCTION":
            open_auction_by_symbol[row["symbol"]] += 1
        if row["session_phase"] == "CLOSING_AUCTION":
            close_auction_by_symbol[row["symbol"]] += 1

        is_complete = row["bar_quality"] == "COMPLETE_M1_5_OF_5" and int(row["m1_count"]) == 5
        capture_asof = None
        capture_asof_text = cal.get("capture_asof_msk", "")
        if capture_asof_text:
            capture_asof = layer.parse_dt(capture_asof_text, "calendar capture_asof_msk")
        capture_closed = layer.bar_closed_by_capture(stamp, row["capture_state"], capture_asof)
        expected_eligible = is_complete and permission_ok and capture_closed
        expected_flag = "Y" if expected_eligible else "N"
        check(row["decision_eligible"] == expected_flag, f"Incorrect decision eligibility for {key}", errors)
        if row["decision_eligible"] == "Y":
            eligible_by_symbol[row["symbol"]] += 1
            eligible_by_phase[row["symbol"]][expected_phase] += 1
            check(is_complete, f"Eligible bar is not complete: {key}", errors)
            check(expected_phase in layer.CONTINUOUS_PHASES, f"Auction/out-of-session bar incorrectly eligible: {key}", errors)
            check(permission_ok, f"Instrument session permission missing for eligible bar: {key}", errors)
            check(capture_closed, f"Open/unverified capture date incorrectly eligible: {key}", errors)
        check(row["decision_eligible"] in {"Y", "N"}, f"Invalid decision_eligible value for {key}", errors)

    source_m5_by_symbol = {r["symbol"]: int(r["m5_rows"]) for r in source_summary}
    for symbol in symbols:
        check(overlay_by_symbol[symbol] == source_m5_by_symbol.get(symbol, -1), f"M5 row count mismatch for {symbol}", errors)
        m5_path = root / "m5" / f"{symbol}_m5.csv"
        m5_source_rows = load_csv(m5_path, layer.M5_COLUMNS)
        m5_keys = [(r["symbol"], r["datetime"]) for r in m5_source_rows]
        check(len(m5_keys) == len(set(m5_keys)), f"Duplicate source M5 keys for {symbol}", errors)
        for key in m5_keys:
            check(key in overlay_by_key, f"Source M5 row missing from overlay: {key}", errors)

    # Every partial bucket must preserve its source key and be blocked from decisions.
    source_partial_keys = {(r["symbol"], r["datetime"]) for r in source_partial}
    output_partial_keys = {(r["symbol"], r["datetime"]) for r in partials}
    check(len(source_partial_keys) == len(source_partial), "Duplicate source partial M5 keys", errors)
    check(len(output_partial_keys) == len(partials), "Duplicate classified partial M5 keys", errors)
    check(source_partial_keys == output_partial_keys, "Classified partial M5 keys differ from source", errors)
    partial_class_counts = Counter(r["partial_class"] for r in partials)
    for row in partials:
        key = (row["symbol"], row["datetime"])
        ov = overlay_by_key.get(key)
        check(ov is not None, f"Partial M5 is missing from full overlay: {key}", errors)
        check(row["decision_eligible"] == "N", f"Partial M5 incorrectly decision-eligible: {key}", errors)
        if ov:
            check(ov["decision_eligible"] == "N", f"Partial M5 overlay incorrectly eligible: {key}", errors)
            check(int(ov["m1_count"]) == int(row["m1_count"]), f"Partial M1 count mismatch: {key}", errors)

    # Every gap must preserve its source endpoints and remain unconfirmed as a feed defect.
    source_gap_keys = {(r["symbol"], r["previous_m1"], r["next_m1"]) for r in source_gaps}
    output_gap_keys = {(r["symbol"], r["previous_m1"], r["next_m1"]) for r in gaps}
    check(len(source_gap_keys) == len(source_gaps), "Duplicate source M1 gap keys", errors)
    check(len(output_gap_keys) == len(gaps), "Duplicate classified M1 gap keys", errors)
    check(source_gap_keys == output_gap_keys, "Classified M1 gap keys differ from source", errors)
    gap_class_counts = Counter(r["gap_class"] for r in gaps)
    for row in gaps:
        day_key = layer.parse_dt(row["previous_m1"], "gap previous M1").date().isoformat()
        cal = calendar_by_date.get(day_key)
        check(cal is not None, f"Gap has no calendar date: {row['symbol']} {row['previous_m1']}", errors)
        if cal:
            exp_class, exp_review, exp_context = layer.classify_gap(row, cal["session_type"])
            check(row["gap_class"] == exp_class, f"Wrong gap class for {row['symbol']} {row['previous_m1']}", errors)
            check(row["review_level"] == exp_review, f"Wrong gap review level for {row['symbol']} {row['previous_m1']}", errors)
            check(row["session_context"] == exp_context, f"Wrong gap context for {row['symbol']} {row['previous_m1']}", errors)
        check(row["feed_defect_confirmed"] == "N", f"Gap incorrectly marked as confirmed feed defect: {row}", errors)

    # Daily outputs reconcile to source counts and overlay/gap observations.
    source_daily_map = {(r["symbol"], r["date"]): r for r in source_daily}
    daily_out_map: dict[tuple[str, str], dict[str, str]] = {}
    for row in daily:
        key = (row["symbol"], row["date"])
        check(key not in daily_out_map, f"Duplicate daily session-quality key: {key}", errors)
        daily_out_map[key] = row
        src = source_daily_map.get(key)
        check(src is not None, f"Daily output key absent in source: {key}", errors)
        if src:
            for field in ("m1_rows", "m5_rows", "m5_complete", "m5_partial"):
                check(row[field] == src[field], f"Daily {field} mismatch for {key}", errors)
        day_overlay = [r for r in overlay if (r["symbol"], r["session_date"]) == key]
        check(int(row["m5_rows"]) == len(day_overlay), f"Daily M5 rows do not reconcile for {key}", errors)
        check(int(row["decision_eligible_m5"]) == sum(r["decision_eligible"] == "Y" for r in day_overlay), f"Daily eligible M5 count mismatch for {key}", errors)
    check(set(daily_out_map) == set(source_daily_map), "Daily output keys differ from source", errors)

    # Final per-symbol summary reconciliation.
    summary_map = {r["symbol"]: r for r in summary}
    source_summary_map = {r["symbol"]: r for r in source_summary}
    check(set(summary_map) == set(symbols), "Session summary symbol set mismatch", errors)
    for symbol in symbols:
        row = summary_map.get(symbol)
        src = source_summary_map.get(symbol)
        if not row or not src:
            continue
        check(int(row["m1_rows"]) == int(src["m1_rows"]), f"Summary M1 count mismatch for {symbol}", errors)
        check(int(row["m5_rows"]) == int(src["m5_rows"]), f"Summary M5 count mismatch for {symbol}", errors)
        check(int(row["decision_eligible_m5"]) == eligible_by_symbol[symbol], f"Summary eligible count mismatch for {symbol}", errors)
        check(int(row["morning_eligible_m5"]) == eligible_by_phase[symbol]["MORNING_CONTINUOUS_TRADING"], f"Summary morning eligible count mismatch for {symbol}", errors)
        check(int(row["main_eligible_m5"]) == eligible_by_phase[symbol]["MAIN_CONTINUOUS_TRADING"], f"Summary main eligible count mismatch for {symbol}", errors)
        check(int(row["evening_eligible_m5"]) == eligible_by_phase[symbol]["EVENING_CONTINUOUS_TRADING"], f"Summary evening eligible count mismatch for {symbol}", errors)
        check(int(row["dswd_eligible_m5"]) == eligible_by_phase[symbol]["DSWD_CONTINUOUS_TRADING"], f"Summary DSWD eligible count mismatch for {symbol}", errors)
        check(int(row["opening_auction_m5"]) == open_auction_by_symbol[symbol], f"Summary opening auction count mismatch for {symbol}", errors)
        check(int(row["closing_auction_m5"]) == close_auction_by_symbol[symbol], f"Summary closing auction count mismatch for {symbol}", errors)
        sym_partial = [r for r in partials if r["symbol"] == symbol]
        check(int(row["partial_open_auction"]) == sum(r["partial_class"] == "EXPECTED_OPENING_AUCTION_BOUNDARY" for r in sym_partial), f"Summary opening partial count mismatch for {symbol}", errors)
        check(int(row["partial_close_auction"]) == sum(r["partial_class"] == "EXPECTED_CLOSING_AUCTION_BOUNDARY" for r in sym_partial), f"Summary closing partial count mismatch for {symbol}", errors)
        sym_gaps = [r for r in gaps if r["symbol"] == symbol]
        unresolved = sum(r["gap_class"].startswith("NO_M1_CANDLE_OBSERVED") for r in sym_gaps)
        known = sum(r["gap_class"] in {
            "OFFICIAL_CLOSING_AUCTION_START_GAP",
            "CLOSING_AUCTION_TO_EVENING_SESSION_TRANSITION",
            "NO_M1_CANDLE_REPORTED_DURING_CLOSING_AUCTION",
        } for r in sym_gaps)
        check(int(row["m1_gaps_total"]) == len(sym_gaps), f"Summary M1 gap count mismatch for {symbol}", errors)
        check(int(row["unresolved_intraday_gaps"]) == unresolved, f"Summary unresolved gap count mismatch for {symbol}", errors)
        check(int(row["known_auction_related_gaps"]) == known, f"Summary known auction gap count mismatch for {symbol}", errors)
        if row["latest_date_capture_state"] == "SESSION_OPEN_AT_CAPTURE":
            latest_rows = [r for r in overlay if r["symbol"] == symbol and r["session_date"] == row["latest_date"]]
            for latest_row in latest_rows:
                cal = calendar_by_date[latest_row["session_date"]]
                asof = layer.parse_dt(cal["capture_asof_msk"], "calendar capture_asof_msk") if cal["capture_asof_msk"] else None
                stamp = layer.parse_dt(latest_row["datetime"], "latest M5 datetime")
                capture_complete = layer.bar_closed_by_capture(
                    stamp, latest_row["capture_state"], asof
                )
                if not capture_complete:
                    check(latest_row["decision_eligible"] == "N", f"M5 interval ending after capture is eligible for {symbol}: {latest_row['datetime']}", errors)

    # Fixed pilot invariants for the dataset actually under test.
    if root.name == "20260824_20261121":
        check(partial_class_counts["EXPECTED_OPENING_AUCTION_BOUNDARY"] == 430, "Expected 430 opening-auction partial buckets", errors)
        check(partial_class_counts["EXPECTED_CLOSING_AUCTION_BOUNDARY"] == 320, "Expected 320 closing-auction partial buckets", errors)
        check(gap_class_counts["OFFICIAL_CLOSING_AUCTION_START_GAP"] == 320, "Expected 320 18:54->18:57 closing-auction starts", errors)
        check(gap_class_counts["CLOSING_AUCTION_TO_EVENING_SESSION_TRANSITION"] == 64, "Expected 64 closing-auction/evening transitions", errors)
        check(gap_class_counts["SESSION_PHASE_TRANSITION_OR_UNCLASSIFIED_GAP"] == 0, "Unclassified session transitions remain", errors)
        check(gap_class_counts["CROSS_DATE_SESSION_BOUNDARY"] == 425, "Expected 425 cross-date boundaries", errors)

    result = {
        "errors": errors,
        "warnings": warnings,
        "overlay_rows": len(overlay),
        "partial_rows": len(partials),
        "gap_rows": len(gaps),
        "calendar_rows": len(calendar),
        "partial_class_counts": partial_class_counts,
        "gap_class_counts": gap_class_counts,
        "eligible_by_symbol": eligible_by_symbol,
        "date_types": date_types,
    }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="PROJECT ALPHA Session-Aware Data Layer Quality Audit v0.2")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--date-key", required=False, default="20260824_20261121")
    parser.add_argument("--symbols", nargs="+", default=layer.DEFAULT_SYMBOLS)
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

    root = HISTORY_ROOT / args.date_key
    print("=" * 76)
    print("PROJECT ALPHA — SESSION-AWARE DATA LAYER QUALITY AUDIT v0.2")
    print("Dataset:", root)
    print("Symbols:", ", ".join(s.upper() for s in args.symbols))
    print("Mode: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS")
    print("=" * 76)
    try:
        result = audit_dataset(root, [s.upper() for s in args.symbols])
        print("\n--- INPUT/OUTPUT COUNTS ---")
        print("Session dates:", result["calendar_rows"])
        print("M5 overlay rows:", result["overlay_rows"])
        print("Partial M5 rows:", result["partial_rows"])
        print("M1 gap rows:", result["gap_rows"])
        print("\n--- SESSION TYPES ---")
        for key, value in sorted(result["date_types"].items()):
            print(f"{key}: {value}")
        print("\n--- PARTIAL CLASSES ---")
        for key, value in sorted(result["partial_class_counts"].items()):
            print(f"{key}: {value}")
        print("\n--- GAP CLASSES ---")
        for key, value in sorted(result["gap_class_counts"].items()):
            print(f"{key}: {value}")
        print("\n--- DECISION-ELIGIBLE M5 ---")
        for key, value in sorted(result["eligible_by_symbol"].items()):
            print(f"{key}: {value}")
        print("\nErrors:", len(result["errors"]))
        if result["errors"]:
            for err in result["errors"][:50]:
                print("ERROR:", err)
            if len(result["errors"]) > 50:
                print("Additional errors:", len(result["errors"]) - 50)
            print("STATUS: SESSION-AWARE VALIDATION FAILED")
            return 1
        print("STATUS: SESSION-AWARE DATA LAYER VALIDATION PASSED")
        print("Overlay is a one-to-one annotation of the source M5 bars.")
        print("Only complete bars in verified continuous sessions after session close are eligible.")
        print("No gap is labelled as a confirmed feed defect.")
        print("Source files were not modified. No QUIK. No orders.")
        print("=" * 76)
        return 0
    except Exception as exc:
        print("\nAUDIT ERROR:", type(exc).__name__, str(exc))
        print("Source files were not modified. No network or trading operations were performed.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
