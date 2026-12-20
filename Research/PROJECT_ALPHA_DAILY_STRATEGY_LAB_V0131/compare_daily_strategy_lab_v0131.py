#!/usr/bin/env python3
"""Compare a v0131 local run to bundled v0130 reference outputs."""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd

TOL = 1e-12
KEYS = ["market_date", "year", "factor", "horizon_days", "sample_type"]

def check(condition, message):
    print(("PASS: " if condition else "FAIL: ") + message)
    return bool(condition)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--output", required=True, type=Path, help="v0131 output folder")
    ap.add_argument("--reference", type=Path, default=Path(__file__).parent/"reference_results"/"weekday_baseline")
    args=ap.parse_args()
    ok=True
    # Daily panel: unchanged values, same keys.
    a=pd.read_csv(args.output/"daily_factor_observations_v0131.csv")
    b=pd.read_csv(args.reference/"daily_factor_observations_v0130.csv")
    ok &= check(list(a.columns)==list(b.columns), "daily panel columns")
    m=a.merge(b,on=KEYS,suffixes=("_new","_ref"),how="outer",indicator=True)
    ok &= check((m._merge=="both").all() and len(a)==len(b), "daily panel keys and row count")
    for c in ["n_symbols","rank_ic","top_quintile_mean_fwd_return","bottom_quintile_mean_fwd_return","top_minus_bottom"]:
        x=pd.to_numeric(m[f"{c}_new"],errors="coerce")
        y=pd.to_numeric(m[f"{c}_ref"],errors="coerce")
        d=(x-y).abs()
        same_nan=(x.isna() & y.isna())
        ok &= check(bool(((d<=TOL)|same_nan).fillna(False).all()), f"daily panel {c} within {TOL:g}")
    # Summary tables: all original metrics except positive percentage remain stable.
    for new_name, old_name, yearly in [
        ("factor_horizon_summary_v0131.csv","factor_horizon_summary_v0130.csv",False),
        ("factor_yearly_stability_v0131.csv","factor_yearly_stability_v0130.csv",True),
    ]:
        a=pd.read_csv(args.output/new_name)
        b=pd.read_csv(args.reference/old_name)
        keys=["sample_type","factor","horizon_days"]+( ["year"] if yearly else ["year"] )
        ok &= check(list(a.columns)==list(b.columns), f"{new_name} columns")
        m=a.merge(b,on=keys,suffixes=("_new","_ref"),how="outer",indicator=True)
        ok &= check((m._merge=="both").all() and len(a)==len(b), f"{new_name} keys and row count")
        for c in a.columns:
            if c in keys or c=="positive_ic_date_pct": continue
            if not pd.api.types.is_numeric_dtype(a[c]): continue
            x=pd.to_numeric(m[f"{c}_new"],errors="coerce")
            y=pd.to_numeric(m[f"{c}_ref"],errors="coerce")
            d=(x-y).abs()
            same_nan=(x.isna() & y.isna())
            ok &= check(bool(((d<=TOL)|same_nan).fillna(False).all()), f"{new_name} {c} within {TOL:g}")
    # Extreme-event audit should be numerically unchanged.
    a=pd.read_csv(args.output/"extreme_price_event_audit_v0131.csv")
    b=pd.read_csv(args.reference/"extreme_price_event_audit_v0130.csv")
    ekeys=["symbol","market_date"]
    ok &= check(list(a.columns)==list(b.columns), "extreme-event audit columns")
    em=a.merge(b,on=ekeys,suffixes=("_new","_ref"),how="outer",indicator=True)
    ok &= check((em._merge=="both").all() and len(a)==len(b), "extreme-event audit keys and row count")
    for c in a.columns:
        if c in ekeys or not pd.api.types.is_numeric_dtype(a[c]): continue
        x=pd.to_numeric(em[f"{c}_new"],errors="coerce")
        y=pd.to_numeric(em[f"{c}_ref"],errors="coerce")
        d=(x-y).abs(); same_nan=x.isna() & y.isna()
        ok &= check(bool(((d<=TOL)|same_nan).fillna(False).all()), f"extreme-event audit {c} within {TOL:g}")
    # Recompute expected positive percentages from v0131 daily IC values.
    daily=a_daily=pd.read_csv(args.output/"daily_factor_observations_v0131.csv")
    expected=[]
    for (sample,factor,h),g in daily.groupby(["sample_type","factor","horizon_days"],sort=False):
        expected.append((sample,factor,h,np.nan,np.mean(g.rank_ic.to_numpy()>TOL)*100))
        for year,gy in g.groupby("year"):
            expected.append((sample,factor,h,int(year),np.mean(gy.rank_ic.to_numpy()>TOL)*100))
    exp=pd.DataFrame(expected,columns=["sample_type","factor","horizon_days","year","expected_pct"])
    for fname in ["factor_horizon_summary_v0131.csv","factor_yearly_stability_v0131.csv"]:
        tab=pd.read_csv(args.output/fname)
        mm=tab.merge(exp,on=["sample_type","factor","horizon_days","year"],how="left")
        d=(mm.positive_ic_date_pct-mm.expected_pct).abs()
        ok &= check(bool((d<=TOL).all()), f"{fname} positive_ic_date_pct follows 1e-12 rule")
    print("\nOVERALL:","PASS" if ok else "FAIL")
    raise SystemExit(0 if ok else 1)

if __name__=="__main__": main()
