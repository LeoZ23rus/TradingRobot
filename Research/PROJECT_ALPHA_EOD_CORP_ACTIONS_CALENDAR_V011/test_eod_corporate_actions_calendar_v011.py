import pandas as pd
from alpha_eod_corporate_actions_calendar_v011 import (
    iss_blocks, frame_for_block, normalize_calendar, build_calendar_join,
    match_changeover_core39, event_date_candidate, build_action_alignment,
)

# 1) ISS table decoder preserves declared column order.
p = {"off_days": {"columns": ["tradedate", "is_traded", "trade_session_date", "reason", "updatetime"],
                   "data": [["2025-03-01", 1, "2025-03-03", "W", "2025-03-01 10:25:04"]]}}
f, blocks = frame_for_block(p, "off_days")
assert f is not None and list(f.columns)[0] == "tradedate"

# 2) Stock calendar route normalization retains W mapping.
cal = normalize_calendar(f)
assert cal.loc[0, "reason"] == "W" and cal.loc[0, "trade_session_date"] == "2025-03-03"

# 3) Wrong block is rejected; metadata is not a dividend event.
wrong = {"description": {"columns": ["name", "value"], "data": [["SECID", "SBER"]]}}
assert frame_for_block(wrong, "dividends")[0] is None

# 4) A dividend record candidate date is extracted only from event fields.
assert event_date_candidate({"registryclosedate": "2025-04-10", "value": 34.84}) == "2025-04-10"
assert event_date_candidate({"name": "ISSUEDATE", "value": "2007-07-20"}) is None

# 5) Calendar mapping retains original market_date and proposes separate session date.
d1 = pd.DataFrame([{"symbol": "SBER", "market_date": "2025-03-01", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1}])
joined, _ = build_calendar_join(d1, cal)
assert joined.loc[0, "market_date"] == "2025-03-01"
assert joined.loc[0, "candidate_session_date"] == "2025-03-03"
assert joined.loc[0, "calendar_mapping_status"] == "MAPPED"

# 6) Changeover matching maps both old and new CORE39 codes without changing source event.
change = pd.DataFrame([{"action_date": "2024-11-27", "old_secid": "TCSG", "new_secid": "T",
                        "raw_record_json": "{}"}])
matched = match_changeover_core39(change)
assert len(matched) == 1 and matched.iloc[0]["matched_symbol"] == "T"

# 7) Action/anomaly alignment is date proximity only, no causal claim.
anom = pd.DataFrame([{"symbol": "SBER", "market_date": "2025-04-09", "flag_large_gap_20pct": 1}])
splits = pd.DataFrame(columns=["symbol", "tradedate"])
divs = pd.DataFrame([{"symbol": "SBER", "registryclosedate": "2025-04-10", "value": 34.84}])
align = build_action_alignment(anom, splits, divs, window=5)
assert len(align) == 1 and align.iloc[0]["delta_calendar_days"] == 1
assert align.iloc[0]["interpretation"] == "DATE_PROXIMITY_ONLY_NOT_CAUSALITY_OR_ADJUSTMENT"

print("SYNTHETIC TESTS: 7/7 PASS")
