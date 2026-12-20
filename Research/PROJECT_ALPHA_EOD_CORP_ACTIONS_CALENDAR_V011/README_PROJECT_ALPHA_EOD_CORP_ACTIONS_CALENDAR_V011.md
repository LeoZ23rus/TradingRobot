# PROJECT ALPHA — EOD Calendar & Corporate Actions v0.1.1

## Purpose

This is a corrective, read-only retry of the user's actual v0.1 run. It does not mutate market data, adjust prices or volumes, connect to QUIK, or submit orders.

## What was wrong in v0.1

1. The stock-calendar URL was requested as `/iss/calendars/stock.json`. The MOEX machine-readable calendar specification documents `/iss/calendars/stock` and the `off_days` table. The correct all-dates request is:
   `https://iss.moex.com/iss/calendars/stock?show_all_days=1&iss.only=off_days`
   For the no-suffix route this version explicitly requests `iss.json=extended`.
2. The dividend parser used a permissive fallback: when the expected `dividends` block was absent, it accepted the first available block. The actual user's file shows that this was the `description` block: rows such as `SECID`, `ISIN`, `ISSUEDATE`, `LISTLEVEL`, `EMITTER_ID`—security metadata, not dividend events. v0.1.1 accepts only an explicit `dividends` block with date and amount fields.
3. The global changeover register had 639 rows, but `symbol` was blank. v0.1.1 explicitly matches `old_secid`/`new_secid` to CORE39, instead of treating the whole register as instrument-specific data.

## Run

Install/confirm dependencies:

```powershell
python -m pip install requests pandas truststore
```

Run the corrected module:

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V011\alpha_eod_corporate_actions_calendar_v011.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --anomalies "C:\New\TradingRobot\TradingRobotData\eod_research_v01\moex_d1_anomaly_events_v01.csv" `
  --from-date 2007-01-01 `
  --till-date 2026-12-05 `
  --output "C:\New\TradingRobot\TradingRobotData\eod_corporate_actions_calendar_v011"
```

Run synthetic tests:

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V011\test_eod_corporate_actions_calendar_v011.py"
```

## Output files

- `moex_stock_calendar_v011.csv`
- `moex_stock_splits_raw_v011.csv`
- `moex_dividends_raw_v011.csv`
- `moex_security_changeover_raw_v011.csv`
- `moex_security_changeover_core39_matches_v011.csv`
- `moex_d1_calendar_join_audit_v011.csv`
- `moex_d1_calendar_join_summary_v011.csv`
- `moex_d1_anomaly_action_alignment_v011.csv`
- `corporate_action_provider_audit_v011.csv`
- `dividend_route_diagnostics_v011.json`
- `corporate_action_calendar_run_summary_v011.json`
- `PROJECT_ALPHA_EOD_CALENDAR_CORPORATE_ACTIONS_V011.md`

## Acceptance gates

- Calendar: explicit `off_days` block, correct columns, nonzero rows, dates covering requested years; missing years remain gaps, never holidays by assumption.
- Dividends: only explicit `dividends` block; required event-date and amount fields; retain raw fields; an empty response is not proof of no distributions.
- Splits: keep raw before/after ratio and event date; independently verify factor direction and effective date before adjustment.
- Changeover: keep global source and provide a separate CORE39 match table.
- Calendar joins: never overwrite `market_date`; `trade_session_date` is a candidate session mapping only. No automatic merging of weekend/weekday rows.
- Price adjustment: always false in this module. Adjusted-price layer is a later separately versioned deliverable.

## Official source references

- MOEX machine-readable calendar specification: https://www.moex.com/files/4qa0v882mt8xp7erfzs3bcjwxn
- MOEX stock calendar route: https://iss.moex.com/iss/calendars/stock?show_all_days=1&iss.only=off_days
- MOEX ISS interface: https://www.moex.com/a8531
- Dividend endpoint candidate requiring strict schema validation: https://iss.moex.com/iss/securities/SBER/dividends.json

## Synthetic QA

`test_eod_corporate_actions_calendar_v011.py` covers 7 deterministic tests for block parsing, stock calendar normalization, metadata-vs-dividend rejection, date extraction, weekend-session candidate mapping, CORE39 changeover matching, and non-causal anomaly alignment.
