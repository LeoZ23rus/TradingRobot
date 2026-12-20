import pandas as pd
from alpha_eod_corporate_actions_calendar_v01 import (
    iss_blocks, build_calendar_join, event_date_candidate, build_action_alignment
)

def test_iss_blocks():
    payload = {"off_days": {"columns": ["tradedate", "is_traded", "trade_session_date", "reason"],
                            "data": [["2025-03-01", 1, "2025-03-03", "W"]]}}
    blocks = iss_blocks(payload)
    assert blocks["off_days"].iloc[0]["reason"] == "W"

def test_weekend_candidate_mapping_preserves_raw_date_and_flags_collision():
    d1 = pd.DataFrame([
        {"symbol": "SBER", "market_date": "2025-03-01", "close": 300.0},
        {"symbol": "SBER", "market_date": "2025-03-03", "close": 301.0},
    ])
    cal = pd.DataFrame([
        {"tradedate": "2025-03-01", "is_traded": 1, "trade_session_date": "2025-03-03", "reason": "W"},
        {"tradedate": "2025-03-03", "is_traded": 1, "trade_session_date": None, "reason": "N"},
    ])
    out, _ = build_calendar_join(d1, cal)
    assert out.loc[0, "market_date"] == "2025-03-01"
    assert out.loc[0, "candidate_session_date"] == "2025-03-03"
    assert out["candidate_session_collision"].tolist() == [1, 1]

def test_calendar_missing_is_unknown_not_holiday():
    d1 = pd.DataFrame([{"symbol": "GAZP", "market_date": "2024-01-02"}])
    out, _ = build_calendar_join(d1, pd.DataFrame())
    assert out.loc[0, "calendar_mapping_status"] == "CALENDAR_NOT_AVAILABLE"
    assert pd.isna(out.loc[0, "calendar_is_traded"])

def test_event_date_is_not_inferred_without_date_field():
    assert event_date_candidate({"SECID": "SBER", "VALUE": 12.0}) is None
    assert event_date_candidate({"registryclosedate": "2024-07-11", "value": 33.3}) == "2024-07-11"

def test_alignment_is_proximity_only():
    anomalies = pd.DataFrame([{"symbol": "SBER", "market_date": "2024-07-10", "flag_large_gap_20pct": 1}])
    dividends = pd.DataFrame([{"symbol": "SBER", "registryclosedate": "2024-07-11"}])
    out = build_action_alignment(anomalies, pd.DataFrame(), dividends, 5)
    assert len(out) == 1
    assert out.iloc[0]["interpretation"] == "DATE_PROXIMITY_ONLY_NOT_CAUSALITY_OR_ADJUSTMENT"

if __name__ == "__main__":
    test_iss_blocks()
    test_weekend_candidate_mapping_preserves_raw_date_and_flags_collision()
    test_calendar_missing_is_unknown_not_holiday()
    test_event_date_is_not_inferred_without_date_field()
    test_alignment_is_proximity_only()
    print("SYNTHETIC TESTS: 5/5 PASS")
