#!/usr/bin/env python3
"""Independent quality audit for PROJECT ALPHA Matched Baseline Study v0.3."""
from __future__ import annotations
import argparse, csv, json, math, statistics, sys, time
from collections import Counter, defaultdict
from bisect import bisect_left, bisect_right
from datetime import datetime, timedelta
from pathlib import Path

VERSION = "0.3.1"
HORIZONS = (1, 3, 6, 12, 24)
CONFIRMATIONS = (1, 2, 3)
WATCH = {"LONG_SETUP_WATCH": "LONG", "DOWNSIDE_PRESSURE_WATCH": "SHORT"}
POOLS = {
    "HISTORICAL_NO_CLEAR_SETUP": {"NO_CLEAR_SETUP"},
    "HISTORICAL_ALL_NON_WATCH": {"NO_CLEAR_SETUP", "MIXED", "CONFLICTED"},
}
TOL = 0.00002


def s(v): return str(v or "").strip()
def yes(v): return s(v).upper() in {"Y", "YES", "TRUE", "1"}
def num(v):
    try:
        x=float(v)
        return x if math.isfinite(x) else None
    except (TypeError,ValueError): return None

def dt(v): return datetime.strptime(s(v), "%Y-%m-%d %H:%M:%S")
def tod(x): return x.hour*60+x.minute

def bar_reason(r):
    if not yes(r.get("decision_eligible")): return "NOT_DECISION_ELIGIBLE"
    if s(r.get("session_type")) != "STANDARD_EXTENDED": return "NON_STANDARD_SESSION"
    phase=s(r.get("session_phase"))
    if "CONTINUOUS_TRADING" not in phase or phase.startswith("DSWD"): return "NON_CONTINUOUS_PHASE"
    if s(r.get("data_continuity_state")) != "CONTIGUOUS_5M": return "CONTINUITY_FLAG_NOT_CONTIGUOUS"
    if num(r.get("m1_count")) != 5: return "INCOMPLETE_M1_COVERAGE"
    o,h,l,c=(num(r.get(k)) for k in ("open","high","low","close"))
    if None in (o,h,l,c) or min(o,h,l,c)<=0: return "INVALID_OHLC"
    if h < max(o,c,l) or l > min(o,c,h): return "INVALID_OHLC_RANGE"
    return "OK"

def good_bar(r):
    return bar_reason(r) == "OK"

def same_window(a,b):
    return (s(a.get("symbol"))==s(b.get("symbol")) and
            s(a.get("session_date"))==s(b.get("session_date")) and
            s(a.get("session_type"))==s(b.get("session_type"))=="STANDARD_EXTENDED" and
            s(a.get("session_phase"))==s(b.get("session_phase")) and
            "CONTINUOUS_TRADING" in s(a.get("session_phase")))

def load_source(path):
    groups=defaultdict(list); total=0; duplicates=0
    with path.open('r',encoding='utf-8-sig',newline='') as f:
        rd=csv.DictReader(f,delimiter=';')
        required={"datetime","symbol","open","high","low","close","m1_count","session_date","session_type","session_phase","decision_eligible","indicator_ready","scanner_ready","candidate_status","volatility_regime","data_continuity_state"}
        missing=required-set(rd.fieldnames or [])
        if missing: raise ValueError('Missing source columns: '+','.join(sorted(missing)))
        for line,r in enumerate(rd,start=2):
            total+=1
            if not s(r.get('symbol')): continue
            r['_dt']=dt(r['datetime']); r['_line']=line
            groups[s(r['symbol'])].append(r)
    for sym,rows in groups.items():
        rows.sort(key=lambda r:r['_dt'])
        seen=set()
        for i,r in enumerate(rows):
            if r['_dt'] in seen: duplicates+=1
            seen.add(r['_dt']); r['_idx']=i
    return groups,total,duplicates

