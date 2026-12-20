# CORE39 M5 Activity-Aware Findings v0.7

Date: 2026-11-28
Source: uploaded `core39_session_m5_research_v06_results.zip` and its `core39_m5_all_classified_v06.csv`.

## 1. v0.6 partition reconciliation

| Partition | Rows |
|---|---:|
| Weekday main strict 5/5 | 281,658 |
| Weekday UDS sensitivity 5/5 | 51,770 |
| Weekday VDS sensitivity 5/5 | 115,999 |
| DSVS sensitivity 5/5 | 61,539 |
| Auction/partial/unclassified review | 84,886 |
| **Total** | **595,852** |

The five files are an exact partition of the classified source: no duplicate `(symbol, datetime)` keys, no overlap between partitions and no source rows omitted. The 84,886 review rows are the 79,115 continuous-session bars with 1–4 M1 source rows plus 5,771 auction bars.

## 2. Structural checks performed on the uploaded classified file

- 595,852 rows; 39 symbols; 86 calendar dates; 3,354 symbol/date pairs.
- No duplicate `(symbol, datetime)` keys.
- All `interval` values are 5 and all datetimes align to five-minute boundaries.
- `calendar_date` matches the date portion of `datetime`.
- All first/last M1 timestamps lie inside their containing 5-minute interval.
- All 510,966 rows labelled complete by the v0.4 complement have `m1_count=5`, first M1 at offset 0 and last M1 at offset 4.
- All 84,886 rows labelled incomplete by the v0.4 policy have `m1_count` 1–4; this establishes sub-bar count, not cause.
- OHLC inequalities pass for all rows; volume/value are nonnegative; required numeric fields are populated.
- All rows have the expected MOEX pair status and Y flags in the three additional-session admission fields.
- Session class is consistent with calendar type and time window.

## 3. Continuous-session observed M5 coverage

| Session | Nominal slots | Observed M5 rows | Slots without M5 row | 5/5 M1 rows | 1–4 M1 rows | Observed coverage | 1–4 share of observed |
|---|---:|---:|---:|---:|---:|---:|---:|
| Weekday UDS | 58,968 | 58,956 | 12 | 51,770 | 7,186 | 99.9797% | 12.19% |
| Weekday main | 292,383 | 292,376 | 7 | 281,658 | 10,718 | 99.9976% | 3.67% |
| Weekday VDS | 142,506 | 142,425 | 81 | 115,999 | 26,426 | 99.9432% | 18.55% |
| DSVS | 96,876 | 96,324 | 552 | 61,539 | 34,785 | 99.4302% | 36.11% |
| **Total** | **590,733** | **590,081** | **652** | **510,966** | **79,115** | **99.8896%** | **13.41%** |

## 4. Methodology issue: `m1_count < 5` is not proof of a corrupted M5 bar

v0.6 currently calls a bar complete only when all five M1 source rows are present. That is a conservative rule, but it may confuse data quality with transaction activity. A MOEX ISS technical article dated 2026-09-09 reports that ISS does not return an empty zero-volume candle for minutes with no trades; it omits the row. This is a third-party technical observation from direct ISS queries, not a formal statement in the MOEX developer manual. The official manual describes `/candles` as pre-calculated chart candles but does not itself settle the no-trade omission question.

Therefore v0.7 does not decide that every 1–4/5 row is valid, nor that it is corrupted. It records `UNRESOLVED_NO_TRADE_OR_SOURCE_DATA_GAP`. The old 5/5 strict subset is preserved as a high-subbar-presence reference. An all-observed continuous-session dataset is added for sensitivity testing. Missing scheduled buckets are listed, never filled.

## 5. Consequence for research

Using only 5/5 bars retains 96.33% of observed weekday-main bars, but only 63.89% of observed DSVS bars. It would therefore select a materially different sample across sessions and likely across instruments. The strict 5/5 subset must not be the only sample for strategy evaluation. Future indicator work should compare the strict reference against the all-observed set, include elapsed-time / skipped-slot information, and avoid forward filling or treating bar-count EMA/RSI/ATR as uniform clock-time measures when timestamps have gaps.

## 6. v0.7 output contract

- `core39_m5_observed_continuous_all_v07.csv`: all observed bars from the four continuous-session classes; includes M1 sub-bar count/ratio/status, unresolved cause and time elapsed since the previous observed bar within symbol/session/date.
- `core39_m5_missing_scheduled_buckets_v07.csv`: nominal continuous-session buckets with no M5 row; no OHLC is created.
- per-symbol/session and per-session activity profiles;
- M1 sub-bar count distribution;
- metadata and independent QA.

No indicators, strategies, trading permissions, or live/Paper Trading approval are produced by this stage.
