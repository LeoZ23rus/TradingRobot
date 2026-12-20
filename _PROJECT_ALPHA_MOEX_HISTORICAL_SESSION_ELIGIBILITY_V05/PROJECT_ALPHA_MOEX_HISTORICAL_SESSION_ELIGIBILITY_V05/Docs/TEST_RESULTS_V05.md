# v0.5 package tests — 27 November 2026

Tests executed in the build environment before delivery.

## Main-script self-test

`SELF-TEST: PASSED`

- English/Russian header alias resolution
- ISO and Russian date parsing
- Y/N, Да/Нет and 1/0 flag normalization
- rejection of incomplete source schema
- no project files read or written by self-test

## Independent QA self-test

`SELF-TEST: PASSED`

- unresolved source rows remain blank
- no missing row or flag is converted to N

## Synthetic end-to-end test: no source snapshots

- 39 symbols loaded from the v0.4 output fixture
- 86 active dates loaded from the v0.3 calendar fixture
- 3,354 expected symbol/date rows emitted
- 0 verified; 3,354 unresolved by design
- status `WAITING_FOR_OFFICIAL_SOURCE_SNAPSHOTS`
- independent output QA `PASS (0 failures)`

## Synthetic end-to-end test: partial source snapshots

A synthetic two-row CSV in Russian field headings was placed in the source folder:
- SBER, 2026-08-25 / exchange trading day 2026-08-25, flags Y/Y/N
- SBER, 2026-08-29 / exchange trading day 2026-08-31, flags Y/Y/Y

Results:
- 2 symbol/date pairs verified
- 3,352 symbol/date pairs unresolved
- weekend calendar-date to next exchange trading-date mapping preserved
- independent output QA `PASS (0 failures)`

## XLSX parser test

A synthetic XLSX file with Russian source headings and Y/N flags was parsed successfully using Python standard-library ZIP/XML processing. No third-party XLSX dependency is required.

## Scope of tests

These are package and synthetic-fixture tests. They do **not** establish that a real MOEX archive file has been downloaded or ingested. Actual source schema matching and historical eligibility verification still require the dated official MOEX files to be supplied locally.
