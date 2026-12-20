# Changelog — PROJECT ALPHA master v3.4

Date: 2026-11-28

- Reviewed the supplied v0.5.1 output ZIP in detail.
- Confirmed in the derived daily table: 3,354 unique symbol/calendar-date rows, full 39/39 coverage on all 86 dates, one observed ISIN per symbol.
- Observed all three session admission flags as Y on every derived pair (3,354 Y each for UDS/VDS/DSVS; 0 N and 0 blank). This remains provisional pending independent raw-source re-parse.
- Confirmed calendar type split: 63 normal weekdays, 22 weekend DSVS dates, 1 holiday DSVS date.
- `source_record_count` sum 67,861 agrees with metadata `source_rows_in_expected_universe_period`; file manifest row counts sum 632,662.
- Flagged metadata accounting semantics: 632,662 parsed rows vs 67,861 in-scope and 64,019 `outside...` leaves 500,782 rows unaccounted if those two subset fields are interpreted as a full partition. v0.5.2 recomputes mutually exclusive raw-row buckets.
- Added v0.5.2 independent raw-source parser/audit, which compares each raw row aggregate against v0.5.1 outputs and checks four source SHA256 hashes.
- No claims of trading approval; session admission is not the same as liquidity or actual execution capability.
