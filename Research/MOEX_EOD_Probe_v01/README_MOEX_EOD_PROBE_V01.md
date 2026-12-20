# PROJECT ALPHA — MOEX EOD History Probe v0.1

The v0.1.1 intraday screen did not find any of seven tested rule variants with positive mean net return at even the 5 bps round-trip cost proxy. The next step is not to optimize those rules on the same sample; it is to test a broader, lower-turnover daily-data research base.

This probe tests the public MOEX ISS daily candles endpoint on 10 representative securities, requesting dates from 1997-03-01 through today. It records actual response coverage, pagination and access errors. It does not assume the endpoint will return the full archive.

## Run

```powershell
python -m pip install requests pandas
```

Extract the ZIP to:
`C:\New\TradingRobot\Research\MOEX_EOD_Probe_v01`

Then run:
```powershell
python "C:\New\TradingRobot\Research\MOEX_EOD_Probe_v01\alpha_moex_eod_history_probe_v01.py"
```

Optional explicit symbol list:
```powershell
python "C:\New\TradingRobot\Research\MOEX_EOD_Probe_v01\alpha_moex_eod_history_probe_v01.py" --symbols SBER,GAZP,LKOH,ROSN,NVTK,VTBR,MOEX,YDEX,OZON,TATN
```

The default symbol list is exactly the same.

## Outputs

`C:\New\TradingRobot\Research\MOEX_EOD_Probe_v01`
- `PROJECT_ALPHA_MOEX_EOD_PROBE_V01.md`
- `moex_eod_probe_summary_v01.json`
- `moex_eod_probe_symbol_audit_v01.csv`
- `moex_eod_probe_candles_v01.csv`

Send back this output folder as ZIP. Do not start a 255+ symbol download until we inspect the first probe.

## Safety / limitations

Read-only HTTP requests to MOEX ISS only; no QUIK or broker connections and no orders. Returned candles are raw price data and need independent validation and corporate-action review before strategy research. The probe does not prove full historical availability if the endpoint returns a short window; official paid archives are a separate source.
