# Run Project Alpha Daily Strategy Lab v0.1.3.1

## Requirements

Python 3.10+ with `pandas`, `numpy`, `scipy`, and `statsmodels`.

## PowerShell

```powershell
$pkg = "C:\New\TradingRobot\Research\PROJECT_ALPHA_DAILY_STRATEGY_LAB_V0130"
$sourceCsv = "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv"
$out = "C:\New\TradingRobot\TradingRobotData\daily_strategy_lab_v0130"

python -m pip install pandas numpy scipy statsmodels
python "$pkg\test_daily_strategy_lab_v0130.py"
if ($LASTEXITCODE -ne 0) { throw "Tests failed." }

python "$pkg\alpha_daily_strategy_lab_v0130.py" `
  --input "$sourceCsv" `
  --output "$out"
if ($LASTEXITCODE -ne 0) { throw "Daily Strategy Lab failed." }
```

To include all supplied weekend rows as a separate sensitivity run, use a different output folder and add `--include-weekends`:

```powershell
python "$pkg\alpha_daily_strategy_lab_v0130.py" `
  --input "$sourceCsv" `
  --output "C:\New\TradingRobot\TradingRobotData\daily_strategy_lab_v0130_all_dates" `
  --include-weekends
```

## Important

This is an exploratory signal study only. It does not model costs, dividends, total returns, historical universe membership, or live execution. It sends no orders and does not connect to QUIK. The extreme-event-censored sample is a sensitivity analysis, not an assertion that every flagged event is erroneous.
