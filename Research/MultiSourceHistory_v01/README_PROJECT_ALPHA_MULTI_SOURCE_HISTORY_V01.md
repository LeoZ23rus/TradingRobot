# PROJECT ALPHA — Multi-Source Historical Data v0.1

## Purpose

Read-only collector to expand and independently cross-check PROJECT ALPHA historical research data. It stores provider outputs separately, preserves source tags, and does not modify existing M1/M5/indicator data or connect to QUIK.

## Sources attempted

1. **MOEX ISS public candles** — official exchange source. The collector discovers the `interval=24` candle border for each SECID and downloads daily candles with pagination. In the user's SBER probe the daily border began 2007-07-20. This adapter uses Windows native certificate trust through `truststore` when installed; TLS verification remains enabled.
2. **Finam Export** — optional legacy public historical export through the `finam-export` Python library. It can provide daily histories and additional timeframes. This interface is not the same as the authenticated Finam Trade API; availability and symbol mapping can change. Each instrument is looked up and logged independently.
3. **GitHub community dataset `vitalio1895/moex-candles`** — 30 large MOEX names, weekly data from 2015 and daily from 2022. Its README states that 25/25 closing prices for five names over 1–7 Sep 2026 matched MOEX ISS to the kopeck; it also explicitly says volume units are unresolved and prices are not adjusted for dividends/splits. Use chiefly for price cross-check and weekly regime research, not absolute volume analysis.
4. **Market History free preview** — latest 100 daily bars without an API key, for Russian stocks. Its current documentation describes the Russian main-board shares (including delisted securities) as 1-minute bars from December 2011. Without a key, the free preview returns only the newest 100 daily bars per ticker; broader history/timeframes use an API key. This package requests only the free daily preview and performs no purchase.

Other possible sources, not automatically accessed in v0.1:
- **T-Invest API** — supports historical candles and yearly minute archives, but requires a T-Invest API token. Daily query limit and historical depth vary by interval and instrument. Never put the token in the script or chat; a later adapter can read it from an environment variable.
- **Kaggle RUSSIA-249-Stocks-Prices-MOEX** — community OHLCV dataset with roughly 3 GB and many symbols/timeframes. It requires Kaggle download/authentication and must be separately audited before use.
- **MOEX paid EOD archive** — aggregated daily trading results from March 1997, charged by calendar month; intentionally not purchased or queried here.

## Install

The user's current Python already has `requests`, `pandas`, and `truststore` from the previous SSL fix. Finam is optional:

```powershell
python -m pip install finam-export
```

## Run for the existing CORE39 universe

```powershell
python "C:\New\TradingRobot\Research\MultiSourceHistory_v01\alpha_multi_source_history_v01.py" `
  --symbols-file "C:\New\TradingRobot\Research\MultiSourceHistory_v01\core39_symbols.txt" `
  --from-date 2007-01-01 `
  --till-date 2026-12-05 `
  --sources moex,finam,github,markethistory `
  --output "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01"
```

If `finam-export` is not installed or is incompatible, the script records a skipped/error status and continues with other sources. The library is old and its README reports automated downloads, but some users have reported HTTP 403 from Finam; treat it as a best-effort source, not a guaranteed provider. No provider error should abort all other providers.

## Outputs

- `moex_iss_d1.csv` — official MOEX daily candles.
- `finam_export_d1.csv` — Finam export, when available.
- `github_moex_candles.csv` — community weekly + daily bars.
- `markethistory_free_preview_d1.csv` — last 100 daily bars per available symbol.
- `all_sources_normalized_separate.csv` — union of rows with source/timeframe tags; **not merged or de-duplicated across providers**.
- `cross_source_daily_close_compare.csv` — daily closing prices side by side where dates overlap.
- `data_quality_summary.csv` — count, range, duplicate and OHLC sanity checks.
- `provider_audit.json` and `PROJECT_ALPHA_MULTI_SOURCE_HISTORY_V01.md` — per-instrument statuses and run report.

## Important handling rules

- Different providers can use different volume units, time zones, session definitions, corporate-action adjustments and trading calendars.
- The program does not replace MOEX prices with third-party prices, does not resample or fabricate missing candles, and does not combine provider rows into a strategy-ready bar stream.
- All downloaded bars are research data only. Independent QA and reconciliation are required before any backtest use.
- No QUIK connection, broker account access or order submission is performed.
