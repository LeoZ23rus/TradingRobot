# PROJECT ALPHA — EOD Corporate Actions & Calendar v0.1.2.1

## Why this patch exists

The v0.1.2 `--probe-only` process printed its TLS/mode startup line and then remained silent while it performed several sequential HTTP checks. The probe function had no intermediate progress messages and reused the full-run retry policy. This could look like a hang even while requests were running or retrying.

## Changes in v0.1.2.1

- Probe mode disables HTTP retries (`max_retries=0`) only for diagnostic requests.
- Default HTTP timeout is 12 seconds; override with `--timeout N`.
- INFO progress is printed before/after each known endpoint, including host/path, elapsed seconds, HTTP status, content type, JSON root, blocks and error.
- Full collection mode keeps retries enabled.
- TLS verification remains ON; Windows native truststore support remains.
- No input price/volume changes; no QUIK; no orders.

Synthetic tests: **13/13 PASS**. Python compile: PASS. Live MOEX endpoint checks still need to be run on the user's Windows environment.

## Windows PowerShell

1. Stop the currently silent v0.1.2 probe with `Ctrl+C`. It is read-only, so safe to stop.
2. Download this ZIP into Downloads.
3. Extract and run tests:

```powershell
$zip = Get-ChildItem "$env:USERPROFILE\Downloads" -Filter "PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0121*.zip" -File | Select-Object -First 1
if (-not $zip) { throw "v0.1.2.1 ZIP not found in Downloads" }
Expand-Archive -LiteralPath $zip.FullName -DestinationPath "C:\New\TradingRobot\Research" -Force

python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0121\test_eod_corporate_actions_calendar_v0121.py"
```

4. Run the four live endpoint probes:

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0121\alpha_eod_corporate_actions_calendar_v0121.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --from-date 2007-01-01 `
  --till-date 2026-12-05 `
  --probe-only `
  --timeout 12 `
  --output "C:\New\TradingRobot\TradingRobotData\eod_ca_probe_v0121"
```

5. The console should now show `PROBE 1/4`, `2/4`, `3/4`, `4/4` and request-level diagnostics. Archive the result:

```powershell
$out = "C:\New\TradingRobot\TradingRobotData\eod_ca_probe_v0121"
Compress-Archive -Path "$out\*" -DestinationPath "$env:USERPROFILE\Desktop\PROJECT_ALPHA_EOD_CA_PROBE_V0121.zip" -Force
```

Upload the ZIP. Do not start the full 39-symbol corporate-action collection until the known endpoint examples have been reviewed.

## Package contents

- `alpha_eod_corporate_actions_calendar_v0121.py`
- `test_eod_corporate_actions_calendar_v0121.py`
- `PROJECT_ALPHA_MASTER.md` (complete project master)
- versioned project master copy
- this README
