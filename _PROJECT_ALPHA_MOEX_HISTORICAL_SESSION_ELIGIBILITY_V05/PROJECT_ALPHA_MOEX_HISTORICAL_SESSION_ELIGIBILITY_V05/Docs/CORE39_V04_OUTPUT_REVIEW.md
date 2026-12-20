# CORE39 Data Quality Gate v0.4 — review of user-provided output archive

**Reviewed source:** `core39_data_quality_gate_v04_results_20261127.zip`.

## 1. Structural cross-check

The archive contained all eight expected output files. The data-level checks below were independently computed from the actual CSVs in the archive.

| Measure | Value |
|---|---:|
| Symbols | 39 |
| Active session gap rows | 91,078 |
| Active gaps with 5+ missing M1 slots | 1,420 |
| Active gaps with 15+ missing M1 slots | 11 |
| Missing M1 slots summed over 1,420 events | 8,914 |
| Partial M5 rows | 84,886 |
| Active-session partial M5 | 78,378 |
| Auction/session-boundary partial M5 | 6,508 |
| Official eligibility records verified at v0.4 stage | 0; template rows remain UNVERIFIED |

The 1,420 long-gap events comprise 1,336 with 5–9 missing slots, 73 with 10–14, and 11 with 15 or more.

## 2. Distribution by calendar type

| Calendar type | 5+ gap events | 15+ gap events | Missing slots summed |
|---|---:|---:|---:|
| `WEEKEND_DSVS` | 1,136 | 9 | 7,234 |
| `WEEKDAY_NORMAL` | 279 | 2 | 1,651 |
| `HOLIDAY_DSVS` | 5 | 0 | 29 |
| **Total** | **1,420** | **11** | **8,914** |

This is a distribution by calendar label, not a causal diagnosis. It does not prove that a trade did not occur or that the data provider omitted a trade.

## 3. Concentration by instrument

| Symbol | Partial M5 | Partial M5 % | Active gaps 5+ |
|---|---:|---:|---:|
| SNGS | 6,652 | 43.9134% | 259 |
| FLOT | 5,589 | 36.8838% | 258 |
| PHOR | 5,161 | 33.9026% | 152 |
| SPBE | 5,234 | 34.3416% | 123 |
| POSI | 4,781 | 31.3982% | 159 |
| SVCB | 4,576 | 29.9948% | 93 |
| MGNT | 4,462 | 29.2840% | 110 |
| HEAD | 4,427 | 28.9611% | 26 |
| NLMK | 4,001 | 26.2000% | 67 |
| AFKS | 3,532 | 23.1334% | 73 |

The ten symbols with the most 5+ gaps account for 1,320 / 1,420 (92.96%) of the queue. The top five account for 951 / 1,420 (66.97%). 23 of 39 symbols have at least one 5+ active gap; 16 have none.

Partial-M5 rate is not, by itself, a sufficient data-quality or trading-eligibility score. Example: GAZP has 182 partial M5 bars (1.19%) and zero active gaps >=5; SBER has 149 partial M5 bars (0.97%) and zero active gaps >=5. Conversely SNGS and FLOT rank high on both dimensions.

## 4. Longest active gaps

| Symbol | Previous M1 | Next M1 | Missing slots | Calendar type |
|---|---|---|---:|---|
| NLMK | 2026-09-19 17:37 | 2026-09-19 18:01 | 23 | WEEKEND_DSVS |
| MGNT | 2026-09-19 14:41 | 2026-09-19 15:01 | 19 | WEEKEND_DSVS |
| SNGS | 2026-10-03 13:47 | 2026-10-03 14:07 | 19 | WEEKEND_DSVS |
| FLOT | 2026-09-24 21:19 | 2026-09-24 21:37 | 17 | WEEKDAY_NORMAL |
| FLOT | 2026-10-04 17:06 | 2026-10-04 17:23 | 16 | WEEKEND_DSVS |
| AFKS | 2026-09-26 16:53 | 2026-09-26 17:09 | 15 | WEEKEND_DSVS |
| FLOT | 2026-10-31 17:33 | 2026-10-31 17:49 | 15 | WEEKEND_DSVS |
| PHOR | 2026-10-03 15:31 | 2026-10-03 15:47 | 15 | WEEKEND_DSVS |
| POSI | 2026-08-30 14:17 | 2026-08-30 14:33 | 15 | WEEKEND_DSVS |
| SPBE | 2026-10-01 21:20 | 2026-10-01 21:36 | 15 | WEEKDAY_NORMAL |
| SPBE | 2026-10-04 18:17 | 2026-10-04 18:33 | 15 | WEEKEND_DSVS |

All 11 are review-priority cases, not established feed errors.

## 5. Partial-M5 policy reconciliation

| Policy class | Rows |
|---|---:|
| `ACTIVE_SESSION_PARTIAL_CAUSE_UNRESOLVED` | 78,378 |
| `AUCTION_OR_SESSION_BOUNDARY_PARTIAL` | 6,508 |
| **Total** | **84,886** |

All incomplete M5 rows remain in the quality-policy output. The strict continuous-session candidate flag is negative for all partial rows; 78,378 active-session partial bars remain excluded pending cause review, while 6,508 auction/boundary bars are separated from the continuous-session baseline. Raw bars were not deleted or modified.

## 6. Historical per-instrument eligibility

The v0.4 `instrument_session_eligibility_template_v04.csv` has 39 rows, all `UNVERIFIED_HISTORICAL_SNAPSHOT_REQUIRED`. The template contains a reference to MOEX official sources, but no dated flag evidence. Therefore no УДС/ВДС/ДСВД flag is verified yet.

The official MOEX "Appendix to Additional Conditions for Stock Market Trading" specifies calendar day, trading day, trading code, ISIN, and Y/N admission fields for morning, evening, and weekend additional sessions. The official archive page is the required source for dated snapshots. The crosswalk package v0.5 accepts CSV/XML/ZIP snapshots and will not infer an N from absence.

## 7. Conclusions

1. v0.4's counts reconcile to the files; the 1,420 queue is complete for the defined active-session >=5 threshold.
2. Data-quality burden is concentrated in a small subset of instruments, especially SNGS/FLOT/POSI/PHOR/SPBE.
3. Weekend sessions explain most long-gap events by calendar distribution, but this is not enough to infer instrument admission or the cause of a gap.
4. Session flags must come from date-specific official MOEX rows and match by trading code + ISIN + calendar/trading date.
5. No clean M5 dataset, indicator recalculation, trading approval, or profitability conclusion is produced by v0.4.
