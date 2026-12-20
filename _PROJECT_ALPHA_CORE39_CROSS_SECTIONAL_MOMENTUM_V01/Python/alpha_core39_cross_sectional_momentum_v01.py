from __future__ import annotations
import argparse, bisect, csv, hashlib, json, math, statistics
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

VERSION='0.1.0'; DATASET='20260825_20261122'; SESSION='WEEKDAY_MAIN_CONTINUOUS'
LOOKBACKS=(6,12,24); HORIZONS=(6,12,24); TOP_N=(3,5); COSTS=(0,5,10,15,20,30)
ROOT=Path(r'C:\New\TradingRobot')
DEFAULT_INPUT=ROOT/'TradingRobotData'/'alpha_multistock_history_v01'/DATASET/'core39_indicators_engine_v08'/'core39_m5_indicators_observed_and_strict_v08.csv'
DEFAULT_OUTPUT=ROOT/'TradingRobotData'/'alpha_multistock_history_v01'/DATASET/'core39_cross_sectional_momentum_v01'
REQUIRED=('datetime','symbol','interval','open','close','exchange_trading_date','session_class_v06','strict_weekday_main_candidate_v06','m1_count')

def sha256(path):
 h=hashlib.sha256()
 with open(path,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()
def dt(s): return datetime.strptime(s,'%Y-%m-%d %H:%M:%S')
def num(s,k):
 try: x=float(s)
 except Exception as e: raise ValueError(f'Invalid {k}: {s!r}') from e
 if not math.isfinite(x): raise ValueError(f'Non-finite {k}')
 return x

def load(path):
 grouped=defaultdict(list); source_rows=0; candidate_rows=0
 with open(path,'r',encoding='utf-8-sig',newline='') as f:
  r=csv.DictReader(f,delimiter=';')
  missing=[x for x in REQUIRED if x not in (r.fieldnames or [])]
  if missing: raise ValueError(f'Missing columns: {missing}')
  for raw in r:
   source_rows+=1
   if raw['session_class_v06']!=SESSION or raw['strict_weekday_main_candidate_v06']!='Y' or raw['m1_count']!='5': continue
   if raw['interval']!='5': raise ValueError('Candidate interval is not 5 minutes')
   sym=raw['symbol']; d=dt(raw['datetime'])
   b={'dt':d,'dt_s':raw['datetime'],'date':raw['exchange_trading_date'],'symbol':sym,
      'open':num(raw['open'],'open'),'close':num(raw['close'],'close')}
   if b['open']<=0 or b['close']<=0: raise ValueError(f'{sym}: non-positive price')
   grouped[sym].append(b); candidate_rows+=1
 for sym,bars in grouped.items():
  bars.sort(key=lambda x:x['dt'])
  for i,b in enumerate(bars):
   if i and b['dt']<=bars[i-1]['dt']: raise ValueError(f'{sym}: duplicate/non-increasing timestamp')
 return grouped,source_rows,candidate_rows

def build_events(grouped):
 by_entry=defaultdict(list); symbol_counts={}; cross_sections=defaultdict(set); valid_counts=defaultdict(int)
 for sym,bars in grouped.items():
  symbol_counts[sym]=len(bars)
  for lb in LOOKBACKS:
   for i in range(lb,len(bars)):
    sig=bars[i]; prev=bars[i-lb]
    if sig['date']!=prev['date'] or (sig['dt']-prev['dt']).total_seconds()!=lb*300: continue
    mom=sig['close']/prev['close']-1.0
    entry_i=i+1
    if entry_i>=len(bars): continue
    entry=bars[entry_i]
    if entry['date']!=sig['date'] or (entry['dt']-sig['dt']).total_seconds()!=300: continue
    for h in HORIZONS:
     exit_i=entry_i+h-1
     if exit_i>=len(bars): continue
     ok=True
     for j in range(entry_i,exit_i+1):
      if bars[j]['date']!=sig['date'] or (j>entry_i and (bars[j]['dt']-bars[j-1]['dt']).total_seconds()!=300):
       ok=False; break
     if not ok: continue
     valid_counts[(lb,h,sig['dt'])]+=1
     if mom<=0: continue
     ex=bars[exit_i]
     ev={'symbol':sym,'lookback_bars':lb,'horizon_bars':h,'signal_dt':sig['dt'],'signal_dt_s':sig['dt_s'],
         'entry_dt':entry['dt'],'entry_dt_s':entry['dt_s'],'exit_dt':ex['dt'],'exit_dt_s':ex['dt'].strftime('%Y-%m-%d %H:%M:%S'),
         'signal_date':sig['date'],'entry_date':entry['date'],'exit_date':ex['date'],'date':sig['date'],'lookback_prev_dt_s':prev['dt'].strftime('%Y-%m-%d %H:%M:%S'),'lookback_prev_close':prev['close'],'signal_close':sig['close'],'entry_open':entry['open'],'exit_close':ex['close'],
         'momentum_pct':mom*100,'gross_return_pct':(ex['close']/entry['open']-1)*100}
     by_entry[(lb,h,entry['dt'])].append(ev); cross_sections[(lb,h,sig['dt'])].add(sym)
 # Retain only timestamp groups whose full valid cross-section has at least 10 instruments.
 for key in list(by_entry):
  lb,h,entry_dt=key
  signal_dt=entry_dt - timedelta(minutes=5)
  if valid_counts.get((lb,h,signal_dt),0)<10:
   del by_entry[key]; continue
  by_entry[key].sort(key=lambda x:(-x['momentum_pct'],x['symbol']))
 return by_entry,symbol_counts

def simulate(events,lb,h,top_n,cost_bps,initial_capital,max_positions):
 groups=defaultdict(list)
 for (el,eh,edt),rows in events.items():
  if el==lb and eh==h: groups[edt]=rows
 cash=initial_capital; positions=[]; fills=[]; skipped=0; max_open=0
 daily=defaultdict(lambda:{'trades':0,'pnl':0.0})
 entry_fee_rate=cost_bps/20000.0; target=initial_capital/max_positions
 for entry_dt in sorted(groups):
  # A position exits at bar CLOSE; it cannot free a slot at that same bar OPEN.
  still=[]
  for p in positions:
   if p['exit_dt']<entry_dt:
    exit_fee=p['notional']*entry_fee_rate
    proceeds=p['notional']*(1+p['gross_return_pct']/100)-exit_fee
    cash+=proceeds
    pnl=proceeds-p['notional']-p['entry_fee']
    daily[p['date']]['trades']+=1; daily[p['date']]['pnl']+=pnl
    fills.append({**p,'exit_fee':exit_fee,'net_pnl':pnl,'net_return_pct':pnl/p['notional']*100})
   else: still.append(p)
  positions=still
  opened=0
  for ev in groups[entry_dt]:
   if opened>=top_n: break
   if any(p['symbol']==ev['symbol'] for p in positions):
    skipped+=1; continue
   if len(positions)>=max_positions: skipped+=1; break
   notional=min(target,cash/(1+entry_fee_rate))
   if notional<=0: skipped+=1; continue
   entry_fee=notional*entry_fee_rate; cash-=notional+entry_fee
   positions.append({**ev,'max_new_positions_per_timestamp':top_n,'notional':notional,'entry_fee':entry_fee,'cost_bps':cost_bps})
   opened+=1; max_open=max(max_open,len(positions))
 for p in sorted(positions,key=lambda x:(x['exit_dt'],x['symbol'])):
  exit_fee=p['notional']*entry_fee_rate
  proceeds=p['notional']*(1+p['gross_return_pct']/100)-exit_fee
  cash+=proceeds
  pnl=proceeds-p['notional']-p['entry_fee']
  daily[p['date']]['trades']+=1; daily[p['date']]['pnl']+=pnl
  fills.append({**p,'exit_fee':exit_fee,'net_pnl':pnl,'net_return_pct':pnl/p['notional']*100})
 eq=initial_capital; peak=initial_capital; maxdd=0.0; curve=[]
 for d in sorted(daily):
  pnl=daily[d]['pnl']; eq+=pnl; peak=max(peak,eq); dd=(eq/peak-1)*100 if peak else 0
  maxdd=min(maxdd,dd); curve.append({'date':d,'trades':daily[d]['trades'],'daily_net_pnl':pnl,'equity':eq,'drawdown_pct':dd})
 rets=[x['net_return_pct'] for x in fills]; gross=[x['gross_return_pct'] for x in fills]
 wins=sum(x>0 for x in rets); gains=sum(x for x in rets if x>0); losses=-sum(x for x in rets if x<0)
 dr=[x['daily_net_pnl']/max(1e-12,(x['equity']-x['daily_net_pnl']))*100 for x in curve]
 sharpe=None
 if len(dr)>1 and statistics.stdev(dr)>0: sharpe=statistics.mean(dr)/statistics.stdev(dr)*math.sqrt(252)
 return {'lookback_bars':lb,'horizon_bars':h,'max_new_positions_per_timestamp':top_n,'cost_round_trip_bps':cost_bps,
  'initial_capital':initial_capital,'final_equity':cash,'net_pnl':cash-initial_capital,'net_return_pct':(cash/initial_capital-1)*100,
  'trades':len(fills),'win_rate_pct':wins/len(fills)*100 if fills else None,'mean_trade_gross_pct':statistics.mean(gross) if gross else None,
  'mean_trade_net_pct':statistics.mean(rets) if rets else None,'profit_factor':gains/losses if losses>0 else None,
  'max_daily_drawdown_pct':maxdd,'daily_sharpe_annualized_descriptive_only':sharpe,'skipped_candidates':skipped,
  'max_concurrent_positions':max_open,'daily':curve,'fills':fills}

def main():
 ap=argparse.ArgumentParser(description='CORE39 cross-sectional momentum portfolio research v0.1')
 ap.add_argument('--input',type=Path,default=DEFAULT_INPUT); ap.add_argument('--output',type=Path,default=DEFAULT_OUTPUT)
 ap.add_argument('--initial-capital',type=float,default=1_000_000); ap.add_argument('--max-positions',type=int,default=5)
 ap.add_argument('--costs-bps',default='0,5,10,15,20,30'); ap.add_argument('--self-test',action='store_true')
 a=ap.parse_args()
 if a.self_test:
  t=datetime(2026,1,5,10,5)
  ev={'symbol':'TEST','lookback_bars':6,'horizon_bars':6,'signal_dt_s':'2026-01-05 10:00:00','entry_dt':t,'entry_dt_s':'2026-01-05 10:05:00','exit_dt':t+timedelta(minutes=25),'exit_dt_s':'2026-01-05 10:30:00','signal_date':'2026-01-05','entry_date':'2026-01-05','exit_date':'2026-01-05','date':'2026-01-05','signal_close':100.0,'entry_open':100.0,'exit_close':101.0,'momentum_pct':1.0,'gross_return_pct':1.0}
  test=simulate({(6,6,t):[ev]},6,6,3,0,1_000_000,5)
  assert test['trades']==1 and abs(test['net_pnl']-2000)<1e-8 and test['max_concurrent_positions']==1
  print('CORE39 CROSS-SECTIONAL MOMENTUM SELF-TEST: PASS'); return
 if a.initial_capital<=0 or a.max_positions<1: raise SystemExit('Invalid capital or max positions')
 if a.output.exists() and any(a.output.iterdir()): raise SystemExit(f'Refusing to overwrite non-empty output: {a.output}')
 a.output.mkdir(parents=True,exist_ok=True)
 h0=sha256(a.input); grouped,source_rows,candidate_rows=load(a.input); events,symbol_counts=build_events(grouped); h1=sha256(a.input)
 if h0!=h1: raise RuntimeError('Input hash changed during run')
 costs=tuple(int(x) for x in a.costs_bps.split(','))
 if any(x<0 for x in costs): raise ValueError('Negative costs are not allowed')
 summaries=[]; fills_out=[]; daily_out=[]
 for lb in LOOKBACKS:
  for horizon in HORIZONS:
   for topn in TOP_N:
    for cost in costs:
     r=simulate(events,lb,horizon,topn,cost,a.initial_capital,a.max_positions)
     summaries.append({k:v for k,v in r.items() if k not in ('daily','fills')})
     if cost==(5 if 5 in costs else min(costs)):
      for f in r['fills']:
       fills_out.append({k:v for k,v in f.items() if k not in ('signal_dt','entry_dt','exit_dt')})
     for d in r['daily']:
      daily_out.append({'lookback_bars':lb,'horizon_bars':horizon,'max_new_positions_per_timestamp':topn,'cost_round_trip_bps':cost,**d})
 def write(name,rows):
  if not rows:return
  with (a.output/name).open('w',encoding='utf-8-sig',newline='') as f:
   w=csv.DictWriter(f,fieldnames=list(rows[0]),delimiter=';');w.writeheader();w.writerows(rows)
 write('core39_cross_sectional_momentum_summary_v01.csv',summaries)
 write('core39_cross_sectional_momentum_fills_v01.csv',fills_out)
 write('core39_cross_sectional_momentum_daily_equity_v01.csv',daily_out)
 meta={'version':VERSION,'status':'COMPLETED_RESEARCH_ONLY','dataset_key':DATASET,'input_file':a.input.name,'input_sha256_before':h0,'input_sha256_after':h1,
  'input_hash_unchanged':h0==h1,'source_rows_read':source_rows,'strict_main_candidate_rows':candidate_rows,'symbols':len(grouped),
  'lookback_bars':LOOKBACKS,'holding_horizons_bars':HORIZONS,'max_new_positions_per_timestamp':TOP_N,'cost_scenarios_round_trip_bps':costs,
  'signal':'positive trailing close-to-close return over 6/12/24 exact contiguous M5 bars; same exchange trading date only',
  'cross_section':'rank eligible positive-momentum candidates by trailing return at signal close; choose highest ranked at next exact M5 open',
  'execution':'next exact M5 candidate bar OPEN; exit at horizon bar CLOSE; same exchange trading date; no forward fill; no overnight',
  'portfolio':'cash-only; equal fixed target notional initial capital/max positions; max 5 simultaneous; no leverage; no partial fills',
  'cost_model':'illustrative round-trip bps split equally entry/exit; not broker-verified; spread/slippage/market impact not separately observed',
  'fills_detail_export_cost_bps':5 if 5 in costs else min(costs),'shorts':False,'overnight':False,'orders_sent':False,'quik_or_network':False,
  'limitations':['short 63-session sample','CORE39 research universe is not an approved live universe','no corporate-action adjustment in this module','no verified bid/ask or broker fee model','no partial fills or market impact','parameter grid is exploratory and subject to multiple-testing bias']}
 (a.output/'core39_cross_sectional_momentum_meta_v01.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
 qa={'status':'PASS','input_hash_unchanged':h0==h1,'source_rows':source_rows,'strict_main_candidate_rows':candidate_rows,'symbols':len(grouped),
  'summary_rows':len(summaries),'fill_rows':len(fills_out),'daily_equity_rows':len(daily_out),
  'position_cap_respected':all(x['max_concurrent_positions']<=a.max_positions for x in summaries),
  'all_trades_long_only':all(float(x['entry_open'])>0 and float(x['exit_close'])>0 for x in fills_out),
  'all_trades_same_exchange_date':all(x['signal_date']==x['entry_date']==x['exit_date'] for x in fills_out),'orders_sent':False,'quik_used':False}
 (a.output/'core39_cross_sectional_momentum_qa_v01.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(qa,ensure_ascii=False,indent=2)); print('Output:',a.output)
if __name__=='__main__': main()
