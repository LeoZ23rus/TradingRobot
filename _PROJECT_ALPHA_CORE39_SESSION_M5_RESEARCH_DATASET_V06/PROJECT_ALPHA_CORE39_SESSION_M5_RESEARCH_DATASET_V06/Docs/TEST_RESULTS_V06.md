# v0.6 Test Results

## Local package tests

- Main classifier self-test: PASS.
- QA self-test: PASS.
- Full synthetic pipeline fixture: PASS.
- Independent output QA: 28 checks, 0 failures.
- Synthetic fixture used the CORE39 date/symbol crosswalk and v0.4 partial-key set, generated exactly 595,852 synthetic test rows (510,966 complete + 84,886 partial), and checked all session boundaries and output reconciliation.

**Important:** this was a synthetic full-size fixture, not the user's actual M5 source. Any synthetic session distribution or candidate count is a test artifact and must not be presented as a project result.

## Actual user dataset status

Not yet run in the user's Windows environment. The actual M5 source schema and actual counts per session partition will be confirmed by the next local run and its independent QA.
