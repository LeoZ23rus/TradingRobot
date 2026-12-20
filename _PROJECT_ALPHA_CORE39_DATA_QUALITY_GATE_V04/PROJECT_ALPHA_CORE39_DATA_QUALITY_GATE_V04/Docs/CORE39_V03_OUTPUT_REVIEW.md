# CORE39 Session-Aware v0.3 — review результатов и подготовка Data Quality Gate v0.4

**Исходный архив:** `coverage_session_aware_v03_results_20261127.zip`  
**Период:** 25.08.2026–22.11.2026  
**Инструменты:** 39 CORE_LIQUIDITY  
**Анализ:** read-only, без изменений первичных свечных CSV.

## 1. Целостность и размер данных

Архив содержит 10 выходных файлов v0.3. Ключевые детализации:
- `m1_gaps_session_aware_v03.csv`: 98 291 строк;
- `partial_m5_session_aware_v03.csv`: 84 886 строк;
- `m1_active_session_gap_review_top500_v03.csv`: 500 строк;
- `symbol_session_aware_quality_v03.csv`: 39 строк;
- календарь: 90 строк.

Метаданные подтверждают одинаковые SHA256 до и после Session-Aware v0.3 для трёх входных файлов v0.2. Все gap/partial causes остаются unresolved. Само наличие M1 gap не доказывает потерю данных.

## 2. Важная коррекция размера очереди M1

В v0.3 сохранена только top-500 очередь, а не все long active-session gaps.

Независимый пересчёт по `m1_gaps_session_aware_v03.csv` показал:

| Критерий | Количество |
|---|---:|
| Все `ACTIVE_SESSION_NO_M1_BAR` | 91 078 |
| Active gaps с 1–4 отсутствующими M1 слотами | 89 658 |
| Active gaps с 5+ отсутствующими M1 слотами | **1 420** |
| Active gaps с 15+ отсутствующими M1 слотами | **11** |
| Очередь v0.3 top-500 | 500 |
| Покрытие top-500 от всех active gaps 5+ | **35,21%** |
| События 5+ слотов, не попавшие в top-500 | **920** |

Это согласуется с более ранним числом 1 436 same-date gaps 5+: в него входили все торговые фазы. Session-aware разложение:
- 1 420 — `ACTIVE_SESSION_NO_M1_BAR`;
- 11 — `CLOSING_AUCTION_WINDOW`;
- 5 — `CROSSES_CLOSING_AUCTION_AND_ACTIVE`.

Таким образом, 16 аукционных/переходных событий не следует смешивать с активными внутрисессионными пропусками. В v0.4 в полную review-очередь включены все 1 420 active-session событий с 5+ слотами; auction/cross-boundary события остаются в своих отдельных классах.

### 2.1 Active gaps 5+ по календарному типу

| Календарный тип | Active gaps 5+ | Active gaps 15+ |
|---|---:|---:|
| `WEEKEND_DSVS` | 1 136 | 9 |
| `WEEKDAY_NORMAL` | 279 | 2 |
| `HOLIDAY_DSVS` | 5 | 0 |
| **Всего** | **1 420** | **11** |

80,35% active gaps 5+ приходятся на выходную/праздничную ДСВД. Это статистическое распределение, а не доказательство того, что в каждую отсутствующую минуту не было сделок.

### 2.2 События 15+ слотов

| Инструмент | Предыдущая M1 | Следующая M1 | Отсутствует слотов | Календарь |
|---|---|---|---:|---|
| NLMK | 19.09.2026 17:37 | 19.09.2026 18:01 | 23 | WEEKEND_DSVS |
| MGNT | 19.09.2026 14:41 | 19.09.2026 15:01 | 19 | WEEKEND_DSVS |
| SNGS | 03.10.2026 13:47 | 03.10.2026 14:07 | 19 | WEEKEND_DSVS |
| FLOT | 24.09.2026 21:19 | 24.09.2026 21:37 | 17 | WEEKDAY_NORMAL |
| FLOT | 04.10.2026 17:06 | 04.10.2026 17:23 | 16 | WEEKEND_DSVS |
| AFKS | 26.09.2026 16:53 | 26.09.2026 17:09 | 15 | WEEKEND_DSVS |
| FLOT | 31.10.2026 17:33 | 31.10.2026 17:49 | 15 | WEEKEND_DSVS |
| PHOR | 03.10.2026 15:31 | 03.10.2026 15:47 | 15 | WEEKEND_DSVS |
| POSI | 30.08.2026 14:17 | 30.08.2026 14:33 | 15 | WEEKEND_DSVS |
| SPBE | 01.10.2026 21:20 | 01.10.2026 21:36 | 15 | WEEKDAY_NORMAL |
| SPBE | 04.10.2026 18:17 | 04.10.2026 18:33 | 15 | WEEKEND_DSVS |

