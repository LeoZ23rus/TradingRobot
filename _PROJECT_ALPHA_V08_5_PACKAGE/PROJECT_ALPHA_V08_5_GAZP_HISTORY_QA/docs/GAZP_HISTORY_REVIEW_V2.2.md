# PROJECT ALPHA — GAZP Full History Pilot Review v2.2

**Дата:** 23 ноября 2026
**Dataset:** `20260825_20261122`
**Instrument:** GAZP / TQBR
**Режим:** read-only, no orders

## Фактическая загрузка

| Метрика | Результат |
|---|---:|
| M1 rows | 75,961 |
| API pages | 152 |
| M5 rows | 15,296 |
| Complete 5-of-5 M5 | 15,114 |
| Incomplete M5 | 182 |
| EMA20 valid | 15,277 |
| EMA50 valid | 15,247 |
| RSI14 valid | 15,282 |
| ATR14 valid | 15,282 |
| Momentum10 valid | 15,286 |

M1 range: `2026-08-25 06:59:00`—`2026-11-22 18:59:00`. M5 range: `2026-08-25 06:55:00`—`2026-11-22 18:55:00`.

## Calendar note: Sunday 22 November 2026

22 November 2026 is marked in the official MOEX November–December 2026 stock-market calendar as an additional weekend trading session (ДСВД/WS). The calendar marks both 21 and 22 November as weekend sessions; 28 and 29 November are closed. Therefore Sunday timestamps are not automatically invalid. Session-Aware must classify the data as `WEEKEND_DSWD`, and per-instrument historical M1 evidence and bar completeness still determine eligibility.

Source: [MOEX official November–December 2026 Securities Market Calendar](https://www.moex.com/media/files/news/nov-dec26-rus-engv2.pdf).

## Gates still pending

1. Independent M1→M5 and indicator recomputation (`alpha_moex_multistock_history_v01_quality.py`).
2. Session-Aware calendar overlay for GAZP.
3. Independent indicators recalculation on decision-eligible continuous-session bars.
4. Only after all PASS, begin full history collection for the remaining 38 CORE instruments.

The 15,114 complete M5 bars do not automatically mean all are eligible: auctions, out-of-session bars, and session permissions must be audited. The 182 incomplete M5 rows remain tagged and must not enter the decision stream.

## Compatibility issue found and isolated

The existing Session-Aware v0.2 can emit permission audit strings of the form `HISTORICAL_M1_ACTIVITY_CONFIRMED;CURRENT_<PHASE>_FLAG_<STATE>` when actual historical M1 activity is present. The v0.2 Session-Aware Indicators engine and its QA expected only shortened values such as `WEEKEND_DSWD_FLAG_YES`. That mismatch can reject valid historical evidence.

A non-destructive v0.2.1 patch is included. It keeps original v0.2 scripts intact, writes to separate directories, explicitly tests 2026-11-22 as `WEEKEND_DSWD`, and accepts only the exact recognized permission forms.