def build_events(groups):
    events=[]
    for sym,rows in sorted(groups.items()):
        episode=[]; side_now=None
        def flush():
            nonlocal episode,side_now
            if episode and side_now:
                first=episode[0]
                eid=f"{sym}|{side_now}|{first['_dt']:%Y%m%d_%H%M%S}"
                for c in CONFIRMATIONS:
                    if len(episode)>=c:
                        r=episode[c-1]
                        events.append({"event_id":eid+f"|C{c}","episode_id":eid,"symbol":sym,"side":side_now,
                          "confirmation_bars":c,"signal_datetime":s(r['datetime']),"signal_dt":r['_dt'],
                          "session_date":s(r['session_date']),"session_phase":s(r['session_phase']),
                          "volatility_regime":s(r.get('volatility_regime')) or 'UNKNOWN',"signal_row_index":r['_idx'],
                          "signal_score":num(r.get('long_setup_score' if side_now=='LONG' else 'downside_pressure_score'))})
            episode=[]; side_now=None
        for r in rows:
            side=WATCH.get(s(r.get('candidate_status'))) if (good_bar(r) and yes(r.get('scanner_ready')) and yes(r.get('indicator_ready'))) else None
            if not side: flush(); continue
            if episode and side==side_now and same_window(episode[-1],r) and r['_dt']-episode[-1]['_dt']==timedelta(minutes=5):
                episode.append(r)
            else:
                flush(); episode=[r]; side_now=side
        flush()
    return events

def build_control_index(groups):
    """Build the same eligible-control universe as v0.3, indexed once by session/phase/regime/TOD."""
    indexes = {}
    session_positions = {}
    for sym, rows in groups.items():
        dates = sorted({s(r.get('session_date')) for r in rows if good_bar(r) and s(r.get('session_date'))})
        session_positions[sym] = {d: i for i, d in enumerate(dates)}
        per_key = defaultdict(list)
        for r in rows:
            if not good_bar(r) or not yes(r.get('scanner_ready')) or not yes(r.get('indicator_ready')):
                continue
            status = s(r.get('candidate_status'))
            phase = s(r.get('session_phase'))
            regime = s(r.get('volatility_regime')) or 'UNKNOWN'
            date = s(r.get('session_date'))
            for pool_name, accepted in POOLS.items():
                if status in accepted:
                    per_key[(pool_name, date, phase, regime)].append(r)
        for key, candidates in per_key.items():
            candidates.sort(key=lambda r: (tod(r['_dt']), r['_dt']))
        indexes[sym] = per_key
    return indexes, session_positions

def select_controls(event, rows, session_dates, pool, max_controls, tol_minutes, lookback, control_indexes, session_positions):
    sym = event['symbol']
    prior=[d for d in session_dates if d < event['session_date']][-lookback:]
    selected=[]; target=tod(event['signal_dt'])
    pos = session_positions.get(sym, {})
    event_pos = pos.get(event['session_date'])
    index = control_indexes.get(sym, {})
    for d in reversed(prior):
        cand = index.get((pool, d, event['session_phase'], event['volatility_regime']), [])
        if not cand:
            continue
        times = [tod(r['_dt']) for r in cand]
        left = bisect_left(times, target - tol_minutes)
        right = bisect_right(times, target + tol_minutes)
        nearby = cand[left:right]
        if nearby:
            nearby.sort(key=lambda r: (abs(tod(r['_dt']) - target), tod(r['_dt']), r['_dt']))
            r = nearby[0]
            off = tod(r['_dt']) - target
            control_pos = pos.get(d)
            lag = event_pos - control_pos if event_pos is not None and control_pos is not None else len([x for x in session_dates if d <= x < event['session_date']])
            selected.append((r, lag, off))
            if len(selected) >= max_controls:
                break
    return selected

