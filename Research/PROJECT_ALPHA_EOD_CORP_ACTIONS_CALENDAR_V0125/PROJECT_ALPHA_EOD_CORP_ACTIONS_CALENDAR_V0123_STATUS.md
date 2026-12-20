# PROJECT ALPHA — EOD CA v0.1.2.3 status

- Build date: 2026-12-06
- Live evidence basis: user-run v0.1.2.2 endpoint probe (uploaded JSON)
- v0.1.2.2 probe: 2/4 endpoint examples confirmed
- v0.1.2.3 local QA: 26/26 synthetic tests PASS; syntax compile PASS; CLI help PASS
- v0.1.2.3 live MOEX probe: NOT YET RUN BY USER

## v0.1.2.3 changes
- Public generic MOEX ISS calendar route `/iss/calendars.json` attempted first.
- APIM stock calendar fallback only if a local `MOEX_APIM_TOKEN` is present.
- Optional Finam Trade API historical dividends adapter with `FINAM_TRADE_API_TOKEN`.
- Finam output keeps `finam_date`; does not assume ex-date/record-date semantics.
- Changeover now requests one global response and does not loop repeated offsets.
- Main PROJECT_ALPHA_MASTER.md updated to v6.0 and included in this package.

No source data modified, no price adjustment, no QUIK connection, no order submission.
