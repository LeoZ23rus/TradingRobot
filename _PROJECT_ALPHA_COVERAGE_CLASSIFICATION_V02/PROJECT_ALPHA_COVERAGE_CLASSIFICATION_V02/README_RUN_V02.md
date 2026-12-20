# PROJECT ALPHA — Coverage Classification v0.2

## Назначение

После CORE39 download и Coverage Audit v0.1 следующий этап — отделить неполные M5 на границах наблюдаемого дня от неполных внутренних M5, а внутридневные M1 gaps — от междневных переходов. Модуль не пытается угадать причину пропуска и не переводит данные в торговые сигналы.

## Состав пакета

- `Python/alpha_multistock_coverage_classify_v02.py` — основной read-only классификатор.
- `Python/alpha_multistock_coverage_classify_v02_quality.py` — независимая структурная QA выходных файлов.
- `PROJECT_ALPHA_COVERAGE_CLASSIFICATION_V02.md` — описание этапа и ограничений.
- `PROJECT_ALPHA_MASTER.md` — актуальный главный паспорт проекта, версия v2.5.

## Куда распаковать

Пример распаковки ZIP в PowerShell (путь к ZIP при необходимости поправьте):

```powershell
$Zip = "$env:USERPROFILE\Downloads\PROJECT_ALPHA_COVERAGE_CLASSIFICATION_V02.zip"
$PackageRoot = "C:\New\TradingRobot\_PROJECT_ALPHA_COVERAGE_CLASSIFICATION_V02"
Expand-Archive -LiteralPath $Zip -DestinationPath $PackageRoot
$Package = "$PackageRoot\PROJECT_ALPHA_COVERAGE_CLASSIFICATION_V02"
```

Скрипты запускаются непосредственно из `$Package`. Проектные архивы и сырые данные не копируются и не изменяются.

## Запуск PowerShell

```powershell
$Package = "C:\New\TradingRobot\_PROJECT_ALPHA_COVERAGE_CLASSIFICATION_V02"
$Main = "$Package\Python\alpha_multistock_coverage_classify_v02.py"
$QA = "$Package\Python\alpha_multistock_coverage_classify_v02_quality.py"

Write-Host "`n========== SELF-TEST: CLASSIFIER ==========" -ForegroundColor Cyan
py -3.15 $Main --self-test
if ($LASTEXITCODE -ne 0) { throw "Classifier self-test failed" }

Write-Host "`n========== CLASSIFICATION RUN ==========" -ForegroundColor Cyan
py -3.15 $Main
if ($LASTEXITCODE -ne 0) { throw "Coverage classification failed" }

Write-Host "`n========== SELF-TEST: INDEPENDENT QA ==========" -ForegroundColor Cyan
py -3.15 $QA --self-test
if ($LASTEXITCODE -ne 0) { throw "QA self-test failed" }

Write-Host "`n========== INDEPENDENT OUTPUT QA ==========" -ForegroundColor Cyan
py -3.15 $QA
if ($LASTEXITCODE -ne 0) { throw "Independent output QA failed" }
```

Если команда `py -3.15` не находит установленную версию, запустите команду через полный путь к `python.exe` вашей версии 3.15.2 или используйте `python`, предварительно проверив `python --version`.

## Входные файлы

По умолчанию читаются только:

`C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\coverage_audit_v01\alpha_multistock_partial_m5_v01.csv`

`...\alpha_multistock_m1_gaps_v01.csv`

`...\alpha_multistock_daily_coverage_v01.csv`

Ожидается, что структура CSV соответствует уже проверенным пользователем полям, включая `edge_position`, `bar_quality`, `gap_scope`, `missing_minute_slots_observed`, `first_m1` и `last_m1`.

## Выходные файлы

Результат записывается в новую папку:

`C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\coverage_classification_v02`

Туда попадают breakdown-таблицы по partial M5 и M1 gaps, подробные классифицированные записи, очередь для ручного просмотра до 500 самых длинных внутридневных разрывов, профиль первых/последних M1 по дням, отчёт Markdown и JSON metadata с SHA256 входных файлов.

Повторный запуск не перезаписывает непустую папку. Для нового запуска укажите отдельный `--output-dir`.

## Интерпретация

- `FIRST_M5_OF_DAY` и `LAST_M5_OF_DAY` — кандидаты на пограничные интервалы. Требуется сопоставление с календарём и расписанием торгов MOEX.
- `INTERIOR_M5_BUCKET` — внутренняя неполная свеча, требующая анализа. Это не автоматическое доказательство ошибки поставщика данных.
- `SAME_DATE` — внутридневной разрыв; он классифицируется по числу отсутствующих M1 timestamp slots.
- `CROSS_DATE` — переход между датами/сессиями; не смешивается с внутридневной статистикой.
- Наличие разрыва в исторических свечах не устанавливает, были ли в этот интервал сделки. Возможны отсутствие сделок, пауза/особенность сессии или потеря данных.

Не использовать forward-fill/interpolation и не создавать синтетические M1/M5. До прохождения дальнейшего session-aware review неполные и неразобранные интервалы не считать signal-eligible.

## Безопасность

Скрипты используют только стандартную библиотеку Python. Нет сетевых запросов, подключения к QUIK, отправки заявок, изменения исходных CSV, истории или индикаторов. Создаётся только новая output-папка.
