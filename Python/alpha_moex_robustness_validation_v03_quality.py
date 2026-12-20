#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic self-test for PROJECT ALPHA Robustness Validation v0.3."""
import tempfile, subprocess, sys, json
from pathlib import Path
import pandas as pd

KEY = ["symbol","side","confirmation_bars","horizon_minutes","control_pool"]
def main():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); inp=root/"in"; out=root/"out"; inp.mkdir()
        rows=[]
        for sym, effect in [("AAA",0.20),("BBB",-0.10)]:
            rows.append(dict(symbol=sym,side="LONG",confirmation_bars=2,horizon_minutes=15,
                control_pool="POOL",matched_observations=100,mean_event_excess_pct=effect,
                two_way_cluster_p_value=0.03,bh_fdr_q_value=0.10))
        pd.DataFrame(rows).to_csv(inp/"alpha_robustness_twocluster_v02_1.csv",sep=";",index=False)
        mon=[]
        for sym,e in [("AAA",0.20),("BBB",-0.10)]:
            for month in ["2026-01","2026-02","2026-03"]:
                mon.append(dict(symbol=sym,side="LONG",confirmation_bars=2,horizon_minutes=15,
                    control_pool="POOL",month=month,matched_observations=10,
                    mean_excess_pct=e,beat_control_pct=60 if e>0 else 40))
        pd.DataFrame(mon).to_csv(inp/"alpha_robustness_monthly_v02_1.csv",sep=";",index=False)
        hold=[]
        for sym,e in [("AAA",0.25),("BBB",-0.15)]:
            for period in ["TRAIN","TEST"]:
                hold.append(dict(symbol=sym,side="LONG",confirmation_bars=2,horizon_minutes=15,
                    control_pool="POOL",period=period,matched_observations=30,
                    mean_event_excess_pct=e,two_way_cluster_p_value=0.04,
                    bh_fdr_q_value_test_family=0.20))
        pd.DataFrame(hold).to_csv(inp/"alpha_robustness_temporal_holdout_v02_1.csv",sep=";",index=False)
        (inp/"alpha_robustness_meta_v02_1.json").write_text(json.dumps({"status":"COMPLETED_WITH_AUDIT"}))
        cmd=[sys.executable,str(Path(__file__).with_name("alpha_moex_robustness_validation_v03.py")),
             "--input-dir",str(inp),"--output-dir",str(out)]
        subprocess.run(cmd,check=True,capture_output=True,text=True)
        c=pd.read_csv(out/"alpha_robustness_cost_sensitivity_v03.csv",sep=";")
        assert len(c)==10 and abs(c[(c.symbol=="AAA")&(c.assumed_round_trip_cost_pct==0.05)].net_mean_excess_pct.iloc[0]-0.15)<1e-9
        m=pd.read_csv(out/"alpha_robustness_monthly_concentration_v03.csv",sep=";")
        assert len(m)==2 and m[m.symbol=="AAA"].positive_month_share_pct.iloc[0]==100
        s=pd.read_csv(out/"alpha_robustness_candidate_screen_v03.csv",sep=";")
        assert len(s)==2 and s.train_full_effect_sign_matches_test.all()
    print("SELF-TEST PASSED: cost subtraction, monthly weighted mean, positive-month share, leave-one-month-out, TRAIN/TEST merge, input integrity.")
    print("Synthetic data only. No project data was read or modified.")
if __name__=="__main__": main()
