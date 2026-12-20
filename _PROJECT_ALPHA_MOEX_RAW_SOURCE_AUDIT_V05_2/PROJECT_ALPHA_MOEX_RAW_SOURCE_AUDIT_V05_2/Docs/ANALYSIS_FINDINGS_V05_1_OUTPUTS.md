# Review of MOEX Historical Session Eligibility v0.5.1 outputs

Archive reviewed: `moex_historical_session_eligibility_v05_results_20261128.zip`.

## Observed derived-table results
- `eligibility_daily_v05.csv`: 3,354 rows (39 symbols × 86 calendar dates), no duplicate `(calendar_date, symbol)` keys.
- `eligibility_coverage_by_date_v05.csv`: all 86 dates have `FULL_39_SYMBOL_COVERAGE` (39/39, zero unresolved).
- `core39_identity_observed_v05.csv`: all 39 symbols have one observed ISIN in the supplied output.
- `eligibility_by_symbol_v05.csv`: every symbol has 86/86 verified dates and zero unresolved dates.
- All three session flags are Y on all 3,354 output rows: UDS Y=3,354/N=0/blank=0; VDS Y=3,354/N=0/blank=0; DSVS Y=3,354/N=0/blank=0.
- Calendar types: 63 `WEEKDAY_NORMAL` (2,457 pairs), 22 `WEEKEND_DSVS` (858 pairs), 1 `HOLIDAY_DSVS` (39 pairs).
- Sum of `source_record_count` is 67,861, matching metadata `source_rows_in_expected_universe_period`.
- Monthly manifest row counts sum to 632,662, matching metadata `source_rows_parsed` and the user-side console output.

## Interpretation boundary
The three fields are admission flags, not proof of an actual trade, continuous minute activity, liquidity, broker permissions, or trading approval. A Y flag for DSVS on a weekday record means the security's admission flag was Y in that dated source snapshot; it does not mean a weekend session occurred on every weekday.

The uploaded output ZIP did not include the four original monthly CSV snapshots. Therefore this review has not independently re-parsed all 632,662 raw source rows. The observed all-Y distribution must be treated as provisional until v0.5.2 independently confirms every raw source record for every symbol/date pair.

## Source-row metadata accounting to check
Metadata reports `source_rows_parsed=632,662`, `source_rows_in_expected_universe_period=67,861`, and `source_rows_outside_expected_calendar_or_universe=64,019`. The latter two numbers sum to 131,880 rather than 632,662. The fields may describe narrower subsets and not a full partition, but definitions are unclear. v0.5.2 recomputes mutually exclusive raw-row buckets and checks the full row total.

## Official schema
MOEX archive schema defines `tradedate` as calendar day, `trade_session_date` as trading day, and `allow_morning_session`, `allow_evening_session`, `allow_weekend_session` as UDS/VDS/DSVS Y/N admission flags. Source: https://www.moex.com/ru/iratraderesultsarchive.
