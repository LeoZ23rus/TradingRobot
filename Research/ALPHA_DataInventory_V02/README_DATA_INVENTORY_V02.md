# PROJECT ALPHA — Data Inventory v0.2

This update fixes the previous inventory failure: the user's CSV files predominantly use semicolon delimiters, while v0.1 read them as comma-separated files.

## Install / run

The script uses the existing Python environment with pandas.

```powershell
python -m pip show pandas
python "C:\New\TradingRobot\Research\ALPHA_DataInventory_V02\alpha_research_data_inventory_v02.py"
```

By default it scans all CSV headers, but streams data rows only for likely source/market layers: M1/M5 raw files, consolidated M5 and CORE39 indicators, MOEX liquidity candles, order-book samples and news files. Add `--deep-all` to stream every CSV, which may take significantly longer because the tree contains very large derived research outputs.

Output folder:
`C:\New\TradingRobot\Research\ALPHA_DataInventory_v02`

Send back:
- `PROJECT_ALPHA_DATA_INVENTORY_V02.md`
- `alpha_research_data_coverage_v02.csv`
- `alpha_research_data_inventory_v02.json`

No network calls, QUIK connection or orders.
