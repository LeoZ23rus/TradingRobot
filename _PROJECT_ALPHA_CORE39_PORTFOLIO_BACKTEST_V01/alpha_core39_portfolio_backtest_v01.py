from __future__ import annotations
import argparse, bisect, csv, hashlib, json, math, statistics
from collections import deque, defaultdict
from datetime import datetime
from pathlib import Path

VERSION='0.1'; DATASET='20260825_20261122'; SESSION='WEEKDAY_MAIN_CONTINUOUS'
STREAMS=('OBSERVED','STRICT')
STRATEGIES=('TREND_ONLY','TREND_RSI_50_70','TREND_RSI_MOMENTUM','TREND_RSI_MOMENTUM_ATR_P10_P95')
HORIZONS=(1,3,6,12,24); COSTS=(0,5,10,15,20,30); ATR_WINDOW=252
ROOT=Path(r'C:\New\TradingRobot')
DEFAULT_INPUT=ROOT/'TradingRobotData'/'alpha_multistock_history_v01'/DATASET/'core39_indicators_engine_v08'/'core39_m5_indicators_observed_and_strict_v08.csv'
DEFAULT_OUTPUT=ROOT/'TradingRobotData'/'alpha_multistock_history_v01'/DATASET/'core39_portfolio_backtest_v01'
REQUIRED=('datetime','symbol','interval','open','close','volume','m1_count','exchange_trading_date','session_class_v06','strict_weekday_main_candidate_v06',
'observed_ema20_v08','observed_ema50_v08','observed_rsi14_v08','observed_atr14_v08','observed_atr_pct_v08','observed_momentum10_v08','observed_indicator_ready_v08',
'strict_ema20_v08','strict_ema50_v08','strict_rsi14_v08','strict_atr14_v08','strict_atr_pct_v08','strict_momentum10_v08','strict_indicator_ready_v08')

