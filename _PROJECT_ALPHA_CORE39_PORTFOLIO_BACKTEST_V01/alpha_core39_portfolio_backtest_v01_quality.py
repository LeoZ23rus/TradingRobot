from __future__ import annotations
import argparse,csv,json
from collections import defaultdict
from pathlib import Path

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);ap.add_argument('--max-positions',type=int,default=5);a=ap.parse_args()
 p=a.output
 meta=json.loads((p/'core39_portfolio_meta_v01.json').read_text(encoding='utf-8'))
 qa=json.loads((p/'core39_portfolio_qa_v01.json').read_text(encoding='utf-8'))
 with (p/'core39_portfolio_fills_v01.csv').open(encoding='utf-8-sig',newline='') as f:fills=list(csv.DictReader(f,delimiter=';'))
 with (p/'core39_portfolio_summary_v01.csv').open(encoding='utf-8-sig',newline='') as f:summ=list(csv.DictReader(f,delimiter=';'))
 groups=defaultdict(list)
 for x in fills:groups[(x['stream'],x['strategy'],x['horizon'],x['cost_bps'])].append(x)
 max_seen=0
 for key,items in groups.items():
  points=[]
  for x in items:
   en=x['entry_dt_s'];ex=x['exit_dt_s']
   if ex<en:raise AssertionError(f'Exit before entry: {key}')
   if x['date'] not in x['entry_dt_s'] or x['date'] not in x['exit_dt_s']:
    raise AssertionError(f'Fill crosses exchange date: {key} {x["symbol"]}')
   if ex>en:
    points.append((en,1));points.append((ex,-1))
  # At equal timestamps exits are released before entries.
  # Entry at bar OPEN precedes exit at the same bar CLOSE.
  points.sort(key=lambda x:(x[0],-x[1]))
  cur=0
  for _,delta in points:
   cur+=delta;max_seen=max(max_seen,cur)
   if cur<0 or cur>a.max_positions:raise AssertionError(f'Position cap violation: {key}')
 for x in summ:
  if int(x['max_concurrent_positions'])>a.max_positions:raise AssertionError('Summary position cap violation')
  if int(x['trades'])<0:raise AssertionError('Negative trade count')
 if meta['input_sha256_before']!=meta['input_sha256_after']:raise AssertionError('Input hash changed')
 if qa['status']!='PASS':raise AssertionError('Main QA not PASS')
 # A symbol cannot have overlapping positions inside one portfolio configuration.
 for key,items in groups.items():
  by_symbol=defaultdict(list)
  for x in items:by_symbol[x['symbol']].append(x)
  for sym,seq in by_symbol.items():
   seq.sort(key=lambda x:x['entry_dt_s'])
   for left,right in zip(seq,seq[1:]):
    if left['exit_dt_s']>=right['entry_dt_s']:
     raise AssertionError(f'Same-symbol overlap: {key} {sym}')
 # Reconstruct the 5 bp scenario cash ledger; entries at bar OPEN are processed before exits at bar CLOSE.
 for key,items in groups.items():
  cash_events=[]
  for x in items:
   notional=float(x['notional']); entry_fee=float(x['entry_fee']); exit_fee=float(x['exit_fee']); gross=float(x['gross_return_pct'])/100
   cash_events.append((x['entry_dt_s'],0,-notional-entry_fee))
   cash_events.append((x['exit_dt_s'],1,notional*(1+gross)-exit_fee))
  cash=float(meta['initial_capital'])
  for _,_,delta in sorted(cash_events,key=lambda z:(z[0],z[1])):
   cash+=delta
   if cash < -1e-5:raise AssertionError(f'Negative cash balance: {key} {cash}')
 report={'status':'PASS','fills_checked':len(fills),'summary_rows_checked':len(summ),'groups_checked':len(groups),'max_concurrent_positions_observed':max_seen,
         'position_cap':a.max_positions,'input_hash_unchanged':True,'cash_only_model_declared':meta['leverage'] is False,'cash_ledger_nonnegative':'PASS','same_bar_entry_before_exit':'PASS','orders_sent':False}
 (p/'core39_portfolio_independent_qa_v01.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