These intervals should be the first manually investigated events. The next evidence source should be transaction/trade history or an independent feed, not only candle rows.

## 3. Partial M5 policy findings

Total partial M5 = 84 886:
- `WEEKDAY_ACTIVE_SESSION_PARTIAL`: 43 893;
- `DSVS_ACTIVE_SESSION_PARTIAL`: 34 485;
- opening/closing auction partials: 5 771;
- session start/end and post-opening boundary classes: 737.

Thus active-session partial M5 = 78 378 (92,33% of partial M5). For a strict continuous-session baseline, v0.4 marks all identified partial M5 rows as provisionally ineligible pending cause review; they are retained for sensitivity analysis, not deleted. This policy does not assert that their OHLC is wrong: a trade-based minute series may omit minutes with no transactions.

## 4. Symbol-level watchlist

| Symbol | Partial M5 | Partial M5 % | Active gaps 5+ |
|---|---:|---:|---:|
| SNGS | 6 652 | 43,91% | 263 |
| FLOT | 5 589 | 36,88% | 261 |
| SPBE | 5 234 | 34,34% | 125 |
| PHOR | 5 161 | 33,90% | 152 |
| POSI | 4 781 | 31,40% | 160 |
| SVCB | 4 576 | 29,99% | 96 |
| MGNT | 4 462 | 29,28% | 111 |
| HEAD | 4 427 | 28,96% | 27 |
| NLMK | 4 001 | 26,20% | 67 |
| AFKS | 3 532 | 23,13% | 74 |
| MTLR | 3 478 | 22,75% | 20 |

These are research-review priorities only. No symbol is automatically excluded or approved from trading based on this table.

## 5. Critical instrument/session eligibility caveat

The calendar overlay is not the same as per-security session admission. MOEX provides per-security admission status for:
- Дополнительная сессия выходного дня (ДСВД);
- утренняя дополнительная сессия (УДС);
- вечерняя дополнительная сессия (ВДС).

MOEX indicates that these statuses are available through the instrument card, the securities listing / trading-regime mapping, and ISS API. The official Additional Trading Conditions table effective from 14.09.2026 includes separate columns for DSVS, UDS and VDS. Therefore:
- a calendar date marked `WEEKEND_DSVS` does not alone prove each symbol was eligible in DSVS on that historical date;
- a weekday time window 06:50–09:49 is not an active morning session for a symbol unless it was admitted to UDS;
- a current or September 2026 instrument list must not be assumed to cover earlier dates in August/early September without historical effective-dated versions.

The v0.4 package therefore contains a 39-symbol eligibility template, left explicitly unverified rather than guessing.

## 6. Recommended policy

1. Keep `WEEKDAY_NORMAL`, `WEEKEND_DSVS`, and `HOLIDAY_DSVS` as distinct research partitions.
2. Use `exchange_trading_date` for daily aggregation and session grouping.
3. Keep opening and closing auctions separate from continuous trading.
4. For the strict baseline, temporarily exclude partial active-session M5 bars pending cause review; keep them in a separate sensitivity dataset with flags.
5. Review every active-session gap with 5+ missing M1 slots; prioritize 15+ first.
6. Do not relabel missing M1 rows as `FEED_ERROR` without independent evidence.
7. Do not forward-fill, interpolate or synthesize candles.
8. Do not reject a symbol solely due to partial M5 percentage.
9. Confirm per-symbol historical DSVS/UDS/VDS admission before constructing the final continuous-session indicator set.
10. Keep DSVS, morning, evening and auction sensitivity tests separate from the first strict weekday-main-session baseline.

## 7. What v0.4 package does

`PROJECT_ALPHA_CORE39_DATA_QUALITY_GATE_V04`:
- expands the v0.3 top-500 review into all 1 420 active-session events with 5+ missing M1 slots;
- gives 15+ events priority 1 and 5–14 events priority 2 (triage only);
- annotates all 84 886 partial M5 rows with provisional strict-baseline/sensitivity policy;
- produces per-symbol summaries and a 39-symbol historical session-eligibility template;
- checks input hashes before/after, source/output row reconciliation, and unresolved cause labels.

It does **not** create a cleaned M5 file, recalculate EMA/RSI/ATR/Momentum, connect to QUIK, call the network, or send orders.

## 8. External official schedule references

- MOEX shares schedule: https://www.moex.com/a1684
- MOEX DSVS overview and per-instrument admission guidance: https://www.moex.com/a8920
- MOEX 2026 weekend calendar: https://www.moex.com/n95564
- MOEX 2026 DSVS calendar update: https://www.moex.com/n103931
- MOEX special 04.11.2026 schedule: https://www.moex.com/n105655
- MOEX securities listing: https://www.moex.com/ru/SecuritiesListing.aspx
- MOEX Additional Trading Conditions (approved 11.09.2026; in force from 14.09.2026): https://www.moex.com/files/4v88fv86z21xk4an3c2c5tfq5n