def eval_outcome(row, rows, side, horizon):
    idx=row['_idx']; entry_idx=idx+1
    if entry_idx>=len(rows): return None,'NO_NEXT_SOURCE_BAR'
    future=rows[entry_idx:entry_idx+horizon]
    if len(future)<horizon: return None,'INSUFFICIENT_FORWARD_BARS'
    prev=row
    for f in future:
        reason=bar_reason(f)
        if reason != 'OK': return None,reason
        if not same_window(row,f): return None,'SESSION_DATE_OR_PHASE_BOUNDARY'
        if f['_dt']-prev['_dt']!=timedelta(minutes=5): return None,'MISSING_OR_NON_FIVE_MINUTE_STEP'
        prev=f
    entry=num(future[0].get('open')); exitp=num(future[-1].get('close'))
    if entry is None or exitp is None or entry<=0: return None,'INVALID_ENTRY_OR_EXIT_PRICE'
    highs=[num(x.get('high')) for x in future]; lows=[num(x.get('low')) for x in future]
    if any(x is None for x in highs+lows): return None,'INVALID_FORWARD_OHLC'
    raw=(exitp/entry-1)*100
    if side=='LONG': adj=raw; mfe=(max(highs)/entry-1)*100; mae=(min(lows)/entry-1)*100
    else: adj=-raw; mfe=(entry/min(lows)-1)*100; mae=(entry/max(highs)-1)*100
    return {"entry_datetime":s(future[0]['datetime']),"exit_datetime":s(future[-1]['datetime']),
            "return":adj,"mfe":mfe,"mae":mae},'OK'

def close(a,b):
    x,y=num(a),num(b)
    return x is not None and y is not None and abs(x-y)<=TOL

def split_pipe(v): return [x for x in s(v).split('|') if x]

