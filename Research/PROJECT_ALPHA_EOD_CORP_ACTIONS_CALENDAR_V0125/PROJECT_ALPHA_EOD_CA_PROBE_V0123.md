# PROJECT ALPHA — Endpoint Probe v0.1.2.3

- Status: PARTIAL_ENDPOINT_RESULTS_REVIEW_REQUIRED
- Checks passed: 2/4
- This is a read-only endpoint probe; no prices adjusted, no QUIK, no orders.

| Endpoint | Result |
|---|---|
| stock_calendar | PUBLIC_ROUTE_UNAVAILABLE_APIM_AUTH_REQUIRED |
| splits | PASS |
| dividends | MOEX_ISS_NO_ROWS_FINAM_TOKEN_REQUIRED |
| changeover | PASS |

See `probe_endpoint_diagnostics_v0123.json` for HTTP status, content type, block names, response preview and known-record checks.
