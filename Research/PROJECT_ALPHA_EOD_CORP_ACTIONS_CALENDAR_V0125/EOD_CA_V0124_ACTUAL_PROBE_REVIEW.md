# EOD Corporate Actions & Calendar — live probe v0.1.2.4 review

**User-run diagnostic time:** 2026-12-06 16:34:23 UTC  
**Overall status:** `PARTIAL_ENDPOINT_RESULTS_REVIEW_REQUIRED`  
**Confirmed examples:** 2/4

| Source | Result | Interpretation |
|---|---|---|
| Stock calendar | `PUBLIC_ROUTE_UNAVAILABLE_APIM_AUTH_REQUIRED`; `token_configured=false`; HTML 200 returned on `iss.moex.com` | The official stock calendar is documented on the APIM host, which requires a Bearer token. No calendar data was fetched. Do not repeat the same probe without a token. |
| Splits | `PASS`; GMKN `2024-04-08`, `1 → 100` | Known control event matched. |
| Dividends | `MOEX_ISS_NO_ROWS_FINAM_TOKEN_REQUIRED` | SBER ISIN `RU0009029540`; candidate SECIDs `SBER`, `RU0009029540`, `SBER-001D`, `SBER-2007`, `SBER03`; none returned an explicit dividends block. Finam token absent. This does not mean no dividends existed. |
| Changeover | `PASS`; 639 rows; sample `TCSG → T`, `2024-11-27` | Sample matched. One response only; total/cursor not independently confirmed, so completeness remains unknown. |

## Calendar source correction

The official MOEX machine-readable calendar reference gives the stock calendar endpoint as `https://apim.moex.com/iss/calendars/stock.json`. The official AlgoPack authentication guide specifies Bearer authentication. Consequently, the public `iss.moex.com` URL used by v0.1.2.4 was not a valid anonymous fallback for this resource. In v0.1.2.5, calendar fetch is APIM-only and token-gated.

Official documentation:
- https://moexalgo.github.io/docs/description/calendar-iss/
- https://moexalgo.github.io/docs/api/algopack-api/

## Next decision

1. If an authorized `MOEX_APIM_TOKEN` exists, configure it in the local PowerShell session and run v0.1.2.5 probe.
2. If no token exists, mark the official calendar `AUTH_REQUIRED/UNKNOWN` and do not spend more time probing it. It is safe to proceed to a read-only full splits/changeover collection with `--skip-dividends`; observed D1 dates remain an inferred set, not an official trading calendar.
3. Do not build adjusted prices until dividends, split ratios, event dates, and identifier continuity have been independently audited.

No OHLCV altered, no adjusted prices created, no QUIK, no orders.
