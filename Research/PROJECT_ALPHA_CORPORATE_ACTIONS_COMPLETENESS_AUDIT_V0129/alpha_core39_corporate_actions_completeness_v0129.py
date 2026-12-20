#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CORE39 Corporate Actions Completeness Audit v0.1.2.9.

This is a diagnostic completeness screen, not an authoritative corporate-actions
feed. It never adjusts source rows, prices, volume, or turnover.
"""
from __future__ import annotations
import argparse, hashlib, json, logging
from pathlib import Path
import pandas as pd
import numpy as np

CORE39 = ["AFKS","AFLT","ALRS","CHMF","FLOT","GAZP","GMKN","HEAD","IRAO","LKOH",
          "MAGN","MGNT","MOEX","MTLR","MTSS","NLMK","NVTK","OZON","PHOR","PLZL",
          "POSI","ROSN","RUAL","SBER","SBERP","SIBN","SMLT","SNGS","SNGSP","SPBE",
          "SVCB","T","TATN","TATNP","TRNFP","VKCO","VTBR","X5","YDEX"]
ALIASES = {
    "date": ["TRADEDATE","TRADE_DATE","DATE","MARKET_DATE"],
    "symbol": ["SECID","SYMBOL","TICKER"],
    "open": ["OPEN","OPENPRICE"],
    "high": ["HIGH","HIGHPRICE"],
    "low": ["LOW","LOWPRICE"],
    "close": ["CLOSE","CLOSEPRICE"],
    "volume": ["VOLUME","VOL"],
    "value": ["VALUE","TURNOVER","VALUE_RUB"],
}
KNOWN_ACTIONS = [
    ("GMKN","2024-04-08",1,100,"https://www.moex.com/n68799"),
    ("PLZL","2025-03-27",1,10,"https://polyus.com/en/media/press-releases/results-of-share-split-procedure/"),
    ("T","2026-04-17",1,10,"https://www.moex.com/n99355"),
    ("TRNFP","2024-02-21",1,100,"https://www.moex.com/n67684"),
    ("VTBR","2024-07-15",5000,1,"https://www.moex.com/n71160"),
]

def sha256(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()

def resolve_columns(df):
    upper={str(c).strip().upper():c for c in df.columns}
    found={}
    for key, opts in ALIASES.items():
        for opt in opts:
            if opt in upper:
                found[key]=upper[opt]; break
        if key not in found:
            raise ValueError(f"Required column missing: {key}; accepted names={opts}")
    return found

def run_audit(input_path: Path, output_dir: Path, reference_dir: Path|None=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    output_dir.mkdir(parents=True,exist_ok=True)
    raw=pd.read_csv(input_path, low_memory=False)
    cols=resolve_columns(raw)
    d=raw[[cols[k] for k in ["date","symbol","open","high","low","close","volume","value"]]].copy()
    d.columns=["date","symbol","open","high","low","close","volume","value"]
    d["date"]=pd.to_datetime(d["date"],errors="coerce")
    d["symbol"]=d["symbol"].astype(str).str.upper().str.strip()
    for c in ["open","high","low","close","volume","value"]:
        d[c]=pd.to_numeric(d[c],errors="coerce")
    valid=(d["date"].notna() & d["symbol"].isin(CORE39) &
           d[["open","high","low","close","volume","value"]].notna().all(axis=1) &
           (d["close"]>0) & (d["volume"]>0) & (d["value"]>0))
    d["valid_bar"]=valid
    d["vwap_close_ratio"]=np.where(valid,(d["value"]/d["volume"])/d["close"],np.nan)
    d["extreme_scale_flag"]=valid & ((d["vwap_close_ratio"]<0.5)|(d["vwap_close_ratio"]>2.0))
    valid_d=d[valid].copy()
    # Rolling daily medians reduce sensitivity to isolated noisy bars.
    daily=(valid_d.groupby(["symbol","date"],as_index=False)
           .agg(ratio_median=("vwap_close_ratio","median"),bars=("close","size")))
    transitions=[]
    for sym,g in daily.sort_values("date").groupby("symbol"):
        g=g.sort_values("date").copy()
        g["prior_ratio"]=g["ratio_median"].shift(1)
        g["step_factor"]=g["ratio_median"]/g["prior_ratio"]
        hit=g[(g["step_factor"]>=2.0)|(g["step_factor"]<=0.5)]
        for _,r in hit.iterrows():
            transitions.append({"symbol":sym,"transition_date":r["date"].date().isoformat(),
                "prior_daily_ratio":r["prior_ratio"],"current_daily_ratio":r["ratio_median"],
                "step_factor":r["step_factor"],"bars_on_date":int(r["bars"]),
                "candidate_status":"INVESTIGATE_SCALE_REGIME_CHANGE_NOT_CORPORATE_ACTION_PROOF"})
    trans=pd.DataFrame(transitions,columns=["symbol","transition_date","prior_daily_ratio","current_daily_ratio","step_factor","bars_on_date","candidate_status"])
    out=[]
    for sym in CORE39:
        g=d[d.symbol==sym]; vg=valid_d[valid_d.symbol==sym]
        fg=g[g.extreme_scale_flag]
        out.append({"symbol":sym,"source_rows":len(g),"valid_bars":len(vg),
            "invalid_or_unusable_rows":int((~g.valid_bar).sum()),
            "first_market_date":vg.date.min().date().isoformat() if len(vg) else "",
            "last_market_date":vg.date.max().date().isoformat() if len(vg) else "",
            "extreme_vwap_close_mismatch_bars":len(fg),
            "min_vwap_close_ratio":vg.vwap_close_ratio.min() if len(vg) else np.nan,
            "median_vwap_close_ratio":vg.vwap_close_ratio.median() if len(vg) else np.nan,
            "max_vwap_close_ratio":vg.vwap_close_ratio.max() if len(vg) else np.nan,
            "scale_regime_transition_candidates":int((trans.symbol==sym).sum()),
            "completeness_status":"SCREENED_NOT_COMPLETE_ACTION_HISTORY"} )
    summary=pd.DataFrame(out)
    actions=pd.DataFrame(KNOWN_ACTIONS,columns=["symbol","action_date","before_shares","after_shares","source_url"])
    actions["share_unit_factor_after_over_before"]=actions.after_shares/actions.before_shares
    actions["evidence_scope"]="CARRIED_FORWARD_FROM_V0128_VERIFIED_EVENT_SET"
    actions["backtest_gate"]="NOT_APPROVED"
    # Existing v0128 lineage rows are retained exactly; no splice decisions are upgraded.
    if reference_dir and (reference_dir/"security_id_lineage_enrichment_v0128.csv").exists():
        lineage=pd.read_csv(reference_dir/"security_id_lineage_enrichment_v0128.csv")
    else:
        lineage=pd.DataFrame(columns=["moex_action_date","old_secid","new_secid","core39_symbol","identity_finding","price_splice_eligible","price_splice_decision","open_issue"])
    if reference_dir and (reference_dir/"historical_volume_factor_registry_v0128.csv").exists():
        factors=pd.read_csv(reference_dir/"historical_volume_factor_registry_v0128.csv")
    else:
        factors=pd.DataFrame()
    # Event-level coverage is intentionally "unknown" outside the carried-forward five events.
    coverage=summary[["symbol","first_market_date","last_market_date","source_rows","valid_bars","extreme_vwap_close_mismatch_bars","scale_regime_transition_candidates"]].copy()
    coverage["known_verified_action_count_in_v0129_seed"]=coverage.symbol.map(actions.groupby("symbol").size()).fillna(0).astype(int)
    coverage["corporate_action_completeness"]="UNKNOWN_NO_AUTHORITATIVE_ALL_EVENT_FEED_ATTACHED"
    coverage["interpretation"]="No extreme mismatch does not establish no corporate actions; consistent price/volume adjustments can evade this screen."
    d.to_csv(output_dir/"bar_level_diagnostics_v0129.csv",index=False)
    summary.to_csv(output_dir/"core39_symbol_completeness_screen_v0129.csv",index=False)
    trans.to_csv(output_dir/"scale_regime_transition_candidates_v0129.csv",index=False)
    actions.to_csv(output_dir/"known_action_seed_registry_v0129.csv",index=False)
    coverage.to_csv(output_dir/"corporate_action_coverage_status_v0129.csv",index=False)
    lineage.to_csv(output_dir/"security_id_lineage_carryforward_v0129.csv",index=False)
    factors.to_csv(output_dir/"historical_volume_factor_carryforward_v0129.csv",index=False)
    report={
      "package":"PROJECT_ALPHA_CORPORATE_ACTIONS_COMPLETENESS_AUDIT_V0129",
      "input_path":str(input_path),"input_sha256":sha256(input_path),
      "input_rows":int(len(raw)),"core39_symbols_expected":39,
      "core39_symbols_observed":int(d[d.symbol.isin(CORE39)].symbol.nunique()),
      "valid_bars":int(valid.sum()),"invalid_or_unusable_rows":int((~valid).sum()),
      "known_verified_action_seed_events":5,"lineage_rows_carried_forward":int(len(lineage)),
      "scale_regime_transition_candidates":int(len(trans)),
      "extreme_vwap_close_mismatch_bars":int(d.extreme_scale_flag.sum()),
      "source_rows_mutated":False,"ohlc_volume_value_adjusted":False,
      "price_splice_approvals_added":0,"volume_factor_approvals_added":0,
      "approval":"DIAGNOSTIC_ONLY_NOT_A_COMPLETE_CORPORATE_ACTION_REGISTER_NOT_APPROVED_FOR_BACKTEST",
      "limitations":[
        "Only five verified action events are carried forward from v0.1.2.8.",
        "No authoritative full-coverage corporate-actions feed is included in this package.",
        "A VWAP/CLOSE scale screen cannot detect actions where fields are consistently adjusted.",
        "No automatic event classification, security splice, or historical adjustment is performed."
      ]}
    (output_dir/"corporate_actions_completeness_run_summary_v0129.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    md=["# PROJECT ALPHA — Corporate Actions Completeness Audit v0.1.2.9","",
        f"- Input rows: {len(raw):,}",f"- Input SHA-256: `{report['input_sha256']}`",
        f"- CORE39 observed: {report['core39_symbols_observed']}/39",
        f"- Valid bars: {report['valid_bars']:,}; unusable rows: {report['invalid_or_unusable_rows']:,}",
        f"- Extreme VWAP/CLOSE mismatches: {report['extreme_vwap_close_mismatch_bars']:,}",
        f"- Scale-regime transition candidates: {len(trans):,}",
        f"- Carried-forward verified action seeds: 5; lineage rows: {len(lineage)}","",
        "## Gate","",
        "**DIAGNOSTIC ONLY.** This package does not claim complete corporate-action coverage. It does not modify source rows, apply factors, or approve price splices. Unknown stays unknown.","",
        "## Interpretation","",
        "A missing scale anomaly is not evidence that no corporate action occurred. Actions may be invisible when price and volume are consistently adjusted. Every transition candidate requires independent primary-source confirmation.",""]
    (output_dir/"RUN_REPORT_CORPORATE_ACTIONS_COMPLETENESS_V0129.md").write_text("\n".join(md),encoding="utf-8")
    logging.info("COMPLETE symbols=%s valid_bars=%s transitions=%s output=%s",report["core39_symbols_observed"],report["valid_bars"],len(trans),output_dir)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",required=True)
    p.add_argument("--output",required=True)
    p.add_argument("--reference-dir",default=None)
    a=p.parse_args()
    run_audit(Path(a.input),Path(a.output),Path(a.reference_dir) if a.reference_dir else None)
if __name__=="__main__": main()
