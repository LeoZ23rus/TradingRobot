# PROJECT ALPHA — EOD CA v0.1.2.4 status

- Build date: 2026-12-06
- Evidence basis: user's live probe v0.1.2.3 plus current MOEX machine-readable calendar documentation
- Previous live probe: 2/4 checks confirmed (splits, changeover); calendar wrong route returned HTTP 200 HTML; dividends unresolved
- v0.1.2.4 code change: public calendar path corrected to `/iss/calendars/stock.json`; schema expects `is_traded`, `trade_session_date`, `reason`
- QA: Python compile PASS; CLI help PASS; 27/27 synthetic tests PASS
- v0.1.2.4 live MOEX probe: NOT YET RUN BY USER

## Safety/data boundary

No source OHLCV modified; no price adjustment; no QUIK connection; no order submission. The new stock-calendar URL is documented but remains unconfirmed until the next user-run probe validates JSON content, `off_days` block, and the 2025-03-01 sample.

## Package contents

Includes updated PROJECT_ALPHA_MASTER.md v6.1, standalone versioned copy, v0.1.2.3 probe diagnostics/review, v0.1.2.4 module/tests and run instructions.
