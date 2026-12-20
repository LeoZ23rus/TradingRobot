# PROJECT ALPHA — MOEX EOD History Probe v0.1.1

## What changed

This is a corrective build for Windows systems where `curl.exe` can reach `iss.moex.com`,
but Python `requests` reports:

`CERTIFICATE_VERIFY_FAILED: self-signed certificate in certificate chain`

The script now uses the Windows native certificate store through the `truststore` package
(Windows CryptoAPI). Certificate verification remains enabled. **The script does not use
`verify=False`, does not disable TLS verification, and does not install or add any root CA.**

It also records the HTTP status and `X-MicexPassport-Marker` response header in the audit.
MOEX documentation explains that `denied` together with HTTP 200 can mean delayed data was
provided; `denied` alone is not proof that the request failed.

## Installation

In PowerShell:

```powershell
python -m pip install requests pandas truststore
```

## First: one-symbol connectivity test

```powershell
python "C:\New\TradingRobot\Research\MOEX_EOD_Probe_v0111\alpha_moex_eod_history_probe_v011.py" `
  --symbols SBER `
  --from-date 2026-11-01 `
  --till-date 2026-12-05
```

Expected successful connectivity: output shows `HTTP status: 200`, then one or more rows
or a clear `no candle rows returned` message. The passport marker is logged separately.

## Then: full 10-symbol probe

```powershell
python "C:\New\TradingRobot\Research\MOEX_EOD_Probe_v0111\alpha_moex_eod_history_probe_v011.py"
```

## Output files

Created in `C:\New\TradingRobot\Research\MOEX_EOD_Probe_v011` by default:

- `PROJECT_ALPHA_MOEX_EOD_PROBE_V011.md`
- `moex_eod_probe_summary_v011.json`
- `moex_eod_probe_symbol_audit_v011.csv`
- `moex_eod_probe_candles_v011.csv`

## Safety and interpretation

- Read-only requests to MOEX ISS.
- No QUIK, broker connection, orders, or changes to `TradingRobotData`.
- HTTPS certificate verification stays on.
- If Windows does not trust the certificate chain either, the test will still fail securely.
- This is an availability probe, not strategy analysis.
- A short returned date range is not evidence that older data does not exist elsewhere.
