import numpy as np
import pandas as pd
from alpha_eod_research_engine_v01 import sma_seeded_ema, wilder_rsi, wilder_atr


def test_ema_sma_seed():
    s = pd.Series([1., 2., 3., 4., 5.])
    e = sma_seeded_ema(s, 3)
    assert np.isnan(e.iloc[0]) and np.isnan(e.iloc[1])
    assert abs(e.iloc[2] - 2.0) < 1e-12
    assert abs(e.iloc[3] - 3.0) < 1e-12


def test_rsi_bounds_and_flat():
    flat = pd.Series([10.] * 30)
    r = wilder_rsi(flat, 14)
    assert r.iloc[14:].notna().all()
    assert (r.iloc[14:] == 50).all()
    rising = wilder_rsi(pd.Series(np.arange(30, dtype=float) + 10), 14)
    assert (rising.iloc[14:] == 100).all()


def test_atr_first_value_and_wilder():
    h = pd.Series([11., 12., 13., 14.])
    l = pd.Series([9., 10., 11., 12.])
    c = pd.Series([10., 11., 12., 13.])
    tr, atr = wilder_atr(h, l, c, 3)
    assert tr.iloc[0] == 2.0
    assert atr.iloc[0:2].isna().all()
    assert abs(atr.iloc[2] - 2.0) < 1e-12
    assert abs(atr.iloc[3] - 2.0) < 1e-12


def test_prior_high_no_lookahead():
    highs = pd.Series([10., 11., 12., 99.])
    prior = highs.rolling(3, min_periods=3).max().shift(1)
    assert np.isnan(prior.iloc[0:3]).all()
    assert prior.iloc[3] == 12.0


if __name__ == "__main__":
    test_ema_sma_seed()
    test_rsi_bounds_and_flat()
    test_atr_first_value_and_wilder()
    test_prior_high_no_lookahead()
    print("SYNTHETIC TESTS: 4/4 PASS")
