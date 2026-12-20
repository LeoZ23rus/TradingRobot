#!/usr/bin/env python3
"""Independent output checks for PROJECT ALPHA EOD Research Engine v0.1."""
import argparse, hashlib, json, sys
from pathlib import Path
import numpy as np
import pandas as pd


def sha256_file(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--input',required=True)
    ap.add_argument('--output',required=True)
    a=ap.parse_args()
    inp=Path(a.input); out=Path(a.output)
    raw=pd.read_csv(inp)
    ind=pd.read_csv(out/'moex_d1_indicators_v01.csv')
    qa=json.loads((out/'eod_engine_qa_v01.json').read_text(encoding='utf-8'))
    checks=[]
    def check(name, ok, detail=''):
        checks.append({'check':name,'status':'PASS' if bool(ok) else 'FAIL','detail':str(detail)})
    check('input_sha256_matches_engine', sha256_file(inp)==qa['input_sha256'], qa['input_sha256'])
    check('rows_preserved', len(raw)==len(ind), f"input={len(raw)}, output={len(ind)}")
    check('symbols_preserved', raw.symbol.nunique()==ind.symbol.nunique()==39, f"input={raw.symbol.nunique()}, output={ind.symbol.nunique()}")
    check('symbol_market_date_unique', not ind.duplicated(['symbol','market_date']).any(), int(ind.duplicated(['symbol','market_date']).sum()))
    check('source_rows_all_moex', set(ind.source.dropna().astype(str))=={'MOEX_ISS'}, sorted(set(ind.source.dropna().astype(str))))
    check('raw_ohlc_preserved', np.allclose(raw[['open','high','low','close']].to_numpy(float),ind[['open','high','low','close']].to_numpy(float),rtol=0,atol=1e-10))
    check('volume_preserved', np.allclose(raw.volume.to_numpy(float),ind.volume.to_numpy(float),rtol=0,atol=0))
    check('no_bad_ohlc', ((ind.high < ind[['open','close','low']].max(axis=1)) | (ind.low > ind[['open','close','high']].min(axis=1)) | (ind.high<ind.low)).sum()==0)
    check('rsi_bounds', ind.rsi14.dropna().between(0,100).all(), f"min={ind.rsi14.min():.6f}, max={ind.rsi14.max():.6f}")
    check('atr_nonnegative', (ind.atr14.dropna()>=0).all())
    check('no_infinite_indicators', np.isfinite(ind.select_dtypes(include=[np.number]).to_numpy()).all() or not np.isinf(ind.select_dtypes(include=[np.number]).to_numpy()).any())
    check('ema200_warmup_exact', all((g.ema200.first_valid_index()==g.index[0]+199) for _,g in ind.groupby('symbol') if len(g)>=200))
    check('rsi14_warmup_exact', all((g.rsi14.first_valid_index()==g.index[0]+14) for _,g in ind.groupby('symbol') if len(g)>14))
    check('atr14_warmup_exact', all((g.atr14.first_valid_index()==g.index[0]+13) for _,g in ind.groupby('symbol') if len(g)>=14))
    # Recompute prior high from raw H values for every symbol and compare the complete rows.
    expected=[]
    for symbol,g in raw.sort_values(['symbol','market_date']).groupby('symbol',sort=True):
        expected.extend(g.high.rolling(20,min_periods=20).max().shift(1).to_list())
    got=ind.prior_high20.to_numpy(float)
    ex=np.array([np.nan if pd.isna(x) else float(x) for x in expected])
    mask=np.isfinite(ex)
    check('prior_high20_no_lookahead', np.allclose(got[mask],ex[mask],rtol=0,atol=1e-12) and np.isnan(got[~mask]).all(), f"tested_rows={int(mask.sum())}")
    check('zero_volume_positive_value_preserved', int(ind.flag_zero_volume_positive_value.sum())==44, int(ind.flag_zero_volume_positive_value.sum()))
    check('weekend_rows_retained', int(ind.is_weekend_market_date.sum())==5873, int(ind.is_weekend_market_date.sum()))
    check('rank_suppressed_below_15', ind.loc[ind.cross_section_n_mom60<15,'momentum60_rank_pct'].isna().all())
    # Signals are marked on close only and must not exist without required indicators.
    check('trend_signal_has_features', (ind.loc[ind.setup_trend_momentum==1,['ema50','ema200','momentum60_pct','rsi14']].notna().all(axis=1)).all())
    check('donchian_signal_has_prior_level', ind.loc[ind.setup_donchian55_breakout==1,'prior_high55'].notna().all())
    report={'status':'PASS' if all(c['status']=='PASS' for c in checks) else 'FAIL','checks_passed':sum(c['status']=='PASS' for c in checks),'checks_total':len(checks),'input_sha256':sha256_file(inp),'checks':checks}
    p=out/'eod_engine_independent_qa_v01.json'
    p.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['status']=='PASS' else 2

if __name__=='__main__': raise SystemExit(main())
