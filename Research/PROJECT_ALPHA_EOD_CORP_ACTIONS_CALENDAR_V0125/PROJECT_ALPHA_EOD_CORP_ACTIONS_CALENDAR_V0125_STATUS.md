# PROJECT ALPHA — EOD CA v0.1.2.5 status

- Build date: 2026-12-06
- Evidence: actual user live probe v0.1.2.4; official MOEX AlgoPack calendar and auth docs rechecked
- v0.1.2.4 observed result: 2/4 (splits and changeover PASS; calendar APIM auth required/no token; dividends unresolved/no provider token)
- Correct host: `https://apim.moex.com/iss/calendars/stock.json`
- Authentication: `Authorization: Bearer <MOEX_APIM_TOKEN>`
- No-token behavior: `AUTH_REQUIRED_TOKEN_NOT_SET`, no calendar network call; no public `iss.moex.com` fallback
- Token behavior: APIM request, expected `off_days` block and known 2025-03-01 sample validation
- No-token full mode: still permits independent splits/changeover collection, exports observed D1 dates separately
- Synthetic tests: 29/29 PASS (run in build environment after package assembly)
- Source OHLCV unchanged; no adjustment; no QUIK; no orders
