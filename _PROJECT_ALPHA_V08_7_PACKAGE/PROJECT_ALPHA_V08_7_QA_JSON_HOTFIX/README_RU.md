# PROJECT ALPHA — QA JSON hotfix v2.4

## Причина

После исправления контракта имени/версии metadata локальный независимый QA GAZP остановился с `NameError: name 'json' is not defined`. В QA-валидаторе вызывался `json.loads`, но модуль `json` не импортировался.

## Что исправлено

- Добавлен `import json`.
- Объединены две одноимённые функции `run_self_test()` (ранее вторая затеняла первую).
- В единственный self-test включены формульные проверки EMA20/EMA50/RSI14/ATR14/Momentum10, границы прогрева, проверка разрешений торговых фаз и реальный JSON encode/decode round-trip.
- Сохранён metadata contract v0.2.1:
  - `alpha_session_aware_meta_v021.json`, `version=0.2.1`, `dataset`;
  - `alpha_session_indicators_meta_v021.json`, `version=0.2.1`, `date_key`.

## Установка на Windows

Скопировать только `Python/alpha_moex_session_indicators_v021_quality.py` в `C:\New\TradingRobot\Python` с заменой. Перед заменой создать резервную копию.

```powershell
$Root = "C:\New\TradingRobot"
$Package = "$Root\_PROJECT_ALPHA_V08_7_QA_JSON_HOTFIX"
$Fix = "$Package\PROJECT_ALPHA_V08_7_QA_JSON_HOTFIX"
$Qa = "$Root\Python\alpha_moex_session_indicators_v021_quality.py"

Copy-Item $Qa "$Qa.before_json_hotfix" -Force
Copy-Item "$Fix\Python\alpha_moex_session_indicators_v021_quality.py" $Qa -Force

python $Qa --self-test
if ($LASTEXITCODE -ne 0) { throw "QA self-test failed" }

python $Qa --date-key 20260825_20261122 --symbols GAZP
if ($LASTEXITCODE -ne 0) { throw "Final GAZP QA failed" }
```

**Не запускать заново:** history download, Coverage Audit, Session-Aware overlay, Session Indicators. Эти результаты уже существуют. Повторяется только независимый QA.

Не переходить к остальным 38 CORE до сообщения `STATUS: SESSION-AWARE INDICATORS VALIDATION PASSED`.

## Проверка сборки

В среде сборки пройдены `python -m py_compile` и `--self-test`. Фактические локальные метаданные и CSV повторно проверяются только на ПК пользователя.
