"""Synthetic parser/QA tests. These do not replace live MOEX endpoint checks."""
import pandas as pd
from datetime import date
from unittest.mock import patch
import alpha_eod_corporate_actions_calendar_v0125 as ca
from alpha_eod_corporate_actions_calendar_v0125 import (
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
assert audit["status"] == "ROWS_RETURNED_SINGLE_RESPONSE"
assert len(bounded) == 2
assert audit["raw_rows_downloaded"] == 2
assert audit["rows_in_requested_date_range"] == 2

# 19. Official stock calendar is hosted on APIM, not the public ISS host.
assert ca.CALENDAR_BASE == "https://apim.moex.com/iss"

# 20. Legacy generic stock_* schema remains normalizable for separately supplied data.
public_cal = pd.DataFrame([{
    "tradedate": "2025-03-01", "stock_workday": 1,
    "stock_trade_session_date": "2025-03-03", "stock_reason": "W"
}])
public_norm = normalize_calendar(public_cal)
assert public_norm.iloc[0]["is_traded"] == 1
assert public_norm.iloc[0]["reason"] == "W"
assert public_norm.iloc[0]["trade_session_date"] == "2025-03-03"

# 21. Finam dividend provider does not attempt network auth without a local token.
import os
old_token = os.environ.pop("FINAM_TRADE_API_TOKEN", None)
try:
    fdf, faudit, fdiag = ca.fetch_finam_past_dividends(object(), ["SBER"], date(2007,1,1), date(2026,12,5), 0, 1)
    assert fdf.empty and faudit[0]["status"] == "AUTH_REQUIRED_TOKEN_NOT_SET"
finally:
    if old_token is not None:
        os.environ["FINAM_TRADE_API_TOKEN"] = old_token

# 22. Finam's date remains a provider date, not silently assigned to ex-date.
assert ca._finam_date({"year": 2025, "month": 4, "day": 10}) == "2025-04-10"
assert ca._finam_date({"year": 0, "month": 4, "day": 10}) is None

# 23. A changeover global response is consumed once, even if larger than requested page_size.
assert audit["status"] == "ROWS_RETURNED_SINGLE_RESPONSE"
assert audit["pages"] == 1


# 24. Calendar fetch sends no request without token; with token it uses APIM Bearer.
public_payload_frame = pd.DataFrame([{
    "tradedate": "2025-03-01", "is_traded": 1,
    "trade_session_date": "2025-03-03", "reason": "W",
    "updatetime": "2025-03-01 10:25:04",
}])
import os
old_moex_token = os.environ.pop("MOEX_APIM_TOKEN", None)
try:
    calls_without_token = []
    with patch.object(ca, "request_json", side_effect=lambda *a, **k: calls_without_token.append((a,k))):
        fetched_empty, auth_audit = ca.fetch_calendar(object(), date(2025,3,1), date(2025,3,3), 0, 1, 100)
    assert fetched_empty.empty and not calls_without_token
    assert auth_audit[0]["status"] == "AUTH_REQUIRED_TOKEN_NOT_SET"
finally:
    if old_moex_token is not None:
        os.environ["MOEX_APIM_TOKEN"] = old_moex_token

old_moex_token = os.environ.get("MOEX_APIM_TOKEN")
os.environ["MOEX_APIM_TOKEN"] = "TEST_TOKEN_NOT_REAL"
calendar_calls = []
def fake_calendar_request(session, base, path, params, timeout, headers=None):
    calendar_calls.append((base, path, params, headers))
    return {
        "ok": True, "http_status": 200, "passport_marker": "granted",
        "content_type": "application/json", "root_type": "dict",
        "blocks": {"off_days": public_payload_frame}, "error": None,
        "response_preview": "", "url": base + path,
    }
try:
    with patch.object(ca, "request_json", side_effect=fake_calendar_request):
        fetched_cal, fetched_audit = ca.fetch_calendar(object(), date(2025,3,1), date(2025,3,3), 0, 1, 100)
finally:
    if old_moex_token is None:
        os.environ.pop("MOEX_APIM_TOKEN", None)
    else:
        os.environ["MOEX_APIM_TOKEN"] = old_moex_token
assert len(fetched_cal) == 1 and fetched_cal.iloc[0]["reason"] == "W"
assert calendar_calls[0][0] == "https://apim.moex.com/iss"
assert calendar_calls[0][1] == "/calendars/stock.json"
assert calendar_calls[0][3] == {"Authorization": "Bearer TEST_TOKEN_NOT_REAL"}
assert fetched_audit[0]["status"] == "ROWS_RETURNED_APIM"

# 25. The known changeover response is consumed with exactly one HTTP request.
call_counter = {"n": 0}
def single_page_request(*args, **kwargs):
    call_counter["n"] += 1
    return fake_response
with patch.object(ca, "request_json", side_effect=single_page_request):
    _, one_page_audit = ca.fetch_changeover(object(), date(2024,11,27), date(2024,11,27),
                                             timeout=1, page_size=100, max_pages=10)
assert call_counter["n"] == 1
assert one_page_audit["status"] == "ROWS_RETURNED_SINGLE_RESPONSE"


# 26. Integrated probe skips calendar network without token and still validates 2 other examples.
old_moex_token = os.environ.pop("MOEX_APIM_TOKEN", None)
split_frame = pd.DataFrame([{"tradedate":"2024-04-08","secid":"GMKN","before":1,"after":100}])
split_response = dict(fake_response)
split_response["blocks"] = {"splits": split_frame}
change_frame = pd.DataFrame([{"action_date":"2024-11-27","old_secid":"TCSG","new_secid":"T"}])
change_response = dict(fake_response)
change_response["blocks"] = {"changeover": change_frame}
try:
    with patch.object(ca, "request_json", side_effect=[split_response, change_response]) as req_mock, \
         patch.object(ca, "fetch_dividend_symbol", return_value=(None, {"status":"NO_ROWS_FOR_DISCOVERED_SECIDS"}, [])), \
         patch.object(ca, "fetch_finam_past_dividends", return_value=(pd.DataFrame(), [{"status":"AUTH_REQUIRED_TOKEN_NOT_SET"}], {"status":"AUTH_REQUIRED_TOKEN_NOT_SET"})): \
        integrated = ca.run_probe(object(), date(2007,1,1), date(2026,12,5), 1)
    assert req_mock.call_count == 2  # split + changeover only; calendar never queried without token
finally:
    if old_moex_token is not None:
        os.environ["MOEX_APIM_TOKEN"] = old_moex_token
assert integrated["probe_checks_passed"] == 2
assert integrated["results"][0]["status"] == "AUTH_REQUIRED_TOKEN_NOT_SET"
assert integrated["results"][0]["detail"]["http_request_sent"] is False
assert integrated["results"][1]["status"] == "PASS"
assert integrated["results"][2]["status"] == "MOEX_ISS_NO_ROWS_FINAM_TOKEN_REQUIRED"
assert integrated["results"][3]["status"] == "PASS"

# 27. HTTP 200 with HTML is not accepted as an ISS JSON endpoint success.
class HtmlResponse:
    status_code = 200
    headers = {"Content-Type": "text/html; charset=utf-8"}
    text = "<html><body>web page, not ISS JSON</body></html>"
    url = "https://apim.moex.com/iss/calendars/stock.json"
    def json(self):
        raise ValueError("not JSON")
class HtmlSession:
    def get(self, *args, **kwargs):
        return HtmlResponse()
html_result = ca.request_json(HtmlSession(), "https://apim.moex.com/iss",
                              "/calendars/stock.json", {"iss.only": "off_days"}, timeout=1)
assert html_result["ok"] is False
assert html_result["root_type"] == "NON_JSON_CONTENT"
assert html_result["http_status"] == 200

# 28. Live calendar probe with a token makes the actual APIM request with Bearer auth.
old_moex_token = os.environ.get("MOEX_APIM_TOKEN")
os.environ["MOEX_APIM_TOKEN"] = "TEST_TOKEN_NOT_REAL"
probe_calendar_calls = []
def probe_calendar_request(session, base, path, params, timeout, headers=None):
    probe_calendar_calls.append((base, path, headers))
    return {"ok": True, "http_status": 200, "passport_marker": "granted",
            "content_type": "application/json", "root_type": "dict",
            "blocks": {"off_days": public_payload_frame}, "error": None,
            "response_preview": "", "url": base + path}
try:
    def dispatcher(session, base, path, params, timeout, headers=None):
        probe_calendar_calls.append((base, path, headers))
        if path == "/calendars/stock.json":
            return {"ok": True, "http_status": 200, "passport_marker": "granted",
                    "content_type": "application/json", "root_type": "dict",
                    "blocks": {"off_days": public_payload_frame}, "error": None,
                    "response_preview": "", "url": base + path}
        if "splits" in path:
            return split_response
        return change_response
    with patch.object(ca, "request_json", side_effect=dispatcher), \
         patch.object(ca, "fetch_dividend_symbol", return_value=(None, {"status":"NO_ROWS_FOR_DISCOVERED_SECIDS"}, [])), \
         patch.object(ca, "fetch_finam_past_dividends", return_value=(pd.DataFrame(), [{"status":"AUTH_REQUIRED_TOKEN_NOT_SET"}], {"status":"AUTH_REQUIRED_TOKEN_NOT_SET"})): \
        probe_with_token = ca.run_probe(object(), date(2007,1,1), date(2026,12,5), 1)
finally:
    if old_moex_token is None:
        os.environ.pop("MOEX_APIM_TOKEN", None)
    else:
        os.environ["MOEX_APIM_TOKEN"] = old_moex_token
assert probe_with_token["results"][0]["status"] == "PASS"
assert probe_calendar_calls[0][0] == "https://apim.moex.com/iss"
assert probe_calendar_calls[0][1] == "/calendars/stock.json"
assert probe_calendar_calls[0][2] == {"Authorization":"Bearer TEST_TOKEN_NOT_REAL"}

# 29. Bearer token is scoped only to the APIM host; no token header on public ISS.
old_moex_token = os.environ.get("MOEX_APIM_TOKEN")
os.environ["MOEX_APIM_TOKEN"] = "TEST_TOKEN_NOT_REAL"
try:
    assert ca.calendar_headers("https://apim.moex.com/iss") == {"Authorization": "Bearer TEST_TOKEN_NOT_REAL"}
    assert ca.calendar_headers("https://iss.moex.com/iss") is None
finally:
    if old_moex_token is None:
        os.environ.pop("MOEX_APIM_TOKEN", None)
    else:
        os.environ["MOEX_APIM_TOKEN"] = old_moex_token

print("SYNTHETIC TESTS: 29/29 PASS")


