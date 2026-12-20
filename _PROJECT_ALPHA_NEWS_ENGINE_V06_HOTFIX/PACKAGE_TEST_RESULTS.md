# PACKAGE TEST RESULTS — NEWS ENGINE v0.6.0

Date: 2026-11-28

## Static checks
- Python syntax compilation: PASS
- Python standard library only: PASS
- Self-tests: 10/10 PASS

## Synthetic end-to-end QA
- Classified news rows: 3
- Instrument master rows: 2
- Resolved event rows: 3
- Entity candidate rows: 1
- Test cases: exact issuer-name resolution, unresolved event preservation, MOEX listing subtype, CBR statistics subtype, timestamp timezone conversion, input hash preservation, UNKNOWN risk/polarity/direction invariants.
- Independent QA: PASS
- Input hashes unchanged: true
- QUIK connection: false
- Orders sent: false

## Important limitation
No real user news CSV or instrument master was available in the active build workspace for this run. The package must be executed locally against the user's actual `alpha_news_classified_v054.csv` and `alpha_moex_instrument_master_v01.csv`; no real-data mapping accuracy is claimed.