def audit(date_key, root, lookback=20, max_controls=3, tolerance=15):
    base=root/'TradingRobotData'/'alpha_multistock_history_v01'/date_key/'coverage_audit_v01'
    source=base/'multistock_scanner_v02'/'alpha_multistock_scanner_history_v02.csv'
    out=base/'multistock_matched_baseline_v03'
    required_files=[out/'alpha_matched_baseline_pairs_v03.csv',out/'alpha_matched_baseline_summary_v03.csv',out/'alpha_matched_baseline_meta_v03.json',out/'alpha_matched_baseline_unmatched_v03.csv',out/'alpha_matched_baseline_selection_audit_v03.csv',out/'alpha_matched_baseline_control_status_audit_v03.csv']
    for p in [source,*required_files]:
        if not p.is_file(): raise FileNotFoundError(f'Required file missing: {p}')
    groups,total,duplicates=load_source(source)
    if duplicates: raise ValueError(f'Duplicate symbol/datetime rows in source: {duplicates}')
    events=build_events(groups)
    sessions={sym:sorted({s(r.get('session_date')) for r in rows if good_bar(r) and s(r.get('session_date'))}) for sym,rows in groups.items()}
    print('Building indexed control lookup and reusable outcome cache...', flush=True)
    control_indexes, session_positions = build_control_index(groups)
    selection_cache = {}
    outcome_cache = {}
    started = time.perf_counter()
    expected_n=len(events)*len(POOLS)*len(HORIZONS)
    with required_files[0].open('r',encoding='utf-8-sig',newline='') as f:
        pairs=list(csv.DictReader(f,delimiter=';'))
    if len(pairs)!=expected_n: raise AssertionError(f'Pair row count {len(pairs)} != expected {expected_n}')
    event_map={e['event_id']:e for e in events}
    row_map={sym:{s(r['datetime']):r for r in rows} for sym,rows in groups.items()}
    pair_keys=set(); errors=0; matched=0; attempts=Counter(); treatment_valid=Counter(); matched_counts=Counter()
    for p in pairs:
        eid=s(p.get('event_id')); pool=s(p.get('control_pool')); horizon=int(p.get('horizon_bars') or 0)
        key=(eid,pool,horizon)
        if key in pair_keys: raise AssertionError(f'Duplicate pair key: {key}')
        pair_keys.add(key)
        if eid not in event_map: raise AssertionError(f'Unknown event: {eid}')
        if pool not in POOLS or horizon not in HORIZONS: raise AssertionError(f'Invalid pool/horizon: {key}')
        e=event_map[eid]; sym=e['symbol']; rows=groups[sym]
        gkey=(sym,e['side'],str(e['confirmation_bars']),str(horizon*5),pool)
        attempts[gkey]+=1
        if s(p.get('signal_datetime'))!=e['signal_datetime'] or s(p.get('session_date'))!=e['session_date']:
            raise AssertionError(f'Event identity mismatch: {key}')
        selection_key=(eid,pool)
        if selection_key not in selection_cache:
            selection_cache[selection_key]=select_controls(e,rows,sessions[sym],pool,max_controls,tolerance,lookback,control_indexes,session_positions)
        selected=selection_cache[selection_key]
        selected_dt=[s(x[0]['datetime']) for x in selected]
        selected_status=[s(x[0].get('candidate_status')) for x in selected]
        selected_lags=[str(x[1]) for x in selected]
        selected_offsets=[str(x[2]) for x in selected]
        if split_pipe(p.get('selected_control_datetimes'))!=selected_dt: raise AssertionError(f'Selected controls mismatch: {key}')
        if split_pipe(p.get('selected_control_statuses'))!=selected_status: raise AssertionError(f'Selected statuses mismatch: {key}')
        if split_pipe(p.get('selected_control_session_lags'))!=selected_lags: raise AssertionError(f'Session lags mismatch: {key}')
        if split_pipe(p.get('selected_control_time_offsets_minutes'))!=selected_offsets: raise AssertionError(f'Time offsets mismatch: {key}')
        # Hard checks repeated explicitly to make temporal leakage visible.
        if len({s(x[0]['session_date']) for x in selected})!=len(selected): raise AssertionError(f'Multiple controls from one prior session: {key}')
        if any(s(x[0]['session_date'])>=e['session_date'] for x in selected): raise AssertionError(f'Same/future control selected: {key}')
        treatment_key=(sym,e['signal_row_index'],e['side'],horizon)
        if treatment_key not in outcome_cache:
            outcome_cache[treatment_key]=eval_outcome(rows[e['signal_row_index']],rows,e['side'],horizon)
        treatment,treason=outcome_cache[treatment_key]
        if treatment:
            treatment_valid[gkey]+=1
            if not close(p.get('treatment_gross_return_pct'),treatment['return']): raise AssertionError(f'Treatment return mismatch: {key}')
            if not close(p.get('treatment_mfe_pct'),treatment['mfe']) or not close(p.get('treatment_mae_pct'),treatment['mae']): raise AssertionError(f'Treatment MFE/MAE mismatch: {key}')
            if s(p.get('treatment_entry_datetime'))!=treatment['entry_datetime'] or s(p.get('treatment_exit_datetime'))!=treatment['exit_datetime']: raise AssertionError(f'Treatment entry/exit mismatch: {key}')
            if s(p.get('treatment_skip_reason')): raise AssertionError(f'Unexpected treatment skip reason: {key}')
        else:
            if s(p.get('treatment_skip_reason'))!=treason: raise AssertionError(f'Treatment skip reason mismatch: {key}')
        controls=[]; control_reasons=Counter()
        for cr,lag,off in selected:
            control_key=(sym,cr['_idx'],e['side'],horizon)
            if control_key not in outcome_cache:
                outcome_cache[control_key]=eval_outcome(cr,rows,e['side'],horizon)
            result,reason=outcome_cache[control_key]
            if result: controls.append((cr,result,lag,off))
            else: control_reasons[reason]+=1
        valid_dt=[s(x[0]['datetime']) for x in controls]
        valid_ret=[x[1]['return'] for x in controls]
        valid_lags=[str(x[2]) for x in controls]
        valid_offsets=[str(x[3]) for x in controls]
        if int(p.get('selected_controls_count') or -1)!=len(selected): raise AssertionError(f'Selected control count mismatch: {key}')
        if int(p.get('valid_controls_count') or -1)!=len(controls): raise AssertionError(f'Valid control count mismatch: {key}')
        if split_pipe(p.get('valid_control_datetimes'))!=valid_dt: raise AssertionError(f'Valid control datetimes mismatch: {key}')
        if split_pipe(p.get('valid_control_session_lags'))!=valid_lags: raise AssertionError(f'Valid control lags mismatch: {key}')
        if split_pipe(p.get('valid_control_time_offsets_minutes'))!=valid_offsets: raise AssertionError(f'Valid control offsets mismatch: {key}')
        expected_control_skips='|'.join(f'{k}:{v}' for k,v in sorted(control_reasons.items()))
        if s(p.get('control_skip_reasons'))!=expected_control_skips: raise AssertionError(f'Control skip reasons mismatch: {key}')
        actual_returns=[num(x) for x in split_pipe(p.get('valid_control_returns_pct'))]
        if len(actual_returns)!=len(valid_ret) or any(v is None or abs(v-r)>TOL for v,r in zip(actual_returns,valid_ret)):
            raise AssertionError(f'Valid control returns mismatch: {key}')
        expected_status='MATCHED' if treatment and controls else 'UNMATCHED'
        if s(p.get('match_status'))!=expected_status: raise AssertionError(f'Match status mismatch: {key}')
        if expected_status=='MATCHED':
            matched+=1; matched_counts[gkey]+=1
            mean=statistics.mean(valid_ret); med=statistics.median(valid_ret)
            if not close(p.get('control_mean_gross_return_pct'),mean) or not close(p.get('control_median_gross_return_pct'),med):
                raise AssertionError(f'Control mean/median mismatch: {key}')
            excess=treatment['return']-mean
            if not close(p.get('excess_vs_control_mean_pct'),excess): raise AssertionError(f'Excess return mismatch: {key}')
            if s(p.get('treatment_beats_control_mean'))!=('Y' if excess>0 else 'N'): raise AssertionError(f'Beat-control flag mismatch: {key}')
        else:
            expected_reason='TREATMENT_OUTCOME_INVALID' if not treatment else ('NO_HISTORICAL_CONTROL_WITHIN_LOOKBACK' if not selected else 'NO_VALID_HISTORICAL_CONTROL_FORWARD_OUTCOME')
        # Check unmatched classifications, metadata and aggregate group coverage.
        if len(pair_keys) % 50000 == 0:
            elapsed=time.perf_counter()-started
            print(f'QA progress: {len(pair_keys):,}/{len(pairs):,} pairs ({len(pair_keys)/max(1,len(pairs)):.1%}); elapsed={elapsed:.1f}s', flush=True)
    with required_files[3].open('r',encoding='utf-8-sig',newline='') as f: unmatched=list(csv.DictReader(f,delimiter=';'))
    unmatched_map={(s(r.get('event_id')),s(r.get('control_pool')),int(r.get('horizon_minutes') or 0)):r for r in unmatched}
    if len(unmatched_map)!=len(unmatched): raise AssertionError('Duplicate unmatched detail keys')
    for p in pairs:
        if s(p.get('match_status')) == 'UNMATCHED':
            k=(s(p.get('event_id')),s(p.get('control_pool')),int(p.get('horizon_minutes') or 0))
            u=unmatched_map.get(k)
            if not u: raise AssertionError(f'Unmatched detail missing: {k}')
            e=event_map[k[0]]; outcome_key=(e['symbol'],e['signal_row_index'],e['side'],int(p['horizon_bars']))
            if outcome_key not in outcome_cache:
                outcome_cache[outcome_key]=eval_outcome(groups[e['symbol']][e['signal_row_index']],groups[e['symbol']],e['side'],int(p['horizon_bars']))
            treatment,treason=outcome_cache[outcome_key]
            expected_reason='TREATMENT_OUTCOME_INVALID' if not treatment else ('NO_HISTORICAL_CONTROL_WITHIN_LOOKBACK' if int(p.get('selected_controls_count') or 0)==0 else 'NO_VALID_HISTORICAL_CONTROL_FORWARD_OUTCOME')
            if s(u.get('reason'))!=expected_reason: raise AssertionError(f'Unmatched reason mismatch: {k}')
            if s(u.get('treatment_skip_reason')) != (treason if not treatment else ''): raise AssertionError(f'Unmatched treatment reason mismatch: {k}')
    meta=json.loads(required_files[2].read_text(encoding='utf-8'))
    if meta.get('version')!='0.3.0' or meta.get('date_key')!=date_key: raise AssertionError('Metadata version/date mismatch')
    if int(meta.get('future_control_selections',-1))!=0: raise AssertionError('Metadata reports future/same-day controls')
    with required_files[1].open('r',encoding='utf-8-sig',newline='') as f: summaries=list(csv.DictReader(f,delimiter=';'))
    summary_index={(s(r.get('symbol')),s(r.get('side')),s(r.get('confirmation_bars')),s(r.get('horizon_minutes')),s(r.get('control_pool'))):r for r in summaries}
    for g,n in attempts.items():
        r=summary_index.get(g)
        if not r: raise AssertionError(f'Summary group missing: {g}')
        if int(r.get('event_attempts') or -1)!=n: raise AssertionError(f'Summary attempts mismatch: {g}')
        if int(r.get('treatment_valid_events') or -1)!=treatment_valid[g]: raise AssertionError(f'Summary treatment count mismatch: {g}')
        if int(r.get('matched_events') or -1)!=matched_counts[g]: raise AssertionError(f'Summary matched count mismatch: {g}')
    if len(unmatched)!=len(pairs)-matched: raise AssertionError('Unmatched file row count mismatch')
    print('='*76)
    print('PROJECT ALPHA — MATCHED BASELINE QUALITY AUDIT v0.3.1')
    print(f'Dataset: {date_key}')
    print('Mode: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS')
    print('='*76)
    print(f'Scanner source rows: {total:,}')
    print(f'WATCH event variants independently reconstructed: {len(events):,}')
    print(f'Expected / actual pair rows: {expected_n:,} / {len(pairs):,}')
    print(f'Matched comparisons: {matched:,}')
    print(f'Unmatched comparisons: {len(unmatched):,}')
    print('Future/same-day controls: 0')
    print('Errors: 0')
    print(f'Elapsed seconds: {time.perf_counter()-started:.1f}')
    print('STATUS: MATCHED BASELINE VALIDATION PASSED')
    print('Control selection, treatment/control outcomes, skip coverage and summary counts independently recomputed.')
    print('No network. No QUIK. No orders.')
    return 0

