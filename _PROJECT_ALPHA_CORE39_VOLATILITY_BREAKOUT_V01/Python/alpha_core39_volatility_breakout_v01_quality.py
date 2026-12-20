#!/usr/bin/env python3
"""Independent output QA for CORE39 Volatility Breakout v0.1."""
import argparse, hashlib, json
from pathlib import Path
import numpy as np
import pandas as pd

def sha256(p):
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--input",required=True); ap.add_argument("--output",required=True)
    a=ap.parse_args(); inp=Path(a.input); out=Path(a.output)
    meta=json.loads((out/"core39_volatility_breakout_meta_v01.json").read_text(encoding="utf-8"))
    summary=pd.read_csv(out/"core39_volatility_breakout_summary_v01.csv")
    fills=pd.read_csv(out/"core39_volatility_breakout_fills_v01.csv")
    daily=pd.read_csv(out/"core39_volatility_breakout_daily_equity_v01.csv")
    checks={}
    checks["input_hash_before_after_equal"]=meta["input_sha256_before"]==meta["input_sha256_after"]==sha256(inp)
    checks["source_rows_match"]=len(pd.read_csv(inp,sep=";",usecols=["datetime"]))==meta["source_rows"]
    checks["strict_rows_positive"]=meta["strict_main_ready_rows"]>0
    checks["symbols_expected_39"]=meta["symbols"]==39
    checks["summary_rows_18"]=len(summary)==18
    checks["cost_scenarios_complete"]=set(summary.cost_bps_round_trip.unique())=={0,5,10}
    checks["no_orders_or_quik"]=meta["orders_sent"] is False and meta["quik_connected"] is False
    checks["fills_count_match"]=len(fills)==meta["fills_rows"]
    checks["daily_count_match"]=len(daily)==meta["daily_rows"]
    if len(fills):
        sig=pd.to_datetime(fills.signal_datetime); ent=pd.to_datetime(fills.entry_datetime); ex=pd.to_datetime(fills.exit_datetime)
        checks["entry_after_signal_exact_5m"]=bool(((ent-sig)==pd.Timedelta(minutes=5)).all())
        checks["exit_horizon_timing"]=bool((((ex-ent).dt.total_seconds()/60)==(fills.horizon_bars*5-5)).all())
        checks["same_exchange_date"]=bool((fills.exchange_trading_date.astype(str)==ent.dt.strftime("%Y-%m-%d")).all() and
                                           (ent.dt.strftime("%Y-%m-%d")==ex.dt.strftime("%Y-%m-%d")).all())
        gross=(fills.exit_price/fills.entry_price-1)*100
        net=gross-fills.cost_bps_round_trip/100
        checks["gross_return_recalculation"]=bool(np.allclose(gross,fills.gross_return_pct,atol=1e-8))
        checks["net_return_recalculation"]=bool(np.allclose(net,fills.net_return_pct,atol=1e-8))
        checks["pnl_recalculation"]=bool(np.allclose(fills.notional*fills.net_return_pct/100,fills.net_pnl,atol=1e-6))
        # Same symbol cannot be re-entered before its prior exit close has completed.
        no_overlap=True
        for _,g in fills.sort_values(["entry_datetime","exit_datetime"]).groupby(["config_id","symbol"]):
            prev_exit=None
            for _,r in g.iterrows():
                e=pd.Timestamp(r.entry_datetime); x=pd.Timestamp(r.exit_datetime)
                if prev_exit is not None and e<=prev_exit: no_overlap=False; break
                prev_exit=x
        checks["no_symbol_overlap"]=no_overlap
        # Capacity sweep: entries occur at OPEN before exits at CLOSE at equal timestamps.
        cap_ok=True; max_seen=0
        for _,g in fills.groupby("config_id"):
            changes={}
            for _,r in g.iterrows():
                changes.setdefault(pd.Timestamp(r.entry_datetime),[0,0])[0]+=1
                changes.setdefault(pd.Timestamp(r.exit_datetime),[0,0])[1]+=1
            active=0
            for t,(adds,removes) in sorted(changes.items()):
                active+=adds; max_seen=max(max_seen,active)
                if active>5: cap_ok=False
                active-=removes
                if active<0: cap_ok=False
        checks["max_positions_le_5"]=cap_ok and max_seen<=5
    else:
        checks["entry_after_signal_exact_5m"]=False
        checks["exit_horizon_timing"]=False
        checks["same_exchange_date"]=False
        checks["gross_return_recalculation"]=False
        checks["net_return_recalculation"]=False
        checks["pnl_recalculation"]=False
        checks["no_symbol_overlap"]=False
        checks["max_positions_le_5"]=False
    if len(summary) and len(daily):
        last=daily.sort_values("date").groupby("config_id").tail(1).set_index("config_id").equity
        s=summary.set_index("config_id")
        checks["ending_equity_matches_daily"]=bool(all(abs(float(s.loc[k,"ending_equity"])-float(v))<1e-5 for k,v in last.items()))
    else: checks["ending_equity_matches_daily"]=False
    result={"status":"PASS" if all(checks.values()) else "FAIL","checks":checks,
            "fills_rows":int(len(fills)),"summary_rows":int(len(summary)),
            "daily_rows":int(len(daily)),"max_positions_observed":int(max_seen if len(fills) else 0),
            "input_sha256":sha256(inp)}
    (out/"core39_volatility_breakout_independent_qa_v01.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result,indent=2))
    if result["status"]!="PASS": raise SystemExit(2)
if __name__=="__main__": main()
