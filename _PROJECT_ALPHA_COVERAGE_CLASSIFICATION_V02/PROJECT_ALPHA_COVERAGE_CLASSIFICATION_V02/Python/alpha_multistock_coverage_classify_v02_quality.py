#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent structural QA for Coverage Classification v0.2 outputs."""
from __future__ import annotations
import argparse
import csv
import json
import sys
from pathlib import Path

DEFAULT_OUTPUT = Path(r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\coverage_classification_v02")
REQUIRED = [
    "partial_m5_by_edge_v02.csv", "partial_m5_by_quality_v02.csv",
    "partial_m5_by_hour_v02.csv", "partial_m5_by_weekday_v02.csv",
    "partial_m5_by_symbol_v02.csv", "partial_m5_detail_classified_v02.csv",
    "m1_gaps_by_scope_v02.csv", "m1_gaps_by_class_v02.csv",
    "m1_gaps_by_hour_v02.csv", "m1_gaps_by_weekday_v02.csv",
    "m1_gaps_by_symbol_v02.csv", "m1_gaps_detail_classified_v02.csv",
    "m1_intraday_gap_review_queue_top500_v02.csv", "daily_session_edge_profile_v02.csv",
    "PROJECT_ALPHA_COVERAGE_CLASSIFICATION_V02.md",
    "alpha_multistock_coverage_classification_meta_v02.json",
]


def rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def self_test() -> None:
    assert len(REQUIRED) == 16
    assert "m1_gaps_detail_classified_v02.csv" in REQUIRED
    assert "PROJECT_ALPHA_COVERAGE_CLASSIFICATION_V02.md" in REQUIRED


def main() -> int:
    ap = argparse.ArgumentParser(description="Independent QA for Coverage Classification v0.2")
    ap.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        self_test()
        print("SELF-TEST: PASSED")
        return 0

    root = args.output_dir.expanduser().resolve()
    missing = [name for name in REQUIRED if not (root / name).is_file()]
    if missing:
        raise FileNotFoundError(f"Missing output files: {missing}")
    meta = json.loads((root / "alpha_multistock_coverage_classification_meta_v02.json").read_text(encoding="utf-8"))
    checks: list[tuple[str, bool, str]] = []

    checks.append(("metadata_version", meta.get("version") == "0.2", str(meta.get("version"))))
    checks.append(("source_unchanged", meta.get("source_unchanged") is True, str(meta.get("source_unchanged"))))
    checks.append(("no_network_or_orders", meta.get("network_access") is False and meta.get("quik_connection") is False and meta.get("orders_sent") is False, "metadata flags"))

    partial_detail = rows(root / "partial_m5_detail_classified_v02.csv")
    gap_detail = rows(root / "m1_gaps_detail_classified_v02.csv")
    gap_scope = rows(root / "m1_gaps_by_scope_v02.csv")
    edge = rows(root / "partial_m5_by_edge_v02.csv")
    review = rows(root / "m1_intraday_gap_review_queue_top500_v02.csv")

    checks.append(("partial_detail_count", len(partial_detail) == int(meta.get("partial_m5_rows", -1)), f"{len(partial_detail)} vs {meta.get('partial_m5_rows')}"))
    checks.append(("gap_detail_count", len(gap_detail) == int(meta.get("m1_gap_rows", -1)), f"{len(gap_detail)} vs {meta.get('m1_gap_rows')}"))
    checks.append(("gap_scope_reconciliation", sum(int(r["records"]) for r in gap_scope) == len(gap_detail), f"{sum(int(r['records']) for r in gap_scope)} vs {len(gap_detail)}"))
    checks.append(("partial_edge_reconciliation", sum(int(r["records"]) for r in edge) == len(partial_detail), f"{sum(int(r['records']) for r in edge)} vs {len(partial_detail)}"))
    checks.append(("review_queue_limit", len(review) <= 500, f"rows={len(review)}"))
    checks.append(("no_automatic_feed_error_label", all((r.get("diagnostic_class", "") != "FEED_ERROR" and not r.get("diagnostic_class", "").startswith("FEED_ERROR_")) for r in gap_detail + partial_detail), "diagnostic classes remain non-causal"))

    failed = False
    print("\n========== COVERAGE CLASSIFICATION V0.2 INDEPENDENT QA ==========")
    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'} | {name} | {detail}")
        failed = failed or not ok
    print(f"Symbols in metadata: {meta.get('symbol_count')}")
    print(f"Output directory: {root}")
    print("This QA checks output structure/reconciliation, not the economic cause of gaps or trading eligibility.")
    print("STATUS: COVERAGE CLASSIFICATION V0.2 VALIDATION PASSED" if not failed else "STATUS: COVERAGE CLASSIFICATION V0.2 VALIDATION FAILED")
    return 0 if not failed else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
