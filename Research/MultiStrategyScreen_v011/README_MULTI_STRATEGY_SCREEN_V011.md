# PROJECT ALPHA — Multi-Strategy Screening v0.1.1

## Почему выпущен v0.1.1

Первый локальный запуск v0.1 остановился до обработки обоих датасетов. Ошибка pandas была вызвана комбинацией `engine="python"` и `low_memory=False`. Несовместимый параметр удалён.

Во время технического аудита обнаружены ещё две логические проблемы, исправленные до повторного запуска:

1. `phase_permission` в Session-Aware источнике — не булевое поле. Для основной сессии оно содержит `MAIN_SESSION_AVAILABLE`. В v0.1 оно ошибочно обрабатывалось как Y/N, что могло выкинуть все годовые строки. Теперь применяется точный фильтр:
   - `session_phase == MAIN_CONTINUOUS_TRADING`
   - `decision_eligible == Y`
   - `phase_permission == MAIN_SESSION_AVAILABLE`

2. В v0.1 строки `indicator_ready=N` удалялись до формирования Opening Range. Это переносило расчёт диапазона открытия на бары после прогрева EMA. Теперь сохраняются все decision-eligible OHLC-бары:
   - Mean Reversion считает rolling z-score с начала последовательности текущей сессии.
   - Opening Range использует первые шесть eligible баров основной непрерывной сессии.
   - Trend использует только строки с `indicator_ready=Y`.

Дополнительный QA:
- проверка положительных и согласованных OHLC;
- проверка дублей `symbol/date/datetime`;
- отчёт отдельно показывает число indicator-ready и warm-up строк.

## Синтетический end-to-end тест

Патч скомпилирован и прогнан на двух синтетических входных датасетах, имитирующих схему обоих источников:
- 2 инструмента × 2 торговые даты × 80 M5 баров в каждом датасете;
- всего 320 строк на датасет;
- 120 indicator-ready и 200 warm-up строк сохранены;
- оба датасета успешно прошли loader и screening;
- получено по 16 событий на датасет;
- ошибок loader/QA нет;
- проверено, что Opening Range сигнал возникает после первых шести сессионных баров, а не после 50-барного прогрева индикаторов.

Это подтверждает техническую работу исправленного кода на контролируемом тесте, но НЕ является проверкой доходности на фактической истории пользователя.

## Запуск на реальных локальных данных

Положи файл в:
`C:\New\TradingRobot\Research\MultiStrategyScreen_v011\alpha_multi_strategy_screen_v011.py`

Запусти:
```powershell
python "C:\New\TradingRobot\Research\MultiStrategyScreen_v011\alpha_multi_strategy_screen_v011.py"
```

Источники читаются из прежнего `C:\New\TradingRobot\TradingRobotData`. Входные файлы не меняются. Сеть, QUIK и заявки не используются.

Выход:
`C:\New\TradingRobot\Research\MultiStrategyScreen_v011`

После запуска пришли ZIP всей этой выходной папки. Нужны в первую очередь:
- `PROJECT_ALPHA_MULTI_STRATEGY_SCREEN_V011.md`
- `multi_strategy_screen_qa_v011.json`
- `YEAR_5_SYMBOL_SESSION_AWARE_summary_by_cost_v011.csv`
- `CORE39_RECENT_STRICT_summary_by_cost_v011.csv`
- соответствующие event/per-symbol/monthly CSV.

## Интерпретация

Это event-study screening, а не portfolio backtest. Сумма доходностей отдельных событий не является доходностью портфеля. Фиксированные bps — сценарии, а не подтверждённые фактические затраты. Bid/ask, spread, slippage, market impact, partial fills, latency, queue priority, liquidity capacity и portfolio cash allocation пока не моделируются. Положительный screening не является разрешением на paper/live trading.
