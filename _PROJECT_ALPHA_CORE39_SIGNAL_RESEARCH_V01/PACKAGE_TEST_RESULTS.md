# Package test results — CORE39 Signal Research v0.1

Tested in the preparation environment against the supplied CORE39 Indicators Engine v0.8 output CSV.

| Check | Result |
|---|---:|
| Input rows read | 590,081 |
| Strict weekday-main 5/5 candidate bars | 281,658 |
| Symbols | 39 |
| Valid event × horizon output rows | 437,204 |
| Aggregate summary groups | 40 |
| Per-symbol summary groups | 1,560 |
| Independent QA | PASS |
| Unique event keys | 437,204 |
| Input SHA256 unchanged | True |
| Look-ahead / entry timing / same trading date / cost recalculation | PASS |

The package is read-only and does not connect to the network, QUIK, or a broker. The package test does not replace a user-local Windows run. The test input hash is stored in the result metadata.

The initial study found no positive average symbol-level non-overlap return after the lowest illustrative 5 bp round-trip cost scenario across the 40 stream × strategy × horizon groups. See the findings report and master passport v4.0 for interpretation and limitations.
