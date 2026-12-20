# Status — PROJECT_ALPHA_EOD_SOURCE_SEMANTICS_LINEAGE_V0128

- Package version: v0.1.2.8
- Master passport: v6.5 (2026-12-06)
- Scope: split OHLC/VOLUME/VALUE semantics + 17 CORE39 security-ID lineage records + universe-wide VWAP/Close scale-mismatch scan
- Local run over verified source SHA-256: completed
- Input: 149,517 rows / 39 symbols / 5,134 market dates
- Price-scale checks: 5/5 PASS
- Volume-scale checks: 5/5 PASS
- 6 pre + 6 post observations per action: 60 band rows
- Changeover records enriched: 17 rows / 15 unique old SECID labels
- Reused labels: IRAO-003D, IRAO-004D (two issue generations / dates)
- Price splices approved: 0
- Synthetic tests: 17/17 PASS
- Python compile: PASS
- CLI help: PASS
- Input source modified: NO
- Experimental full volume-adjusted preview: NOT WRITTEN
- Backtest adjustment approval: NO
- QUIK / orders: NOT USED

**Important:** the partial volume factors are empirical for five known events only and are not approved for backtest use. The D1 input's full corporate-action coverage remains an open task.

- Universe scan: 149,473 valid bars; 18,773 extreme mismatches (ratio outside 0.5–2.0) across exactly GMKN, PLZL, T, TRNFP, VTBR
- Other 34 symbols: zero extreme VWAP/Close scale mismatches by this diagnostic
- Every detected extreme row in the five event-symbol groups is strictly before the corresponding verified split/consolidation date
- Scan limitation: not a complete corporate-action detector; no adjustment or backtest approval
