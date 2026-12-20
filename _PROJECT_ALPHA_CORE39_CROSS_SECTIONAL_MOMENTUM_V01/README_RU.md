# PROJECT ALPHA — CORE39 Cross-Sectional Momentum Research v0.1.0

## Назначение

Первое price-only исследование нового семейства стратегий. Проверяется гипотеза относительной силы: среди синхронно доступных бумаг MOEX покупать наиболее сильные бумаги по trailing return, а не просто покупать любую бумагу с положительным трендовым сигналом.

Это исследовательский модуль, не торговый робот и не рекомендация. Он не подключается к QUIK и не отправляет заявки.

## Входной файл

Используется тот же неизменяемый источник CORE39 Indicators Engine v0.8:

`TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_indicators_engine_v08\core39_m5_indicators_observed_and_strict_v08.csv`

Контрольный SHA-256:

`af014184d7fce853f4a264c2cbbdf5209353c60cd390c6d45fe405ba65fba5ad`

Используется только `WEEKDAY_MAIN_CONTINUOUS`, `strict_weekday_main_candidate_v06=Y`, `m1_count=5`, интервал M5. Никакого forward-fill и синтетических баров.

## Спецификация гипотезы

- Lookback: 6, 12 или 24 точных последовательных M5-бара (30/60/120 минут).
- Признак: trailing return `Close[t] / Close[t-lookback] - 1`.
- Для каждого timestamp строится cross-section из бумаг, для которых есть точная непрерывная история и допустимый путь выхода; требуется не менее 10 валидных инструментов.
- В ранжирование попадают только инструменты с положительным trailing return; сортировка по доходности по убыванию, tie-break по ticker.
- Вход: OPEN следующего точного M5-бара.
- Удержание: 6/12/24 бара; выход по CLOSE соответствующего бара.
- Вход и выход должны оставаться в той же exchange trading date; все бары между входом и выходом должны быть точными M5-соседями.
- На одном timestamp разрешено открыть до 3 или 5 новых позиций (два заданных варианта); общий лимит — 5 открытых позиций.
- Long-only, cash-only, без плеча, без overnight, без partial fills. Целевой номинал — первоначальный капитал / 5.
- Начальный капитал: 1 000 000 ₽.
- Сценарии round-trip costs: 0/5/10/15/20/30 bps. Издержки делятся пополам между входом и выходом.

5 bps — только чувствительность, а не подтверждённый тариф SberInvest. Фактические spread, комиссия, slippage, market impact и очередь стакана отдельно не измеряются.

## Запуск Windows

Распаковать архив в:

`C:\New\TradingRobot\_PROJECT_ALPHA_CORE39_CROSS_SECTIONAL_MOMENTUM_V01`

В PowerShell:

```powershell
$Package = "C:\New\TradingRobot\_PROJECT_ALPHA_CORE39_CROSS_SECTIONAL_MOMENTUM_V01"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$Package\RUN_CORE39_CROSS_SECTIONAL_MOMENTUM_V01.ps1"
```

Runner проверяет наличие исходного CSV, выполняет self-test, строит результаты, запускает отдельный QA и запрещает перезапись непустой выходной папки.

## Выходы

Создаются в:

`TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_cross_sectional_momentum_v01`

- `core39_cross_sectional_momentum_summary_v01.csv` — 108 строк: 3 lookback × 3 holding horizon × 2 entry caps × 6 cost scenarios.
- `core39_cross_sectional_momentum_fills_v01.csv` — детализация сделок для 5 bps.
- `core39_cross_sectional_momentum_daily_equity_v01.csv` — дневные результаты.
- `core39_cross_sectional_momentum_meta_v01.json` — спецификация, хеши, ограничения.
- `core39_cross_sectional_momentum_qa_v01.json` — QA расчётного прогона.
- `core39_cross_sectional_momentum_independent_qa_v01.json` — независимые проверки.

После запуска упаковать результаты:

```powershell
$Output = "C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_cross_sectional_momentum_v01"
$Zip = "C:\New\TradingRobot\core39_cross_sectional_momentum_v01_results.zip"
Compress-Archive -Path "$Output\*" -DestinationPath $Zip -CompressionLevel Optimal -Force
```

Загрузить ZIP в чат для сверки локального прогона.

## Ограничения

- История охватывает 63 exchange trading dates — слишком короткая для окончательных выводов.
- 39 бумаг — исследовательская выборка, не live whitelist.
- В модуле нет полного corporate-action adjustment, проверенной bid/ask истории, реального тарифа, market impact, partial fills и лимитов по обороту.
- Параметры — небольшой заранее ограниченный exploratory grid; всё равно присутствует риск множественных проверок.
- Подготовительный прогон не заменяет локальную проверку на компьютере пользователя.
- Ни одна конфигурация не получила торгового допуска.

## Следующий этап

Не оптимизировать этот результат дальше на том же окне. Следующий модуль — volatility contraction/breakout на тех же исходных данных и с тем же протоколом исполнения. Затем mean reversion. После фиксации всех первичных результатов — chronological validation/untouched holdout, поправки на multiple testing, block bootstrap и сравнение с простыми benchmarks.
