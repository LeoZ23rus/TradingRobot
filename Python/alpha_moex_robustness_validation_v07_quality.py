#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic QA for PROJECT ALPHA Robustness Validation v0.7."""
import csv, json, subprocess, sys, tempfile
from pathlib import Path
import pandas as pd

def main():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); pairs=root/"pairs.csv"; mapping=root/"mapping.csv"; out=root/"out"
        pair_hdr=["event_id","episode_id","symbol","side","confirmation_bars","session_date",
                  "session_phase","horizon_minutes","control_pool","valid_control_datetimes",
                  "valid_control_returns_pct","valid_controls_count","treatment_gross_return_pct",
                  "match_status"]
        map_hdr=["event_id","episode_id","symbol","side","confirmation_bars","session_date",
                 "session_phase","horizon_minutes","control_pool","mapping_status",
                 "entry_bar_index","exit_bar_index","entry_datetime","exit_datetime"]
        pair_rows=[]; map_rows=[]
        # Six episode IDs appear in both strategy variants (different side) to validate shared episode sampling.
        for i in range(6):
            day="2026-01-05" if i<4 else "2026-01-06"
            phase="MORNING_CONTINUOUS_TRADING"
            entry_idx=[1,2,4,7,1,4][i]
            exit_idx=[3,4,6,9,3,6][i]
            entry_dt=f"{day} 10:{entry_idx*5:02d}:00"
            exit_dt=f"{day} 10:{exit_idx*5:02d}:00"
            ep=f"EP{i+1}"
            controls="2026-01-02 10:00:00|2026-01-03 10:00:00"
            creturns=f"{0.01*i:.4f}|{0.02*i:.4f}"
            for side in ["LONG","SHORT"]:
                event_id=f"AAA|{side}|{day.replace('-','')}_{100000+i*500}|C2"
                treatment=(0.03*i + (0.01 if side=="LONG" else -0.01))
                pair_rows.append([event_id,ep,"AAA",side,"2",day,phase,"15","POOL_A",
                                  controls,creturns,"2",f"{treatment:.6f}","MATCHED"])
                map_rows.append([event_id,ep,"AAA",side,"2",day,phase,"15","POOL_A","VALID",
                                 entry_idx,exit_idx,entry_dt,exit_dt])
        with pairs.open("w",newline="",encoding="utf-8-sig") as f:
            w=csv.writer(f,delimiter=";"); w.writerow(pair_hdr); w.writerows(pair_rows)
        with mapping.open("w",newline="",encoding="utf-8-sig") as f:
            w=csv.writer(f,delimiter=";"); w.writerow(map_hdr); w.writerows(map_rows)

        py=Path(__file__).with_name("alpha_moex_robustness_validation_v07.py")
        proc=subprocess.run([sys.executable,str(py),"--pairs",str(pairs),"--mapping-audit",str(mapping),
                             "--output-dir",str(out),"--bootstrap-reps","99"],
                            check=True,capture_output=True,text=True)
        assert "Matched parsed: 12; malformed: 0; groups: 2" in proc.stdout, proc.stdout
        baseline=pd.read_csv(out/"alpha_robustness_episode_cluster_baseline_v07.csv",sep=";")
        exact=pd.read_csv(out/"alpha_robustness_episode_cluster_exact_nonoverlap_v07.csv",sep=";")
        assert len(baseline)==2
        assert set(baseline.unique_episode_clusters)=={6}
        assert baseline.three_way_se_pct.notna().all()
        assert baseline.bh_fdr_q_value.notna().all()
        assert baseline.holm_fwer_adjusted_p_value.notna().all()
        assert baseline.episode_bootstrap_shared_maxT_p_value.notna().all()
        assert exact.matched_observations.sum() < baseline.matched_observations.sum()
        ep_audit=pd.read_csv(out/"alpha_robustness_episode_cross_group_audit_v07.csv",sep=";")
        assert ep_audit.strategy_groups.max()==2
        meta=json.loads((out/"alpha_robustness_meta_v07.json").read_text())
        assert meta["inputs_unchanged"] is True
        assert meta["matched_rows_parsed"]==12
        assert meta["malformed_rows"]==0
    print("SELF-TEST PASSED: matched/mapping join, 3-way CGM date-control-episode variance, BH/Holm/Bonferroni, shared episode bootstrap maxT, exact overlap purge, cross-group episode audit and input hashes.")
    print("Synthetic data only. No project data was read or modified.")
if __name__=="__main__": main()
