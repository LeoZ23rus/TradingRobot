# Run Project Alpha Daily Strategy Lab v0.1.3.2 (package V0131)

## Requirements

Python 3.10+ with `pandas`, `numpy`, `scipy`, and `statsmodels`.

## PowerShell — weekday baseline

```powershell
$pkg = "C:\New\TradingRobot\Research\PROJECT_ALPHA_DAILY_STRATEGY_LAB_V0131"
$sourceCsv = "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv"
$out = "C:\New\TradingRobot\TradingRobotData\daily_strategy_lab_v0131"

python -m pip install pandas numpy scipy statsmodels
python "$pkg\test_daily_strategy_lab_v0131.py"
if ($LASTEXITCODE -ne 0) { throw "Tests failed." }

python "$pkg\alpha_daily_strategy_lab_v0131.py" `
  --input "$sourceCsv" `
  --output "$out"
if ($LASTEXITCODE -ne 0) { throw "Daily Strategy Lab failed." }
```

## Optional all-dates sensitivity

```powershell
python "$pkg\alpha_daily_strategy_lab_v0131.py" `
  --input "$sourceCsv" `
  --output "C:\New\TradingRobot\TradingRobotData\daily_strategy_lab_v0131_all_dates" `
  --include-weekends
if ($LASTEXITCODE -ne 0) { throw "All-dates sensitivity failed." }
```

## v0131 numerical rule

`positive_ic_date_pct` counts daily rank IC values strictly greater than `1e-12`. Values from `-1e-12` through `+1e-12` are treated as numerical zero. The raw rank IC, forward returns, HAC statistics, p-values and BH q-values are not changed by this rule. The package also uses `Series.dt.day_of_week` to avoid the pandas deprecation warning.

## Important limitations

Exploratory signal research only. No costs, dividends, total-return adjustment, historical universe reconstruction, authoritative exchange calendar or live execution. No orders are sent and QUIK is not used.
