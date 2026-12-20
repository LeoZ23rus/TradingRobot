#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic QA for PROJECT ALPHA Robustness Validation v0.5.1."""
import csv, json, subprocess, sys, tempfile
from pathlib import Path
import pandas as pd

def main():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); src=root/"pairs.csv"; out=root/"out"
        hdr=["event_id","session_date","symbol","side","confirmation_bars","horizon_minutes",
             "control_pool","treatment_gross_return_pct","valid_control_datetimes",
             "valid_control_returns_pct","valid_controls_count"]
        rows=[
          # Group A: e1/e2 share c1, e3/e4 share c4. Event windows: e1/e2 overlap,
          # e3/e4 do not (20-minute gap). Each event has two controls.
          ["AAA|LONG|20260105_100000|C2","2026-01-05","AAA","LONG","2","15","POOL_A","0.30",
           "2026-01-02 10:00:00|2026-01-03 10:00:00","0.10|0.20","2"],
          ["AAA|LONG|20260105_101000|C2","2026-01-05","AAA","LONG","2","15","POOL_A","0.20",
           "2026-01-02 10:00:00|2026-01-04 10:00:00","0.10|0.00","2"],
          ["AAA|LONG|20260105_104000|C2","2026-01-05","AAA","LONG","2","15","POOL_A","0.40",
           "2026-01-05 10:00:00|2026-01-06 10:00:00","0.10|0.10","2"],
          ["AAA|LONG|20260105_110000|C2","2026-01-05","AAA","LONG","2","15","POOL_A","0.25",
           "2026-01-05 10:00:00|2026-01-07 10:00:00","0.10|0.10","2"],
          # Another group, with one control per event.
          ["BBB|SHORT|20260106_100000|C1","2026-01-06","BBB","SHORT","1","5","POOL_B","-0.10",
           "2026-01-05 10:00:00","-0.20","1"],
          ["BBB|SHORT|20260106_101000|C1","2026-01-06","BBB","SHORT","1","5","POOL_B","-0.05",
           "2026-01-05 10:05:00","-0.20","1"],
        ]
        with src.open("w",newline="",encoding="utf-8-sig") as f:
            w=csv.writer(f,delimiter=";"); w.writerow(hdr); w.writerows(rows)
        py=Path(__file__).with_name("alpha_moex_robustness_validation_v05_1.py")
        proc=subprocess.run([sys.executable,str(py),"--input",str(src),"--output-dir",str(out)],
                            check=True,capture_output=True,text=True)
        assert "matched candidates: 6" in proc.stdout, proc.stdout
        assert "malformed: 0" in proc.stdout, proc.stdout

        caps=pd.read_csv(out/"alpha_robustness_reuse_cap_runs_v05.csv",sep=";")
        assert len(caps)==2*3*5
        assert (caps.max_selected_control_reuse <= caps.max_control_reuse_cap).all()
        csum=pd.read_csv(out/"alpha_robustness_reuse_cap_summary_v05.csv",sep=";")
        assert csum.cap_constraint_passed.all()

        inv=pd.read_csv(out/"alpha_robustness_inverse_reuse_weighting_v05.csv",sep=";")
        assert len(inv)==2
        assert inv.inverse_reuse_control_and_event_weighted_mean_excess_pct.notna().all()

        ov=pd.read_csv(out/"alpha_robustness_overlap_purge_summary_v05.csv",sep=";")
        a=ov[ov.symbol=="AAA"].iloc[0]
        assert a.events_missing_datetime==0
        assert a.retained_nonoverlap_events==3, a.to_dict()
        assert a.overlapping_or_purged_events==1, a.to_dict()

        selected=pd.read_csv(out/"alpha_robustness_reuse_cap_selected_events_v05.csv",sep=";")
        for _, row in selected.groupby(["symbol","side","confirmation","horizon_minutes","control_pool",
                                        "max_control_reuse_cap","seed"]):
            counts={}
            import json
            for cell in row.control_keys:
                for key in json.loads(str(cell)):
                    counts[key]=counts.get(key,0)+1
            cap=int(row.max_control_reuse_cap.iloc[0])
            assert max(counts.values(), default=0) <= cap

        meta=json.loads((out/"alpha_robustness_meta_v05.json").read_text())
        assert meta["input_unchanged"] is True
        assert meta["valid_matched_rows_used"]==6
        assert meta["malformed_matched_rows"]==0
    print("SELF-TEST PASSED (v0.5.1 optimized parser): source parsing, within-group reuse caps 1/2/3, multi-seed selection, inverse reuse weighting, overlap purge, output constraints and input hash integrity.")
    print("Synthetic data only. No project data was read or modified.")
if __name__=="__main__": main()
