# PROJECT ALPHA — EOD CA Probe Launcher FIXED3

## Confirmed issue in FIXED2

The user-provided `probe_run.log` contains only the synthetic-test section:
`SYNTHETIC_TESTS EXIT=0` and `SYNTHETIC TESTS: 13/13 PASS`.
There is no `MOEX_PROBE` section and no probe diagnostics JSON in the result ZIP.
Therefore the MOEX API probe did not run.

The captured runner contained this faulty gate:
```python
re.search(r"SYNTHETIC TESTS:\\s*13/13 PASS", test_text)
```
Because it is a raw regex, `\\s` in the Python source resolves to a pattern that looks for a literal backslash followed by `s`, not whitespace. The real output uses normal spaces, so the runner exited before the MOEX probe.

## FIXED3

Corrected gate:
```python
re.search(r"SYNTHETIC TESTS:\s*13/13 PASS", test_text)
```

The wrapper still uses `subprocess.run(argv, capture_output=True)`; no shell redirection is used. The run captures stdout and stderr separately and makes a result ZIP on the Desktop.

## Run

1. Download and extract this ZIP to `C:\New\TradingRobot\Research`.
2. Open PowerShell and run:
```powershell
powershell -ExecutionPolicy Bypass -File "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CA_PROBE_LAUNCHER_V0121_FIXED3\RUN_PROJECT_ALPHA_EOD_CA_PROBE_V0121_FIXED3.ps1"
```

The launcher:
- checks that the input MOEX D1 file and module files exist;
- runs the 13 synthetic tests;
- only if the test line is confirmed, runs four read-only MOEX probes;
- stores full output under `C:\New\TradingRobot\TradingRobotData\eod_ca_probe_v0121_capturefix3`;
- creates `PROJECT_ALPHA_EOD_CA_PROBE_V0121.zip` on the Desktop.

## What confirms that the real probe ran

The console should show `[MOEX_PROBE] START`, followed by `[MOEX_PROBE] EXIT=...`.
The result archive must include `moex_probe.stdout.txt`, `moex_probe.stderr.txt`, and ideally `probe_endpoint_diagnostics_v0121.json`.

If the `[MOEX_PROBE] START` line is absent, the live endpoints were not tested.

This is a launcher fix only. No adjusted prices are created, source data are not modified, TLS certificate verification remains enabled, QUIK is not connected and no orders are submitted.
