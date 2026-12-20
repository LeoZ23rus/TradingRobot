#!/usr/bin/env python3
"""Independent QA for CORE39 M5 activity-aware review v0.7."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import pandas as pd

EXPECTED = {
    "WEEKDAY_UDS_CONTINUOUS": (58968, 58956, 51770, 7186, 12),
    "WEEKDAY_MAIN_CONTINUOUS": (292383, 292376, 281658, 10718, 7),
    "WEEKDAY_VDS_CONTINUOUS": (142506, 142425, 115999, 26426, 81),
    "DSVS_CONTINUOUS": (96876, 96324, 61539, 34785, 552),
}

def self_test():
    assert sum(v[0] for v in EXPECTED.values()) == 590733
    assert sum(v[1] for v in EXPECTED.values()) == 590081
    assert sum(v[2] for v in EXPECTED.values()) == 510966
    assert sum(v[3] for v in EXPECTED.values()) == 79115
    assert sum(v[4] for v in EXPECTED.values()) == 652
    print("SELF-TEST: PASSED")
    print("Expected/observed/sparse/missing session totals reconciled.")
    print("No project files read or written.")

def run(output_dir: Path):
    meta_path=output_dir/"core39_m5_activity_review_meta_v07.json"
    obs_path=output_dir/"core39_m5_observed_continuous_all_v07.csv"
    miss_path=output_dir/"core39_m5_missing_scheduled_buckets_v07.csv"
    prof_path=output_dir/"core39_m5_activity_profile_by_session_v07.csv"
    if not all(p.is_file() for p in [meta_path,obs_path,miss_path,prof_path]):
        raise FileNotFoundError("Required v0.7 output file missing")
    meta=json.loads(meta_path.read_text(encoding="utf-8"))
    obs=pd.read_csv(obs_path,sep=";",low_memory=False)
    miss=pd.read_csv(miss_path,sep=";",low_memory=False)
    prof=pd.read_csv(prof_path,sep=";",low_memory=False)
    failures=[]
    def check(name, condition, detail=""):
        ok=bool(condition)
        print(f"{'PASS' if ok else 'FAIL'} | {name}" + (f" | {detail}" if detail else ""))
        if not ok: failures.append(name)
    check("metadata_version",meta.get("version")=="0.7",str(meta.get("version")))
    check("symbols_39",meta.get("symbols")==39,str(meta.get("symbols")))
    check("calendar_dates_86",meta.get("calendar_dates")==86,str(meta.get("calendar_dates")))
    check("pairs_3354",meta.get("symbol_date_pairs")==3354,str(meta.get("symbol_date_pairs")))
    check("observed_continuous_rows",len(obs)==590081,f"rows={len(obs)}")
    check("expected_slots",meta.get("expected_continuous_m5_slots")==590733,str(meta.get("expected_continuous_m5_slots")))
    check("strict_5of5_rows",int((obs.m1_count==5).sum())==510966,f"rows={(obs.m1_count==5).sum()}")
    check("sparse_1to4_rows",int((obs.m1_count<5).sum())==79115,f"rows={(obs.m1_count<5).sum()}")
    check("missing_slot_rows",len(miss)==652,f"rows={len(miss)}")
    check("missing_causes_unresolved",miss.cause_status_v07.eq("UNRESOLVED_NO_M5_ROW_OBSERVED").all())
    check("sparse_causes_unresolved",obs.loc[obs.m1_count<5,"cause_of_sparse_m1_count_v07"].eq("UNRESOLVED_NO_TRADE_OR_SOURCE_DATA_GAP").all())
    check("all_observed_candidates_Y",obs.observed_m5_candidate_v07.eq("Y").all())
    check("strict_reference_flag_matches_count",(obs.strict_5of5_reference_v07.eq("Y")==obs.m1_count.eq(5)).all())
    check("m1_count_range",obs.m1_count.between(1,5).all())
    check("m1_subbar_status_matches_count", ((obs.m1_subbar_status_v07.eq("FIVE_OF_FIVE_M1_ROWS_PRESENT")) == (obs.m1_count.eq(5))).all())
    check("continuous_classes_only", set(obs.session_class_v06.unique()) == set(EXPECTED))
    elapsed = pd.to_numeric(obs.minutes_since_previous_observed_m5_v07, errors="coerce").dropna()
    skipped = pd.to_numeric(obs.scheduled_5m_slots_skipped_before_current_v07, errors="coerce").dropna()
    check("elapsed_minutes_positive_5m_multiple", ((elapsed >= 5) & ((elapsed % 5) == 0)).all(), f"rows={len(elapsed)}")
    check("elapsed_skipped_slots_reconcile", len(skipped) == len(elapsed) and (skipped == (elapsed / 5 - 1).round()).all())
    check("unique_observed_keys",obs.duplicated(["symbol","datetime"]).sum()==0)
    check("unique_missing_keys",miss.duplicated(["symbol","datetime"]).sum()==0)
    obs_keys=set(zip(obs.symbol,obs.datetime))
    miss_keys=set(zip(miss.symbol,miss.datetime))
    check("no_overlap_observed_missing",obs_keys.isdisjoint(miss_keys))
    check("observed_plus_missing_reconciles_to_expected",len(obs_keys | miss_keys)==590733,f"union={len(obs_keys | miss_keys)}")
    dt = pd.to_datetime(obs.datetime)
    md = dt.dt.hour*60 + dt.dt.minute
    time_ok = (
        ((obs.session_class_v06=="WEEKDAY_UDS_CONTINUOUS") & (md.between(420,535))) |
        ((obs.session_class_v06=="WEEKDAY_MAIN_CONTINUOUS") & (md.between(540,1130))) |
        ((obs.session_class_v06=="WEEKDAY_VDS_CONTINUOUS") & (md.between(1140,1425))) |
        ((obs.session_class_v06=="DSVS_CONTINUOUS") & (md.between(600,1135)))
    )
    check("observed_session_class_timegrid_matches",time_ok.all())
    check("flags_y_and_pair_pass",((obs.allow_morning_session=="Y")&(obs.allow_evening_session=="Y")&(obs.allow_weekend_session=="Y")&(obs.eligibility_pair_status_v06=="PASS")).all())
    check("profile_sessions_4",set(prof.session_class_v06)==set(EXPECTED))
    for cls,vals in EXPECTED.items():
        row=prof[prof.session_class_v06==cls]
        if len(row)!=1:
            check(f"session_{cls}_row",False,f"rows={len(row)}")
            continue
        r=row.iloc[0]
        checks=(int(r.expected_slots),int(r.observed_bars),int(r.m1_count_5_bars),int(r.m1_count_1_to_4_bars),int(r.absent_scheduled_slots))
        check(f"session_{cls}_counts",checks==vals,str(checks))
    check("meta_input_hash_unchanged",meta.get("input_hash_unchanged") is True)
    check("no_candles_created",meta.get("candles_created") is False)
    check("no_forward_fill",meta.get("interpolation_or_forward_fill") is False)
    check("no_network_quik_orders",meta.get("network_or_quik") is False and meta.get("orders_sent") is False)
    print(f"STATUS: {'PASS' if not failures else 'FAIL'} ({len(failures)} failures)")
    if failures:
        raise RuntimeError("Independent QA failed: "+", ".join(failures))

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--self-test",action="store_true")
    ap.add_argument("--output",type=Path)
    args=ap.parse_args()
    if args.self_test:
        self_test(); return 0
    base=Path(r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122")
    run(args.output or (base/"core39_m5_activity_aware_review_v07"))
    return 0
if __name__=="__main__":
    try: raise SystemExit(main())
    except Exception as e:
        print(f"ERROR: {e}",file=sys.stderr); raise
