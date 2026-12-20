#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent QA for PROJECT ALPHA CORE39 Data Quality Gate v0.4."""
from __future__ import annotations
import argparse, csv, hashlib, json, sys
from collections import Counter
from pathlib import Path

VERSION = "0.4"
DEFAULT_HISTORY_DIR = Path(
    r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122"
)
INPUT_DIRNAME = "coverage_session_aware_v03"
OUTPUT_DIRNAME = "core39_data_quality_gate_v04"
INPUT_FILES = [
    "alpha_multistock_session_aware_coverage_meta_v03.json",
    "m1_gaps_session_aware_v03.csv",
    "partial_m5_session_aware_v03.csv",
    "m1_active_session_gap_review_top500_v03.csv",
    "symbol_session_aware_quality_v03.csv",
    "partial_m5_by_session_class_v03.csv",
    "m1_gaps_by_session_class_v03.csv",
    "coverage_by_calendar_type_v03.csv",
    "moex_session_calendar_20260825_20261122_v03.csv",
    "README_SESSION_AWARE_V03.md",
]
OUTPUT_FILES = [
    "m1_active_session_gap_review_all_5plus_v04.csv",
    "m1_active_gap_triage_by_calendar_v04.csv",
    "symbol_data_quality_triage_v04.csv",
    "partial_m5_policy_v04.csv",
    "session_class_policy_v04.csv",
    "instrument_session_eligibility_template_v04.csv",
    "core39_data_quality_gate_meta_v04.json",
    "CORE39_DATA_QUALITY_GATE_FINDINGS_V04.md",
]

def sha256_file(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()

def read_csv(path: Path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))

def passline(label: str, ok: bool, detail: str = "") -> bool:
    print(f"{'PASS' if ok else 'FAIL'} | {label}" + (f" | {detail}" if detail else ""))
    return ok

def self_test() -> int:
    # No files are read or written by this self-test.
    checks = [
        len(INPUT_FILES) == 10,
        len(OUTPUT_FILES) == 8,
        VERSION == "0.4",
        INPUT_DIRNAME == "coverage_session_aware_v03",
    ]
    if all(checks):
        print("SELF-TEST: PASSED")
        print("No project files read or written.")
        return 0
    print("SELF-TEST: FAILED")
    return 1

