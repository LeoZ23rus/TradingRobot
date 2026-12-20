# Audit of user-provided EOD CA v0.1 output ZIP

Archive: `PROJECT_ALPHA_EOD_CA_RUN_V01.zip`
Input: 149,517 MOEX D1 rows, 39 symbols; SHA-256 `8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0`.

## Findings

| Output | Rows | Independent interpretation |
|---|---:|---|
| Stock calendar | 0 | Request failed to return parseable JSON in all 20 year chunks; calendar unavailable |
| Splits | 5 | Raw event records only; no adjustment accepted |
| Candidate dividends | 1,057 | **Not dividends** — all rows are `description` block metadata for securities |
| Changeover | 639 | Global registry; 40 rows match CORE39 via old/new SECID |
| D1 calendar join | 149,517 | All rows `CALENDAR_NOT_AVAILABLE`; 5,873 weekend dates preserved |
| Anomaly/action alignment | 0 | No validated action alignment produced |

## Dividend root cause

The v0.1 output has one block name: `description`. Its field names include SECID, ISSUENAME, NAME, SHORTNAME, ISIN, REGNUMBER, ISSUEDATE, LISTLEVEL and EMITTER_ID. The number 27/28 rows per security is the count of description fields, not the count of dividend events. The v0.1 parser silently fell back to the first available table when the required `dividends` block was absent.

## Calendar root cause and correction

The audit reports HTTP 200 but JSON parse failures for all calendar year requests using `/iss/calendars/stock.json`. The MOEX machine-readable calendar document specifies `/iss/calendars/stock` and the `off_days` table, with `show_all_days=1&iss.only=off_days`; for a no-suffix path, explicit `iss.json=extended` requests JSON. The v0.1.1 module adopts this route and strictly validates block/columns.

## Changeover

The 639 rows have null `symbol` because this is a global old/new security-code register. Exact matching of `old_secid` and `new_secid` against CORE39 yielded 40 matches. This is an ID/code mapping reference, not proof of price continuity.

## Split records

Five raw events were returned: GMKN 2024-04-08 1→100; PLZL 2025-03-27 1→10; T 2026-04-17 1→10; TRNFP 2024-02-21 1→100; VTBR 2024-07-15 5000→1. Factors and dates require independent validation before any adjustment.

No adjusted price series should be created from v0.1 outputs.
