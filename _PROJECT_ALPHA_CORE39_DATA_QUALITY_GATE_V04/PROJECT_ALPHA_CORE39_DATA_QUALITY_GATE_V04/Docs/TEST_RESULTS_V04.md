# CORE39 Data Quality Gate v0.4 — package test record

**Test basis:** user-provided `coverage_session_aware_v03_results_20261127.zip` extracted into a temporary test directory. The user's Windows project folder was not accessed.

## Results

| Stage | Result |
|---|---|
| Main script in-memory self-test | PASS |
| Main script full analysis against supplied v0.3 output | Completed |
| Independent QA self-test | PASS |
| Independent output QA | PASS, 0 failures |

Facts reproduced by the script:
- 39 symbols
- 91,078 active-session M1 gap records
- 1,420 active-session gaps with 5+ missing M1 slots
- 11 active-session gaps with 15+ missing M1 slots
- 84,886 partial M5 policy rows
- v0.3's top-500 queue covers 35.21% of the full active-session 5+ queue
- 1,436 all-class same-date gaps with 5+ slots reconcile to 1,420 active + 11 closing-auction + 5 cross-boundary
- all 10 v0.3 source files have identical SHA256 before/after analysis

The package did not connect to a broker or network, did not create candles, and did not send orders.

**Important:** these tests ran in the package build environment against the uploaded archive. The user-side Windows/ Python 3.15 execution of v0.4 is still pending.
