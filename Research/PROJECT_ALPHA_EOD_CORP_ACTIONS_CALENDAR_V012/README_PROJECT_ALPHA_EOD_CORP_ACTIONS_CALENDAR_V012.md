# PROJECT ALPHA — EOD Calendar & Corporate Actions v0.1.2

## Why v0.1.2 exists

The user-provided live output ZIP for v0.1.1 showed:
- calendar endpoint: HTTP 200 but `text/html` and `X-MicexPassport-Marker=denied`;
- split/dividend/changeover requests: ISS JSON responses used the extended list root (`[{charsetinfo...}, {block...}]`), while v0.1.1 only accepted a dictionary root and reported `UNEXPECTED_ROOT: list`;
- the prior v0.1 output had 5 split rows and 639 changeover rows, demonstrating why the v0.1.1 zero rows must not be interpreted as absence of events;
- dividend history must remain strict: only an explicit `dividends` block with event-date and amount fields can be accepted. `description` metadata is never a dividend event.

## Main corrections

1. `iss_blocks()` accepts both ordinary JSON object responses and extended list-root responses, preserving named ISS table blocks.
2. `request_json()` no longer silently adds `iss.json=extended` to every `.json` request.
3. The stock calendar uses the documented `.json` route on `https://apim.moex.com/iss/calendars/stock.json` first, with `https://iss.moex.com/iss/calendars/stock.json` as fallback. It verifies JSON content type, explicit `off_days` block and required columns before accepting data.
4. Each endpoint audit records HTTP status, Passport marker, content type, JSON root type, block names, request ID, final URL, error and response preview.
5. A small `--probe-only` mode checks a known stock-calendar W session (2025-03-01 → 2025-03-03), the previously observed GMKN split record (2024-04-08), an explicit SBER dividends block with date+amount columns, and the known TCSG → T changeover (2024-11-27).
6. The APIM calendar route may require a MOEX AlgoPack Bearer token. The code checks `MOEX_APIM_TOKEN` from the local environment and falls back to the `.json` route on `iss.moex.com`; never send the token in chat.
6. Full CORE39 extraction is separate from probe mode. No prices or volumes are adjusted.

## Requirements

```powershell
python -m pip install requests pandas truststore
```

`truststore` is optional but recommended on the user's Windows environment because the existing connection required Windows native trust. Certificate verification remains ON.

If the user already has a MOEX AlgoPack API token, set it locally before running the probe (do not paste it into chat):

```powershell
$env:MOEX_APIM_TOKEN = "YOUR_TOKEN_HERE"
```

If no token is present, the script still tests the documented APIM route unauthenticated and then attempts the ISS `.json` fallback. A 401/403 is retained in diagnostics; it is not treated as an empty calendar.

## Step 1 — synthetic tests

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V012\test_eod_corporate_actions_calendar_v012.py"
```

Expected local result: `SYNTHETIC TESTS: 11/11 PASS`.

## Step 2 — probe four real endpoints before full collection

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V012\alpha_eod_corporate_actions_calendar_v012.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --from-date 2007-01-01 `
  --till-date 2026-12-05 `
  --probe-only `
  --output "C:\New\TradingRobot\TradingRobotData\eod_ca_probe_v012"
```

This creates `probe_endpoint_diagnostics_v012.json` and `PROJECT_ALPHA_EOD_CA_PROBE_V012.md`. Review the endpoint statuses and response diagnostics before the full 39-symbol run. Probe mode does not download the full history.

## Step 3 — full collection after probe review

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V012\alpha_eod_corporate_actions_calendar_v012.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --anomalies "C:\New\TradingRobot\TradingRobotData\eod_research_v01\moex_d1_anomaly_events_v01.csv" `
  --from-date 2007-01-01 `
  --till-date 2026-12-05 `
  --output "C:\New\TradingRobot\TradingRobotData\eod_corporate_actions_calendar_v012"
```

## Output files

- `moex_stock_calendar_v012.csv`
- `moex_stock_splits_raw_v012.csv`
- `moex_dividends_raw_v012.csv`
- `moex_security_changeover_raw_v012.csv`
- `moex_security_changeover_core39_matches_v012.csv`
- `moex_d1_calendar_join_audit_v012.csv`
- `moex_d1_calendar_join_summary_v012.csv`
- `moex_d1_anomaly_action_alignment_v012.csv`
- `corporate_action_provider_audit_v012.csv`
- `dividend_route_diagnostics_v012.json`
- `corporate_action_calendar_run_summary_v012.json`
- `PROJECT_ALPHA_EOD_CALENDAR_CORPORATE_ACTIONS_V012.md`

## Acceptance rules

- HTTP 200 alone is never enough; require JSON content type and a recognized named table block.
- A valid empty event table is distinct from HTTP, schema or route failure.
- Dividends require a `dividends` block and at least one event date field plus an amount field.
- `description` metadata is rejected.
- Calendar `H`/`W`/`N`/`T` values are retained; `market_date` never overwritten. Weekend session mappings are candidates only.
- Split ratios and date semantics remain raw references until independently verified.
- Changeover is identifier mapping only, not proof of price continuity.
- No adjusted-price stream is created. Original MOEX D1 and CORE39 M1/M5 remain unchanged.
- No QUIK, no broker connection, no orders.

## Official reference

MOEX machine-readable stock calendar documents `https://apim.moex.com/iss/calendars/stock.json` and the `off_days` fields `tradedate`, `is_traded`, `trade_session_date`, `reason`, `updatetime`.

https://moexalgo.github.io/docs/description/calendar-iss/
https://www.moex.com/a8531
