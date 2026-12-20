#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PROJECT ALPHA — MOEX Market Universe Quality Audit v0.2

Read-only structural audit for alpha_moex_market_universe_v02.csv and its JSON
completion metadata. This validates completeness claims recorded by the fetcher,
identifier integrity, duplicates, safe eligibility flags and overlap with the
previous 36-symbol News Engine discovery registry. It does not independently
re-query MOEX and does not approve any instrument for trading.
"""
from __future__ import annotations

import csv
import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

VERSION = "0.2.1"
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "TradingRobotData"
INPUT_CSV = DATA_DIR / "alpha_moex_market_universe_v02.csv"
INPUT_META = DATA_DIR / "alpha_moex_market_universe_v02_meta.json"
KNOWN_REGISTRY = DATA_DIR / "alpha_moex_symbol_registry_v02.csv"

REQUIRED_FIELDS = {
    "secid", "shortname", "security_name", "isin", "regnumber",
    "issuer_id", "issuer_title", "security_type", "security_group",
    "primary_boardid", "reported_is_traded", "instrument_class",
    "universe_bucket", "source_engine", "source_market",
    "api_filter_is_trading", "strategy_eligibility", "raw_fields_json",
}
SECID_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,19}$")
ALLOWED_CLASSES = {
    "COMMON_SHARE", "PREFERRED_SHARE", "DEPOSITARY_RECEIPT",
    "FUND_UNIT_OR_ETF", "BOND", "UNKNOWN_REQUIRES_REVIEW",
}
ALLOWED_BUCKETS = {
    "EQUITY_CANDIDATE", "REVIEW_SEPARATELY", "NON_EQUITY_REVIEW",
    "UNCLASSIFIED_REVIEW",
}


def load_csv(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    if not path.exists():
        raise FileNotFoundError(f"Missing file: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        fields = list(reader.fieldnames or [])
        return list(reader), fields


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Missing metadata: {path}")
    with path.open("r", encoding="utf-8-sig") as f:
        payload = json.load(f)
    if not isinstance(payload, dict):
        raise ValueError("Metadata root must be a JSON object")
    return payload


def load_known_secids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    rows, _ = load_csv(path)
    return {str(r.get("secid") or "").strip().upper() for r in rows if str(r.get("secid") or "").strip()}


def validate(rows: list[dict[str, str]], fields: list[str], meta: dict[str, Any], known_secids: set[str]) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    missing_fields = REQUIRED_FIELDS.difference(fields)
    if missing_fields:
        errors.append("Missing required columns: " + ", ".join(sorted(missing_fields)))

    query = meta.get("query") or {}
    if meta.get("schema_version") != "0.2":
        errors.append(f"Unexpected metadata schema_version: {meta.get('schema_version')!r}")
    if meta.get("completed") is not True:
        errors.append("Metadata does not declare completed=true")
    if meta.get("endpoint") != "/iss/securities.json":
        errors.append(f"Unexpected endpoint: {meta.get('endpoint')!r}")
    if meta.get("response_format") != "compact":
        errors.append("Metadata response_format must be compact")
    if query.get("engine") != "stock" or query.get("market") != "shares" or str(query.get("is_trading")) != "1":
        errors.append("Metadata query filters are not engine=stock, market=shares, is_trading=1")
    if meta.get("tls_certificate_verification_required") is not True:
        errors.append("TLS certificate verification was not recorded as required")

    secids: list[str] = []
    category_counts: Counter[str] = Counter()
    bucket_counts: Counter[str] = Counter()
    blank_counts: Counter[str] = Counter()
    for index, row in enumerate(rows, start=2):
        secid = (row.get("secid") or "").strip().upper()
        if not SECID_RE.fullmatch(secid):
            errors.append(f"Row {index}: invalid SECID {secid!r}")
        secids.append(secid)
        if row.get("source_engine") != "stock" or row.get("source_market") != "shares":
            errors.append(f"Row {index} ({secid}): unexpected engine/market")
        if row.get("api_filter_is_trading") != "1":
            errors.append(f"Row {index} ({secid}): missing is_trading=1 filter marker")
        if row.get("strategy_eligibility") != "NOT_APPROVED":
            errors.append(f"Row {index} ({secid}): instrument was incorrectly marked approved")
        if row.get("instrument_class") not in ALLOWED_CLASSES:
            errors.append(f"Row {index} ({secid}): invalid instrument_class {row.get('instrument_class')!r}")
        if row.get("universe_bucket") not in ALLOWED_BUCKETS:
            errors.append(f"Row {index} ({secid}): invalid universe_bucket {row.get('universe_bucket')!r}")
        try:
            raw = json.loads(row.get("raw_fields_json") or "")
            if not isinstance(raw, dict):
                raise ValueError("raw fields is not object")
            raw_secid = str(raw.get("SECID") or raw.get("secid") or "").strip().upper()
            if raw_secid and raw_secid != secid:
                errors.append(f"Row {index} ({secid}): SECID mismatch in raw_fields_json")
        except Exception as exc:
            errors.append(f"Row {index} ({secid}): invalid raw_fields_json ({type(exc).__name__})")
        category_counts[row.get("instrument_class") or "<EMPTY>"] += 1
        bucket_counts[row.get("universe_bucket") or "<EMPTY>"] += 1
        for key in ("shortname", "isin", "security_type", "security_group", "issuer_title", "primary_boardid", "lot_size"):
            if not (row.get(key) or "").strip():
                blank_counts[key] += 1

    duplicates = sorted(secid for secid, count in Counter(secids).items() if secid and count > 1)
    if duplicates:
        errors.append(f"Duplicate SECID rows: {len(duplicates)}")

    meta_unique = meta.get("unique_secids")
    if not isinstance(meta_unique, int) or meta_unique != len(rows):
        errors.append(f"Metadata unique_secids={meta_unique!r} does not match CSV rows={len(rows)}")
    raw_count = meta.get("raw_rows_received")
    if not isinstance(raw_count, int) or raw_count < len(rows):
        errors.append(f"Invalid raw_rows_received metadata: {raw_count!r}")
    page_count = meta.get("page_count")
    pages = meta.get("pages")
    if not isinstance(page_count, int) or not isinstance(pages, list) or page_count != len(pages) or page_count < 1:
        errors.append("Pagination metadata is incomplete or inconsistent")
    elif any(p.get("http_status") != 200 for p in pages):
        errors.append("One or more pages did not return HTTP 200")
    if raw_count != len(rows) + sum((meta.get("duplicate_secids") or {}).values()):
        # Invalid SECID rows skipped can legitimately explain the remainder.
        accounted = len(rows) + sum((meta.get("duplicate_secids") or {}).values()) + int(meta.get("invalid_rows_skipped") or 0)
        if raw_count != accounted:
            warnings.append("Raw-to-output row count does not reconcile exactly; inspect duplicate/invalid row metadata")

    if meta.get("duplicate_secids"):
        warnings.append(f"ISS returned duplicate SECIDs: {len(meta['duplicate_secids'])}")
    if meta.get("invalid_rows_skipped", 0):
        warnings.append(f"Invalid ISS rows skipped: {meta['invalid_rows_skipped']}")
    unknown_count = category_counts.get("UNKNOWN_REQUIRES_REVIEW", 0)
    if unknown_count:
        warnings.append(f"Instrument type requires review for {unknown_count} securities")
    for field in ("security_type", "security_group", "issuer_title", "lot_size", "primary_boardid"):
        if blank_counts[field]:
            warnings.append(f"Blank {field}: {blank_counts[field]} rows")

    coverage = None
    missing_known: list[str] = []
    if known_secids:
        current = set(secids)
        missing_known = sorted(known_secids - current)
        coverage = {
            "known_registry_count": len(known_secids),
            "found_in_market_universe": len(known_secids & current),
            "not_found_in_currently_traded_filter": missing_known,
        }
        if missing_known:
            warnings.append(f"{len(missing_known)} of {len(known_secids)} News Engine discovery SECIDs are absent from current is_trading=1 universe")

    return {
        "errors": errors,
        "warnings": warnings,
        "category_counts": category_counts,
        "bucket_counts": bucket_counts,
        "blank_counts": blank_counts,
        "duplicate_secids": duplicates,
        "coverage": coverage,
    }


def self_test() -> int:
    # Exercise metadata decoding with both plain UTF-8 and UTF-8 BOM.
    # The v0.2 fetcher currently writes its JSON metadata through a shared
    # UTF-8-SIG writer, so the validator must accept that valid representation.
    bom_json_test = False
    plain_json_test = False
    try:
        with tempfile.TemporaryDirectory(prefix="alpha_universe_qa_") as temp_dir:
            bom_path = Path(temp_dir) / "meta_bom.json"
            plain_path = Path(temp_dir) / "meta_plain.json"
            bom_path.write_bytes(b"\xef\xbb\xbf{\"schema_version\":\"0.2\"}")
            plain_path.write_text("{\"schema_version\":\"0.2\"}", encoding="utf-8")
            bom_json_test = load_json(bom_path).get("schema_version") == "0.2"
            plain_json_test = load_json(plain_path).get("schema_version") == "0.2"
    except Exception:
        bom_json_test = False
        plain_json_test = False

    sample_fields = list(REQUIRED_FIELDS)
    common = {k: "" for k in sample_fields}
    common.update({
        "secid": "AAA", "instrument_class": "COMMON_SHARE", "universe_bucket": "EQUITY_CANDIDATE",
        "source_engine": "stock", "source_market": "shares", "api_filter_is_trading": "1",
        "strategy_eligibility": "NOT_APPROVED", "raw_fields_json": '{"SECID":"AAA"}',
    })
    meta = {
        "schema_version": "0.2", "completed": True, "endpoint": "/iss/securities.json", "response_format": "compact",
        "query": {"engine": "stock", "market": "shares", "is_trading": "1"},
        "tls_certificate_verification_required": True, "unique_secids": 1,
        "raw_rows_received": 1, "page_count": 1, "pages": [{"http_status": 200}],
        "duplicate_secids": {}, "invalid_rows_skipped": 0,
    }
    report = validate([common], sample_fields, meta, set())
    dup_report = validate([common, common], sample_fields, {**meta, "unique_secids": 2, "raw_rows_received": 2}, set())
    tests = [
        ("VALID_SAMPLE_PASSES", not report["errors"]),
        ("REQUIRED_COLUMN_CHECK", bool(validate([common], sample_fields[:-1], meta, set())["errors"])),
        ("DUPLICATE_SECID_DETECTED", bool(dup_report["errors"])),
        ("APPROVED_FLAG_REJECTED", bool(validate([{**common, "strategy_eligibility": "APPROVED"}], sample_fields, meta, set())["errors"])),
        ("WRONG_MARKET_REJECTED", bool(validate([{**common, "source_market": "bonds"}], sample_fields, meta, set())["errors"])),
        ("INVALID_RAW_JSON_REJECTED", bool(validate([{**common, "raw_fields_json": "{"}], sample_fields, meta, set())["errors"])),
        ("KNOWN_REGISTRY_COVERAGE_WARNED", bool(validate([common], sample_fields, meta, {"AAA", "BBB"})["warnings"])),
        ("UTF8_BOM_METADATA_READ", bom_json_test),
        ("PLAIN_UTF8_METADATA_READ", plain_json_test),
    ]
    errors = sum(not passed for _, passed in tests)
    print("=" * 72)
    print("PROJECT ALPHA — MOEX MARKET UNIVERSE QUALITY SELF-TEST")
    print("=" * 72)
    for name, passed in tests:
        print(f"{name}: {'PASS' if passed else 'FAIL'}")
    print(f"Total tests: {len(tests)}")
    print(f"Total test errors: {errors}")
    print("STATUS: " + ("SELF-TEST PASSED" if errors == 0 else "SELF-TEST FAILED"))
    return 0 if errors == 0 else 1


def main() -> int:
    if "--self-test" in sys.argv[1:]:
        return self_test()
    print("=" * 72)
    print("PROJECT ALPHA — MOEX MARKET UNIVERSE QUALITY AUDIT")
    print(f"Version: {VERSION}")
    print("=" * 72)
    try:
        rows, fields = load_csv(INPUT_CSV)
        meta = load_json(INPUT_META)
        known = load_known_secids(KNOWN_REGISTRY)
        report = validate(rows, fields, meta, known)
        print(f"Universe CSV: {INPUT_CSV}")
        print(f"Rows: {len(rows)}")
        print(f"Metadata: {INPUT_META}")
        print(f"ISS pages recorded: {meta.get('page_count')}")
        print(f"Raw API rows: {meta.get('raw_rows_received')}")
        print(f"Unique SECID: {len({r.get('secid') for r in rows})}")
        if report["coverage"] is not None:
            c = report["coverage"]
            print("\n--- NEWS REGISTRY CROSS-CHECK ---")
            print(f"Known SECIDs: {c['known_registry_count']}")
            print(f"Found in current universe: {c['found_in_market_universe']}")
            print(f"Not found: {len(c['not_found_in_currently_traded_filter'])}")
            if c["not_found_in_currently_traded_filter"]:
                print("Missing list:", ", ".join(c["not_found_in_currently_traded_filter"]))
        print("\n--- INSTRUMENT CLASS COUNTS ---")
        for k, v in sorted(report["category_counts"].items()):
            print(f"{k}: {v}")
        print("\n--- UNIVERSE BUCKET COUNTS ---")
        for k, v in sorted(report["bucket_counts"].items()):
            print(f"{k}: {v}")
        print("\n--- FIELD COMPLETENESS ---")
        for k, v in sorted(report["blank_counts"].items()):
            print(f"{k}: {v} blank")
        print("\n--- VALIDATION RESULT ---")
        print(f"Errors: {len(report['errors'])}")
        print(f"Warnings: {len(report['warnings'])}")
        for item in report["errors"][:25]:
            print("ERROR:", item)
        for item in report["warnings"][:25]:
            print("WARNING:", item)
        print("\nStrategy eligibility remains NOT_APPROVED for every instrument.")
        print("No source files were modified. No QUIK connection. No orders were sent.")
        if report["errors"]:
            print("STATUS: VALIDATION FAILED")
            return 1
        if report["warnings"]:
            print("STATUS: VALIDATION PASSED WITH WARNINGS")
            return 0
        print("STATUS: VALIDATION PASSED")
        return 0
    except Exception as exc:
        print(f"AUDIT ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        print("STATUS: VALIDATION FAILED", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