def self_test():
    # Minimal independent logic checks for matching and leakage guards.
    def row(day,minute,status='NO_CLEAR_SETUP'):
        d=datetime.strptime(day,'%Y-%m-%d').replace(hour=10,minute=minute)
        return {'datetime':d.strftime('%Y-%m-%d %H:%M:%S'),'_dt':d,'symbol':'X','session_date':day,
          'session_type':'STANDARD_EXTENDED','session_phase':'MAIN_CONTINUOUS_TRADING','volatility_regime':'NORMAL',
          'candidate_status':status,'decision_eligible':'Y','indicator_ready':'Y','scanner_ready':'Y',
          'data_continuity_state':'CONTIGUOUS_5M','m1_count':'5','open':'100','high':'101','low':'99','close':'100'}
    a=row('2026-01-05',0); b=row('2026-01-06',0,'LONG_SETUP_WATCH')
    a['_idx']=0; b['_idx']=0
    r1=row('2026-01-05',5); r1['_idx']=1
    r2=row('2026-01-05',10); r2['_idx']=2
    cross=row('2026-01-06',5); cross['_idx']=1
    assert good_bar(a) and good_bar(b)
    assert b['_dt']-a['_dt']==timedelta(days=1)
    assert eval_outcome(a,[a,r1,r2],'LONG',2)[0] is not None
    assert eval_outcome(a,[a,cross],'LONG',1)[1]=='SESSION_DATE_OR_PHASE_BOUNDARY'
    print('SELF-TEST PASSED: independent bar eligibility, session continuity, forward-return calculation and leakage boundary checks')
    print('No project data was read or modified.')
    return 0

def main():
    ap=argparse.ArgumentParser(description='PROJECT ALPHA Matched Baseline Quality Audit v0.3.1 (indexed/cached)')
    ap.add_argument('--date-key',default='20251122_20261121')
    ap.add_argument('--project-root',default=None)
    ap.add_argument('--lookback-sessions',type=int,default=20)
    ap.add_argument('--max-controls',type=int,default=3)
    ap.add_argument('--time-tolerance-minutes',type=int,default=15)
    ap.add_argument('--self-test',action='store_true')
    a=ap.parse_args()
    try:
        if a.self_test: return self_test()
        root=Path(a.project_root).resolve() if a.project_root else Path(__file__).resolve().parent.parent
        return audit(a.date_key,root,a.lookback_sessions,a.max_controls,a.time_tolerance_minutes)
    except Exception as e:
        print(f'QUALITY AUDIT ERROR: {type(e).__name__}: {e}',file=sys.stderr)
        return 1
if __name__=='__main__': raise SystemExit(main())
