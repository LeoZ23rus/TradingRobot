# Changelog — PROJECT ALPHA MASTER v2.9

**27 November 2026**

- Reviewed the full uploaded CORE39 Session-Aware Coverage v0.3 output archive.
- Identified that v0.3 stored only 500 review rows, while the full detail contains 1,420 active-session gaps with >=5 missing M1 slots (920 were not included in the old queue).
- Reconciled the earlier same-date count of 1,436: 1,420 active-session events + 11 closing-auction events + 5 events crossing auction/active boundaries.
- Recorded 11 active-session events with >=15 missing slots; 9 fall on weekend DSVS and 2 on ordinary weekdays.
- Recorded 84,886 partial M5 rows, of which 78,378 are tagged as weekday/DSVS active-session partials, without claiming their causes.
- Added explicit historical per-instrument DSVS/UDS/VDS eligibility requirement; calendar classification alone is insufficient.
- Prepared CORE39 Data Quality Gate v0.4 scripts, independent QA, full review queue generation and a 39-symbol eligibility template.
- Local synthetic/in-memory tests and run against the uploaded v0.3 archive passed. User-side execution of v0.4 is still pending.
- No cleaned M5 set, indicator recalculation, QUIK connection or orders are part of v0.4.

