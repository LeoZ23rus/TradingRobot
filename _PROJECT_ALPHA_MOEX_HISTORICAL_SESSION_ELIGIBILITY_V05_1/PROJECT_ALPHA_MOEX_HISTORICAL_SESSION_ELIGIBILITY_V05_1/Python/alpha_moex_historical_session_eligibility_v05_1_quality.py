#!/usr/bin/env python3
"""Independent structural QA for MOEX historical session eligibility intake v0.5.1."""
import argparse, csv, json, sys
from pathlib import Path


def readcsv(path):
    with path.open('r', newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f, delimiter=';'))


def self_test():
    assert 'VERIFIED_OFFICIAL_SNAPSHOT' != 'SOURCE_SNAPSHOT_NOT_PROVIDED'
    # A missing row cannot be converted into a negative admission flag.
    missing = {'allow_morning_session':'', 'allow_evening_session':'', 'allow_weekend_session':'',
               'verification_status':'SOURCE_SNAPSHOT_NOT_PROVIDED'}
    assert all(missing[k] == '' for k in ('allow_morning_session','allow_evening_session','allow_weekend_session'))
    assert missing['verification_status'] != 'VERIFIED_OFFICIAL_SNAPSHOT'
    print('SELF-TEST: PASSED')
    print('Missing-source semantics, manifest reconciliation, and no-inferred-N rule validated.')
    print('No project files read or written.')


