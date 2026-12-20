#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic QA for Robustness Validation v0.4.2."""
import csv, json, subprocess, sys, tempfile
from pathlib import Path
import pandas as pd

def main():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); src=root/"pairs.csv"; out=root/"out"
        rows=[
          ["AAA|LONG|20260105_100000|C2","2026-01-05","AAA","LONG","2","5","POOL_A","0.30",
           "2026-01-02 10:00:00|2026-01-03 10:00:00","0.10|0.20","2",""],
          ["AAA|LONG|20260105_101000|C2","2026-01-05","AAA","LONG","2","5","POOL_A","0.10",
           "2026-01-02 10:00:00|2026-01-04 10:00:00","0.10|0.00","2",""],
          ["AAA|LONG|20260106_100000|C2","2026-01-06","AAA","LONG","2","5","POOL_A","0.20",
           "2026-01-03 10:00:00|2026-01-04 10:00:00","0.20|0.10","2",""],
          ["BBB|SHORT|20260106_110000|C1","2026-01-06","BBB","SHORT","1","15","POOL_B","-0.10",
           "2026-01-05 10:00:00","-0.20","1",""],
          # Unmatched rows with non-empty controls but missing outcome/horizon.
          ["AAA|LONG|20260107_100000|C2","2026-01-07","AAA","LONG","2","nan","POOL_A","nan",
           "2026-01-06 10:00:00","0.05","1",""],
          ["AAA|LONG|20260108_100000|C2","2026-01-08","AAA","LONG","2","5","POOL_A","nan",
           "2026-01-06 10:00:00","0.05","1",""],
          # Unmatched rows with explicit missing control markers.
          ["AAA|LONG|20260109_100000|C2","2026-01-09","AAA","LONG","2","5","POOL_A","0.10",
           "nan","nan","0",""],
        ]
        hdr=["event_id","session_date","symbol","side","confirmation_bars","horizon_minutes",
             "control_pool","treatment_gross_return_pct","valid_control_datetimes",
             "valid_control_returns_pct","valid_controls_count","market_regime"]
        with src.open("w",newline="",encoding="utf-8-sig") as f:
            w=csv.writer(f,delimiter=";"); w.writerow(hdr); w.writerows(rows)
        script=Path(__file__).with_name("alpha_moex_robustness_validation_v04_2.py")
        proc=subprocess.run([sys.executable,str(script),"--input",str(src),"--output-dir",str(out)],
                       check=True,capture_output=True,text=True)
        assert "matched candidates: 4" in proc.stdout, proc.stdout
        assert "unmatched/incomplete: 3" in proc.stdout, proc.stdout
        assert "malformed matched rows skipped: 0" in proc.stdout, proc.stdout
        base=pd.read_csv(out/"alpha_robustness_group_baseline_v04.csv",sep=";")
        days=pd.read_csv(out/"alpha_robustness_day_leaveout_v04.csv",sep=";")
        ctrls=pd.read_csv(out/"alpha_robustness_control_leaveout_v04.csv",sep=";")
        conc=pd.read_csv(out/"alpha_robustness_event_concentration_v04.csv",sep=";")
        reuse=pd.read_csv(out/"alpha_robustness_control_reuse_v04.csv",sep=";")
        meta=json.loads((out/"alpha_robustness_meta_v04.json").read_text())
        assert len(base)==2, base
        aaa=base[base.symbol=="AAA"].iloc[0]
        assert abs(aaa.mean_event_excess_pct - (0.15+0.05+0.05)/3) < 1e-8
        assert len(days[days.symbol=="AAA"])==2
        assert len(ctrls[ctrls.symbol=="AAA"])==3
        assert len(conc)==2
        assert (reuse.event_row_references.max() >= 2)
        assert meta["input_unchanged"] is True
        assert meta["source_rows_read"]==7
        assert meta["unmatched_rows"]==3
        assert meta["matched_candidate_rows"]==4
        assert meta["valid_matched_rows_used"]==4
        assert meta["malformed_matched_rows_skipped"]==0
        assert meta["unmatched_reason_counts"]["missing_or_invalid_treatment_or_horizon"]==2
        assert meta["unmatched_reason_counts"]["both_control_lists_empty_or_missing"]==1
    print("SELF-TEST PASSED: matched-row eligibility, incomplete rows with stale controls, literal nan markers, pipe parsing, paired effects, day/control leave-out, concentration and input integrity.")
    print("Synthetic data only. No project data was read or modified.")
if __name__=="__main__": main()
