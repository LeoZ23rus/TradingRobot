# Changelog — PROJECT ALPHA v3.6

Date: 2026-11-28

## Added: CORE39 M5 Activity-Aware Review v0.7

- Independently inspected the uploaded v0.6 result archive.
- Confirmed exact non-overlapping partition of all 595,852 source M5 rows into the four continuous-session candidates plus the auction/partial review file.
- Confirmed 590,081 observed continuous-session M5 rows, 510,966 rows with five M1 source rows, and 79,115 rows with one to four M1 source rows.
- Built a nominal continuous-session grid of 590,733 instrument/time slots; 652 slots have no M5 row. Their cause remains unresolved.
- Reframed `m1_count < 5` as sparse M1 sub-bar presence, not proof of M5 corruption.
- Preserved the old 5/5 strict baseline as a comparison reference, not the only eligible research dataset.
- Added elapsed-time and skipped-scheduled-slot fields for non-uniform observed-bar sequences.
- No candles are synthesized or forward-filled; source M5 files remain unchanged.
- Added independent QA and full master document v3.6.

## No strategy approval

No indicators were recalculated. No trading strategy, broker execution, Paper Trading or live trading approval is granted by this stage.