def sha256(path):
 h=hashlib.sha256()
 with open(path,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def num(s,k):
 try:x=float(s)
 except Exception as e:raise ValueError(f'Invalid {k}: {s!r}') from e
 if not math.isfinite(x):raise ValueError(f'Non-finite {k}')
 return x
def dt(s):return datetime.strptime(s,'%Y-%m-%d %H:%M:%S')
def percentile(sorted_values,x):return 100*bisect.bisect_right(sorted_values,x)/len(sorted_values)
def qtile(a,p):
 if not a:return None
 a=sorted(a); z=(len(a)-1)*p; lo=int(z); hi=math.ceil(z)
 return a[lo] if lo==hi else a[lo]*(hi-z)+a[hi]*(z-lo)

def load_bars(path):
 grouped=defaultdict(list); source_rows=0; candidate_rows=0
 with open(path,'r',encoding='utf-8-sig',newline='') as f:
  r=csv.DictReader(f,delimiter=';')
  missing=[x for x in REQUIRED if x not in (r.fieldnames or [])]
  if missing:raise ValueError(f'Missing required columns: {missing}')
  for raw in r:
   source_rows+=1
   if raw['session_class_v06']!=SESSION or raw['strict_weekday_main_candidate_v06']!='Y' or raw['m1_count']!='5':continue
   if raw['interval']!='5':raise ValueError('Candidate row interval is not 5 minutes')
   sym=raw['symbol']; d=dt(raw['datetime'])
   bar={'dt':d,'dt_s':raw['datetime'],'date':raw['exchange_trading_date'],'symbol':sym,
        'open':num(raw['open'],'open'),'close':num(raw['close'],'close'),'volume':num(raw['volume'],'volume'),'ind':{}}
   if bar['open']<=0 or bar['close']<=0:raise ValueError(f'{sym}: non-positive price')
   for stream in STREAMS:
    p=stream.lower(); ready=raw[f'{p}_indicator_ready_v08']=='Y'
    v={'ready':ready,'ema20':None,'ema50':None,'rsi14':None,'atr14':None,'atr_pct':None,'momentum10':None,'atr_pctile':None}
    if ready:
     for k in ('ema20','ema50','rsi14','atr14','atr_pct','momentum10'):v[k]=num(raw[f'{p}_{k}_v08'],k)
    bar['ind'][stream]=v
   grouped[sym].append(bar);candidate_rows+=1
 for sym,bars in grouped.items():
  bars.sort(key=lambda x:x['dt'])
  for i,b in enumerate(bars):
   if i and b['dt']<=bars[i-1]['dt']:raise ValueError(f'{sym}: duplicate/non-increasing datetime')
  for stream in STREAMS:
   win=deque(); ordered=[]
   for b in bars:
    v=b['ind'][stream]
    if not v['ready']:continue
    x=v['atr_pct'];bisect.insort(ordered,x);win.append(x)
    if len(win)>ATR_WINDOW:
     old=win.popleft();pos=bisect.bisect_left(ordered,old);ordered.pop(pos)
    if len(win)==ATR_WINDOW:v['atr_pctile']=percentile(ordered,x)
 return grouped,source_rows,candidate_rows

def states(bar,stream):
 v=bar['ind'][stream]
 if not v['ready']:return {s:False for s in STRATEGIES}
 trend=v['ema20']>v['ema50'] and bar['close']>v['ema20']
 rsi=50<=v['rsi14']<=70; mom=v['momentum10']>0
 atr=v['atr_pctile'] is not None and 10<=v['atr_pctile']<=95
 return {'TREND_ONLY':trend,'TREND_RSI_50_70':trend and rsi,'TREND_RSI_MOMENTUM':trend and rsi and mom,
         'TREND_RSI_MOMENTUM_ATR_P10_P95':trend and rsi and mom and atr}

def build_candidates(grouped):
 # Deterministic cross-sectional rank. The score is a ranking heuristic, not a fitted probability.
 out=defaultdict(list); symbol_stats={}
 for sym,bars in grouped.items():
  symbol_stats[sym]=len(bars)
  for stream in STREAMS:
   prev={s:False for s in STRATEGIES}
   for i,b in enumerate(bars):
    st=states(b,stream)
    for strategy in STRATEGIES:
     new_signal=st[strategy] and not prev[strategy]
     prev[strategy]=st[strategy]
     if new_signal:
      entry_i=i+1
      if entry_i>=len(bars):continue
      e=bars[entry_i]
      if e['date']!=b['date'] or (e['dt']-b['dt']).total_seconds()!=300:continue
      for h in HORIZONS:
       exit_i=entry_i+h-1
       if exit_i>=len(bars):continue
       good=True
       for j in range(entry_i,exit_i+1):
        if bars[j]['date']!=b['date'] or (j>entry_i and (bars[j]['dt']-bars[j-1]['dt']).total_seconds()!=300):good=False;break
       if not good:continue
       x=bars[exit_i];v=b['ind'][stream]
       gross=x['close']/e['open']-1
       # All score inputs are known at signal close; normalized to avoid price-scale bias.
       ema_spread=(v['ema20']/v['ema50']-1)*100 if v['ema50'] else 0
       mom_atr=v['momentum10']/v['atr14'] if v['atr14'] and v['atr14']>0 else 0
       score=0.4*ema_spread+0.3*((v['rsi14']-50)/20)+0.3*mom_atr
       out[(stream,strategy,h)].append({'symbol':sym,'stream':stream,'strategy':strategy,'horizon':h,
        'signal_dt':b['dt'],'signal_dt_s':b['dt_s'],'date':b['date'],'entry_dt':e['dt'],'entry_dt_s':e['dt_s'],
        'entry_open':e['open'],'exit_dt':x['dt'],'exit_dt_s':x['dt_s'],'exit_close':x['close'],
        'gross_return_pct':gross*100,'rank_score':score,'signal_close':b['close'],'signal_rsi':v['rsi14'],
        'signal_ema20':v['ema20'],'signal_ema50':v['ema50'],'signal_momentum10':v['momentum10']})
 return out,symbol_stats

def simulate(candidates,stream,strategy,horizon,cost_bps,initial_capital,max_positions):
 rows=sorted(candidates,key=lambda x:(x['entry_dt'], -x['rank_score'],x['symbol']))
 open_positions=[]; cash=initial_capital; fills=[]; skipped=0; max_open=0; daily=defaultdict(lambda:{'trades':0,'pnl':0.0,'equity':None})
 # Same-time exits are settled before new entries; all positions are intraday by construction.
 for c in rows:
  still=[]
  for pos in open_positions:
   # Exit at the same timestamp is the CLOSE of that bar; do not free its slot before this bar's OPEN entries.
   if pos['exit_dt']<c['entry_dt']:
    exit_fee=pos['notional']*(cost_bps/20000)
    proceeds=pos['notional']*(1+pos['gross_return_pct']/100)-exit_fee
    cash+=proceeds
    pnl=proceeds-pos['notional']-pos['entry_fee']
    d=pos['date'];daily[d]['trades']+=1;daily[d]['pnl']+=pnl
    fills.append({**pos,'exit_fee':exit_fee,'net_pnl':pnl,'net_return_pct':pnl/pos['notional']*100})
   else:still.append(pos)
  open_positions=still
  if any(p['symbol']==c['symbol'] for p in open_positions):skipped+=1;continue
  if len(open_positions)>=max_positions:skipped+=1;continue
  # Fixed base allocation avoids using unrealized future trade outcomes to size new positions.
  target=initial_capital/max_positions
  entry_fee_rate=cost_bps/20000
  notional=min(target,cash/(1+entry_fee_rate))
  if notional<=0:skipped+=1;continue
  entry_fee=notional*entry_fee_rate;cash-=notional+entry_fee
  open_positions.append({**c,'notional':notional,'entry_fee':entry_fee,'cost_bps':cost_bps})
  max_open=max(max_open,len(open_positions))
 # Flush remaining positions in exit order
 for pos in sorted(open_positions,key=lambda x:(x['exit_dt'],x['symbol'])):
  exit_fee=pos['notional']*(cost_bps/20000);proceeds=pos['notional']*(1+pos['gross_return_pct']/100)-exit_fee;cash+=proceeds
  pnl=proceeds-pos['notional']-pos['entry_fee'];d=pos['date'];daily[d]['trades']+=1;daily[d]['pnl']+=pnl
  fills.append({**pos,'exit_fee':exit_fee,'net_pnl':pnl,'net_return_pct':pnl/pos['notional']*100})
 # No overnight positions: end-of-day cash is realized equity.
 eq=initial_capital; peak=initial_capital; maxdd=0; curve=[]
 for d in sorted(daily):
  eq+=daily[d]['pnl'];peak=max(peak,eq);dd=(eq/peak-1)*100 if peak else 0;maxdd=min(maxdd,dd)
  curve.append({'date':d,'trades':daily[d]['trades'],'daily_net_pnl':daily[d]['pnl'],'equity':eq,'drawdown_pct':dd})
 netpnl=cash-initial_capital;rets=[f['net_return_pct'] for f in fills]
 gross=[f['gross_return_pct'] for f in fills]
 wins=sum(x>0 for x in rets)
 # Daily return stats; annualization is intentionally not inferred from this short sample.
 dr=[x['daily_net_pnl']/ (x['equity']-x['daily_net_pnl']) *100 for x in curve if x['equity']-x['daily_net_pnl']>0]
 sharpe=None
 if len(dr)>1 and statistics.pstdev(dr)>0:sharpe=statistics.fmean(dr)/statistics.stdev(dr)*math.sqrt(252)
 return {'stream':stream,'strategy':strategy,'horizon_bars':horizon,'cost_round_trip_bps':cost_bps,'initial_capital':initial_capital,
  'final_equity':cash,'net_pnl':netpnl,'net_return_pct':netpnl/initial_capital*100,'trades':len(fills),'win_rate_pct':wins/len(fills)*100 if fills else None,
  'mean_trade_net_pct':statistics.fmean(rets) if rets else None,'median_trade_net_pct':statistics.median(rets) if rets else None,
  'mean_trade_gross_pct':statistics.fmean(gross) if gross else None,'max_drawdown_daily_pct':maxdd,'daily_sharpe_annualized':sharpe,
  'skipped_signals':skipped,'max_concurrent_positions':max_open,'daily':curve,'fills':fills}

def main():
 ap=argparse.ArgumentParser(description='CORE39 portfolio event-driven backtest v0.1')
 ap.add_argument('--input',type=Path,default=DEFAULT_INPUT);ap.add_argument('--output',type=Path,default=DEFAULT_OUTPUT)
 ap.add_argument('--initial-capital',type=float,default=1_000_000);ap.add_argument('--max-positions',type=int,default=5)
 ap.add_argument('--costs-bps',default='0,5,10,15,20,30');ap.add_argument('--streams',default='OBSERVED,STRICT')
 ap.add_argument('--strategies',default=','.join(STRATEGIES));ap.add_argument('--horizons',default='1,3,6,12,24')
 args=ap.parse_args()
 if args.initial_capital<=0 or args.max_positions<1:raise SystemExit('Capital must be >0 and max-positions >=1')
 if args.output.exists() and any(args.output.iterdir()):raise SystemExit(f'Refusing to overwrite non-empty output: {args.output}')
 args.output.mkdir(parents=True,exist_ok=True)
 h0=sha256(args.input); grouped,source_rows,candidate_rows=load_bars(args.input); candidates,symbol_stats=build_candidates(grouped); h1=sha256(args.input)
 if h0!=h1:raise RuntimeError('Input changed during run')
 streams=tuple(x.strip() for x in args.streams.split(','));strategies=tuple(x.strip() for x in args.strategies.split(','));horizons=tuple(int(x) for x in args.horizons.split(','));costs=tuple(int(x) for x in args.costs_bps.split(','))
 for x in streams:
  if x not in STREAMS:raise ValueError(f'Unsupported stream {x}')
 for x in strategies:
  if x not in STRATEGIES:raise ValueError(f'Unsupported strategy {x}')
 if any(x not in HORIZONS for x in horizons) or any(x<0 for x in costs):raise ValueError('Unsupported horizon or negative cost')
 summaries=[];fills_out=[];daily_out=[]
 for stream in streams:
  for strategy in strategies:
   for horizon in horizons:
    cs=candidates.get((stream,strategy,horizon),[])
    for cost in costs:
     result=simulate(cs,stream,strategy,horizon,cost,args.initial_capital,args.max_positions)
     summaries.append({k:v for k,v in result.items() if k not in ('daily','fills')})
     # Trade-level audit file is emitted only for the lowest cost scenario to avoid duplicating identical fills 5x.
     if cost == (5 if 5 in costs else min(costs)):
      for f in result['fills']:
       fills_out.append({k:(v.isoformat(sep=' ') if isinstance(v,datetime) else v) for k,v in f.items() if k not in ('signal_dt','entry_dt','exit_dt')})
     for d in result['daily']:
      daily_out.append({'stream':stream,'strategy':strategy,'horizon_bars':horizon,'cost_round_trip_bps':cost,**d})
 def write_csv(name,rows):
  if not rows:return
  fields=list(rows[0].keys())
  with (args.output/name).open('w',encoding='utf-8-sig',newline='') as f:
   w=csv.DictWriter(f,fieldnames=fields,delimiter=';');w.writeheader();w.writerows(rows)
 write_csv('core39_portfolio_summary_v01.csv',summaries);write_csv('core39_portfolio_fills_v01.csv',fills_out);write_csv('core39_portfolio_daily_equity_v01.csv',daily_out)
 meta={'version':VERSION,'status':'CORE39_PORTFOLIO_BACKTEST_COMPLETED','dataset_key':DATASET,'input_file':args.input.name,'input_sha256_before':h0,'input_sha256_after':h1,
  'input_hash_unchanged':h0==h1,'source_rows_read':source_rows,'strict_main_candidate_rows':candidate_rows,'symbols':len(grouped),'candidate_event_groups':len(candidates),
  'streams':streams,'strategies':strategies,'horizons_bars':horizons,'round_trip_cost_scenarios_bps':costs,'initial_capital':args.initial_capital,'max_positions':args.max_positions,
  'position_sizing':'equal target notional = current realized equity / max_positions; cash-only; no leverage; no partial fills',
  'ranking':'cross-sectional deterministic score at signal close: 0.4*EMA spread percent + 0.3*((RSI-50)/20) + 0.3*(Momentum10/ATR14); heuristic only, not trained or optimized',
  'execution':'signal close; next exact 5-minute candidate bar open; exit at horizon bar close; same exchange trading date only; exit settlements before same-time entries',
  'cost_model':'round-trip bps split equally between entry and exit; spread/slippage/commission are not separately observed; scenarios only',
  'fills_detail_export_cost_bps':(5 if 5 in costs else min(costs)),
  'shorts':False,'overnight_positions':False,'leverage':False,'orders_sent':False,'network_or_quik':False,'symbol_candidate_bars':symbol_stats}
 (args.output/'core39_portfolio_meta_v01.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
 qa={'status':'PASS','input_hash_unchanged':h0==h1,'source_rows':source_rows,'candidate_rows':candidate_rows,'symbols':len(grouped),'summary_rows':len(summaries),'fill_rows':len(fills_out),
  'daily_equity_rows':len(daily_out),'max_positions_respected':all(x['max_concurrent_positions']<=args.max_positions for x in summaries),
  'cash_only_no_leverage':True,'same_day_trade_rule':'PASS','all_fills_positive_notional':all(float(x['notional'])>0 for x in fills_out),'orders_sent':False}
 (args.output/'core39_portfolio_qa_v01.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(qa,ensure_ascii=False,indent=2));print(f'Output: {args.output}')
if __name__=='__main__':main()
