from __future__ import annotations
import argparse,csv,hashlib,json,math
from collections import defaultdict
from datetime import datetime,timedelta
from pathlib import Path

def sha256(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def readcsv(p):
 with open(p,'r',encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f,delimiter=';'))
def dt(s):return datetime.strptime(s,'%Y-%m-%d %H:%M:%S')
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--input',type=Path,required=True);ap.add_argument('--output',type=Path,required=True);a=ap.parse_args()
 meta=json.loads((a.output/'core39_cross_sectional_momentum_meta_v01.json').read_text(encoding='utf-8'))
 summary=readcsv(a.output/'core39_cross_sectional_momentum_summary_v01.csv')
 fills=readcsv(a.output/'core39_cross_sectional_momentum_fills_v01.csv')
 daily=readcsv(a.output/'core39_cross_sectional_momentum_daily_equity_v01.csv')
 assert sha256(a.input)==meta['input_sha256_before']==meta['input_sha256_after'],'Input hash mismatch'
 assert len(summary)==len(meta['lookback_bars'])*len(meta['holding_horizons_bars'])*len(meta['max_new_positions_per_timestamp'])*len(meta['cost_scenarios_round_trip_bps'])
 assert all(int(x['max_concurrent_positions'])<=5 for x in summary)
 # Independently validate fill mechanics for the exported 5bp scenario.
 groups=defaultdict(list)
 for x in fills:
  key=(int(x['lookback_bars']),int(x['horizon_bars']),int(x['max_new_positions_per_timestamp']),int(x['cost_bps']))
  groups[key].append(x)
 checks=0; max_concurrent=0; min_cash=float('inf')
 for key,rows in groups.items():
  lb,h,topn,cost=key; rows.sort(key=lambda x:(dt(x['entry_dt_s']),x['symbol']))
  for x in rows:
   s=dt(x['signal_dt_s']);e=dt(x['entry_dt_s']);z=dt(x['exit_dt_s'])
   assert e-s==timedelta(minutes=5),'Entry not next exact M5 bar'
   prev=dt(x['lookback_prev_dt_s'])
   assert s-prev==timedelta(minutes=5*lb),'Lookback bars are not exact contiguous M5 bars'
   assert abs((float(x['signal_close'])/float(x['lookback_prev_close'])-1)*100-float(x['momentum_pct']))<1e-9,'Momentum feature mismatch'
   assert z-e==timedelta(minutes=5*(h-1)),'Exit horizon mismatch'
   assert x['signal_date']==x['entry_date']==x['exit_date'],'Cross-date trade'
   gross=(float(x['exit_close'])/float(x['entry_open'])-1)*100
   assert abs(gross-float(x['gross_return_pct']))<1e-9,'Gross return mismatch'
   fee=float(x['notional'])*cost/20000
   pnl=float(x['notional'])*gross/100-fee-float(x['entry_fee'])
   assert abs(pnl-float(x['net_pnl']))<1e-6,'Net PnL mismatch'
   checks+=1
  # Position intervals are inclusive at the exit timestamp: entry at that bar OPEN
  # cannot use a slot that is only released at that bar CLOSE.
  points=[]
  for x in rows:
   points.append((dt(x['entry_dt_s']),1,'entry',x['symbol']))
   points.append((dt(x['exit_dt_s']),0,'exit',x['symbol']))
  points.sort(key=lambda p:(p[0],p[1])) # entry (1) before exit (0)? corrected below by explicit ordering
  active=0; peak=0
  timeline=defaultdict(lambda:{'entries':0,'exits':0})
  for x in rows:
   timeline[dt(x['entry_dt_s'])]['entries']+=1;timeline[dt(x['exit_dt_s'])]['exits']+=1
  for t in sorted(timeline):
   active+=timeline[t]['entries'];peak=max(peak,active);active-=timeline[t]['exits']
  assert peak<=5,'Position cap exceeded in fill details'
  max_concurrent=max(max_concurrent,peak)
  by_entry_time=defaultdict(int)
  by_symbol=defaultdict(list)
  for x in rows:
   by_entry_time[dt(x['entry_dt_s'])]+=1; by_symbol[x['symbol']].append(x)
  assert all(n<=topn for n in by_entry_time.values()),'Per-timestamp entry cap exceeded'
  for sym,seq in by_symbol.items():
   seq.sort(key=lambda x:dt(x['entry_dt_s']))
   for left,right in zip(seq,seq[1:]):
    assert dt(left['exit_dt_s'])<dt(right['entry_dt_s']),f'Overlapping same-symbol positions: {sym}'
  # Cash ledger: settle only positions whose exit CLOSE precedes the next entry OPEN.
  cash=1_000_000.0;openp=[];target=200_000.0;fee_rate=cost/20000
  bytime=defaultdict(list)
  for x in rows:bytime[dt(x['entry_dt_s'])].append(x)
  for t in sorted(bytime):
   remain=[]
   for p in openp:
    if dt(p['exit_dt_s'])<t:
     proceeds=float(p['notional'])*(1+float(p['gross_return_pct'])/100)-float(p['notional'])*fee_rate
     cash+=proceeds
    else:remain.append(p)
   openp=remain
   for x in bytime[t]:
    n=float(x['notional']);fee=n*fee_rate
    cash-=n+fee;min_cash=min(min_cash,cash)
    assert cash>=-1e-6,'Negative cash ledger'
    openp.append(x)
  for p in sorted(openp,key=lambda x:dt(x['exit_dt_s'])):
   cash+=float(p['notional'])*(1+float(p['gross_return_pct'])/100)-float(p['notional'])*fee_rate
  assert cash>0
 # Summary and daily files must be finite and well-formed.
 for x in summary:
  for k in ('final_equity','net_pnl','net_return_pct','max_concurrent_positions'):
   assert math.isfinite(float(x[k]))
 for x in daily:
  assert math.isfinite(float(x['equity'])) and math.isfinite(float(x['daily_net_pnl']))
 qa={'status':'PASS','input_hash_unchanged':True,'summary_rows':len(summary),'fill_rows':len(fills),'daily_equity_rows':len(daily),
     'fill_timing_feature_and_return_checks':checks,'same_exchange_date':'PASS','max_concurrent_positions_observed_in_fills':max_concurrent,
     'cash_ledger_nonnegative':'PASS','position_cap':5,'orders_sent':False,'quik_used':False}
 (a.output/'core39_cross_sectional_momentum_independent_qa_v01.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(qa,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
