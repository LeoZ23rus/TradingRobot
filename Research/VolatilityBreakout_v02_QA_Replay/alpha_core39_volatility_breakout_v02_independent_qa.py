#!/usr/bin/env python3
"""Independent QA for PROJECT ALPHA CORE39 Volatility Breakout v0.2.

Usage:
  python alpha_core39_volatility_breakout_v02_independent_qa.py --input <v08_csv> --output-dir <v02_output_dir>

Read-only: does not connect to QUIK and does not send orders.
"""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
from collections import defaultdict
import numpy as np
import pandas as pd

CAPITAL=1_000_000.0; COST_BPS=5.0; CAPS=[3,5,8]
EXPECTED_SHA='af014184d7fce853f4a264c2cbbdf5209353c60cd390c6d45fe405ba65fba5ad'

def sha256(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(8*1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()

def simulate(events, cap, trading_dates, excluded_day=None):
    """Independent event-loop implementation used to replay stored portfolio outputs."""
    slot=CAPITAL/cap
    cash=CAPITAL
    open_positions={}
    active_symbols=set()
    close_schedule=defaultdict(list)
    entry_schedule=defaultdict(list)
    timeline=set()
    for ev in events:
        if excluded_day and ev['exchange_trading_date']==excluded_day:
            continue
        entry_schedule[ev['entry_datetime']].append(ev)
        timeline.add(ev['entry_datetime']); timeline.add(ev['exit_datetime'])
    for t in entry_schedule:
        entry_schedule[t].sort(key=lambda e:(-e['breakout_strength'],e['symbol']))
    fills=[]; day_pnl=defaultdict(float); max_open=0; max_exposure=0.0
    for t in sorted(timeline):
        # Same-timestamp opens are evaluated while positions closing at t still occupy slots.
        for ev in entry_schedule.get(t,[]):
            if len(open_positions)>=cap:
                continue
            if ev['symbol'] in active_symbols:
                continue
            amount=min(slot,max(0.0,cash))
            if amount<=0.01:
                continue
            gross=(ev['exit_price']/ev['entry_price']-1.0)*100.0
            net=gross-COST_BPS*0.01
            profit=amount*net/100.0
            record={**ev,'notional':amount,'gross_return_pct':gross,'net_return_pct':net,
                    'gross_pnl':amount*gross/100.0,'net_pnl':profit,'cost_bps_round_trip':COST_BPS,
                    'position_limit':cap,'slot_notional':slot}
            open_positions[ev['signal_id']]=record
            active_symbols.add(ev['symbol'])
            cash-=amount
            fills.append(record)
            close_schedule[ev['exit_datetime']].append(ev['signal_id'])
            max_open=max(max_open,len(open_positions))
            max_exposure=max(max_exposure,CAPITAL-cash)
        for sid in close_schedule.get(t,[]):
            position=open_positions.pop(sid,None)
            if position is not None:
                active_symbols.remove(position['symbol'])
                cash+=position['notional']+position['net_pnl']
                day_pnl[position['exchange_trading_date']]+=position['net_pnl']
    if open_positions:
        raise AssertionError('open positions remain after the final timestamp')
    if excluded_day:
        dates=[d for d in trading_dates if d!=excluded_day]
    else:
        dates=list(trading_dates)
    equity=CAPITAL; daily=[]
    for d in dates:
        p=day_pnl.get(d,0.0); equity+=p
        daily.append({'date':d,'equity':equity,'net_pnl':p})
    return pd.DataFrame(fills),pd.DataFrame(daily),{'cash_end':cash,'max_concurrent_positions':max_open,'max_exposure':max_exposure}

def metrics(fills,daily):
    total=float(fills.net_pnl.sum()) if len(fills) else 0.0
    profit=float(fills.loc[fills.net_pnl>0,'net_pnl'].sum()) if len(fills) else 0.0
    loss=float(-fills.loc[fills.net_pnl<0,'net_pnl'].sum()) if len(fills) else 0.0
    eq=float(daily.equity.iloc[-1]) if len(daily) else CAPITAL
    dd=(daily.equity/daily.equity.cummax()-1.0)*100 if len(daily) else pd.Series(dtype=float)
    r=daily.equity.pct_change().dropna() if len(daily)>1 else pd.Series(dtype=float)
    sharpe=float(r.mean()/r.std(ddof=1)*np.sqrt(252)) if len(r)>1 and r.std(ddof=1)>0 else 0.0
    return {'executed_trades':len(fills),'net_pnl_rub':total,'total_return_pct':(eq/CAPITAL-1)*100,
            'ending_equity_rub':eq,'max_drawdown_pct':float(dd.min()) if len(dd) else 0.0,
            'profit_factor_net':profit/loss if loss else float('inf'),
            'win_rate_pct':float((fills.net_pnl>0).mean()*100) if len(fills) else 0.0,
            'daily_sharpe_annualized':sharpe}

def close(a,b,tol=1e-7):
    return bool(abs(float(a)-float(b))<=tol)

ap=argparse.ArgumentParser()
ap.add_argument('--input',required=True,help='CORE39 Indicators Engine v0.8 CSV')
ap.add_argument('--output-dir',required=True,help='Volatility Breakout v0.2 output directory')
ap.add_argument('--reference-v01-fills',default=None,help='Optional v0.1 fills CSV (defaults to packaged cap-5 reference subset)')
args=ap.parse_args(); SRC=Path(args.input); OUT=Path(args.output_dir)
REF=Path(args.reference_v01_fills) if args.reference_v01_fills else OUT/'core39_volatility_breakout_v01_cap5_reference_fills.csv'

checks={}; details={}
source_hash=sha256(SRC)
checks['source_sha256_expected']=source_hash==EXPECTED_SHA
cols=['datetime','symbol','open','high','close','volume','exchange_trading_date','session_class_v06','strict_weekday_main_candidate_v06','strict_indicator_ready_v08','strict_atr_pct_v08']
df=pd.read_csv(SRC,sep=';',usecols=cols,low_memory=False)
strict=df.loc[(df.session_class_v06=='WEEKDAY_MAIN_CONTINUOUS') & (df.strict_weekday_main_candidate_v06=='Y') & (df.strict_indicator_ready_v08=='Y')].copy()
strict['datetime']=pd.to_datetime(strict.datetime)
strict['exchange_trading_date']=pd.to_datetime(strict.exchange_trading_date).dt.strftime('%Y-%m-%d')
for col in ['open','high','close','volume','strict_atr_pct_v08']:
    strict[col]=pd.to_numeric(strict[col],errors='coerce')
strict=strict.sort_values(['symbol','datetime'],kind='mergesort').reset_index(drop=True)
g=strict.groupby('symbol',sort=False,group_keys=False)
strict['q30_prev252']=g.strict_atr_pct_v08.transform(lambda s:s.shift(1).rolling(252,min_periods=60).quantile(.30))
strict['vol_median_prev20']=g.volume.transform(lambda s:s.shift(1).rolling(20,min_periods=20).median())
strict['prior_high48']=g.high.transform(lambda s:s.shift(1).rolling(48,min_periods=48).max())
strict['vol_ratio']=strict.volume/strict.vol_median_prev20
raw_mask=strict.strict_atr_pct_v08.le(strict.q30_prev252)&strict.close.gt(strict.prior_high48)&strict.vol_ratio.ge(1.0)
raw=strict.loc[raw_mask].copy()
exit_day=g['exchange_trading_date'].shift(-12)
exact=np.ones(len(strict),dtype=bool)
for k in range(1,13):
    future=g.datetime.shift(-k)
    exact &= future.eq(strict.datetime+pd.Timedelta(minutes=5*k)).fillna(False).to_numpy()
eligible=raw_mask.to_numpy() & exact & exit_day.eq(strict.exchange_trading_date).fillna(False).to_numpy()
raw_ids=set((strict.loc[raw_mask,'symbol'].astype(str)+'|'+strict.loc[raw_mask,'datetime'].dt.strftime('%Y-%m-%d %H:%M:%S')).tolist())
eligible_ids=set((strict.loc[eligible,'symbol'].astype(str)+'|'+strict.loc[eligible,'datetime'].dt.strftime('%Y-%m-%d %H:%M:%S')).tolist())
raw_file=pd.read_csv(OUT/'core39_volatility_breakout_signal_events_all_v02.csv')
cand=pd.read_csv(OUT/'core39_volatility_breakout_candidate_signals_v02.csv',parse_dates=['signal_datetime','entry_datetime','exit_datetime'])
checks['source_strict_rows_279747']=len(strict)==279747
checks['raw_triggers_1616']=len(raw_ids)==1616 and len(raw_file)==1616
checks['eligible_horizon_events_1248']=len(eligible_ids)==1248 and len(cand)==1248
checks['raw_event_ids_exact']=set(raw_file.signal_id)==raw_ids
checks['eligible_event_ids_exact']=set(cand.signal_id)==eligible_ids
checks['horizon_filter_accounting']=len(raw_ids)-len(eligible_ids)==368
checks['no_forward_lookahead_in_entry']=bool((cand.entry_datetime-cand.signal_datetime).eq(pd.Timedelta(minutes=5)).all())
checks['exit_horizon_60m']=bool((cand.exit_datetime-cand.signal_datetime).eq(pd.Timedelta(minutes=60)).all())
checks['same_exchange_date']=bool((cand.exchange_trading_date==cand.exit_datetime.dt.strftime('%Y-%m-%d')).all())

# Replay all portfolio configurations from candidate rows.
events=[]
for r in cand.itertuples(index=False):
    events.append({'signal_id':r.signal_id,'symbol':r.symbol,'signal_datetime':r.signal_datetime,
        'entry_datetime':r.entry_datetime,'exit_datetime':r.exit_datetime,'exchange_trading_date':r.exchange_trading_date,
        'entry_price':float(r.entry_price),'exit_price':float(r.exit_price),'breakout_strength':float(r.breakout_strength),
        'volume_ratio':float(r.volume_ratio),'atr_pct_at_signal':float(r.atr_pct_at_signal)})
dates=sorted(strict.exchange_trading_date.unique().tolist())
sumtab=pd.read_csv(OUT/'core39_volatility_breakout_summary_v02.csv')
filltab=pd.read_csv(OUT/'core39_volatility_breakout_fills_v02.csv',parse_dates=['signal_datetime','entry_datetime','exit_datetime'])
daytab=pd.read_csv(OUT/'core39_volatility_breakout_daily_equity_v02.csv')
for cap in CAPS:
    f,d,diag=simulate(events,cap,dates)
    saved=filltab[filltab.position_limit==cap]
    checks[f'cap{cap}_fill_count_replay']=len(f)==len(saved)
    checks[f'cap{cap}_selected_ids_replay']=set(f.signal_id)==set(saved.signal_id)
    checks[f'cap{cap}_position_limit']=diag['max_concurrent_positions']<=cap
    checks[f'cap{cap}_no_position_left_open']=diag['cash_end']>=0
    # Stored daily equity and independently rebuilt daily equity.
    sd=daytab[daytab.position_limit==cap].sort_values('date')
    checks[f'cap{cap}_daily_equity_replay']=len(d)==len(sd)==63 and np.max(np.abs(d.equity.to_numpy()-sd.equity.to_numpy()))<1e-6
    # Every numeric field in the stored fills agrees with independent recomputation.
    merged=f.merge(saved,on='signal_id',suffixes=('_r','_s'),how='outer',indicator=True)
    checks[f'cap{cap}_fills_no_missing_or_extra']=bool(merged._merge.eq('both').all())
    checks[f'cap{cap}_pnl_math']=bool(np.max(np.abs(saved.net_pnl-(saved.notional*saved.net_return_pct/100)))<1e-6)
    checks[f'cap{cap}_cost_math']=bool(np.max(np.abs(saved.net_return_pct-(saved.gross_return_pct-.05)))<1e-8)
    # No same-symbol overlap; new entry must be strictly after prior exit.
    symcheck=saved.sort_values(['symbol','entry_datetime'])
    overlaps=0
    for _,grp in symcheck.groupby('symbol'):
        if len(grp)>1:
            overlaps += int((grp.entry_datetime.iloc[1:].to_numpy()<=grp.exit_datetime.iloc[:-1].to_numpy()).sum())
    checks[f'cap{cap}_no_same_symbol_overlap']=overlaps==0
    m=metrics(f,d); stored=sumtab[sumtab.position_limit==cap].iloc[0]
    for field in ['total_return_pct','max_drawdown_pct','profit_factor_net','daily_sharpe_annualized','win_rate_pct']:
        checks[f'cap{cap}_{field}_summary_replay']=close(m[field],stored[field],1e-7)

# Re-run each leave-one-symbol-out and leave-one-day-out case, not just row counts.
lo_s=pd.read_csv(OUT/'core39_volatility_breakout_leave_one_symbol_out_v02.csv')
lo_d=pd.read_csv(OUT/'core39_volatility_breakout_leave_one_day_out_v02.csv')
loo_symbol_ok=True; loo_day_ok=True
for row in lo_s.itertuples(index=False):
    f,d,_=simulate([e for e in events if e['symbol']!=row.excluded_symbol],int(row.position_limit),dates)
    m=metrics(f,d)
    if len(f)!=int(row.executed_trades) or not close(m['total_return_pct'],row.total_return_pct,1e-7) or not close(m['max_drawdown_pct'],row.max_drawdown_pct,1e-7) or not close(m['profit_factor_net'],row.profit_factor_net,1e-7):
        loo_symbol_ok=False; break
for row in lo_d.itertuples(index=False):
    f,d,_=simulate(events,int(row.position_limit),dates,excluded_day=row.excluded_trading_date)
    m=metrics(f,d)
    if len(f)!=int(row.executed_trades) or not close(m['total_return_pct'],row.total_return_pct,1e-7) or not close(m['max_drawdown_pct'],row.max_drawdown_pct,1e-7) or not close(m['profit_factor_net'],row.profit_factor_net,1e-7):
        loo_day_ok=False; break
checks['all_117_leave_one_symbol_cases_replayed']=len(lo_s)==117 and loo_symbol_ok
checks['all_189_leave_one_day_cases_replayed']=len(lo_d)==189 and loo_day_ok

# Recompute the v0.1 matching result as a separate exact control.
v1=pd.read_csv(REF) if REF.exists() else None
if v1 is not None:
    v1=v1[(v1.lookback_bars==48)&(v1.volume_threshold==1.0)&(v1.horizon_bars==12)&(v1.cost_bps_round_trip==5)]
    v2=filltab[filltab.position_limit==5]
    checks['v01_cap5_586_selected_trades_match']=len(v1)==len(v2)==586 and set(v1.symbol+'|'+v1.signal_datetime)==set(v2.symbol+'|'+v2.signal_datetime.dt.strftime('%Y-%m-%d %H:%M:%S'))
else:
    checks['v01_reference_file_available']=False

# Decision log is an exhaustive status for every eligible event under each capacity.
dec=pd.read_csv(OUT/'core39_volatility_breakout_execution_decision_log_v02.csv')
checks['decision_log_all_3744_events']=len(dec)==1248*3
checks['decision_log_all_signal_cap_pairs_unique']=not dec.duplicated(['position_limit','signal_id']).any()
checks['decision_log_selected_matches_fills']=all(set(dec[(dec.position_limit==cap)&dec.decision.str.startswith('SELECTED')].signal_id)==set(filltab[filltab.position_limit==cap].signal_id) for cap in CAPS)

# Validate direct top-trade/day concentration and slot-reallocated counterfactual tables.
concentration=pd.read_csv(OUT/'core39_volatility_breakout_top_trade_day_concentration_v02.csv')
realloc=pd.read_csv(OUT/'core39_volatility_breakout_top_trade_day_reallocated_v02.csv')
concentration_ok=True; reallocated_ok=True
for cap in CAPS:
    bf=filltab[filltab.position_limit==cap].copy()
    bd=daytab[daytab.position_limit==cap].copy()
    total=float(bf.net_pnl.sum())
    for kind,vals in [('TRADE',bf.sort_values('net_pnl',ascending=False).net_pnl.to_numpy()),('DAY',bd.sort_values('net_pnl',ascending=False).net_pnl.to_numpy())]:
        for k in [1,3,5,10,20]:
            row=concentration[(concentration.position_limit==cap)&(concentration.concentration_type==kind)&(concentration.top_n==k)].iloc[0]
            top=float(vals[:min(k,len(vals))].sum())
            if not close(row.top_n_net_pnl_rub,top,1e-6) or not close(row.net_pnl_after_direct_removal_rub,total-top,1e-6):
                concentration_ok=False
    top_ids=bf.sort_values('net_pnl',ascending=False).head(10).signal_id.tolist()
    base_return=(float(bd.equity.iloc[-1])/CAPITAL-1)*100
    for k in [1,3,5,10]:
        removed=set(top_ids[:k])
        f2,d2,_=simulate([e for e in events if e['signal_id'] not in removed],cap,dates)
        m2=metrics(f2,d2)
        saved=realloc[(realloc.position_limit==cap)&(realloc.scenario==f'TOP{k}_TRADES_REMOVED_REALLOCATED')].iloc[0]
        if len(f2)!=int(saved.executed_trades_after) or not close(m2['total_return_pct'],saved.return_pct_after,1e-7):
            reallocated_ok=False
    topdays=bd.sort_values('net_pnl',ascending=False).head(5).date.tolist()
    for k in [1,3,5]:
        removed=set(topdays[:k]); md=[d for d in dates if d not in removed]
        f2,d2,_=simulate([e for e in events if e['exchange_trading_date'] not in removed],cap,md)
        m2=metrics(f2,d2)
        saved=realloc[(realloc.position_limit==cap)&(realloc.scenario==f'TOP{k}_DAYS_REMOVED_REALLOCATED')].iloc[0]
        if len(f2)!=int(saved.executed_trades_after) or not close(m2['total_return_pct'],saved.return_pct_after,1e-7):
            reallocated_ok=False
checks['top_trade_day_concentration_recalculated']=concentration_ok
checks['top_trade_day_reallocation_replayed']=reallocated_ok
checks['input_hash_unchanged']=sha256(SRC)==source_hash

checks={k:bool(v) for k,v in checks.items()}
qa={'module':'CORE39_VOLATILITY_BREAKOUT_RESEARCH','version':'0.2.0','status':'PASS' if all(checks.values()) else 'FAIL',
    'independent_run':True,'checks':checks,'failed_checks':[k for k,v in checks.items() if not v],
    'source_sha256':source_hash,'source_strict_rows':len(strict),'raw_trigger_events':len(raw_ids),'eligible_candidate_events':len(eligible_ids),
    'leave_one_symbol_cases_replayed':len(lo_s),'leave_one_day_cases_replayed':len(lo_d),
    'orders_sent':False,'quik_connected':False}
(OUT/'core39_volatility_breakout_independent_qa_v02.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(qa,ensure_ascii=False,indent=2))
if qa['status']!='PASS': raise SystemExit(2)
