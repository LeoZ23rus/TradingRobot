# PROJECT ALPHA — EOD CA Probe Launcher FIXED2

This package replaces the previous PowerShell Start-Process redirection launcher. The error `python.exe: can't open file 'C:\New\TradingRobot\stderr'` is a local launcher argument/redirection failure; it is not a MOEX endpoint result.

## Included
- `RUN_PROJECT_ALPHA_EOD_CA_PROBE_V0121_CAPTURED.ps1`: minimal PowerShell entry point (ASCII-only).
- `run_eod_ca_probe_capture_v0121.py`: safely runs the tests and four-endpoint probe using `subprocess.run` with an argv list and captured stdout/stderr.
- `PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0121/`: the validated v0.1.2.1 engine and 13/13 synthetic tests.
- `PROJECT_ALPHA_MASTER.md` and versioned v5.7 snapshot.

## Install/run
1. Extract this ZIP into `C:\New\TradingRobot\Research` (preserve folder structure).
2. In PowerShell run:

```powershell
powershell -ExecutionPolicy Bypass -File "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CA_PROBE_LAUNCHER_V0121_FIXED2\RUN_PROJECT_ALPHA_EOD_CA_PROBE_V0121_CAPTURED.ps1"
```

The launcher requires `python` on PATH and the source file `C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv`. It performs 13 synthetic tests, then a read-only four-endpoint probe with 12-second HTTP timeout and no retries. It writes full UTF-8 stdout/stderr/log files under `TradingRobotData\eod_ca_probe_v0121_capturefix` and creates `PROJECT_ALPHA_EOD_CA_PROBE_V0121.zip` on Desktop.

It does not disable TLS verification, modify source data, adjust prices, connect to QUIK, or submit orders.
