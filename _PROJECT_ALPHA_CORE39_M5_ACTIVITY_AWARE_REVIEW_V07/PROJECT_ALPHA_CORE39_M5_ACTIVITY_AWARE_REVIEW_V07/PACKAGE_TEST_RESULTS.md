# Package Test Results — v0.7

Pre-tested on the actual uploaded `core39_session_m5_research_v06_results.zip` in the analysis environment, using the uploaded real `core39_m5_all_classified_v06.csv` (not a synthetic full-sized dataset).

Main run:
- 595,852 classified source M5 rows read.
- 39 symbols, 86 dates, 3,354 symbol/date pairs.
- 590,081 observed continuous-session M5 rows output.
- 510,966 rows with 5/5 M1 source rows.
- 79,115 continuous-session rows with 1–4 M1 source rows and unresolved cause.
- 590,733 nominal continuous-session slots; 652 slots without an M5 row.
- Input SHA256 unchanged.

Independent QA:
- Main and QA self-tests passed.
- All four session count sets reconciled exactly.
- No duplicate observed/missing keys and no overlap.
- Sparse/absent causes remain unresolved.
- Session flags and pair status are consistent.
- Elapsed-time/skipped-slot fields reconcile.
- 0 QA failures.

This is a package test using the uploaded output data in this environment. The user still needs to run it on the Windows project folder. No indicators or orders were produced.
