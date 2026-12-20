# PROJECT ALPHA — Live Output Audit: EOD Calendar & Corporate Actions v0.1.1

**Source:** user-uploaded `PROJECT_ALPHA_EOD_CA_RUN_V011.zip`  
**Run timestamp in output:** 2026-12-05 17:29:02 UTC  
**Input SHA-256:** `8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0`  
**Input:** 149,517 MOEX D1 rows, 39 instruments.

## 1. Observed output

| Component | Rows in v0.1.1 output | Interpretation |
|---|---:|---|
| Stock calendar | 0 | Request/schema failure; not proof of no calendar records |
| Splits | 0 | Parser rejected valid JSON list-root responses |
| Dividends | 0 | Parser rejected JSON list-root responses before it could inspect the named dividends block |
| Changeover | 0 | Parser rejected a valid JSON list-root response |
| Calendar join audit | 149,517 | All rows marked `CALENDAR_NOT_AVAILABLE`; 5,873 weekend dates preserved |
| Calendar join mapped rows | 0 | Expected while calendar unavailable |

## 2. Root causes established from the uploaded diagnostics

### 2.1 JSON root-type mismatch affected splits, dividends and changeover

`corporate_action_provider_audit_v011.csv` records HTTP 200 with `UNEXPECTED_ROOT: list` for all 39 split requests and the global changeover request. `dividend_route_diagnostics_v011.json` records HTTP 200 `application/json` responses whose decoded root is a list for both JSON route variants.

The actual split response preview for GMKN is valid ISS extended JSON:

```json
[
  {"charsetinfo": {"name": "utf-8"}},
  {"splits": {"columns": ["tradedate", "secid", "before", "after"],
               "data": [["2024-04-08", "GMKN", 1, 100]]}}
]
```

The v0.1.1 `get_json()` silently appended `iss.json=extended` to every request. Its `iss_blocks()` then accepted only a dictionary root. Therefore the endpoint responded successfully with data, but the parser discarded it as `UNEXPECTED_ROOT: list`. This explains the zero split and changeover rows and prevented the dividend parser from checking the expected block.

### 2.2 Calendar route returned HTML, not API JSON

For each requested calendar year, the audit records HTTP 200 with `Content-Type: text/html`, `X-MicexPassport-Marker=denied`, and an HTML response preview. HTTP 200 was therefore not API success. The v0.1.1 route was `https://iss.moex.com/iss/calendars/stock` without a `.json` suffix.

Current MOEX machine-readable calendar documentation specifies the `.json` route on `apim.moex.com`:

`https://apim.moex.com/iss/calendars/stock.json?show_all_days=1&iss.only=off_days`

It defines the `off_days` block and fields `tradedate`, `is_traded`, `trade_session_date`, `reason`, `updatetime`. Reason codes: `H` holiday, `W` additional weekend session, `N` normal, `T` transferred trading date. See the official MOEX AlgoPack calendar reference: https://moexalgo.github.io/docs/description/calendar-iss/.

## 3. What is not established

- Zero rows in v0.1.1 do **not** mean no splits, dividends, changeovers or calendar records exist.
- Dividend endpoint contents remain unknown until a named `dividends` block is parsed and date/amount columns are validated.
- Five split records and 639 global changeover records from v0.1 are useful earlier raw evidence, but should be re-fetched and compared rather than blindly merged with the failed v0.1.1 result.
- No adjusted prices or volumes were generated. No change was made to original MOEX D1 or CORE39 M1/M5 inputs.

## 4. Corrective v0.1.2 changes

1. `iss_blocks()` decodes both standard dictionary-root and extended list-root ISS payloads.
2. The request helper no longer injects `iss.json=extended` into every `.json` endpoint call.
3. Calendar probe uses the documented `apim.moex.com/iss/calendars/stock.json` route first and `iss.moex.com` `.json` route as fallback; it rejects HTML even on HTTP 200.
4. Provider audits retain HTTP status, Passport marker, content type, root type, block names, request ID, URL, error and response preview.
5. Probe-only mode checks four known endpoint examples before a 39-symbol full run: calendar W day, known GMKN split, explicit SBER dividends schema, and TCSG→T changeover.
6. Dividend acceptance remains strict: explicit `dividends` block plus event-date and amount columns; description/security metadata is never accepted.

## 5. Verification status

- v0.1.2 Python syntax compilation: PASS.
- v0.1.2 synthetic tests: **11/11 PASS**.
- v0.1.2 live MOEX endpoint probe: NOT YET RUN by the user.
- Price adjustment: NOT APPROVED / NOT PERFORMED.
- QUIK connection: false; orders sent: false.
