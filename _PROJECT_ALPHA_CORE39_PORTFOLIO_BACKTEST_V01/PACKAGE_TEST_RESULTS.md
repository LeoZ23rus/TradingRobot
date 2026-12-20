# Package test results — CORE39 Portfolio Backtest v0.1

Full preparation-environment run completed on the exact user-confirmed v0.8 source CSV.

- Input SHA-256 before/after: `af014184d7fce853f4a264c2cbbdf5209353c60cd390c6d45fe405ba65fba5ad` (unchanged)
- Source rows: 590,081
- Strict weekday-main candidate bars: 281,658
- Symbols: 39
- Portfolio configurations: 40
- Cost scenarios: 6 (0/5/10/15/20/30 bps)
- Summary rows: 240
- Fill detail rows (5 bps): 198,601
- Daily equity rows: 15,000
- Built-in QA: PASS
- Independent QA: PASS
- Maximum concurrent positions: 5/5
- Cash ledger: nonnegative
- Same-symbol overlap: none
- Same-bar OPEN entry before CLOSE exit ordering: verified
- QUIK/network/orders: not used; `orders_sent=false`

The package was syntax-checked and run end-to-end against the complete source CSV in the preparation environment. The user-side Windows runner is still required to confirm the exact local execution and output archive.
