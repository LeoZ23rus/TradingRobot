# PROJECT ALPHA — CORE39 Indicators Engine v0.8

**Дата сборки:** 28.11.2026  
**Вход:** CORE39 M5 Activity-Aware Review v0.7  
**Статус пакета:** синтетические self-test пройдены; полный прогон и независимый QA выполнены на загруженном реальном v0.7 ZIP в рабочей среде подготовки пакета. Локальный запуск пользователя ещё требуется.

## 1. Назначение

Пакет рассчитывает технические индикаторы для 39 инструментов CORE39 по четырём независимым классам непрерывных сессий:

- `WEEKDAY_UDS_CONTINUOUS`;
- `WEEKDAY_MAIN_CONTINUOUS`;
- `WEEKDAY_VDS_CONTINUOUS`;
- `DSVS_CONTINUOUS`.

Считаются два параллельных потока:

1. **Observed stream** — каждая реально наблюдаемая M5-строка с `m1_count=1..5`.
2. **Strict 5/5 reference** — только M5-строки с `m1_count=5`; индикаторы пересчитываются независимо на этом подмножестве.

Потоки рассчитываются отдельно для каждого сочетания `symbol × session_class`. Состояние переносится через календарные даты только внутри той же сессионной группы. Данные УДС, основной сессии, ВДС и ДСВД не смешиваются.

## 2. Формулы и warm-up

Формулы сохранены совместимыми с ранее проверенным PROJECT ALPHA Indicators Engine:

| Индикатор | Формула / метод | Первый валидный индекс |
|---|---|---:|
| EMA20 | SMA seed, затем EMA, α=2/(20+1) | 20-й бар |
| EMA50 | SMA seed, затем EMA, α=2/(50+1) | 50-й бар |
| RSI14 | Wilder smoothing по 14 close-to-close изменениям | 15-й бар |
| ATR14 | Wilder smoothing; TR использует previous close; seed по TR баров 2–15 | 15-й бар |
| ATR% | ATR14 / Close × 100 | вместе с ATR14 |
| Momentum10 | Close[t] − Close[t−10] | 11-й бар |

Все периоды считаются в **наблюдаемых барах**. Поэтому Momentum10 может охватывать больше 50 минут, если между наблюдениями были временные разрывы. В v0.8 это не исправляется искусственными свечами или forward-fill; фактическое elapsed time записывается отдельно.

Комплексный флаг `indicator_ready=Y` устанавливается после прогрева EMA50, то есть с 50-го бара соответствующего потока. При 39 инструментах и четырёх классах сессий ожидается 156 потоков; при наличии не менее 50 баров в каждом потоке ожидается 49 warm-up строк на поток.

## 3. Важная семантика времени

`elapsed_minutes` отражает фактическое календарное время между последовательными наблюдениями внутри одного `symbol × session_class` потока.

Переход на другую календарную дату помечается отдельным флагом `*_calendar_date_transition_v08=Y`. Междневной перерыв **не** переводится в количество пропущенных внутридневных M5-слотов.

`*_same_date_skipped_5m_slots_v08` рассчитывается только в пределах одной календарной даты. Для strict stream дополнительно указывается число observed M5-строк, пропущенных strict-подвыборкой между двумя strict наблюдениями.

## 4. Установка и запуск

1. Скопируй ZIP в `C:\New\TradingRobot`.
2. Распакуй его в `C:\New\TradingRobot\_PROJECT_ALPHA_CORE39_INDICATORS_ENGINE_V08`.
3. Запусти PowerShell:

```powershell
$Zip = "C:\New\TradingRobot\PROJECT_ALPHA_CORE39_INDICATORS_ENGINE_V08.zip"
$Extract = "C:\New\TradingRobot\_PROJECT_ALPHA_CORE39_INDICATORS_ENGINE_V08"
Expand-Archive -LiteralPath $Zip -DestinationPath $Extract -Force
$Runner = Get-ChildItem $Extract -Filter "RUN_CORE39_INDICATORS_ENGINE_V08.ps1" -File -Recurse | Select-Object -First 1
if (-not $Runner) { throw "Runner not found" }
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$($Runner.FullName)"
$RunExitCode = $LASTEXITCODE
if ($RunExitCode -ne 0) { throw "CORE39 INDICATORS V08 FAILED: $RunExitCode" }
Write-Host "V08 COMPLETED SUCCESSFULLY" -ForegroundColor Green
```

Используется `py -3.15`. Пакет написан на стандартной библиотеке Python и не требует установки NumPy/pandas, хотя эти версии уже установлены в локальном окружении пользователя.

## 5. Входные файлы

Ожидаются:

```text
C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_m5_activity_aware_review_v07\core39_m5_observed_continuous_all_v07.csv
C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_m5_activity_aware_review_v07\core39_m5_activity_review_meta_v07.json
```

Контрольный input total — 590,081 observed continuous-session M5 rows; из них 510,966 с `m1_count=5` и 79,115 с `m1_count=1..4`.

## 6. Результаты

Каталог:

```text
TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_indicators_engine_v08
```

Файлы:

- `core39_m5_indicators_observed_and_strict_v08.csv` — одна выходная строка на каждую из 590,081 входных observed continuous M5 строк; содержит оба независимых набора индикаторов.
- `core39_indicator_summary_by_symbol_session_v08.csv` — сводка по 39 × 4 потокам.
- `core39_indicators_meta_v08.json` — параметры, контрольные количества, хеш источника и safety flags.
- `PROJECT_ALPHA_INDICATORS_METHOD_V08.md` — краткое описание метода.

Если выходной каталог уже существует, движок останавливается и не перезаписывает результаты. Сохрани старый каталог под другим именем, прежде чем проводить повторный прогон.

## 7. Контрольные ожидания по фактическому v0.7 ZIP

- Observed source/output rows: 590,081.
- Observed M1 5/5 rows: 510,966.
- Observed M1 1–4/5 rows: 79,115.
- Observed indicator-ready rows: 582,437.
- Strict 5/5 indicator-ready rows: 503,322.
- Symbol × session streams: 156.
- Input SHA256 unchanged: True.

Контрольные значения рассчитаны исходя из 49 warm-up баров в каждом из 156 потоков; локальный Runner и независимый QA должны подтвердить их по фактическим CSV.

## 8. QA и ограничения

Runner последовательно запускает:

1. основной self-test;
2. расчёт на локальном CORE39 M5;
3. независимый QA self-test;
4. независимую повторную математическую проверку каждого значения индикатора, однозначного соответствия input/output и summary.

QA отдельно проверяет отсутствие смешения сессий, корректную обработку переходов между календарными датами и отсутствие strict-значений на строках с `m1_count=1..4`.

Это **исследовательский слой индикаторов**, не BUY/SELL сигналы, не разрешение сканеру отправлять заявки и не подтверждение прибыльности. В v0.8 нет сетевых запросов, подключения QUIK, заявок, генерации свечей, интерполяции и forward-fill. Исходные M1/M5 и v0.7 результаты не изменяются.
