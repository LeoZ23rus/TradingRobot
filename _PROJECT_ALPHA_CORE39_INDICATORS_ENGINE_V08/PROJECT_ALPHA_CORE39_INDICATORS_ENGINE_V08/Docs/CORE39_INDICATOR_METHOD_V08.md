# CORE39 Indicator Method v0.8

## Исходные данные

Рассмотрен архив `core39_m5_activity_aware_review_v07_results.zip`:
- 590,081 observed continuous-session M5 rows;
- 510,966 rows with five M1 sub-bars;
- 79,115 rows with one to four M1 sub-bars;
- 652 scheduled continuous 5-minute slots with no M5 row (these are not synthesized).

## Activity profile highlights

Доля observed M5-строк с 1–4 M1 sub-bars различается между бумагами и сессиями.

Топ sparse-share observations from supplied v0.7 profile:

| Symbol | Main | UDS | VDS | DSVS |
|---|---:|---:|---:|---:|
| SNGS | 22.34% | 46.95% | 61.74% | 79.60% |
| FLOT | 11.56% | 45.86% | 56.97% | 76.57% |
| PHOR | 9.60% | 38.37% | 52.74% | 74.00% |
| POSI | 8.99% | 32.36% | 46.19% | 73.67% |
| SPBE | 21.73% | — | 45.00% | — |

Dash indicates the report summary table does not list a value in this abbreviated top-five view; it must not be read as zero. Full 39 × 4 profile remains in v0.7 result files.

The strict 5/5 filter retains 96.33% of observed main-session rows, 87.81% UDS, 81.45% VDS and 63.89% DSVS. It is therefore kept as a sensitivity/reference stream, not as the only dataset.

## Indicator calculation contexts

The engine calculates each indicator family in 156 independent streams (39 symbols × 4 session classes):

- observed stream contains all observed M5 rows (M1 count 1–5);
- strict reference stream contains only rows with M1 count 5/5.

Stream state carries across calendar dates within the same session class; it does not carry from one session class into another. This allows a main-session signal series not to inherit evening or weekend bars. Calendar-date transitions are explicitly flagged and their overnight/non-trading elapsed time is not misclassified as missing intraday 5-minute buckets.

## Method consistency

The formulas are retained from prior PROJECT ALPHA validated indicator scripts: SMA-seeded EMA20/50; Wilder RSI14; Wilder ATR14 with previous close for true range; ATR percent; Momentum10 as a price difference over ten preceding observed bars. The definition is an observed-bar period, not a guaranteed 50-minute elapsed period.

## Validation in package preparation environment

The package was executed on the uploaded v0.7 ZIP data. Results:

- Engine output rows: 590,081.
- Observed indicator-ready rows: 582,437.
- Strict indicator-ready rows: 503,322.
- Streams: 156.
- Independent QA errors: 0.
- Input SHA256 unchanged: True.

This confirms the package on the supplied archive in the preparation environment. A separate run on the user's local Windows dataset is still required.
