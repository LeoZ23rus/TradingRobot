# PROJECT ALPHA — CORE39 Signal Research v0.1

## Назначение

Первое заранее специфицированное исследование LONG-сигналов Trend Following + RSI + Momentum + ATR volatility gate на исторической CORE39 M5 базе.

**Режим:** read-only research. Нет сети, QUIK, брокерских подключений или заявок. Скрипты не изменяют входные CSV.

## Входные данные

По умолчанию:

`C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_indicators_engine_v08\core39_m5_indicators_observed_and_strict_v08.csv`

Используется только `session_class_v06=WEEKDAY_MAIN_CONTINUOUS` и `strict_weekday_main_candidate_v06=Y` (M1 count = 5). Observed и Strict индикаторы сравниваются на одном и том же наборе strict 5/5 execution bars.

## Предопределённые правила

Все сигналы формируются на закрытии M5. Вход — OPEN следующей свечи, только если она начинается ровно через 5 минут и остаётся в том же `exchange_trading_date`. Выход — CLOSE 1/3/6/12/24-й свечи удержания. Для каждого горизонта запрещены внутридневные разрывы и перенос позиции через торговую дату.

Стратегии:

1. `TREND_ONLY`: EMA20 > EMA50 и Close > EMA20.
2. `TREND_RSI_50_70`: TREND_ONLY и RSI14 от 50 до 70 включительно.
3. `TREND_RSI_MOMENTUM`: предыдущие условия и Momentum10 > 0.
4. `TREND_RSI_MOMENTUM_ATR_P10_P95`: предыдущие условия и trailing ATR% percentile в диапазоне 10–95.

ATR percentile — trailing window 252 strict-main candidate bars, включая текущую свечу. Сигналы edge-triggered: создаётся событие только при переходе setup false→true, а не на каждом баре сохраняющегося состояния.

Observed и Strict используют свои собственные значения EMA/RSI/ATR/Momentum, но одинаковые strict 5/5 свечи для сигнала, входа и выхода. Это позволяет изолировать чувствительность к способу расчёта индикаторов.

## Издержки

Сценарии round-trip затрат: 5, 10, 15, 20 и 30 bp (1 bp = 0.01 процентного пункта доходности). Это сценарии чувствительности, не подтверждённые тарифы СберИнвестиции. В них отдельно не моделируются bid/ask spread, slippage, market impact, очередь, частичное исполнение и биржевые сборы, если они не включены в выбранный сценарий.

## Запуск Windows

Распаковать пакет в `C:\New\TradingRobot\_PROJECT_ALPHA_CORE39_SIGNAL_RESEARCH_V01`, затем запустить PowerShell:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\New\TradingRobot\_PROJECT_ALPHA_CORE39_SIGNAL_RESEARCH_V01\RUN_CORE39_SIGNAL_RESEARCH_V01.ps1"
```

Runner использует `py -3.15`, создаёт новый output directory и отказывается перезаписывать существующий. Для повторного запуска выберите новый output path вручную через Python CLI, не удаляя старые результаты.

## Выходы

- `core39_signal_events_v01.csv` — валидные signal × stream × strategy × horizon outcomes.
- `core39_signal_summary_v01.csv` — агрегаты по stream/strategy/horizon.
- `core39_signal_by_symbol_summary_v01.csv` — разбивка по каждой бумаге.
- `core39_signal_daily_summary_v01.csv` — дневные агрегаты.
- `core39_signal_research_meta_v01.json` — параметры, входной SHA256 и объёмы.
- `core39_signal_research_qa_v01.json` — независимый QA.
- `CORE39_SIGNAL_RESEARCH_FINDINGS_V01.md` — методика и ограничения.

## Ограничения интерпретации

Это exploratory event study, а не портфельный backtest и не доказательство прибыльности. Symbol-level non-overlap не устраняет общерыночную/межтикерную зависимость. Нет статистических p-values, оптимизации порогов, short-тестов, реального spread/slippage/commission model или исполнения заявок. Положительный валовый результат не означает положительный результат после реальных издержек. Нужны out-of-sample, walk-forward, режимные, кластерные и portfolio-level проверки.
