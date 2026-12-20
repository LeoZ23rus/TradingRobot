#!/usr/bin/env python3
"""CORE39 Volatility Contraction -> Breakout Research v0.1.
Research-only. Long-only, strict weekday main M5 stream, next-bar-open execution.
"""
from __future__ import annotations
import argparse, hashlib, json, math
from pathlib import Path
import numpy as np
import pandas as pd

LOOKBACKS = (12, 24, 48)
VOLUME_THRESHOLDS = (1.0, 1.5)
HORIZONS = (12,)
COSTS_BPS = (0, 5, 10)
ATR_PERCENTILE = 0.30
ATR_WINDOW = 252
ATR_MIN_PERIODS = 60
VOLUME_WINDOW = 20
START_CAPITAL = 1_000_000.0
MAX_POSITIONS = 5
SLOT_NOTIONAL = START_CAPITAL / MAX_POSITIONS
EXPECTED_COLUMNS = [
    "datetime","symbol","open","high","low","close","volume","value",
    "exchange_trading_date","session_class_v06","strict_weekday_main_candidate_v06",
    "strict_atr_pct_v08","strict_indicator_ready_v08"
]

def sha256(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()

def load_data(path: Path) -> pd.DataFrame:
    # The source is a semicolon-delimited CSV, regardless of its .csv extension.
    df=pd.read_csv(path,sep=";",low_memory=False)
    missing=[c for c in EXPECTED_COLUMNS if c not in df.columns]
    if missing: raise ValueError(f"Missing required columns: {missing}")
    df=df[(df.session_class_v06=="WEEKDAY_MAIN_CONTINUOUS") &
          (df.strict_weekday_main_candidate_v06=="Y")].copy()
    df["datetime"]=pd.to_datetime(df.datetime,errors="coerce")
    df["exchange_trading_date"]=df.exchange_trading_date.astype(str)
    numeric=["open","high","low","close","volume","value","strict_atr_pct_v08"]
    for c in numeric: df[c]=pd.to_numeric(df[c],errors="coerce")
    df=df[df.strict_indicator_ready_v08=="Y"].copy()
    df=df.dropna(subset=["datetime","symbol","exchange_trading_date","open","high","low","close","volume","strict_atr_pct_v08"])
    df=df[(df.open>0)&(df.high>0)&(df.low>0)&(df.close>0)&(df.volume>=0)&(df.strict_atr_pct_v08>0)]
    df=df.sort_values(["symbol","datetime"]).reset_index(drop=True)
    return df

def make_candidates(df: pd.DataFrame, lookback: int, volume_threshold: float) -> pd.DataFrame:
    rows=[]
    for symbol,g0 in df.groupby("symbol",sort=False):
        g=g0.sort_values("datetime").reset_index(drop=True)
        g["prior_range_high"]=g.high.shift(1).rolling(lookback,min_periods=lookback).max()
        g["atr_compression_cutoff"]=g.strict_atr_pct_v08.shift(1).rolling(
            ATR_WINDOW,min_periods=ATR_MIN_PERIODS).quantile(ATR_PERCENTILE)
        g["prior_median_volume"]=g.volume.shift(1).rolling(
            VOLUME_WINDOW,min_periods=VOLUME_WINDOW).median()
        g["volume_ratio"]=g.volume/g.prior_median_volume.replace(0,np.nan)
        signal=(g.strict_atr_pct_v08<=g.atr_compression_cutoff) & \
               (g.close>g.prior_range_high) & (g.volume_ratio>=volume_threshold)
        indices=np.flatnonzero(signal.fillna(False).to_numpy())
        for i in indices:
            j=i+1
            if j>=len(g): continue
            sig=g.iloc[i]; ent=g.iloc[j]
            if ent.datetime-sig.datetime != pd.Timedelta(minutes=5): continue
            if ent.exchange_trading_date != sig.exchange_trading_date: continue
            strength=(float(sig.close)/float(sig.prior_range_high)-1.0)/max(float(sig.strict_atr_pct_v08)/100.0,1e-9)
            for horizon in HORIZONS:
                k=j+horizon-1
                if k>=len(g): continue
                ex=g.iloc[k]
                if ex.datetime-ent.datetime != pd.Timedelta(minutes=5*(horizon-1)): continue
                if ex.exchange_trading_date != ent.exchange_trading_date: continue
                rows.append({
                    "symbol":symbol,"signal_datetime":sig.datetime,"entry_datetime":ent.datetime,
                    "entry_open":float(ent.open),"signal_close":float(sig.close),
                    "prior_range_high":float(sig.prior_range_high),
                    "atr_pct_at_signal":float(sig.strict_atr_pct_v08),
                    "atr_compression_cutoff":float(sig.atr_compression_cutoff),
                    "volume_ratio":float(sig.volume_ratio),"breakout_strength":strength,
                    "exchange_trading_date":sig.exchange_trading_date,
                    "horizon_bars":horizon,"exit_datetime":ex.datetime,
                    "exit_close":float(ex.close),"holding_minutes":5*horizon
                })
    return pd.DataFrame(rows)

def simulate_portfolio(events: pd.DataFrame, price_marks: dict, day_end_times: dict, cost_bps: int,
                       lookback: int, vol_threshold: float, horizon: int):
    ev=events[events.horizon_bars==horizon].copy()
    if ev.empty:
        return [], [], {"trade_count":0,"total_return_pct":0.0,"max_drawdown_pct":0.0,
                        "profit_factor":0.0,"win_rate_pct":0.0,"avg_net_trade_pct":0.0,
                        "daily_sharpe_annualized":0.0,"ending_equity":START_CAPITAL,
                        "max_concurrent_positions":0}
    ev=ev.sort_values(["entry_datetime","breakout_strength","symbol"],
                      ascending=[True,False,True])
    entries={t:g for t,g in ev.groupby("entry_datetime",sort=False)}
    exits_by_time={t:g for t,g in ev.groupby("exit_datetime",sort=False)}
    timeline=sorted(set(entries.keys()) | set(exits_by_time.keys()) | set(day_end_times.values()))
    positions=[]
    fills=[]
    cash=START_CAPITAL
    active_by_symbol={}
    daily=[]
    max_concurrent=0
    current_day=None
    day_equity=None
    for dt in timeline:
        day=str(pd.Timestamp(dt).date())
        # Open new positions at this bar's OPEN. Positions expiring at this bar's CLOSE
        # still consume capacity at the OPEN (no same-bar reuse of capital).
        grp=entries.get(dt)
        if grp is not None:
            for _,r in grp.sort_values(["breakout_strength","symbol"],ascending=[False,True]).iterrows():
                if len(positions)>=MAX_POSITIONS: continue
                if r.symbol in active_by_symbol: continue
                notional=min(SLOT_NOTIONAL,cash)
                if notional<=0: continue
                pos={"symbol":r.symbol,"entry_datetime":r.entry_datetime,
                     "exit_datetime":r.exit_datetime,"entry_price":float(r.entry_open),
                     "exit_price":float(r.exit_close),"qty":notional/float(r.entry_open),
                     "notional":notional,"gross_return":float(r.exit_close)/float(r.entry_open)-1.0,
                     "signal_datetime":r.signal_datetime,"breakout_strength":float(r.breakout_strength),
                     "volume_ratio":float(r.volume_ratio),"atr_pct_at_signal":float(r.atr_pct_at_signal),
                     "exchange_trading_date":r.exchange_trading_date,"last_mark":float(r.entry_open),
                     "lookback_bars":lookback,"volume_threshold":vol_threshold,
                     "horizon_bars":horizon}
                positions.append(pos); active_by_symbol[r.symbol]=pos; cash-=notional
                max_concurrent=max(max_concurrent,len(positions))
        # Mark open positions at the current bar close.
        marks=price_marks.get(dt,{})
        for p in positions:
            if p["symbol"] in marks:
                p["last_mark"]=float(marks[p["symbol"]])
        # Close positions at this bar's CLOSE, after entries and marking.
        exits=[p for p in positions if p["exit_datetime"]==dt]
        for p in exits:
            gross=p["exit_price"]/p["entry_price"]-1.0
            net=gross-cost_bps/10000.0
            pnl=p["notional"]*net
            cash+=p["notional"]+pnl
            fills.append({
                "symbol":p["symbol"],"signal_datetime":p["signal_datetime"],
                "entry_datetime":p["entry_datetime"],"exit_datetime":p["exit_datetime"],
                "exchange_trading_date":p["exchange_trading_date"],
                "entry_price":p["entry_price"],"exit_price":p["exit_price"],
                "notional":p["notional"],"gross_return_pct":gross*100,
                "cost_bps_round_trip":cost_bps,"net_return_pct":net*100,
                "gross_pnl":p["notional"]*gross,"net_pnl":pnl,
                "breakout_strength":p["breakout_strength"],"volume_ratio":p["volume_ratio"],
                "atr_pct_at_signal":p["atr_pct_at_signal"],
                "lookback_bars":lookback,"volume_threshold":vol_threshold,
                "horizon_bars":horizon
            })
            positions.remove(p); active_by_symbol.pop(p["symbol"],None)
        # Mark-to-market equity = cash + market value of open positions at each bar close.
        equity=cash+sum(p["qty"]*p["last_mark"] for p in positions)
        if current_day is None: current_day=day
        if day!=current_day:
            daily.append({"date":current_day,"equity":day_equity})
            current_day=day
        day_equity=equity
    if current_day is not None:
        daily.append({"date":current_day,"equity":day_equity})
    fills_df=pd.DataFrame(fills)
    if fills_df.empty:
        metrics={"trade_count":0,"total_return_pct":0.0,"max_drawdown_pct":0.0,
                 "profit_factor":0.0,"win_rate_pct":0.0,"avg_net_trade_pct":0.0,
                 "daily_sharpe_annualized":0.0,"ending_equity":float(daily[-1]["equity"] if daily else START_CAPITAL),
                 "max_concurrent_positions":max_concurrent}
    else:
        daily_df=pd.DataFrame(daily).sort_values("date")
        eq=np.r_[START_CAPITAL,daily_df.equity.to_numpy(dtype=float)]
        peaks=np.maximum.accumulate(eq)
        dd=(eq/peaks-1)*100
        rets=fills_df.net_return_pct.to_numpy()/100
        gp=fills_df.loc[fills_df.net_pnl>0,"net_pnl"].sum()
        gl=-fills_df.loc[fills_df.net_pnl<0,"net_pnl"].sum()
        dr=pd.Series(daily_df.equity.to_numpy(dtype=float)).pct_change().dropna()
        sharpe=float(np.sqrt(252)*dr.mean()/dr.std(ddof=1)) if len(dr)>1 and dr.std(ddof=1)>0 else 0.0
        metrics={"trade_count":int(len(fills_df)),
                 "total_return_pct":float((daily_df.equity.iloc[-1]/START_CAPITAL-1)*100),
                 "max_drawdown_pct":float(dd.min()),
                 "profit_factor":float(gp/gl) if gl>0 else (999.0 if gp>0 else 0.0),
                 "win_rate_pct":float((rets>0).mean()*100),
                 "avg_net_trade_pct":float(rets.mean()*100),
                 "daily_sharpe_annualized":sharpe,
                 "ending_equity":float(daily_df.equity.iloc[-1]),
                 "max_concurrent_positions":max_concurrent}
    return fills, daily, metrics

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--input",required=True); ap.add_argument("--output",required=True)
    a=ap.parse_args(); inp=Path(a.input); out=Path(a.output); out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()): raise SystemExit(f"Refusing to overwrite non-empty output: {out}")
    h_before=sha256(inp); raw=pd.read_csv(inp,sep=";",low_memory=False)
    df=load_data(inp)
    all_fills=[]; all_daily=[]; summaries=[]; event_count=0
    candidate_meta=[]
    # Precompute price marks once; simulations only visit entry/exit and session-end timestamps.
    price_marks={t:g[["symbol","close"]].set_index("symbol")["close"].to_dict()
                 for t,g in df.groupby("datetime",sort=False)}
    day_end_times=df.groupby("exchange_trading_date")["datetime"].max().to_dict()
    for lb in LOOKBACKS:
        for vt in VOLUME_THRESHOLDS:
            ev=make_candidates(df,lb,vt)
            event_count+=len(ev[ev.horizon_bars==HORIZONS[0]]) if not ev.empty else 0
            candidate_meta.append({"lookback_bars":lb,"volume_threshold":vt,
                                   "candidate_event_horizon_rows":int(len(ev))})
            for hz in HORIZONS:
                for cost in COSTS_BPS:
                    fills,daily,metrics=simulate_portfolio(ev,price_marks,day_end_times,cost,lb,vt,hz)
                    key=f"LB{lb}_VOL{vt}_H{hz}_C{cost}"
                    for x in fills: x["config_id"]=key
                    for x in daily: x.update({"config_id":key,"lookback_bars":lb,
                                               "volume_threshold":vt,"horizon_bars":hz,
                                               "cost_bps_round_trip":cost})
                    all_fills.extend(fills); all_daily.extend(daily)
                    summaries.append({"config_id":key,"lookback_bars":lb,
                                      "volume_threshold":vt,"horizon_bars":hz,
                                      "cost_bps_round_trip":cost,**metrics})
    fills_df=pd.DataFrame(all_fills); daily_df=pd.DataFrame(all_daily); summary_df=pd.DataFrame(summaries)
    if not fills_df.empty: fills_df.to_csv(out/"core39_volatility_breakout_fills_v01.csv",index=False)
    else: pd.DataFrame().to_csv(out/"core39_volatility_breakout_fills_v01.csv",index=False)
    daily_df.to_csv(out/"core39_volatility_breakout_daily_equity_v01.csv",index=False)
    summary_df.to_csv(out/"core39_volatility_breakout_summary_v01.csv",index=False)
    meta={"module":"CORE39_VOLATILITY_BREAKOUT_RESEARCH","version":"0.1.0",
          "status":"RESEARCH_ONLY","input_file":inp.name,"input_sha256_before":h_before,
          "input_sha256_after":sha256(inp),"input_hash_unchanged":h_before==sha256(inp),
          "source_rows":int(len(raw)),"strict_main_ready_rows":int(len(df)),
          "symbols":int(df.symbol.nunique()),"trading_dates":int(df.exchange_trading_date.nunique()),
          "date_min":str(df.datetime.min()),"date_max":str(df.datetime.max()),
          "lookbacks":LOOKBACKS,"volume_thresholds":VOLUME_THRESHOLDS,
          "horizons":HORIZONS,"costs_bps":COSTS_BPS,
          "atr_compression_percentile":ATR_PERCENTILE,"atr_rolling_window":ATR_WINDOW,
          "atr_min_periods":ATR_MIN_PERIODS,"max_positions":MAX_POSITIONS,
          "starting_capital":START_CAPITAL,"slot_notional":SLOT_NOTIONAL,
          "candidate_generation":candidate_meta,
          "fills_rows":int(len(fills_df)),"daily_rows":int(len(daily_df)),
          "summary_rows":int(len(summary_df)),"orders_sent":False,"quik_connected":False,
          "limitations":["long-only","strict weekday main continuous only","no overnight positions",
             "next exact M5 open entry","exit at close of holding horizon bar",
             "round-trip costs are scenarios, not broker tariffs",
             "no spread/slippage/market-impact model beyond fixed bps",
             "fixed notional slots; lot-size rounding not modeled",
             "daily equity is marked to market at strict M5 closes; exits are booked at scheduled close",
             "sample is 63 sessions and is not an independent holdout"] }
    (out/"core39_volatility_breakout_meta_v01.json").write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"status":"COMPLETED","strict_main_ready_rows":len(df),
                      "symbols":int(df.symbol.nunique()),"fills_rows":len(fills_df),
                      "summary_rows":len(summary_df),"input_sha256":h_before,
                      "output":str(out)},ensure_ascii=False,indent=2))
if __name__=="__main__": main()
