import importlib.util
from pathlib import Path
import pandas as pd
import numpy as np

P = Path(__file__).with_name('alpha_daily_strategy_lab_v0131.py')
spec = importlib.util.spec_from_file_location('lab', P)
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)


def synthetic():
    rows=[]
    dates=pd.bdate_range('2020-01-01', periods=310)
    for j,sym in enumerate(['AAA','BBB','CCC','DDD','EEE']):
        for i,dt in enumerate(dates):
            close=100 + j*5 + i*(0.08 + j*0.01) + np.sin(i/7+j)*0.2
            op=close*(1-0.001)
            rows.append({'symbol':sym,'market_date':dt,'open':op,'high':close*1.01,'low':op*0.99,'close':close,'volume':1000+j,'value':close*(1000+j)})
    return pd.DataFrame(rows)


def test_features_have_no_lookahead_on_prior_high():
    d=synthetic()
    p=lab.build_features(d)
    g=p[p.symbol=='AAA'].reset_index(drop=True)
    assert pd.isna(g.loc[54,'donchian_55'])
    assert pd.notna(g.loc[55,'donchian_55'])
    assert g.loc[55,'prior_high_55'] == max(g.loc[0:54,'high'])


def test_forward_return_enters_next_open():
    d=synthetic()
    p=lab.build_features(d)
    g=p[p.symbol=='AAA'].reset_index(drop=True)
    expected=g.loc[5,'close']/g.loc[1,'open']-1
    assert abs(g.loc[0,'fwd_5']-expected)<1e-12


def test_weekend_and_zero_volume_filter():
    d=synthetic()
    d.loc[0,'volume']=0
    weekend=d.iloc[[1]].copy()
    weekend.loc[:,'market_date']=pd.Timestamp('2020-01-04')
    d=pd.concat([d,weekend],ignore_index=True)
    p,diag=lab.load_and_prepare_from_frame(d, weekdays_only=True) if hasattr(lab,'load_and_prepare_from_frame') else (None,None)
    # Directly verify filtering logic through a temporary CSV.
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        f=Path(td)/'x.csv'; d.to_csv(f,index=False)
        out,info=lab.load_and_prepare(f,weekdays_only=True)
        assert len(out) == len(d)-2
        assert info['zero_volume_positive_value_rows']==1


def test_extreme_event_censoring_is_applied_to_lookback_and_forward_windows():
    d=synthetic()
    # Add a severe price discontinuity on one instrument at observation 100.
    mask=(d.symbol=='AAA') & (d.market_date==pd.bdate_range('2020-01-01', periods=310)[100])
    d.loc[mask, ['open','high','low','close']] *= 2.0
    p=lab.build_features(d, extreme_threshold=0.50)
    g=p[p.symbol=='AAA'].reset_index(drop=True)
    assert bool(g.loc[100,'extreme_price_event'])
    assert pd.isna(g.loc[95,'fwd_5_clean'])
    assert pd.isna(g.loc[100,'mom_20_clean'])
    assert pd.notna(g.loc[122,'mom_20_clean'])


def test_positive_ic_percentage_ignores_machine_precision_noise():
    tol = lab.RANK_IC_ZERO_TOLERANCE
    values = [0.25 * tol, -0.25 * tol, tol, -tol, 2 * tol, -2 * tol, 0.01, -0.01]
    # Only 2 of 8 observations are strictly above the neutral band.
    assert abs(lab.positive_percentage(values) - 25.0) < 1e-12


def test_positive_ic_percentage_keeps_nan_in_denominator():
    values = [0.02, float("nan"), -0.02, 0.0]
    assert abs(lab.positive_percentage(values) - 25.0) < 1e-12


def test_bh_monotonicity():
    q=lab.bh_adjust([0.01,0.04,0.03,0.5])
    assert np.all(q <= 1)
    assert q[0] <= q[1]

if __name__=='__main__':
    test_features_have_no_lookahead_on_prior_high()
    test_forward_return_enters_next_open()
    test_weekend_and_zero_volume_filter()
    test_bh_monotonicity()
    test_extreme_event_censoring_is_applied_to_lookback_and_forward_windows()
    test_positive_ic_percentage_ignores_machine_precision_noise()
    test_positive_ic_percentage_keeps_nan_in_denominator()
    print('7/7 PASS')