def run(history_dir: Path, output_dir: Path) -> int:
    input_dir=history_dir/INPUT_DIRNAME
    fails=0
    for name in INPUT_FILES:
        ok=(input_dir/name).is_file()
        fails += not passline(f"input_exists_{name}", ok)
    for name in OUTPUT_FILES:
        ok=(output_dir/name).is_file()
        fails += not passline(f"output_exists_{name}", ok)
    if fails:
        print(f"STATUS: FAIL ({fails} preconditions)")
        return 2

    meta=json.loads((output_dir/"core39_data_quality_gate_meta_v04.json").read_text(encoding="utf-8-sig"))
    in_meta=json.loads((input_dir/"alpha_multistock_session_aware_coverage_meta_v03.json").read_text(encoding="utf-8-sig"))
    gaps=read_csv(input_dir/"m1_gaps_session_aware_v03.csv")
    partials=read_csv(input_dir/"partial_m5_session_aware_v03.csv")
    all_review=read_csv(output_dir/"m1_active_session_gap_review_all_5plus_v04.csv")
    gap_cal=read_csv(output_dir/"m1_active_gap_triage_by_calendar_v04.csv")
    symbols=read_csv(output_dir/"symbol_data_quality_triage_v04.csv")
    policy=read_csv(output_dir/"partial_m5_policy_v04.csv")
    eligibility=read_csv(output_dir/"instrument_session_eligibility_template_v04.csv")
    calendar=read_csv(input_dir/"moex_session_calendar_20260825_20261122_v03.csv")

    checks=[]
    checks.append(passline("metadata_version", str(meta.get("version"))==VERSION, str(meta.get("version"))))
    checks.append(passline("symbol_count_39", len(symbols)==39==int(meta.get("symbol_count", -1)), f"rows={len(symbols)}"))
    checks.append(passline("calendar_count", len(calendar)==int(meta.get("calendar_days", -1)), f"rows={len(calendar)}"))
    checks.append(passline("gap_detail_count", len(gaps)==int(in_meta["m1_gap_rows"]), f"{len(gaps)}"))
    checks.append(passline("partial_detail_count", len(partials)==int(in_meta["partial_m5_rows"]), f"{len(partials)}"))
    checks.append(passline("expanded_review_queue", len(all_review)==int(meta["active_session_gap_5plus"]), f"rows={len(all_review)}"))
    checks.append(passline("all_review_threshold_ge5", all(int(r["missing_slots_int"])>=5 for r in all_review)))
    checks.append(passline("all_review_causes_unresolved", all(r["cause_status"]=="UNRESOLVED_FROM_CANDLE_ARCHIVE" for r in all_review)))
    keys=[(r["symbol"],r["previous_m1"],r["next_m1"]) for r in all_review]
    checks.append(passline("no_duplicate_review_keys", len(keys)==len(set(keys))))
    checks.append(passline("full_queue_size_matches_expected", len(all_review)==1420, f"rows={len(all_review)}; expected=1420"))
    checks.append(passline("v03_top500_coverage_pct", abs(float(meta["v03_top500_coverage_pct_of_full_5plus_queue"])-500/1420*100)<0.01, f"{meta['v03_top500_coverage_pct_of_full_5plus_queue']}%"))
    checks.append(passline("partial_policy_count", len(policy)==len(partials), f"{len(policy)}"))
    checks.append(passline("all_partial_causes_unresolved", all(r["cause_status"]=="INCOMPLETE_M1_BUCKET_CAUSE_UNRESOLVED" for r in policy)))
    checks.append(passline("eligibility_template_39", len(eligibility)==39 and all(r["verification_status"]=="UNVERIFIED_HISTORICAL_SNAPSHOT_REQUIRED" for r in eligibility)))
    checks.append(passline("no_trading_approval", meta.get("trading_eligibility_approved") is False))
    checks.append(passline("no_network_quik_orders", meta.get("network_access") is False and meta.get("quik_connection") is False and meta.get("orders_sent") is False))
    checks.append(passline("no_candles_created", meta.get("candles_created") is False))
    checks.append(passline("source_hashes_before_after_equal", meta.get("source_input_sha256_before")==meta.get("source_input_sha256_after")))
    checks.append(passline("source_inputs_unchanged_flag", meta.get("source_inputs_unchanged") is True))
    current_hashes={name:sha256_file(input_dir/name) for name in INPUT_FILES}
    checks.append(passline("source_hashes_match_current_inputs", current_hashes==meta.get("source_input_sha256_after")))
    # Reconcile full review count independently from original gap rows.
    source_count=0
    for r in gaps:
        if r.get("session_aware_class")=="ACTIVE_SESSION_NO_M1_BAR":
            try:
                if int(r["missing_minute_slots_observed"])>=5:
                    source_count+=1
            except Exception:
                pass
    checks.append(passline("review_queue_reconciles_to_source", source_count==len(all_review), f"{source_count} vs {len(all_review)}"))
    all_same_date_ge5 = [
        r for r in gaps
        if r.get("gap_scope")=="SAME_DATE"
        and str(r.get("missing_minute_slots_observed","")).isdigit()
        and int(r["missing_minute_slots_observed"])>=5
    ]
    same_date_counts = Counter(r.get("session_aware_class","") for r in all_same_date_ge5)
    checks.append(passline("same_date_ge5_reconciliation", len(all_same_date_ge5)==1436, f"rows={len(all_same_date_ge5)}; expected=1436"))
    checks.append(passline("auction_boundary_ge5_reconciliation", len(all_same_date_ge5)-len(all_review)==16 and same_date_counts.get("CLOSING_AUCTION_WINDOW",0)==11 and same_date_counts.get("CROSSES_CLOSING_AUCTION_AND_ACTIVE",0)==5, f"non-active={len(all_same_date_ge5)-len(all_review)}; classes={dict(same_date_counts)}"))
    checks.append(passline("all_source_gap_causes_unresolved", all(r.get("cause_status")=="UNRESOLVED_FROM_CANDLE_ARCHIVE" for r in gaps)))
    # Calendar-type summary must reconcile the full queue.
    checks.append(passline("calendar_summary_reconciles", sum(int(r["active_gap_5plus"]) for r in gap_cal)==len(all_review)))
    # No active-session events are relabelled as feed errors.
    checks.append(passline("no_feed_error_labels", all("FEED_ERROR" not in str(r.get("triage_class","")) for r in all_review)))
    # All partial bars are marked as not baseline-ready in this strict provisional policy.
    checks.append(passline("partial_bars_not_strict_baseline", all(r["strict_continuous_baseline_candidate"].startswith("NO") for r in policy)))
    fail_count=sum(not x for x in checks)
    print(f"STATUS: {'PASS' if fail_count==0 else 'FAIL'} ({fail_count} failures)")
    print("This QA checks source/output reconciliation and provisional policy labels.")
    print("It does not prove the cause of any missing minute, per-security historical session eligibility, or strategy profitability.")
    return 0 if fail_count==0 else 3

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--history-dir",type=Path,default=DEFAULT_HISTORY_DIR)
    p.add_argument("--output-dir",type=Path,default=None)
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test: return self_test()
    out=a.output_dir or (a.history_dir/OUTPUT_DIRNAME)
    return run(a.history_dir,out)

if __name__=="__main__":
    raise SystemExit(main())
