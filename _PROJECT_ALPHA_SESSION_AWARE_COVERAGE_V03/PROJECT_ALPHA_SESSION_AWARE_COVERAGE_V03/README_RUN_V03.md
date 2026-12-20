# PROJECT ALPHA — Session-Aware Coverage v0.3

## Назначение
Добавить официальное расписание и календарь MOEX 2026 к уже рассчитанным деталям Coverage Classification v0.2.

Пакет:
- не скачивает данные;
- не подключается к QUIK;
- не отправляет заявки;
- не изменяет исходные CSV v0.2;
- не создаёт и не заполняет свечи;
- сохраняет все результаты отдельно в `coverage_session_aware_v03`.

## Что делает v0.3
1. Строит календарь 25.08.2026–22.11.2026: 90 календарных дней, 86 дат сессий, 4 закрытых выходных даты.
2. Учитывает активные weekend DSVS, закрытые 12–13.09 и 24–25.10, а также праздничную DSVS 04.11.2026.
3. Присваивает weekend DSVS следующую биржевую торговую дату (понедельник); 04.11 присваивает 05.11.
4. Разделяет будние opening/closing auction, обычные сессионные окна и выходные DSVS.
5. Создаёт отдельную review queue для разрывов внутри активной сессии с пятью и более отсутствующими M1-слотами.
6. Независимый QA сверяет row counts, классификации, календарные даты и SHA256 исходных файлов.

## Содержимое
- `Python/alpha_multistock_session_aware_coverage_v03.py` — основной классификатор.
- `Python/alpha_multistock_session_aware_coverage_v03_quality.py` — независимый QA.
- `RUN_SESSION_AWARE_V03.ps1` — запуск всех этапов.
- `PROJECT_ALPHA_MASTER.md` — главный паспорт проекта v2.7.
- `Docs/CORE39_SESSION_AWARE_FINDINGS_V01.md` — аналитический отчёт по полученному архиву.
- `README_RUN_V03.md` — эта инструкция.

## Установка и запуск
Скопируй ZIP в `C:\New\TradingRobot`, затем выполни:

```powershell
$Zip = "C:\New\TradingRobot\PROJECT_ALPHA_SESSION_AWARE_COVERAGE_V03.zip"
$Extract = "C:\New\TradingRobot\_PROJECT_ALPHA_SESSION_AWARE_COVERAGE_V03"

Expand-Archive -LiteralPath $Zip -DestinationPath $Extract -Force

$Runner = Get-ChildItem $Extract -Filter "RUN_SESSION_AWARE_V03.ps1" -File -Recurse |
    Select-Object -First 1

if (-not $Runner) { throw "RUN_SESSION_AWARE_V03.ps1 not found" }

& $Runner.FullName
```

История по умолчанию ожидается здесь:
`C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122`

Входная папка:
`coverage_classification_v02`

Выходная папка:
`coverage_session_aware_v03`

Если история находится в другом месте — передай `-HistoryDir` в runner (по умолчанию используется путь выше):
```powershell
& $Runner.FullName -HistoryDir "C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122"
```

## Ожидаемые ключевые итоги на текущем CORE39 archive
- Partial M5: 84,886.
- M1 gap records: 98,291.
- Gap classes:
  - active session no M1 bar: 91,078;
  - within weekday closing auction: 3,828;
  - crosses closing auction and active window: 70;
  - cross-date session transitions: 3,315.
- Review queue: 500 top records among active-session gaps with at least five missing M1 slots.
- Source SHA256 unchanged: `True`.

Полные ожидаемые числа частичных M5 приведены в главном паспорте и findings report.

## Интерпретация
`ACTIVE_SESSION_NO_M1_BAR` означает, что в интервале, относящемся к запланированному активному окну торгов, отсутствует M1 запись. Это **не** доказывает потерю данных: причина остаётся неопределённой без сделок/котировок или независимого источника.

`PASS` в QA — проверка структуры, календарной классификации, количества записей и неизменности входов. Это не подтверждение прибыльности, качества исполнения или торгового допуска.

## Источники календаря и времени
Официальные страницы MOEX указаны в `Docs/CORE39_SESSION_AWARE_FINDINGS_V01.md` и в `README_SESSION_AWARE_V03.md`, формируемом выходным скриптом.
