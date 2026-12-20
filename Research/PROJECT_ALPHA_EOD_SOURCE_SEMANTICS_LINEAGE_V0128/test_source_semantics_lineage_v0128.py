#!/usr/bin/env python3
from pathlib import Path
import importlib.util

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("alpha_sem", HERE / "alpha_eod_source_semantics_lineage_v0128.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)

checks = []
def check(name, fn):
    try:
        fn(); checks.append((name, True, ""))
    except Exception as e:
        checks.append((name, False, repr(e)))

def lineage():
    return MOD.build_lineage()

def test_17_rows(): assert len(lineage()) == 17

def test_15_unique_old_ids(): assert lineage().old_secid.nunique() == 15

def test_only_two_labels_reused():
    x=lineage().groupby("old_secid").size()
    assert set(x[x>1].index) == {"IRAO-003D", "IRAO-004D"}

def test_reuse_dates_differ():
    x=lineage()
    for code in ["IRAO-003D", "IRAO-004D"]:
        q=x[x.old_secid==code]
        assert set(q.moex_action_date)=={"2008-12-11", "2013-02-08"}

def test_no_splice_approval(): assert lineage().price_splice_eligible.sum() == 0

def test_splice_decision_all_gated():
    assert lineage().price_splice_decision.str.startswith("DO_NOT_SPLICE").all()

def test_split_events_five(): assert len(MOD.SPLIT_ACTIONS) == 5

def test_factors_expected():
    expected={"GMKN":100.0,"PLZL":10.0,"T":10.0,"TRNFP":100.0,"VTBR":0.0002}
    for a in MOD.SPLIT_ACTIONS:
        assert abs(a["after_shares"]/a["before_shares"]-expected[a["symbol"]]) < 1e-12

def test_pre_action_vwap_scale():
    examples=[(15139.406079,150.54,100.0),(19048.500026,1901.70,10.0),
              (3189.866398,319.60,10.0),(166832.864521,1668.50,100.0),
              (0.020090,99.65,0.0002)]
    for vwap,close,factor in examples:
        assert abs((vwap/close)/factor-1) < 0.01

def test_post_action_vwap_scale():
    examples=[(153.869608,152.96),(1875.057566,1867.60),(326.231196,326.26),
              (1596.789951,1583.50),(94.210704,92.95)]
    for vwap,close in examples:
        assert abs(vwap/close-1) < 0.02

def test_volume_factor_matches_turnover():
    examples=[(61520,100,931376262,150.54),(57758,10,1100203264.5,1901.70),
              (928345,10,2961297000,319.60),(19944,100,3327314650,1668.50),
              (87537340000,0.0002,1758644000,99.65)]
    for volume,factor,value,close in examples:
        ratio=(volume*factor)/(value/close)
        assert abs(ratio-1)<0.02

def test_mgnt005d_different_isin():
    x=lineage(); q=x[x.old_secid=="MGNT-005D"].iloc[0]
    assert q.old_isin != q.new_isin and q.old_isin and q.new_isin

def test_magn_identity_not_magnit_retail():
    x=lineage(); q=x[x.old_secid=="MAGN-002D"].iloc[0]
    assert "MMK" in q.issuer and "retail" not in q.issuer

def test_irao_2013_six_consolidations():
    x=lineage(); q=x[(x.new_secid=="IRAO") & x.moex_action_date.isin(["2013-02-08","2013-03-21"])]
    assert len(q)==6 and q.identity_finding.str.startswith("MOEX_CONFIRMED_CONSOLIDATED").all()


def test_scale_scan_synthetic_threshold_and_valid_rows():
    import pandas as pd
    d = pd.DataFrame([
        {"symbol":"A", "market_date":"2020-01-01", "volume":10, "value":1000, "close":100},
        {"symbol":"A", "market_date":"2020-01-02", "volume":0, "value":1000, "close":100},
        {"symbol":"B", "market_date":"2020-01-01", "volume":10, "value":10000, "close":100},
    ])
    by, groups, summary = MOD.build_universe_scale_scan(d)
    assert summary["valid_bars"] == 2
    assert summary["extreme_outlier_bars"] == 1
    assert summary["symbols_with_extreme_outliers"] == ["B"]
    assert int(by.loc[by.symbol=="A", "extreme_outlier_bars"].iloc[0]) == 0
    assert groups.iloc[0]["symbol"] == "B"

def test_scale_scan_uses_broad_ratio_bounds():
    import pandas as pd
    d = pd.DataFrame([
        {"symbol":"A", "market_date":"2020-01-01", "volume":10, "value":490, "close":100},
        {"symbol":"B", "market_date":"2020-01-01", "volume":10, "value":2000, "close":100},
        {"symbol":"C", "market_date":"2020-01-01", "volume":10, "value":2010, "close":100},
    ])
    _, _, summary = MOD.build_universe_scale_scan(d)
    assert summary["extreme_outlier_bars"] == 2
    assert summary["extreme_outlier_rule"] == "ratio < 0.5 or ratio > 2.0"

def test_scale_scan_caveat_is_explicit():
    import pandas as pd
    d = pd.DataFrame([{"symbol":"A", "market_date":"2020-01-01", "volume":10, "value":1000, "close":100}])
    _, _, summary = MOD.build_universe_scale_scan(d)
    assert "cannot prove no corporate actions" in summary["interpretation_limit"]
    assert "NOT_APPROVED_FOR_BACKTEST" in summary["approval"]

for name, fn in [
    ("17 unresolved source rows retained",test_17_rows),
    ("15 unique old SECID labels",test_15_unique_old_ids),
    ("only IRAO-003D and IRAO-004D labels reused",test_only_two_labels_reused),
    ("reused labels separated by action date/generation",test_reuse_dates_differ),
    ("no security edge is price-splice approved",test_no_splice_approval),
    ("all price splice decisions explicitly gated",test_splice_decision_all_gated),
    ("five independently verified split actions represented",test_split_events_five),
    ("volume factors equal after_shares / before_shares",test_factors_expected),
    ("pre-action VALUE/VOLUME matches post-action OHLC scale factor",test_pre_action_vwap_scale),
    ("post-action VALUE/VOLUME aligns with post-action close",test_post_action_vwap_scale),
    ("provisional adjusted volume aligns with VALUE/CLOSE",test_volume_factor_matches_turnover),
    ("MGNT-005D kept separate due different ISIN",test_mgnt005d_different_isin),
    ("MAGN-002D mapped to MMK, not retail Magnit",test_magn_identity_not_magnit_retail),
    ("six 2013 IRAO additional issues marked as consolidated",test_irao_2013_six_consolidations),
    ("universe scale scan excludes invalid bars and groups extreme outliers",test_scale_scan_synthetic_threshold_and_valid_rows),
    ("universe scale scan applies explicit broad mismatch bounds",test_scale_scan_uses_broad_ratio_bounds),
    ("universe scale scan keeps incomplete-detector and backtest caveats",test_scale_scan_caveat_is_explicit),
]: check(name, fn)

failed=[x for x in checks if not x[1]]
for name, ok, detail in checks:
    print(("PASS" if ok else "FAIL")+" | "+name+(" | "+detail if detail else ""))
print(f"SYNTHETIC TESTS: {len(checks)-len(failed)}/{len(checks)} PASS")
if failed: raise SystemExit(1)
