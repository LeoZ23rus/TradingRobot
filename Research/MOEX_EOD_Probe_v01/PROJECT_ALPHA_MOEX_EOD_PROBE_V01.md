# PROJECT ALPHA — MOEX EOD History Probe v0.1

- Requested range: 1997-03-01 to 2026-12-05
- Interval code: 24 (daily)
- Symbols requested: 10
- Symbols with rows: 0
- Symbols with HTTP/schema errors: 10
- Candle rows returned: 0
- HTTP requests: 10

| SECID | Rows | First returned | Last returned | Status |
|---|---:|---|---|---|
| SBER | 0 |  |  | ERROR |
| GAZP | 0 |  |  | ERROR |
| LKOH | 0 |  |  | ERROR |
| ROSN | 0 |  |  | ERROR |
| NVTK | 0 |  |  | ERROR |
| VTBR | 0 |  |  | ERROR |
| MOEX | 0 |  |  | ERROR |
| YDEX | 0 |  |  | ERROR |
| OZON | 0 |  |  | ERROR |
| TATN | 0 |  |  | ERROR |

## Interpretation

- This probe tests only what the unauthenticated MOEX ISS candles endpoint returns for the supplied sample.
- A short returned range does not prove older exchange data does not exist; the official historical archive may require a separate subscription.
- It does not guarantee point-in-time universe completeness, delisted-instrument coverage, dividend/split adjustments, or survivorship-bias control.
- It makes read-only requests to MOEX ISS. It does not use QUIK or submit orders.