# PROJECT ALPHA — MOEX EOD History Probe v0.1.1

- Requested range: 1997-03-01 to 2026-12-05
- Interval code: 24 (daily)
- Symbols requested: 1
- Symbols with rows: 1
- Symbols with HTTP/schema errors: 0
- Candle rows returned: 5001
- HTTP requests: 12

| SECID | Rows | First returned | Last returned | HTTP | Passport marker | Status |
|---|---:|---|---|---|---|---|
| SBER | 5001 | 2007-07-20 00:00:00 | 2026-12-05 00:00:00 | 200;200;200;200;200;200;200;200;200;200;200;200 | denied | ROWS_RETURNED |

## Interpretation

- HTTPS certificate verification remains enabled and uses the Windows native trust store via truststore.
- X-MicexPassport-Marker=denied with HTTP 200 can mean that the endpoint returned delayed/free data; it is not by itself an access failure.
- This probe tests only what the MOEX ISS candles endpoint returns for the supplied sample.
- A short returned range does not prove older exchange data does not exist; the official historical archive may require a separate subscription.
- It does not guarantee point-in-time universe completeness, delisted-instrument coverage, dividend/split adjustments, or survivorship-bias control.
- It makes read-only requests to MOEX ISS. It does not use QUIK or submit orders.