# MOEX Historical Session Eligibility v0.5.1 — test results

Date: 27 November 2026

## Parser self-test

`SELF-TEST: PASSED`

The test uses the observed MOEX monthly CSV shape:

```text
dra_trade_params

tradedate;trade_session_date;trading_mode_name;currency;issuer;issuer_country_code;secid;isin;registry_number;instrument_type;lot_size;tick_size;price_decimals;calculated_price_rub;calculated_price_date;min_disclose_amount_iceberg;allow_morning_session;allow_evening_session;allow_weekend_session;is_foreign;additional_info;systime
```

It confirms date mappings, ticker/ISIN extraction, the three Y/N flags, and rejection of a schema missing a required flag.

## Full synthetic pipeline

Synthetic fixture only; not official MOEX evidence.

| Test | Result |
|---|---:|
| Expected instruments | 39 |
| Expected active dates | 86 |
| Expected symbol/date pairs | 3,354 |
| Parsed rows | 3,354 |
| Verified synthetic pairs | 3,354 |
| Unresolved | 0 |
| Status | `OFFICIAL_SNAPSHOT_INGEST_COMPLETE` |
| Independent QA | PASS, 0 failures |

## Empty/malformed input cases

- No snapshots: `WAITING_FOR_OFFICIAL_SOURCE_SNAPSHOTS`; QA PASS.
- One malformed file and zero parsed rows: `OFFICIAL_SOURCE_FILES_UNPARSEABLE`; QA PASS; manifest records the parse issue.

## Real user files

Four real monthly MOEX files are present on the user's PC, but have not yet been reprocessed with v0.5.1. The previous v0.5 run yielded 0 parsed rows due to the missing date aliases and header preamble. Real verified counts remain pending.
