"""Synthetic parser/QA tests. These do not replace live MOEX endpoint checks."""
import pandas as pd
from alpha_eod_corporate_actions_calendar_v0121 import (
    iss_blocks, normalize_calendar, validate_dividend_frame, build_calendar_join,
    match_changeover_core39, event_date_candidate, build_action_alignment, make_session,
)

# 1. Standard ISS JSON object.
standard = {"splits": {"columns": ["tradedate", "secid", "before", "after"],
                       "data": [["2024-04-08", "GMKN", 1, 100]]}}
b = iss_blocks(standard)
assert list(b) == ["splits"] and b["splits"].iloc[0]["secid"] == "GMKN"

# 2. Extended ISS list root with charsetinfo wrapper.
extended = [
    {"charsetinfo": {"name": "utf-8"}},
    {"splits": {"columns": ["tradedate", "secid", "before", "after"],
                "data": [["2024-04-08", "GMKN", 1, 100]]}},
]
b = iss_blocks(extended)
assert "splits" in b and len(b["splits"]) == 1

# 3. Extended root merges same named table blocks if split across wrappers.
extended_multi = [
    {"splits": {"columns": ["tradedate", "secid", "before", "after"],
                "data": [["2024-04-08", "GMKN", 1, 100]]}},
    {"splits": {"columns": ["tradedate", "secid", "before", "after"],
                "data": [["2025-01-01", "TEST", 1, 2]]}},
]
b = iss_blocks(extended_multi)
assert len(b["splits"]) == 2

# 4. Calendar schema and W mapping are normalized.
cal_raw = pd.DataFrame([{
    "tradedate": "2025-03-01", "is_traded": 1,
    "trade_session_date": "2025-03-03", "reason": "W", "updatetime": "2025-03-01 10:25:04"
}])
cal = normalize_calendar(cal_raw)
assert cal.loc[0, "reason"] == "W" and cal.loc[0, "trade_session_date"] == "2025-03-03"

# 5. Missing calendar schema is not silently accepted.
try:
    normalize_calendar(pd.DataFrame([{"tradedate": "2025-01-01", "reason": "H"}]))
    raise AssertionError("missing calendar fields were accepted")
except ValueError:
    pass

# 6. A valid dividend schema requires both an event date and an amount.
dividends = pd.DataFrame(columns=["registryclosedate", "value", "currencyid"])
assert validate_dividend_frame(dividends)[0] is True
wrong = pd.DataFrame(columns=["name", "value"])
assert validate_dividend_frame(wrong)[0] is False

# 7. Security-description metadata is never considered dividends.
wrong_blocks = iss_blocks({"description": {"columns": ["name", "value"], "data": [["ISSUEDATE", "2007-07-20"]]}})
assert "dividends" not in wrong_blocks
assert event_date_candidate({"name": "ISSUEDATE", "value": "2007-07-20"}) is None

# 8. Event date extraction retains explicit event semantics.
assert event_date_candidate({"registryclosedate": "2025-04-10", "value": 34.84}) == "2025-04-10"

# 9. Calendar mapping preserves source market_date and proposes a separate candidate date.
d1 = pd.DataFrame([{"symbol": "SBER", "market_date": "2025-03-01",
                     "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1}])
joined, summary = build_calendar_join(d1, cal)
assert joined.loc[0, "market_date"] == "2025-03-01"
assert joined.loc[0, "candidate_session_date"] == "2025-03-03"
assert joined.loc[0, "calendar_mapping_status"] == "MAPPED"

# 10. Changeover correctly matches both sides to CORE39.
change = pd.DataFrame([{"action_date": "2024-11-27", "old_secid": "TCSG", "new_secid": "T",
                        "raw_record_json": "{}"}])
matched = match_changeover_core39(change)
assert len(matched) == 1 and matched.iloc[0]["matched_symbol"] == "T"

# 11. Anomaly/action timing is proximity only, not causality.
anom = pd.DataFrame([{"symbol": "SBER", "market_date": "2025-04-09", "flag_large_gap_20pct": 1}])
splits = pd.DataFrame(columns=["symbol", "tradedate"])
divs = pd.DataFrame([{"symbol": "SBER", "registryclosedate": "2025-04-10", "value": 34.84}])
align = build_action_alignment(anom, splits, divs, window=5)
assert len(align) == 1 and align.iloc[0]["delta_calendar_days"] == 1
assert align.iloc[0]["interpretation"] == "DATE_PROXIMITY_ONLY_NOT_CAUSALITY_OR_ADJUSTMENT"

# 12. Probe HTTP adapter must disable retries to avoid opaque long waits.
probe_session = make_session(retries_enabled=False)
assert probe_session.get_adapter("https://").max_retries.total == 0

# 13. Full collection keeps retry policy enabled.
full_session = make_session(retries_enabled=True)
assert full_session.get_adapter("https://").max_retries.total == 3

print("SYNTHETIC TESTS: 13/13 PASS")
