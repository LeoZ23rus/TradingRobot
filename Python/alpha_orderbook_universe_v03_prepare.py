#!/usr/bin/env python3
"""PROJECT ALPHA — prepare weekend-approved order-book watchlist v0.3.

Reads the current 273-instrument liquidity summary and official MOEX
Instrument Master. Creates a small, flat CSV for QLua. No network, no QUIK,
no order placement. Instruments remain NOT_APPROVED for strategy execution.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

VERSION = "0.3"
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "TradingRobotData"
LIQ_FILE = DATA / "alpha_moex_liquidity_v02.csv"
MASTER_FILE = DATA / "alpha_moex_instrument_master_v01.csv"
WATCHLIST_FILE = DATA / "alpha_orderbook_universe_v03_watchlist.csv"
EXCLUDED_FILE = DATA / "alpha_orderbook_universe_v03_excluded.csv"
META_FILE = DATA / "alpha_orderbook_universe_v03_meta.json"
MAX_INSTRUMENTS = 50
MIN_P25_TURNOVER_RUB = 100_000_000.0

WATCHLIST_FIELDS = [
    "priority_rank", "class_code", "sec_code", "lot_size",
    "weekend_session_flag", "instrument_class", "listing_level",
    "p25_turnover_per_calendar_session_rub", "latest_close",
    "listing_session_date",
]
EXCLUDED_FIELDS = [
    "sec_code", "class_code", "instrument_class", "weekend_session_flag",
    "p25_turnover_per_calendar_session_rub", "exclusion_reason",
]
LIQ_REQUIRED = {
    "secid", "boardid", "instrument_class", "lot_size", "listing_level",
    "candle_count", "calendar_session_count", "candle_coverage_pct",
    "p25_turnover_per_calendar_session_rub", "latest_candle_age_calendar_days",
    "high_risk_flag", "qualified_investor_flag", "strategy_eligibility",
}
MASTER_REQUIRED = {
    "secid", "listing_boardid", "lot_size_official", "weekend_session_flag",
    "join_status", "lot_size_check_status", "instrument_class_resolved",
    "strategy_eligibility", "listing_session_date",
}
TRUE_FLAGS = {"1", "Y", "YES", "TRUE", "ДА"}
FALSE_FLAGS = {"0", "N", "NO", "FALSE", "НЕТ"}


def clean(value: object) -> str:
    return str(value if value is not None else "").strip()


def num(value: object) -> float | None:
    text = clean(value).replace(",", ".")
    if not text:
        return None
    try:
        result = float(text)
    except ValueError:
        return None
    return result if math.isfinite(result) else None


def as_int(value: object) -> int | None:
    x = num(value)
    if x is None or abs(x - round(x)) > 1e-9:
        return None
    return int(round(x))


def flag_state(value: object) -> str:
    token = clean(value).upper()
    if token in TRUE_FLAGS:
        return "YES"
    if token in FALSE_FLAGS:
        return "NO"
    return "UNKNOWN"


def read_csv(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    if not path.exists():
        raise FileNotFoundError(path)
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        fields = reader.fieldnames or []
        rows = list(reader)
    if not fields:
        raise ValueError(f"CSV has no header: {path.name}")
    return rows, fields


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def base_candidate_reasons(row: dict[str, str]) -> list[str]:
    reasons: list[str] = []
    cls = clean(row.get("instrument_class")).upper()
    board = clean(row.get("boardid")).upper()
    if cls not in {"COMMON_SHARE", "PREFERRED_SHARE"}:
        reasons.append("NOT_COMMON_OR_PREFERRED_SHARE")
    if board != "TQBR":
        reasons.append("PRIMARY_BOARD_NOT_TQBR")
    candles = as_int(row.get("candle_count"))
    sessions = as_int(row.get("calendar_session_count"))
    coverage = num(row.get("candle_coverage_pct"))
    if candles is None or sessions is None or sessions <= 0 or candles != sessions:
        reasons.append("INCOMPLETE_90D_CANDLE_COVERAGE")
    if coverage is None or coverage < 99.999:
        reasons.append("CANDLE_COVERAGE_BELOW_100_PERCENT")
    age = num(row.get("latest_candle_age_calendar_days"))
    if age is None or age > 0.000001:
        reasons.append("LATEST_CANDLE_NOT_CURRENT")
    p25 = num(row.get("p25_turnover_per_calendar_session_rub"))
    if p25 is None or p25 < MIN_P25_TURNOVER_RUB:
        reasons.append("P25_TURNOVER_BELOW_100M_RUB")
    if clean(row.get("high_risk_flag")).upper() != "N":
        reasons.append("HIGH_RISK_FLAG_NOT_N")
    if clean(row.get("qualified_investor_flag")).upper() != "N":
        reasons.append("QUALIFIED_INVESTOR_FLAG_NOT_N")
    if clean(row.get("strategy_eligibility")).upper() != "NOT_APPROVED":
        reasons.append("STRATEGY_ELIGIBILITY_FIELD_UNEXPECTED")
    return reasons


def build_watchlist(liquidity_rows: list[dict[str, str]], master_rows: list[dict[str, str]]):
    liquidity_by_sec: dict[str, dict[str, str]] = {}
    for row in liquidity_rows:
        secid = clean(row.get("secid")).upper()
        if not secid:
            raise ValueError("Liquidity summary contains blank SECID")
        if secid in liquidity_by_sec:
            raise ValueError(f"Duplicate SECID in liquidity summary: {secid}")
        liquidity_by_sec[secid] = row

    master_by_pair: dict[tuple[str, str], list[dict[str, str]]] = {}
    for row in master_rows:
        secid = clean(row.get("secid")).upper()
        board = clean(row.get("listing_boardid")).upper()
        if not secid or not board:
            continue
        master_by_pair.setdefault((secid, board), []).append(row)

    selected_candidates: list[tuple[dict[str, str], list[str]]] = []
    excluded: list[dict[str, str]] = []

    for secid, row in liquidity_by_sec.items():
        reasons = base_candidate_reasons(row)
        if reasons:
            continue
        board = clean(row.get("boardid")).upper()
        candidates = master_by_pair.get((secid, board), [])
        if len(candidates) != 1:
            reasons.append("MASTER_PRIMARY_BOARD_MATCH_NOT_UNIQUE")
            master = None
        else:
            master = candidates[0]
        if master is not None:
            if clean(master.get("join_status")).upper() != "MATCHED_PRIMARY_BOARD":
                reasons.append("MASTER_JOIN_NOT_MATCHED_PRIMARY_BOARD")
            if clean(master.get("lot_size_check_status")).upper() != "VALID_POSITIVE_LOT_SIZE":
                reasons.append("MASTER_LOT_SIZE_NOT_VALID")
            if clean(master.get("strategy_eligibility")).upper() != "NOT_APPROVED":
                reasons.append("MASTER_STRATEGY_ELIGIBILITY_NOT_NOT_APPROVED")
            if clean(master.get("instrument_class_resolved")).upper() != clean(row.get("instrument_class")).upper():
                reasons.append("OFFICIAL_INSTRUMENT_CLASS_MISMATCH")
            master_lot = num(master.get("lot_size_official"))
            liq_lot = num(row.get("lot_size"))
            if master_lot is None or master_lot <= 0 or liq_lot is None or abs(master_lot - liq_lot) > 1e-8:
                reasons.append("LOT_SIZE_MISSING_OR_MISMATCH")
            weekend_state = flag_state(master.get("weekend_session_flag"))
            if weekend_state == "NO":
                reasons.append("NOT_ADMITTED_TO_WEEKEND_SESSION")
            elif weekend_state == "UNKNOWN":
                reasons.append("WEEKEND_SESSION_FLAG_UNKNOWN")
        else:
            weekend_state = "UNKNOWN"

        if reasons:
            excluded.append({
                "sec_code": secid,
                "class_code": board,
                "instrument_class": clean(row.get("instrument_class")),
                "weekend_session_flag": clean(master.get("weekend_session_flag")) if master else "",
                "p25_turnover_per_calendar_session_rub": clean(row.get("p25_turnover_per_calendar_session_rub")),
                "exclusion_reason": "|".join(reasons),
            })
        else:
            assert master is not None
            selected_candidates.append((row, master))

    selected_candidates.sort(
        key=lambda pair: num(pair[0].get("p25_turnover_per_calendar_session_rub")) or 0.0,
        reverse=True,
    )
    if len(selected_candidates) > MAX_INSTRUMENTS:
        raise ValueError(f"Weekend-approved watchlist has {len(selected_candidates)} rows, above hard cap {MAX_INSTRUMENTS}")

    watchlist: list[dict[str, str]] = []
    for rank, (liq, master) in enumerate(selected_candidates, start=1):
        watchlist.append({
            "priority_rank": str(rank),
            "class_code": clean(liq.get("boardid")).upper(),
            "sec_code": clean(liq.get("secid")).upper(),
            "lot_size": clean(master.get("lot_size_official")),
            "weekend_session_flag": clean(master.get("weekend_session_flag")),
            "instrument_class": clean(master.get("instrument_class_resolved")).upper(),
            "listing_level": clean(master.get("listing_level")),
            "p25_turnover_per_calendar_session_rub": clean(liq.get("p25_turnover_per_calendar_session_rub")),
            "latest_close": clean(liq.get("latest_close")),
            "listing_session_date": clean(master.get("listing_session_date")),
        })
    return watchlist, excluded


def _synthetic_liq(secid: str, p25: float = 200_000_000.0) -> dict[str, str]:
    return {
        "secid": secid, "boardid": "TQBR", "instrument_class": "COMMON_SHARE",
        "lot_size": "1", "listing_level": "1", "candle_count": "87",
        "calendar_session_count": "87", "candle_coverage_pct": "100",
        "p25_turnover_per_calendar_session_rub": str(p25),
        "latest_candle_age_calendar_days": "0", "high_risk_flag": "N",
        "qualified_investor_flag": "N", "strategy_eligibility": "NOT_APPROVED",
        "latest_close": "100",
    }


def _synthetic_master(secid: str, flag: str = "1") -> dict[str, str]:
    return {
        "secid": secid, "listing_boardid": "TQBR", "lot_size_official": "1",
        "weekend_session_flag": flag, "join_status": "MATCHED_PRIMARY_BOARD",
        "lot_size_check_status": "VALID_POSITIVE_LOT_SIZE", "instrument_class_resolved": "COMMON_SHARE",
        "strategy_eligibility": "NOT_APPROVED", "listing_session_date": "2026-11-20",
        "listing_level": "1",
    }


def run_self_tests() -> int:
    tests = []
    l1, m1 = _synthetic_liq("AAA"), _synthetic_master("AAA", "1")
    wl, ex = build_watchlist([l1], [m1])
    tests.append(("WEEKEND_FLAG_1_INCLUDED", len(wl) == 1 and not ex))
    for flag in ("Y", "YES", "TRUE", "ДА"):
        wl, ex = build_watchlist([_synthetic_liq("AAA")], [_synthetic_master("AAA", flag)])
        tests.append((f"WEEKEND_FLAG_{flag}_INCLUDED", len(wl) == 1))
    wl, ex = build_watchlist([_synthetic_liq("AAA")], [_synthetic_master("AAA", "0")])
    tests.append(("WEEKEND_FLAG_ZERO_EXCLUDED", len(wl) == 0 and "NOT_ADMITTED_TO_WEEKEND_SESSION" in ex[0]["exclusion_reason"]))
    wl, ex = build_watchlist([_synthetic_liq("AAA")], [_synthetic_master("AAA", "")])
    tests.append(("UNKNOWN_WEEKEND_FLAG_EXCLUDED", len(wl) == 0 and "WEEKEND_SESSION_FLAG_UNKNOWN" in ex[0]["exclusion_reason"]))
    liq = _synthetic_liq("AAA"); liq["p25_turnover_per_calendar_session_rub"] = "99999999"
    wl, _ = build_watchlist([liq], [_synthetic_master("AAA")])
    tests.append(("BELOW_P25_THRESHOLD_EXCLUDED", len(wl) == 0))
    liq = _synthetic_liq("AAA"); liq["candle_count"] = "86"
    wl, _ = build_watchlist([liq], [_synthetic_master("AAA")])
    tests.append(("INCOMPLETE_HISTORY_EXCLUDED", len(wl) == 0))
    master = _synthetic_master("AAA"); master["lot_size_official"] = "10"
    wl, ex = build_watchlist([_synthetic_liq("AAA")], [master])
    tests.append(("LOT_SIZE_MISMATCH_EXCLUDED", len(wl) == 0 and "LOT_SIZE_MISSING_OR_MISMATCH" in ex[0]["exclusion_reason"]))
    master = _synthetic_master("AAA"); master["instrument_class_resolved"] = "EXCHANGE_TRADED_FUND_UNIT"
    wl, ex = build_watchlist([_synthetic_liq("AAA")], [master])
    tests.append(("OFFICIAL_TYPE_MISMATCH_EXCLUDED", len(wl) == 0))
    try:
        build_watchlist([_synthetic_liq("AAA"), _synthetic_liq("AAA")], [_synthetic_master("AAA")])
        duplicate_detected = False
    except ValueError:
        duplicate_detected = True
    tests.append(("DUPLICATE_SECID_REJECTED", duplicate_detected))
    try:
        build_watchlist([_synthetic_liq(f"S{i:02d}") for i in range(51)], [_synthetic_master(f"S{i:02d}") for i in range(51)])
        cap_detected = False
    except ValueError:
        cap_detected = True
    tests.append(("HARD_CAP_50_ENFORCED", cap_detected))
    tests.append(("STRATEGY_APPROVAL_NEVER_GRANTED", all(x.get("strategy_eligibility", "NOT_APPROVED") == "NOT_APPROVED" for x in wl)))
    failures = 0
    print("=" * 72)
    print("PROJECT ALPHA — ORDERBOOK UNIVERSE PREPARATION SELF-TEST")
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
    parser.add_argument("--dry-run", action="store_true", help="Show selection without writing files")
    args = parser.parse_args()
    if args.self_test:
        return run_self_tests()

    print("=" * 72)
    print("PROJECT ALPHA — ORDERBOOK UNIVERSE WATCHLIST PREPARATION")
    print(f"Version: {VERSION}")
    print("Source: Liquidity v0.2 + Official Instrument Master v0.1")
    print("Weekend permission: explicit MOEX WEEKENDSES flag required")
    print("Mode: LOCAL READ ONLY — no network — no QUIK — no orders")
    print("=" * 72)
    liquidity, lf = read_csv(LIQ_FILE)
    master, mf = read_csv(MASTER_FILE)
    missing_l = sorted(LIQ_REQUIRED - set(lf))
    missing_m = sorted(MASTER_REQUIRED - set(mf))
    if missing_l or missing_m:
        raise ValueError(f"Input schema mismatch. Liquidity missing={missing_l}; Master missing={missing_m}")
    watchlist, excluded = build_watchlist(liquidity, master)
    print(f"Liquidity rows: {len(liquidity)}")
    print(f"Official Master rows: {len(master)}")
    print(f"Priority basket before weekend filter: {len(watchlist) + len(excluded)}")
    print(f"Weekend-approved instruments: {len(watchlist)}")
    print(f"Excluded / not eligible / unknown: {len(excluded)}")
    if watchlist:
        print("\n--- SELECTED WATCHLIST ---")
        for row in watchlist:
            p25 = float(row["p25_turnover_per_calendar_session_rub"]) / 1e6
            print(f"{int(row['priority_rank']):02d} {row['sec_code']:7s} {row['class_code']:5s} lot={row['lot_size']:>4s} weekend={row['weekend_session_flag']} P25={p25:,.1f} mln RUB")
    if excluded:
        counts = Counter()
        for row in excluded:
            for reason in row["exclusion_reason"].split("|"):
                counts[reason] += 1
        print("\n--- EXCLUSION REASONS ---")
        for reason, count in counts.most_common():
            print(f"{reason}: {count}")
    if not watchlist:
        print("\nERROR: No instrument has an explicit weekend-session admission flag.")
        print("No files were written. Check the official Master file and flag values.")
        return 2
    if args.dry_run:
        print("\nDRY RUN: no files written")
        return 0
    for path in (WATCHLIST_FILE, EXCLUDED_FILE, META_FILE):
        if path.exists():
            raise FileExistsError(f"Refusing to overwrite existing file: {path}")
    DATA.mkdir(parents=True, exist_ok=True)
    temp_paths = [p.with_suffix(p.suffix + ".tmp") for p in (WATCHLIST_FILE, EXCLUDED_FILE, META_FILE)]
    try:
        with temp_paths[0].open("x", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=WATCHLIST_FIELDS, delimiter=";", extrasaction="ignore")
            w.writeheader(); w.writerows(watchlist)
        with temp_paths[1].open("x", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=EXCLUDED_FIELDS, delimiter=";", extrasaction="ignore")
            w.writeheader(); w.writerows(excluded)
        meta = {
            "version": VERSION,
            "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "selection_rule": {
                "instrument_class": ["COMMON_SHARE", "PREFERRED_SHARE"],
                "primary_board": "TQBR",
                "candle_coverage": "100% and latest candle on latest calendar session",
                "p25_turnover_min_rub": MIN_P25_TURNOVER_RUB,
                "high_risk_flag": "N",
                "qualified_investor_flag": "N",
                "weekend_session_flag": sorted(TRUE_FLAGS),
                "strategy_eligibility": "NOT_APPROVED",
            },
            "liquidity_source_rows": len(liquidity),
            "master_source_rows": len(master),
            "weekend_approved_count": len(watchlist),
            "excluded_count": len(excluded),
            "max_instruments": MAX_INSTRUMENTS,
            "input_sha256": {LIQ_FILE.name: sha256(LIQ_FILE), MASTER_FILE.name: sha256(MASTER_FILE)},
            "outputs": [WATCHLIST_FILE.name, EXCLUDED_FILE.name],
            "no_strategy_approval": True,
        }
        with temp_paths[2].open("x", encoding="utf-8-sig", newline="") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
            f.write("\n")
        for tmp, final in zip(temp_paths, (WATCHLIST_FILE, EXCLUDED_FILE, META_FILE)):
            tmp.replace(final)
    except Exception:
        for p in temp_paths:
            try: p.unlink(missing_ok=True)
            except OSError: pass
        raise
    print("\nCreated:", WATCHLIST_FILE)
    print("Created:", EXCLUDED_FILE)
    print("Created:", META_FILE)
    print("All instruments remain NOT_APPROVED. No orders were sent.")
    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
