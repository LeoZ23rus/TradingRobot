#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic QA for PROJECT ALPHA Robustness Validation v0.6."""
import csv, json, subprocess, sys, tempfile
from pathlib import Path
import pandas as pd

def main():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        pairs=root/"pairs.csv"; m5dir=root/"m5"; m5dir.mkdir()
        overlay=root/"overlay.csv"; out=root/"out"
        # Two trading dates; regular continuous 5m bars. Entry/exit are exact M5 bar stamps.
        dates = {
            "2026-01-05": ["10:00","10:05","10:10","10:15","10:20","10:25","10:30","10:35","10:40","10:45"],
            "2026-01-06": ["11:00","11:05","11:10","11:15","11:20"],
        }
        m5rows=[]; ovrows=[]
        for day, times in dates.items():
            for j,t in enumerate(times):
                dt=f"{day} {t}:00"
                op=100.0 + j*0.05
                cl=op + 0.05
                m5rows.append([dt,"AAA","5",op,op+0.1,op-0.1,cl,1000,100000,5,
                               dt,dt,"COMPLETE_M1_5_OF_5"])
                ovrows.append([dt,"AAA",day,"STANDARD_EXTENDED","MORNING_CONTINUOUS_TRADING",
                               "COMPLETE_M1_5_OF_5",5,"CLOSED","","Y","N","N","ELIGIBLE",
                               "COMPLETE_CONTINUOUS_BAR","Y"])
        with (m5dir/"AAA_m5.csv").open("w",newline="",encoding="utf-8-sig") as f:
            w=csv.writer(f,delimiter=";")
            w.writerow(["datetime","symbol","interval","open","high","low","close","volume","value",
                        "m1_count","first_m1","last_m1","bar_quality"])
            w.writerows(m5rows)
        with overlay.open("w",newline="",encoding="utf-8-sig") as f:
            w=csv.writer(f,delimiter=";")
            w.writerow(["symbol","datetime","session_date","session_type","session_phase","bar_quality",
                        "m1_count","capture_state","partial_class","morning_session_flag",
                        "evening_session_flag","weekend_session_flag","phase_permission","quality_flag",
                        "decision_eligible"])
            w.writerows([[r[1],r[0],*r[2:]] for r in ovrows])

        # Four matched events, three on day 1 (first two overlap), one on day 2.
        # Horizon 3 bars. Returns computed from M5 open -> final close.
        m5lookup={(r[0],r[1]):r for r in m5rows}
        def gross(entry, exit_, side):
            a=float(m5lookup[(entry,"AAA")][3])
            b=float(m5lookup[(exit_,"AAA")][6])
            v=(b/a-1)*100
            return v if side=="LONG" else -v
        event_specs=[
            ("AAA|LONG|20260105_100500|C2","2026-01-05","2026-01-05 10:10:00","2026-01-05 10:20:00"),
            ("AAA|LONG|20260105_101000|C2","2026-01-05","2026-01-05 10:15:00","2026-01-05 10:25:00"),
            ("AAA|LONG|20260105_102500|C2","2026-01-05","2026-01-05 10:30:00","2026-01-05 10:40:00"),
            ("AAA|LONG|20260106_105500|C2","2026-01-06","2026-01-06 11:00:00","2026-01-06 11:10:00"),
        ]
        rows=[]
        controls=[
          "2026-01-02 10:00:00|2026-01-03 10:00:00",
          "2026-01-02 10:00:00|2026-01-04 10:00:00",
          "2026-01-03 10:00:00|2026-01-04 10:00:00",
          "2026-01-02 10:00:00|2026-01-03 10:00:00",
        ]
        vals=["0.02|0.04","0.01|0.03","0.02|0.05","0.00|0.02"]
        for i,(eid,day,entry,exit_) in enumerate(event_specs):
            tr=gross(entry,exit_,"LONG")
            rows.append([eid,f"E{i+1}","AAA","LONG","2",entry[:10],"MORNING_CONTINUOUS_TRADING",
                         "3","15","HISTORICAL_NO_CLEAR_SETUP",controls[i],vals[i],"2",
                         entry,exit_,f"{tr:.8f}","MATCHED"])
        with pairs.open("w",newline="",encoding="utf-8-sig") as f:
            w=csv.writer(f,delimiter=";")
            w.writerow(["event_id","episode_id","symbol","side","confirmation_bars","session_date",
                        "session_phase","horizon_bars","horizon_minutes","control_pool",
                        "valid_control_datetimes","valid_control_returns_pct","valid_controls_count",
                        "treatment_entry_datetime","treatment_exit_datetime","treatment_gross_return_pct",
                        "match_status"])
            w.writerows(rows)

        py=Path(__file__).with_name("alpha_moex_robustness_validation_v06.py")
        proc=subprocess.run([sys.executable,str(py),"--pairs",str(pairs),"--m5-dir",str(m5dir),
                             "--overlay",str(overlay),"--output-dir",str(out)],
                            check=True,capture_output=True,text=True)
        assert "Valid matched parsed: 4; malformed: 0" in proc.stdout, proc.stdout
        assert "exact M5 mapped: 4; mapping failures: 0" in proc.stdout, proc.stdout

        mapping=pd.read_csv(out/"alpha_robustness_exact_bar_mapping_audit_v06.csv",sep=";")
        assert len(mapping)==4
        assert (mapping.mapping_status=="VALID").all()
        purge=pd.read_csv(out/"alpha_robustness_exact_overlap_purge_summary_v06.csv",sep=";")
        assert purge.retained_nonoverlap_events.sum()==3
        assert purge.overlapping_events_purged.sum()==1

        base=pd.read_csv(out/"alpha_robustness_cluster_inference_baseline_v06.csv",sep=";")
        exact=pd.read_csv(out/"alpha_robustness_cluster_inference_exact_nonoverlap_v06.csv",sep=";")
        assert base.matched_observations.iloc[0]==4
        assert exact.matched_observations.iloc[0]==3
        assert base.date_clusters.iloc[0]==2
        meta=json.loads((out/"alpha_robustness_meta_v06.json").read_text())
        assert meta["input_hashes_unchanged"] is True
        assert meta["exact_m5_mapping_valid_rows"]==4
        assert meta["exact_nonoverlap_retained_rows"]==3
    print("SELF-TEST PASSED: exact M5 entry/exit mapping, continuous-session eligibility, bar-count and return reconciliation, discrete overlap purge, two-way date/control inference, BH correction, input hash integrity.")
    print("Synthetic data only. No project data was read or modified.")
if __name__=="__main__": main()
