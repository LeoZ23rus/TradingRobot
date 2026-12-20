"""Synthetic parser/QA tests. These do not replace live MOEX endpoint checks."""
import pandas as pd
from datetime import date
from unittest.mock import patch
import alpha_eod_corporate_actions_calendar_v0122 as ca
from alpha_eod_corporate_actions_calendar_v0122 import (
    iss_blocks, normalize_calendar, validate_dividend_frame, build_calendar_join,
    match_changeover_core39, event_date_candidate, build_action_alignment, make_session,
    changeover_page_fingerprint, build_observed_d1_dates, extract_isin_from_description,
    fetch_changeover,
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



# 14. Stable fingerprint and changes when a changeover page differs.
page_a = pd.DataFrame([{"action_date": "2024-11-27", "old_secid": "TCSG", "new_secid": "T"}])
page_b = pd.DataFrame([{"action_date": "2024-11-28", "old_secid": "MAIL", "new_secid": "VKCO"}])
assert changeover_page_fingerprint(page_a) == changeover_page_fingerprint(page_a.copy())
assert changeover_page_fingerprint(page_a) != changeover_page_fingerprint(page_b)

# 15. Observed D1 dates remain explicitly non-official and do not infer W/T.
observed = build_observed_d1_dates(pd.DataFrame([
    {"symbol": "SBER", "market_date": "2025-03-01"},
    {"symbol": "GAZP", "market_date": "2025-03-01"},
    {"symbol": "LKOH", "market_date": "2025-03-03"},
]))
assert len(observed) == 2
weekend = observed.loc[observed["tradedate"].eq("2025-03-01")].iloc[0]
assert weekend["is_weekend"] == 1
assert weekend["official_calendar_status"] == "NOT_CONFIRMED"
assert pd.isna(weekend["reason"]) and pd.isna(weekend["trade_session_date"])

# 16. ISIN is extracted only from a security description row labelled ISIN.
desc = pd.DataFrame([
    {"name": "SHORTNAME", "title": "Short name", "value": "Сбербанк"},
    {"name": "ISIN", "title": "ISIN", "value": "RU0009029540"},
])
assert extract_isin_from_description(desc) == "RU0009029540"

# 17. A generic description value is not misclassified as ISIN.
desc_wrong = pd.DataFrame([{"name": "ISSUEDATE", "title": "Issue date", "value": "2007-07-20"}])
assert extract_isin_from_description(desc_wrong) is None

# 18. Bounded changeover pagination stops when the same page is returned twice.
fake_frame = pd.DataFrame([
    {"action_date": "2024-11-27", "old_secid": "TCSG", "new_secid": "T"},
    {"action_date": "2024-11-27", "old_secid": "MAIL", "new_secid": "VKCO"},
])
fake_response = {
    "ok": True, "http_status": 200, "passport_marker": None,
    "content_type": "application/json", "root_type": "dict",
    "blocks": {"changeover": fake_frame}, "error": None,
    "response_preview": "", "url": "https://iss.moex.com/fake",
}
with patch.object(ca, "request_json", return_value=fake_response):
    bounded, audit = fetch_changeover(object(), date(2024, 11, 27), date(2024, 11, 27),
                                      timeout=1, page_size=2, max_pages=5)
assert audit["status"] == "REPEATED_PAGE_STOP"
assert len(bounded) == 2
assert audit["raw_rows_downloaded"] == 2
assert audit["rows_in_requested_date_range"] == 2

# 19. Probe calendar route has no silent public-host fallback.
assert ca.CALENDAR_BASES == ["https://apim.moex.com/iss"]

print("SYNTHETIC TESTS: 19/19 PASS")
