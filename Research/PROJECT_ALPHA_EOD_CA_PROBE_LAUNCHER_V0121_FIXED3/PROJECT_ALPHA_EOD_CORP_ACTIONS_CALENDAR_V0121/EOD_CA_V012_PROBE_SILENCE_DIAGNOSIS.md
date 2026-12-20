# EOD Corporate Actions v0.1.2 — Probe Output Review / v0.1.2.1 patch

Observed screenshot: console printed only `TLS=WINDOWS_NATIVE_TRUSTSTORE (verification ON), mode=PROBE_ONLY` and then no progress line.

Code review confirmed that `run_probe()` had no intermediate log statements. It sequentially calls the stock calendar (up to two hosts), GMKN split, SBER dividends (up to two URL candidates) and one changeover query. The shared session used 3 retries with exponential backoff and a 25-second timeout, so the console could stay silent during network waits.

Corrective patch v0.1.2.1 disables retries in probe-only mode, sets default timeout to 12 seconds, adds per-endpoint/per-route progress and response diagnostics, and retains retries for the full data collection mode. Synthetic QA 13/13 PASS; compile PASS. No live API result is claimed yet.

Safe immediate action: press Ctrl+C in the current v0.1.2 probe terminal and rerun v0.1.2.1. Probe is read-only; it does not mutate source datasets or place orders.
