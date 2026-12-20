#!/usr/bin/env python3
"""Build a documentary evidence overlay from local v0129 audit outputs.

This script never edits market data, never applies adjustment factors, and never
approves a backtest or price splice.
"""
from __future__ import annotations
import argparse, csv, json
from pathlib import Path
from datetime import datetime, timezone

EXPECTED = {
    "GMKN": ("2024-04-08", "100.0"),
    "PLZL": ("2025-03-27", "10.0"),
    "T": ("2026-04-17", "10.0"),
    "TRNFP": ("2024-02-21", "100.0"),
    "VTBR": ("2024-07-15", "0.0002"),
}
FILES = {
    "seed": "known_action_seed_registry_v0129.csv",
    "transitions": "scale_regime_transition_candidates_v0129.csv",
    "coverage": "corporate_action_coverage_status_v0129.csv",
    "lineage": "security_id_lineage_carryforward_v0129.csv",
}
def read_csv(path):
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))
def write_csv(path, rows):
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w=csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
def run(input_dir: Path, evidence_file: Path, output_dir: Path):
    for key, name in FILES.items():
        if not (input_dir/name).is_file():
            raise FileNotFoundError(f"Missing required input: {input_dir/name}")
    seeds=read_csv(input_dir/FILES["seed"])
    transitions=read_csv(input_dir/FILES["transitions"])
    coverage=read_csv(input_dir/FILES["coverage"])
    lineage=read_csv(input_dir/FILES["lineage"])
    evidence=read_csv(evidence_file)
    seed_map={r["symbol"]:r for r in seeds}
    transition_map={r["symbol"]:r for r in transitions}
    evidence_map={r["symbol"]:r for r in evidence}
    errors=[]
    if len(coverage) != 39: errors.append(f"Expected 39 coverage rows, got {len(coverage)}")
    if len(seeds) != 5: errors.append(f"Expected 5 seed events, got {len(seeds)}")
    if len(transitions) != 5: errors.append(f"Expected 5 transition candidates, got {len(transitions)}")
    if set(evidence_map) != set(EXPECTED): errors.append("Evidence symbols do not match expected five-event set")
    for sym,(date,factor) in EXPECTED.items():
        s=seed_map.get(sym); t=transition_map.get(sym); e=evidence_map.get(sym)
        if not s or not t or not e:
            errors.append(f"{sym}: missing seed, transition, or evidence row"); continue
        if s.get("action_date") != date or t.get("transition_date") != date:
            errors.append(f"{sym}: date mismatch across v0129 seed/transition")
        if abs(float(s.get("share_unit_factor_after_over_before","nan"))-float(factor)) > 1e-10:
            errors.append(f"{sym}: seed share factor mismatch")
        if e.get("registry_action_date") != date:
            errors.append(f"{sym}: evidence registry date mismatch")
        if e.get("event_confirmation_status") != "PRIMARY_SOURCE_CONFIRMED":
            errors.append(f"{sym}: evidence status is not primary-source confirmed")
        if e.get("historical_price_adjustment_gate") != "NOT_APPROVED_SOURCE_SEMANTICS_AND_PRICE_QA":
            errors.append(f"{sym}: adjustment gate must remain closed")
    if errors:
        raise ValueError("VALIDATION FAILED:\n- " + "\n- ".join(errors))
    output_dir.mkdir(parents=True, exist_ok=True)
    # Evidence overlay is kept separate from original seed/candidate files.
    write_csv(output_dir/"primary_source_event_evidence_v0132.csv", evidence)
    write_csv(output_dir/"security_id_lineage_carryforward_v0132.csv", lineage)
    write_csv(output_dir/"corporate_action_coverage_status_v0132.csv", coverage)
    summary={
        "package":"PROJECT_ALPHA_CORPORATE_ACTIONS_EVIDENCE_REGISTER_V0132",
        "version":"0.1.3.2",
        "generated_utc":datetime.now(timezone.utc).isoformat(),
        "input_files":FILES,
        "coverage_symbols":len(coverage),
        "lineage_rows":len(lineage),
        "primary_source_confirmed_events":len(evidence),
        "event_types":{"SPLIT":4,"CONSOLIDATION":1},
        "price_adjustments_applied":0,
        "price_splices_approved":0,
        "source_rows_mutated":False,
        "backtest_approval":"NOT_APPROVED",
        "limitations":[
            "Five known events are source-confirmed; this is not a complete corporate-actions history.",
            "Dividend history and total-return reconstruction are not included.",
            "Historical price adjustment remains blocked pending raw-source semantics and pre/post price QA.",
            "Coverage status for all 39 instruments remains UNKNOWN unless separately proven."
        ],
        "validation":"PASS"
    }
    (output_dir/"run_summary_v0132.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    report="""# Project Alpha — Corporate Actions Evidence Register v0.1.3.2

## Result
- Primary-source-confirmed events: 5 (4 splits, 1 consolidation)
- Security-lineage rows carried forward: {lineage}
- Coverage rows: {coverage}
- Historical price adjustments applied: 0
- Price splices approved: 0
- Source rows mutated: false
- Backtest approval: NOT APPROVED

## Important date distinction
For PLZL, the registrar performed the 1:10 split on 2025-03-25; trading resumed on 2025-03-27. The evidence overlay preserves the registry/trading date and the economic operation date separately.

## Gate
This package confirms documentary evidence for the five carried-forward seed events only. It does not establish complete event coverage for CORE39, does not include dividends, and does not create total-return prices. The historical adjustment gate remains closed until source-price semantics and pre/post price continuity are independently checked.

## Reproducibility
The script validates the five seed events against the five scale-regime candidates and checks that all 39 coverage rows are present. It copies coverage and lineage into the new output for traceability; it does not modify the v0129 source files or market data.
""".format(lineage=len(lineage),coverage=len(coverage))
    (output_dir/"RUN_REPORT_CORPORATE_ACTIONS_EVIDENCE_REGISTER_V0132.md").write_text(report,encoding="utf-8")
    return summary

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input-dir",required=True)
    p.add_argument("--evidence-file",default=str(Path(__file__).resolve().parents[1]/"evidence"/"primary_source_event_evidence_v0132.csv"))
    p.add_argument("--output-dir",required=True)
    a=p.parse_args()
    s=run(Path(a.input_dir),Path(a.evidence_file),Path(a.output_dir))
    print(json.dumps(s,ensure_ascii=False,indent=2))
if __name__=="__main__": main()
