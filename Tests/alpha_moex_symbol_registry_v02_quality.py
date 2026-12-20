#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PROJECT ALPHA — MOEX Symbol Registry Quality Audit v0.2

Read-only validator for alpha_moex_symbol_registry.py outputs.
Does not connect to MOEX/QUIK, modify source files, or place orders.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "TradingRobotData"
CLASSIFIED_FILE = DATA_DIR / "alpha_news_classified_v054.csv"
REGISTRY_FILE = DATA_DIR / "alpha_moex_symbol_registry_v02.csv"
ISIN_FILE = DATA_DIR / "alpha_moex_symbol_isin_v02.csv"
ISIN_RE = re.compile(r"\bRU[0-9A-Z]{10}\b", re.IGNORECASE)
ALLOWED_STATUSES = {
    "ACTIVE_SHARES_MARKET_BOARD",
    "SHARES_BOARD_NOT_CURRENTLY_TRADED",
    "SHARES_BOARD_STATUS_UNKNOWN",
    "NOT_IN_SHARES_MARKET",
    "MOEX_NO_RECORDS",
    "INSUFFICIENT_ISS_DATA",
    "API_ERROR",
}


def read_csv(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    if not path.exists():
        raise FileNotFoundError(f"Missing file: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        return list(reader), list(reader.fieldnames or [])


def extract_expected_symbols(rows: list[dict[str, str]]) -> tuple[set[str], Counter[str]]:
    symbols: set[str] = set()
    counts: Counter[str] = Counter()
    for row in rows:
        for secid in (row.get("classified_symbols") or "").split("|"):
            secid = secid.strip().upper()
            if secid:
                symbols.add(secid)
                counts[secid] += 1
    return symbols, counts


def extract_expected_isins(rows: list[dict[str, str]]) -> set[str]:
    found: set[str] = set()
    for row in rows:
        if "SECURITY_CODE_NOT_EXTRACTED" in (row.get("classification_reason") or "").upper():
            found.update(x.upper() for x in ISIN_RE.findall(row.get("title") or ""))
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate the PROJECT ALPHA MOEX symbol registry output")
    parser.add_argument("--classified", type=Path, default=CLASSIFIED_FILE)
    parser.add_argument("--registry", type=Path, default=REGISTRY_FILE)
    parser.add_argument("--isin", type=Path, default=ISIN_FILE)
    args = parser.parse_args()

    print("=" * 76)
    print("PROJECT ALPHA — MOEX SYMBOL REGISTRY QUALITY AUDIT")
    print("Quality audit version: 0.2")
    print("=" * 76)
    errors: list[str] = []
    warnings: list[str] = []

    try:
        classified_rows, classified_fields = read_csv(args.classified)
        registry_rows, registry_fields = read_csv(args.registry)
        isin_rows, isin_fields = read_csv(args.isin)
    except Exception as exc:
        print(f"INPUT ERROR: {exc}", file=sys.stderr)
        return 2

    expected_symbols, expected_symbol_counts = extract_expected_symbols(classified_rows)
    actual_symbols = [row.get("secid", "").strip().upper() for row in registry_rows]
    actual_symbol_set = set(x for x in actual_symbols if x)
    duplicate_symbols = sorted(x for x, count in Counter(actual_symbols).items() if x and count > 1)
    missing_symbols = sorted(expected_symbols - actual_symbol_set)
    extra_symbols = sorted(actual_symbol_set - expected_symbols)
    source_isins = extract_expected_isins(classified_rows)
    output_isins = {row.get("isin", "").strip().upper() for row in isin_rows if row.get("isin")}

    required_classified = {"classified_symbols", "classified_category", "event_id"}
    required_registry = {"secid", "news_group_count", "verification_status", "active_shares_boards", "http_status"}
    required_isin = {"isin", "verification_status", "event_id"}
    if not required_classified.issubset(classified_fields):
        errors.append("Classified input lacks required columns")
    if not required_registry.issubset(registry_fields):
        errors.append("Registry file lacks required columns")
    if not required_isin.issubset(isin_fields):
        errors.append("ISIN report lacks required columns")

    if duplicate_symbols:
        errors.append(f"Duplicate SECID rows: {', '.join(duplicate_symbols)}")
    if missing_symbols:
        errors.append(f"Missing SECID rows: {', '.join(missing_symbols)}")
    if extra_symbols:
        errors.append(f"Unexpected SECID rows: {', '.join(extra_symbols)}")

    status_counts = Counter(row.get("verification_status", "") for row in registry_rows)
    for row in registry_rows:
        secid = row.get("secid", "").strip().upper()
        status = row.get("verification_status", "")
        if status not in ALLOWED_STATUSES:
            errors.append(f"{secid}: invalid verification_status '{status}'")
        try:
            expected_count = expected_symbol_counts[secid]
            actual_count = int(row.get("news_group_count", ""))
            if expected_count != actual_count:
                errors.append(f"{secid}: news_group_count mismatch ({actual_count} != {expected_count})")
        except ValueError:
            errors.append(f"{secid}: news_group_count is not an integer")

    incomplete_statuses = {
        "API_ERROR", "INSUFFICIENT_ISS_DATA", "SHARES_BOARD_STATUS_UNKNOWN", "MOEX_NO_RECORDS"
    }
    for status in sorted(incomplete_statuses):
        n = status_counts.get(status, 0)
        if n:
            warnings.append(f"{status}: {n} instruments require manual investigation")

    if source_isins != output_isins:
        missing_isins = sorted(source_isins - output_isins)
        extra_isins = sorted(output_isins - source_isins)
        errors.append(f"ISIN lineage mismatch; missing={missing_isins}; extra={extra_isins}")
    for row in isin_rows:
        if row.get("verification_status") != "ISIN_ONLY_NOT_TREATED_AS_TICKER":
            errors.append(f"ISIN {row.get('isin', '')}: unexpected status")

    print("\n--- INPUT ---")
    print(f"Classified records: {len(classified_rows)}")
    print(f"Unique expected SECID values: {len(expected_symbols)}")
    print(f"Registry rows: {len(registry_rows)}")
    print(f"ISIN-only references in source: {len(source_isins)}")
    print(f"ISIN-only references in report: {len(isin_rows)}")

    print("\n--- MOEX VERIFICATION COUNTS ---")
    for status, count in sorted(status_counts.items()):
        print(f"{status}: {count}")

    confirmed = status_counts.get("ACTIVE_SHARES_MARKET_BOARD", 0)
    nonactive = status_counts.get("SHARES_BOARD_NOT_CURRENTLY_TRADED", 0)
    outside = status_counts.get("NOT_IN_SHARES_MARKET", 0)
    print("\n--- SUMMARY ---")
    print(f"Confirmed active shares-market board(s): {confirmed}")
    print(f"Shares-market board not currently traded: {nonactive}")
    print(f"No shares-market board in ISS board list: {outside}")
    print(f"Duplicate SECID rows: {len(duplicate_symbols)}")
    print(f"Missing SECID rows: {len(missing_symbols)}")
    print(f"Extra SECID rows: {len(extra_symbols)}")

    print("\n--- VALIDATION RESULT ---")
    print(f"Errors: {len(errors)}")
    print(f"Warnings: {len(warnings)}")
    for item in errors:
        print(f"ERROR: {item}")
    for item in warnings:
        print(f"WARNING: {item}")

    print("\nNo source files were modified.")
    print("No QUIK connection.")
    print("No orders were sent.")
    if errors:
        print("STATUS: VALIDATION FAILED")
        return 1
    if warnings:
        if status_counts.get("API_ERROR", 0) == len(registry_rows) and registry_rows:
            print("STATUS: STRUCTURE VALID — MOEX LOOKUP NOT COMPLETED (API_ERROR FOR ALL INSTRUMENTS)")
        else:
            print("STATUS: VALIDATION PASSED WITH UNVERIFIED INSTRUMENTS")
        return 0
    print("STATUS: VALIDATION PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
