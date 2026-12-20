# PROJECT ALPHA — Source semantics / SECID lineage run

- Input rows: 149,517
- Symbols: 39
- Input SHA-256: `8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0`
- Split checks: 5/5 price scale PASS; 5/5 volume scale PASS
- SECID lineage rows: 17; unique old SECID labels: 15

- CORE39 scale scan: 149,473 valid bars; 18,773 extreme VWAP/Close scale mismatches in 5 symbols
- All detected extreme mismatches are strictly pre-action for the five known split symbols: True

## Data-use gate

No source D1 rows were modified. The provisional historical volume factor registry covers only five independently verified corporate-action events. It does not establish complete split coverage for CORE39 and is NOT approved for backtest use. No price splice is approved for any of the 17 identifier edges. The universe-wide VWAP/Close scan is only a scale-mismatch diagnostic, not a complete corporate-action detector.
