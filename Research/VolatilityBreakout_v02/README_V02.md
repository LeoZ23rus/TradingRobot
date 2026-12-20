# PROJECT ALPHA — CORE39 Volatility Breakout v0.2

## Содержимое

- `CORE39_VOLATILITY_BREAKOUT_FINDINGS_V02.md` — полный исследовательский отчёт.
- `core39_volatility_breakout_signal_events_all_v02.csv` — все 1 616 ценовых триггеров и причины eligibility/status.
- `core39_volatility_breakout_candidate_signals_v02.csv` — 1 248 событий с точным входом и полным 12-барным outcome.
- `core39_volatility_breakout_fills_v02.csv` — исполненные симулированные сделки для лимитов 3/5/8.
- `core39_volatility_breakout_daily_equity_v02.csv` — дневная equity для базовых портфелей.
- `core39_volatility_breakout_summary_v02.csv` — сводка базовых портфелей.
- `core39_volatility_breakout_execution_decision_log_v02.csv` — 3 744 решения по каждому eligible-сигналу и каждому лимиту.
- `core39_volatility_breakout_leave_one_symbol_out_v02.csv` — 117 leave-one-symbol прогонов.
- `core39_volatility_breakout_leave_one_day_out_v02.csv` — 189 leave-one-day прогонов с повторным портфельным распределением на оставшихся датах.
- `core39_volatility_breakout_top_trade_day_concentration_v02.csv` — прямой вклад лучших сделок и дней.
- `core39_volatility_breakout_top_trade_day_reallocated_v02.csv` — counterfactual удаление лучших кандидатов/дней с повторным распределением слотов.
- `core39_volatility_breakout_robustness_summary_v02.csv` — компактная сводка LOO.
- `core39_volatility_breakout_meta_v02.json` — параметры, объёмы и контрольные метаданные.
- `core39_volatility_breakout_independent_qa_v02.json` — результаты независимой QA.
- `alpha_core39_volatility_breakout_v02_independent_qa.py` — независимый read-only QA/replay-скрипт.
- `core39_volatility_breakout_v01_cap5_reference_fills.csv` — 586 строк v0.1 для точного контроля cap5.
- `source_manifest_v02.json` — SHA-256 исходных и reference-файлов.

## Воспроизведение QA

Требуются Python, NumPy и pandas. На компьютере проекта: `C:\New\TradingRobot`. После распаковки архива и размещения исходного файла CORE39 v0.8 выполните: 

```powershell
py -3.15 -m pip install numpy pandas
py -3.15 .\alpha_core39_volatility_breakout_v02_independent_qa.py `
  --input "C:\New\TradingRobot\TradingRobotData\<путь>\core39_m5_indicators_observed_and_strict_v08.csv" `
  --output-dir "C:\New\TradingRobot\PROJECT_ALPHA_CORE39_VOLATILITY_BREAKOUT_V02"
```

Если reference-файл v0.1 находится отдельно, укажите `--reference-v01-fills <path>`. Скрипт проверяет SHA-256 исходника и ожидает тот же снимок данных, что зафиксирован в `source_manifest_v02.json`.

## Статус

Независимая QA: PASS, 61/61. Это исследовательский пакет, не разрешение на торговлю. QUIK не подключается, заявки не отправляются. Результаты основаны на 63 торговых датах и фиксированном 5 bps round-trip сценарии; spread/slippage/market impact/partial fills не моделировались.
