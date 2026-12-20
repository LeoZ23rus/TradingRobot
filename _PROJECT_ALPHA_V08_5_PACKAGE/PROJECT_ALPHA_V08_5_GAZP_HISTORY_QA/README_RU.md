# PROJECT ALPHA — GAZP history QA / Session-Aware patch v0.2.1

## Что внутри
- `Python/alpha_moex_session_aware_v021.py` — копия Session-Aware v0.2 с отдельной папкой результатов и явным self-test 22.11.2026 = WEEKEND_DSWD.
- `Python/alpha_moex_session_indicators_v021.py` — исправлен валидатор session permission: поддерживает явное историческое M1 evidence от Session-Aware. Запись в отдельную папку.
- `Python/alpha_moex_session_indicators_v021_quality.py` — независимый QA, тот же строгий permission gate, `--self-test`.
- `GAZP_POST_DOWNLOAD_QA_SESSION_PIPELINE.ps1` — поэтапный QA runner (сначала проверяет, затем создаёт отдельные выходы; не перезаписывает старые каталоги).
- `PROJECT_ALPHA_MASTER_v2.2.md` — главный паспорт с фактическими результатами GAZP.
- `docs/GAZP_HISTORY_REVIEW_V2.2.md` — отчёт по пилоту и ограничениям.

## Этап 1. Независимая проверка сырой истории
Скопировать master в `C:\New\TradingRobot\PROJECT_ALPHA_MASTER.md` после сохранения текущей версии. Затем из PowerShell: `python C:\New\TradingRobot\Python\alpha_moex_multistock_history_v01_quality.py 20260825_20261122 GAZP`. Продолжать только при exit code 0 и `INDEPENDENT M1->M5 + INDICATOR VALIDATION PASSED`.

## Этап 2. Установка v0.2.1 без замены старых файлов
Скопировать три файла из папки `Python` в `C:\New\TradingRobot\Python`. Имена новые, старые скрипты не перезаписываются.

Перед запуском убедиться, что существуют `TradingRobotData\alpha_moex_instrument_master_v01.csv` и `TradingRobotData\alpha_moex_liquidity_calendar_v02.csv`.

Выполнить self-tests:
```powershell
python C:\New\TradingRobot\Python\alpha_moex_session_aware_v021.py --self-test
python C:\New\TradingRobot\Python\alpha_moex_session_indicators_v021_quality.py --self-test
```

Затем запускать отдельные stages в порядке из `GAZP_POST_DOWNLOAD_QA_SESSION_PIPELINE.ps1`, либо выполнить этот файл целиком из PowerShell. Скрипт прекращает работу при любой ошибке, не перезаписывает существующие выходные каталоги, не использует сеть/QUIK и не отправляет заявки (кроме ранее завершённой загрузки, quality/session stages локальные).

## Строгое условие
Пока GAZP не пройдёт независимый history QA, Session-Aware, Session-Aware Indicators v0.2.1 и их QA — не запускать full-history загрузку для всех 39 акций и не подавать первичные индикаторы в scanner.
