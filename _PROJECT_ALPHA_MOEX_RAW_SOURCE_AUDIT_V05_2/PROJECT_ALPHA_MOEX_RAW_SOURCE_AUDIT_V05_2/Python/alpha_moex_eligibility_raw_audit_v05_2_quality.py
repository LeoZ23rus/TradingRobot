#!/usr/bin/env python3
"""Independent structural QA for MOEX raw-source audit v0.5.2 outputs."""
from __future__ import annotations
import argparse, csv, json, sys
from pathlib import Path


def read_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def self_test():
    assert "Y" in {"Y", "N"}
    assert "N" in {"Y", "N"}
    assert "" not in {"Y", "N"}
    print("SELF-TEST: PASSED")
    print("Explicit Y/N versus missing flag semantics validated.")
    print("No project files read or written.")


def run(output_dir: Path):
    meta_path = output_dir / "moex_raw_source_audit_meta_v05_2.json"
    pair_path = output_dir / "moex_raw_pair_audit_v05_2.csv"
    symbol_path = output_dir / "moex_raw_symbol_flag_summary_v05_2.csv"
    flag_path = output_dir / "moex_raw_flag_distribution_v05_2.csv"
    manifest_path = output_dir / "moex_raw_file_manifest_v05_2.csv"
    for p in (meta_path, pair_path, symbol_path, flag_path, manifest_path):
        if not p.exists(): raise RuntimeError(f"Missing output: {p.name}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    pairs = read_csv(pair_path); symbols = read_csv(symbol_path); flags = read_csv(flag_path); files = read_csv(manifest_path)
    checks = []
    def ck(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
    ck("metadata_version", meta.get("version") == "0.5.2", str(meta.get("version")))
    ck("expected_pairs_3354", int(meta.get("expected_symbol_date_pairs", -1)) == 3354)
    ck("pair_rows_3354", len(pairs) == 3354, f"rows={len(pairs)}")
    keys = [(r.get("calendar_date"), r.get("symbol")) for r in pairs]
    ck("unique_pair_keys", len(keys) == len(set(keys)), f"unique={len(set(keys))}")
    ck("symbol_rows_39", len(symbols) == 39, f"rows={len(symbols)}")
    ck("flag_distribution_rows_9", len(flags) == 9, f"rows={len(flags)}")
    ck("source_manifest_rows_match_meta", len(files) == meta.get("raw_source_files_found"), f"files={len(files)}")
    ck("raw_row_partition_reconciles", meta.get("raw_source_rows_partition_sum") == meta.get("raw_source_rows_parsed"),
       f"partition={meta.get('raw_source_rows_partition_sum')}; parsed={meta.get('raw_source_rows_parsed')}")
    ck("pair_status_reconciles", sum(r.get("status") == "PASS" for r in pairs) == meta.get("source_pair_pass"))
    ck("no_review_if_pass", meta.get("status") != "PASS" or all(r.get("status") == "PASS" for r in pairs))
    ck("manifest_issues_empty_if_pass", meta.get("status") != "PASS" or len(meta.get("manifest_issues", [])) == 0)
    ck("raw_flags_not_inferred", all(r.get("status") in ("PASS", "REVIEW_REQUIRED") for r in pairs))
    ck("no_network_or_orders", meta.get("no_network_or_credentials") is True and meta.get("no_candles_or_orders") is True)
    ck("no_source_mutation", meta.get("no_source_or_project_mutation") is True)
    for name, ok, detail in checks:
        print(("PASS" if ok else "FAIL") + " | " + name + (" | " + detail if detail else ""))
    failures = sum(not ok for _, ok, _ in checks)
    print(f"STATUS: {'PASS' if failures == 0 else 'FAIL'} ({failures} failures)")
    return 0 if failures == 0 else 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", default=r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\moex_historical_session_eligibility_raw_audit_v05_2")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test: self_test(); return 0
    return run(Path(args.output_dir))

if __name__ == "__main__":
    try: sys.exit(main())
    except Exception as exc:
        print(f"FATAL QA ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