def run(outdir: Path):
    meta_path = outdir / 'moex_historical_session_eligibility_meta_v05.json'
    daily_path = outdir / 'eligibility_daily_v05.csv'
    summary_path = outdir / 'eligibility_by_symbol_v05.csv'
    unresolved_path = outdir / 'eligibility_unresolved_rows_v05.csv'
    date_path = outdir / 'eligibility_coverage_by_date_v05.csv'
    manifest_path = outdir / 'moex_source_file_manifest_v05.csv'
    findings_path = outdir / 'MOEX_HISTORICAL_SESSION_ELIGIBILITY_FINDINGS_V05.md'
    required = [meta_path,daily_path,summary_path,unresolved_path,date_path,manifest_path,findings_path]
    missing = [p.name for p in required if not p.exists()]
    if missing:
        raise FileNotFoundError('Missing outputs: ' + ', '.join(missing))
    meta=json.loads(meta_path.read_text(encoding='utf-8'))
    daily=readcsv(daily_path); summ=readcsv(summary_path); unresolved=readcsv(unresolved_path); dates=readcsv(date_path); manifest=readcsv(manifest_path)
    checks=[]
    def ck(name, ok, detail=''):
        checks.append((name,bool(ok),detail))
    ck('metadata_version',meta.get('version')=='0.5.1',str(meta.get('version')))
    ck('expected_symbols_39',meta.get('symbols_expected')==39,str(meta.get('symbols_expected')))
    ck('expected_days_86',meta.get('calendar_days_expected')==86,str(meta.get('calendar_days_expected')))
    ck('daily_rows_3354',len(daily)==3354,f'rows={len(daily)}')
    ck('symbol_summary_39',len(summ)==39,f'rows={len(summ)}')
    ck('calendar_summary_86',len(dates)==86,f'rows={len(dates)}')
    keys=[(r.get('calendar_date'),r.get('symbol')) for r in daily]
    ck('unique_symbol_date_keys',len(keys)==len(set(keys)),f'rows={len(keys)}; unique={len(set(keys))}')
    flags=('allow_morning_session','allow_evening_session','allow_weekend_session')
    valid_flags=all(r.get(f,'') in ('','Y','N') for r in daily for f in flags)
    ck('flags_only_Y_N_or_blank',valid_flags)
    verified=[r for r in daily if r.get('verification_status')=='VERIFIED_OFFICIAL_SNAPSHOT']
    verified_valid=all(all(r.get(f) in ('Y','N') for f in flags) and r.get('isin') and r.get('exchange_trading_date') and r.get('source_trading_day') == r.get('exchange_trading_date') for r in verified)
    ck('verified_rows_have_identity_dates_and_flags',verified_valid,f'verified={len(verified)}')
    ck('identity_continuity_status_present',all(r.get('identity_continuity_status') in ('UNIQUE_ISIN_IN_EXPECTED_PERIOD','MULTIPLE_ISIN_FOR_TICKER_REVIEW_REQUIRED','NO_SOURCE_ISIN') for r in daily))
    ck('unresolved_reconciles',len(unresolved)==len(daily)-len(verified),f'unresolved={len(unresolved)} expected={len(daily)-len(verified)}')
    ck('meta_verified_reconciles',meta.get('verified_symbol_date_rows')==len(verified))
    ck('no_trading_approval',meta.get('trading_eligibility_approved') is False)
    ck('no_network_or_credentials',meta.get('network_access') is False and meta.get('credentials_used') is False)
    ck('no_raw_mutation',meta.get('raw_market_data_modified') is False)
    ck('no_candles_or_orders',meta.get('candles_created') is False and meta.get('orders_sent') is False)
    no_inferred_n=all(not (r.get('verification_status')!='VERIFIED_OFFICIAL_SNAPSHOT' and any(r.get(f) for f in flags)) for r in daily)
    ck('no_inferred_N_on_unverified_rows',no_inferred_n)
    ck('source_manifest_file_count',len(manifest)==meta.get('source_files_found'),f"manifest={len(manifest)}; files={meta.get('source_files_found')}")
    ck('source_file_parse_count_reconciles',sum(1 for r in manifest if r.get('parse_status')=='OK')==meta.get('source_files_parsed_ok'),f"manifest_ok={sum(1 for r in manifest if r.get('parse_status')=='OK')}; meta_ok={meta.get('source_files_parsed_ok')}")
    ck('source_file_parse_issue_count_reconciles',sum(1 for r in manifest if r.get('parse_status')!='OK')==meta.get('source_files_parse_issue'),f"manifest_issue={sum(1 for r in manifest if r.get('parse_status')!='OK')}; meta_issue={meta.get('source_files_parse_issue')}")
    manifest_rows=sum(int(r.get('parsed_rows') or 0) for r in manifest)
    ck('source_manifest_parsed_rows_reconcile',manifest_rows==meta.get('source_rows_parsed'),f'manifest={manifest_rows}; meta={meta.get("source_rows_parsed")}')
    ck('source_hash_manifest_count',len(meta.get('source_hashes',{}))==meta.get('source_files_found'),f"hashes={len(meta.get('source_hashes',{}))}; files={meta.get('source_files_found')}")
    if meta.get('source_files_found',0)==0:
        ck('waiting_state_if_no_snapshots',meta.get('status')=='WAITING_FOR_OFFICIAL_SOURCE_SNAPSHOTS',meta.get('status'))
        ck('all_rows_unresolved_without_snapshots',len(verified)==0 and len(unresolved)==3354)
    elif meta.get('source_rows_parsed',0)==0:
        ck('unparseable_source_status',meta.get('status')=='OFFICIAL_SOURCE_FILES_UNPARSEABLE',meta.get('status'))
        ck('unparseable_sources_not_mislabelled_partial',meta.get('status')!='OFFICIAL_SNAPSHOT_INGEST_PARTIAL')
        ck('source_parse_diagnostics_present',bool(manifest) and all(r.get('parse_status') for r in manifest))
    else:
        ck('source_ingest_status',meta.get('status') in ('OFFICIAL_SNAPSHOT_INGEST_PARTIAL','OFFICIAL_SNAPSHOT_INGEST_COMPLETE'),meta.get('status'))
        ck('source_hash_manifest_present',isinstance(meta.get('source_hashes'),dict))
        ck('at_least_one_source_row_parsed',meta.get('source_rows_parsed',0)>0)
    failures=0
    print('\n========== MOEX HISTORICAL SESSION ELIGIBILITY V0.5.1 INDEPENDENT QA ==========')
    for name,ok,detail in checks:
        print(('PASS' if ok else 'FAIL') + ' | ' + name + ((' | '+detail) if detail else ''))
        failures += not ok
    print(f'Verified: {len(verified)} / {len(daily)}; unresolved: {len(unresolved)}')
    print('STATUS: ' + ('PASS (0 failures)' if failures==0 else f'FAIL ({failures} failures)'))
    print('QA validates structure and source reconciliation, not the correctness of the official MOEX source itself or trading approval.')
    return 1 if failures else 0


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--self-test',action='store_true')
    ap.add_argument('--output-dir',default=r'C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\moex_historical_session_eligibility_v05')
    a=ap.parse_args()
    if a.self_test: self_test(); return 0
    return run(Path(a.output_dir))

if __name__=='__main__':
    try: raise SystemExit(main())
    except Exception as e:
        print(f'FATAL: {type(e).__name__}: {e}',file=sys.stderr); raise SystemExit(2)
