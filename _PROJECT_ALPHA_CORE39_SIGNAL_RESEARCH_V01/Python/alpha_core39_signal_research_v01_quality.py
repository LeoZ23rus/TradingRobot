from __future__ import annotations
import argparse, csv, hashlib, json, math
from collections import defaultdict
from datetime import datetime
from pathlib import Path

FMT = "%Y-%m-%d %H:%M:%S"
DELIM = ";"
HORIZONS = {1,3,6,12,24}
COSTS = (5,10,15,20,30)

def sha256(path: Path) -> str:
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

def minute(s): return int(datetime.strptime(s,FMT).timestamp()//60)
def num(s):
    x=float(s)
    if not math.isfinite(x): raise AssertionError('non-finite numeric')
    return x

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--input',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True)
    args=ap.parse_args()
    meta=json.loads((args.output/'core39_signal_research_meta_v01.json').read_text(encoding='utf-8'))
    assert meta['input_hash_unchanged'] is True
    assert sha256(args.input)==meta['input_sha256_before']==meta['input_sha256_after']
    source={}; candidate_count=0; source_count=0
    with args.input.open(newline='',encoding='utf-8-sig') as f:
        r=csv.DictReader(f,delimiter=DELIM)
        for row in r:
            source_count+=1
            if row['session_class_v06']=='WEEKDAY_MAIN_CONTINUOUS' and row['strict_weekday_main_candidate_v06']=='Y':
                candidate_count+=1
                assert row['m1_count']=='5'
                source[(row['symbol'],row['datetime'])]={
                    'date':row['exchange_trading_date'],'minute':minute(row['datetime']),
                    'open':num(row['open']),'close':num(row['close']),
                    'observed_ready':row['observed_indicator_ready_v08']=='Y',
                    'strict_ready':row['strict_indicator_ready_v08']=='Y'}
    assert source_count==meta['source_rows_read']
    assert candidate_count==meta['strict_weekday_main_candidate_rows']
    event_count=0; keys=set(); nonoverlap_last={}; by_group=defaultdict(int)
    with (args.output/'core39_signal_events_v01.csv').open(newline='',encoding='utf-8-sig') as f:
        r=csv.DictReader(f,delimiter=DELIM)
        for e in r:
            event_count+=1
            assert e['indicator_stream'] in {'OBSERVED','STRICT'}
            assert e['strategy'] in {'TREND_ONLY','TREND_RSI_50_70','TREND_RSI_MOMENTUM','TREND_RSI_MOMENTUM_ATR_P10_P95'}
            h=int(e['horizon_bars']); assert h in HORIZONS
            k=(e['symbol'],e['indicator_stream'],e['strategy'],h,e['signal_datetime'])
            assert k not in keys, f'duplicate event key {k}'
            keys.add(k)
            s=source[(e['symbol'],e['signal_datetime'])]
            ent=source[(e['symbol'],e['entry_datetime'])]
            ex=source[(e['symbol'],e['exit_datetime'])]
            assert s['date']==e['signal_exchange_trading_date']==ent['date']==ex['date']
            assert ent['minute']-s['minute']==5
            assert ex['minute']-ent['minute']==5*(h-1)
            assert s[e['indicator_stream'].lower()+'_ready']
            gross=(ex['close']/ent['open']-1)*100
            assert abs(gross-num(e['gross_return_pct']))<1e-7
            assert abs(num(e['entry_open'])-ent['open'])<1e-9
            assert abs(num(e['exit_close'])-ex['close'])<1e-9
            for c in COSTS:
                assert abs(num(e[f'cost_{c}bp_net_pct'])-(gross-c/100))<1e-7
            if e['non_overlap_symbol']=='Y':
                group=(e['symbol'],e['indicator_stream'],e['strategy'],h)
                if group in nonoverlap_last:
                    assert ent['minute'] > nonoverlap_last[group]
                nonoverlap_last[group]=ex['minute']
                by_group[group]+=1
    with (args.output/'core39_signal_summary_v01.csv').open(newline='',encoding='utf-8-sig') as f:
        summary_rows=list(csv.DictReader(f,delimiter=DELIM))
    assert len(summary_rows)==2*4*5
    with (args.output/'core39_signal_by_symbol_summary_v01.csv').open(newline='',encoding='utf-8-sig') as f:
        by_symbol_rows=list(csv.DictReader(f,delimiter=DELIM))
    assert sum(int(r['valid_event_count']) for r in by_symbol_rows)==event_count
    for row in summary_rows:
        assert int(row['valid_event_count'])>=0
        assert int(row['symbol_nonoverlap_count'])<=int(row['valid_event_count'])
    report={'status':'PASS','source_rows':source_count,'strict_main_candidate_rows':candidate_count,
      'symbols':meta['symbols_processed'],'event_rows':event_count,'summary_rows':len(summary_rows),
      'by_symbol_summary_rows':len(by_symbol_rows),'unique_event_keys':len(keys),
      'nonoverlap_groups':len(by_group),'source_sha256_unchanged':True,
      'lookahead_checks':'PASS','execution_timing_checks':'PASS','same_exchange_date_checks':'PASS',
      'cost_recalculation_checks':'PASS'}
    (args.output/'core39_signal_research_qa_v01.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))
    return 0
if __name__=='__main__': raise SystemExit(main())
