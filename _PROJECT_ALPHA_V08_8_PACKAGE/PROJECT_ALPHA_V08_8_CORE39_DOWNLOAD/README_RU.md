# PROJECT ALPHA v2.5 — CORE 39 history download and QA

## Текущий подтверждённый статус

23 ноября 2026 года GAZP прошёл все этапы пилота:

- 75 961 M1; 15 296 M5; 15 114 complete/decision-eligible; 182 incomplete/non-eligible.
- Independent history quality: PASS.
- Coverage Audit: PASS; 182 partial M5 bars and 196 timestamp gaps classified. Gaps remain explicit review data, not automatically treated as feed defects.
- Session-Aware v0.2.1: PASS; 15 296 overlay rows, 15 114 decision-eligible.
- Session Indicators v0.2.1: 15 114 eligible rows, 15 065 indicator-ready, 49 warm-up, 182 non-eligible.
- Independent Session Indicators QA v0.2.1: PASS, 0 errors.

## Что делает скрипт

`CORE39_HISTORY_DOWNLOAD_AND_QA.ps1`:

1. Читает 39 CORE symbols из локального `alpha_moex_signal_scan_watchlist_v03.csv`, без вручную заданного списка.
2. Проверяет, что GAZP checkpoint состоит из 152 уже сохранённых страниц.
3. Запускает existing history engine для полного набора 39 тикеров. GAZP должен использовать готовый checkpoint, остальные 38 будут скачаны с постраничным checkpoint/resume.
4. Создаёт резервную копию трёх уже проверенных GAZP CSV в `C:\New\TradingRobot\_backup_core39_history_<timestamp>`, затем включает GAZP в агрегированные combined CSV и metadata, чтобы набор был цельным.
5. Выполняет independent history quality audit для всех 39.
6. Сохраняет полные логи в `TradingRobotData\alpha_multistock_history_v01\20260825_20261122\logs`.

Скрипт не запускает Coverage Audit/Session-Aware/Session Indicators — эти этапы будут выполнены отдельным контролируемым шагом после подтверждения всех M1/M5 источников.

## Установка и запуск

Скопировать `PROJECT_ALPHA_MASTER.md` из пакета в `C:\New\TradingRobot\PROJECT_ALPHA_MASTER.md`, сохранив текущую копию под отдельным именем. Сам PS1 можно запускать прямо из распакованной папки.

Открыть обычный PowerShell (не требуется запуск от администратора), выполнить:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
& "C:\New\TradingRobot\_PROJECT_ALPHA_V08_8_PACKAGE\PROJECT_ALPHA_V08_8_CORE39_DOWNLOAD\CORE39_HISTORY_DOWNLOAD_AND_QA.ps1"
```

Перед запуском ZIP нужно распаковать так, чтобы структура была:
`C:\New\TradingRobot\_PROJECT_ALPHA_V08_8_PACKAGE\PROJECT_ALPHA_V08_8_CORE39_DOWNLOAD\...`

## Повторный запуск после прерывания

Если процесс прерван или MOEX временно недоступен, не удалять `raw_m1_pages`. Запустить тот же PS1 повторно. History engine проверяет непрерывность page offsets и использует законченные checkpoints. Не запускайте одновременно две копии этого скрипта.

## Ограничения

- MOEX ISS full history download — многостраничный процесс; при 0.5 секунды между страницами 38 оставшихся акций потребуют заметного времени. Фактическое время зависит от числа свечей, сетевой задержки и retry.
- Probe 39/39 проверил только первую страницу на каждый SECID; полный проход и независимый QA всё ещё обязательны.
- Успешный history QA подтверждает целостность данных и математические расчёты, но не прибыльность стратегии и не разрешает торговлю.
- После истории для всех 39 обязательно провести Coverage Audit → Session-Aware v0.2.1 → Session Indicators v0.2.1 → независимый QA. Только после этого разрешается строить обновлённый динамический scan dataset.
- Реальные заявки отключены.
