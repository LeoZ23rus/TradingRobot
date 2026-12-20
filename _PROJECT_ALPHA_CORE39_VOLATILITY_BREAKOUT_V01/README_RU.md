# PROJECT ALPHA — CORE39 Volatility Contraction → Breakout Research v0.1

## Назначение
Исследовательский модуль проверяет long-only гипотезу: после сжатия волатильности и закрытия M5-бара выше максимума предыдущего диапазона может возникать продолжение движения.

Это не торговый совет, не production strategy и не подключение к QUIK.

## Данные
Источник: CORE39 Indicators Engine v0.8, файл `core39_m5_indicators_observed_and_strict_v08.csv`.
Используется только `session_class_v06=WEEKDAY_MAIN_CONTINUOUS`, `strict_weekday_main_candidate_v06=Y`, `strict_indicator_ready_v08=Y`.
Потоки других сессий и неполные M5-бары исключены.

## Формализация гипотезы
На закрытии бара t:
1. Compression: `strict_atr_pct_v08[t]` не выше 30-го процентиля значений ATR% за предыдущие 252 strict main M5-бара (не включая t; минимум 60 наблюдений).
2. Breakout: `close[t] > max(high[t-N ... t-1])`, N ∈ {12,24,48}.
3. Volume confirmation: `volume[t] / median(volume[t-20 ... t-1]) >= V`, V ∈ {1.0,1.5,2.0}.
4. Сигнал формируется только после закрытия t.
5. Вход — OPEN следующего точного M5-бара, только если он через 5 минут и в той же `exchange_trading_date`.
6. Выход — CLOSE 6/12/24-го бара удержания; выход не переносится через торговую дату; пропуски M5-бара делают событие недопустимым.

## Портфельная модель
- Long-only, максимум 5 позиций одновременно.
- Стартовый капитал 1 000 000 ₽; слот до 200 000 ₽.
- Новые сигналы одного времени сортируются по `(close/prior_range_high - 1) / (ATR% / 100)`.
- На одном timestamp новые позиции открываются по OPEN до закрытия позиций по CLOSE этого же бара. Позиции, выходящие на CLOSE, занимают слот на OPEN.
- Одновременно не более одной позиции на один SECID.
- Фиксированные сценарии round-trip затрат: 0/5/10 б.п.
- Equity mark-to-market по закрытиям доступных strict M5 баров; daily equity — последняя отметка каждой даты.

## Варианты
3 lookbacks × 2 volume thresholds × 2 holding horizons × 3 cost scenarios = 36 конфигураций.
ATR compression percentile/window фиксированы на v0.1, не перебираются.

## Ограничения
- Только long-only; short не тестируется.
- Только weekday main continuous; утренние, вечерние и выходные сессии исключены.
- Фиксированные bps — чувствительность, не фактический тариф СберИнвест.
- Не моделируются bid-ask spread отдельно, market impact, queue, partial fills, price limits, auction microstructure.
- Размер позиции не округляется по биржевым лотам; требуется lot-size model до production.
- Нет портфельной оптимизации на ковариациях.
- Выборка содержит 63 торговые даты; это не независимый holdout и не доказательство устойчивости.
- Сигналы и результаты не разрешают реальные заявки.

## Запуск
Распаковать пакет в `C:\New\TradingRobot\_PROJECT_ALPHA_CORE39_VOLATILITY_BREAKOUT_V01`.
Запустить:
```powershell
$Package = "C:\New\TradingRobot\_PROJECT_ALPHA_CORE39_VOLATILITY_BREAKOUT_V01"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$Package\RUN_CORE39_VOLATILITY_BREAKOUT_V01.ps1"
```
Вход по умолчанию:
`TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_indicators_engine_v08\core39_m5_indicators_observed_and_strict_v08.csv`
Выход:
`TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_volatility_breakout_v01`

Runner откажется перезаписывать непустую выходную папку.
