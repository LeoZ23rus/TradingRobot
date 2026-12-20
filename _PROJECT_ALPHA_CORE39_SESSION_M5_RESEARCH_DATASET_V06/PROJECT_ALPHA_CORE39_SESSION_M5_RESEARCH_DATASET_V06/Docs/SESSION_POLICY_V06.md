# CORE39 Session-Aware M5 Policy v0.6

## 1. Source-backed eligibility

The v0.5.2 raw-source audit compares the 632,662 source rows from four official monthly MOEX snapshots against every expected CORE39 calendar-date pair. Its supplied output reports:
- 3,354/3,354 pairs PASS;
- no source pair requiring review;
- one observed ISIN per ticker;
- all three session flags explicitly `Y` in all 3,354 pairs;
- zero raw trading-date mismatches for expected pairs;
- zero raw manifest/hash issues.

The full raw-row partition is mutually exclusive:
- 554,701 rows outside the CORE39 universe;
- 10,100 CORE39 rows outside the 86-date target calendar;
- 67,861 rows in the exact CORE39/date scope;
- total 632,662.

These are instrument-level exchange admission flags. They are not broker permission flags, not proof of an actual trade and not a proxy for liquidity.

## 2. Schedule partition

The 39 symbols are all UDS-admitted in the supplied historical crosswalk. Therefore the weekday schedule for securities admitted to UDS is applied.

| Calendar class | M5 interval-start time | Classification |
|---|---|---|
| WEEKDAY_NORMAL | 06:50–06:59 | UDS opening auction |
| WEEKDAY_NORMAL | 07:00–08:59 | UDS continuous |
| WEEKDAY_NORMAL | 09:00–18:54 | Main continuous |
| WEEKDAY_NORMAL | 18:55–18:59 | Main closing auction |
| WEEKDAY_NORMAL | 19:00–23:49 | VDS continuous |
| WEEKEND_DSVS / HOLIDAY_DSVS | 09:50–09:59 | DSVS opening auction |
| WEEKEND_DSVS / HOLIDAY_DSVS | 10:00–18:59 | DSVS continuous |

The interval boundaries follow the MOEX pages in README. The script labels the M5 bar by its interval-start timestamp. An M5 bar beginning at 18:50 covers 18:50:00–18:54:59 and is within main continuous trading; a bar beginning at 18:55 is the closing-auction bucket and is excluded from the strict continuous baseline.

The 04.11.2026 DSVS uses its **calendar date** for M5 timestamp matching and the pair audit's `exchange_trading_date` (05.11.2026) for trading-date aggregation.

## 3. Research partitions

### Strict primary baseline
`WEEKDAY_MAIN_CONTINUOUS` + complete M5 + pair status PASS.
This is the primary dataset for initial indicator recalculation and primary weekday strategy tests.

### Separate sensitivity datasets
- weekday UDS continuous;
- weekday VDS continuous;
- weekend/holiday DSVS continuous.

They must not be merged into the strict baseline. Their liquidity, spreads, participant mix and volatility may differ.

### Review-only data
- opening/closing auction bars;
- all 84,886 incomplete M5 bars;
- any timestamp outside the known calendar/session windows;
- any row without a matching verified pair.

Review rows are retained; they are not silently deleted or corrected.

## 4. Completeness

Completeness is taken from the v0.4 `partial_m5_policy_v04.csv`. A source M5 row in that policy is marked partial. A row absent from that policy is marked complete by the policy complement, subject to the source count reconciliation (595,852 total = 510,966 complete + 84,886 partial).

A partial M5 bar is not automatically a feed error. It can reflect no M1 observation in a bucket, auction mechanics, a session boundary or an unresolved source issue. This v0.6 step does not decide the economic cause.

## 5. Next stage

After the user runs v0.6 and uploads the results:
1. review the real per-symbol/session row counts;
2. verify no source rows were lost, duplicated or relabeled;
3. independently recompute EMA20/EMA50, RSI14, ATR14 and Momentum on strict weekday main data;
4. keep UDS/VDS/DSVS indicator sets separate for sensitivity analysis;
5. only then return qualified features to the dynamic scanner.
