# PROJECT ALPHA — EOD Research Engine v0.1

## Назначение

Отдельный read-only исследовательский слой на основе **только MOEX ISS D1**. Он рассчитывает дневные индикаторы, рыночную ширину и технические флаги-кандидаты. Это не торговая система, не бэктест и не генератор заявок.

## Почему только MOEX ISS

В Multi-Source History v0.1 Finam вернул 0 строк по 39/39 бумагам; GitHub community и MarketHistory preview сохраняются как отдельные QA-источники. Они не подмешиваются в MOEX цены и объёмы. Причины Finam NOT_FOUND/0 rows не доказаны — библиотека/URL mapping/ответ сайта требуют отдельной диагностики.

## Фактический контрольный прогон на предоставленной базе (05.12.2026)

В среде подготовки движок выполнен на загруженном `moex_iss_d1.csv`:

- 149,517 строк, 39 инструментов; диапазон `2007-01-09` — `2026-12-05`.
- SHA-256 источника: `8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0`.
- 0 duplicate `symbol × market_date`, 0 null обязательных OHLCV, 0 нарушений базовых OHLC, 0 бесконечных индикаторов.
- Готовы: EMA200 — 141,756 строк; RSI14 — 148,971; ATR14 — 149,010.
- Сохранены 5,873 строки с выходным `market_date`; это 160 разных субботних/воскресных market dates по набору. Они не удалялись.
- 398 строк попали в anomaly-файл: 44 с `volume=0` при `value>0`, 10 с гэпом открытия не менее 20%, 185 с close-to-close движением не менее 20%, 282 с intraday range не менее 25%. Флаги пересекаются.
- Диагностические флаги: trend momentum — 57,317; Donchian55 — 4,765; RSI oversold — 3,545; trend pullback — 30,028; cross-sectional momentum top20 — 24,856 symbol-date строк. Это не сделки и не доходность.
- Синтетические проверки формул — 4/4 PASS; независимая проверка фактического output — 20/20 PASS.

Контрольный прогон не является локальным пользовательским запуском Windows. Его нужно воспроизвести на машине проекта, чтобы зафиксировать локальные пути и среду.

## Состав v0.1

- `alpha_eod_research_engine_v01.py` — расчётный движок.
- `test_eod_engine_v01.py` — синтетические тесты формул и no-lookahead rolling extrema.
- `strategy_registry_eod_v01.json` — фиксированный перечень исследовательских сетапов, пока без результатов бэктеста.
- `PROJECT_ALPHA_MASTER_v4.8_2026-12-05.md` — обновлённый главный паспорт проекта.

## Установка

```powershell
python -m pip install pandas numpy
```

## Распаковка и запуск на Windows

```powershell
$zip = Get-ChildItem "$env:USERPROFILE\Downloads" -Filter "PROJECT_ALPHA_EOD_RESEARCH_ENGINE_V01*.zip" -File | Select-Object -First 1
if (-not $zip) { throw "ZIP not found in Downloads" }
Expand-Archive -LiteralPath $zip.FullName -DestinationPath "C:\New\TradingRobot\Research" -Force

$engine = "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_RESEARCH_ENGINE_V01"
$out = "C:\New\TradingRobot\TradingRobotData\eod_research_v01"

python "$engine\alpha_eod_research_engine_v01.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --output $out

python "$engine\alpha_eod_indicators_independent_qa_v01.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --output $out

python "$engine\test_eod_engine_v01.py"
```

В архив уже включён контрольный результат на предоставленном CSV в папке `results`; повторный локальный прогон нужен для проверки установки на Windows и совпадения source hash.

## Выходы

- `moex_d1_indicators_v01.csv` — исходные поля плюс расчётные индикаторы и сетап-флаги.
- `moex_d1_symbol_summary_v01.csv` — покрытие и последнее доступное состояние по каждой бумаге.
- `moex_d1_market_breadth_v01.csv` — дневная ширина рынка с явным числом доступных инструментов.
- `moex_d1_anomaly_events_v01.csv` — нулевой объём при положительном value, крупные гэпы, доходности и диапазоны.
- `eod_engine_qa_v01.json` — source SHA-256, QA и статус расчёта.
- `eod_engine_independent_qa_v01.json` — независимые 20 проверок выходного набора.

## Методология

- Основной ключ временного ряда: `symbol × market_date`. Источником даты служит колонка `market_date`, а не `timestamp`.
- Никаких forward-fill, интерполяции или синтетических свечей.
- Дубликаты `symbol × market_date`, null в обязательных OHLCV или нарушения OHLC приводят к остановке.
- EMA20/50/100/200: SMA seed, далее рекурсивная EMA.
- RSI14: Wilder smoothing с SMA seed по первым 14 изменениям.
- ATR14: True Range с предыдущим close, Wilder smoothing.
- Momentum 10/20/60/120/252 — процентное изменение close относительно соответствующего количества предыдущих баров.
- Realized volatility 20/60 — стандартное отклонение дневных close-to-close доходностей, без годового пересчёта.
- Prior highs/lows 20/55/120/252 вычисляются только по предыдущим барам (`shift(1)`), что предотвращает включение текущего бара в уровень пробоя.
- Volume/value ratios сравнивают текущие показатели с медианой предыдущих 20 баров; это допустимо только внутри MOEX одного тикера. Объём сохраняет нативную единицу поставщика и не нормализуется между источниками.
- Cross-sectional ranks рассчитываются на каждой market_date; rank скрывается, если доступно меньше 15 бумаг. Это не устраняет survivorship bias и не заменяет point-in-time universe.
- Выходные даты не удаляются. Они только помечаются: торговый календарь / тип дополнительной сессии ещё нужно нормализовать.

## Критические ограничения

1. MOEX источник помечен `UNKNOWN_RAW_EXCHANGE_CANDLES`; корпоративные действия и total-return корректировка не выполнены.
2. 44 ряда с volume=0 и value>0 помечаются и остаются в данных без подстановки объёма.
3. Большие гэпы/доходности могут быть корпоративными действиями, изменениями номинала, тикерными/ценовыми особенностями или ошибками; engine только маркирует их.
4. Session остаётся UNKNOWN; субботние/воскресные market_date не отбрасываются.
5. Сетапы в файле — исследовательские флаги на закрытии дня; они не являются сделками. Следующий шаг — action-adjusted total-return layer, календарь и event-driven portfolio backtest.
6. QUIK не подключается, заявок нет; research-only.
