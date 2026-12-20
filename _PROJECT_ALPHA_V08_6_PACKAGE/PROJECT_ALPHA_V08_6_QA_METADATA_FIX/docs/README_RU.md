# PROJECT ALPHA — GAZP final QA metadata fix v2.3

## Что произошло

Локальная обработка GAZP успешно прошла:
- independent M1→M5 history QA: PASS;
- Coverage Audit: PASS;
- Session-Aware v0.2.1: 15,296 overlay rows;
- Session Indicators v0.2.1: 15,114 eligible; 15,065 ready; 49 warm-up.

Финальный независимый индикаторный QA остановился из-за дефекта самого QA-скрипта: он искал `alpha_session_aware_meta_v02.json` и версию `0.2`, но producer v0.2.1 формирует `alpha_session_aware_meta_v021.json` и version `0.2.1`.

## Установка

Скопировать `Python/alpha_moex_session_indicators_v021_quality.py` в `C:\New\TradingRobot\Python` с заменой старой QA-версии. Скрипт Session-Aware не требуется запускать заново. Второй файл в этом пакете содержит только исправленную строку имени metadata в генерируемом отчёте — его можно установить при следующем полном прогоне, но текущему финальному QA он не нужен.

## Команды

```powershell
$Root = "C:\New\TradingRobot"
$Fix = "$Root\_PROJECT_ALPHA_V08_6_QA_METADATA_FIX"
Copy-Item "$Fix\Python\alpha_moex_session_indicators_v021_quality.py" "$Root\Python" -Force

python "$Root\Python\alpha_moex_session_indicators_v021_quality.py" --self-test
python "$Root\Python\alpha_moex_session_indicators_v021_quality.py" --date-key 20260825_20261122 --symbols GAZP
```

Не запускать снова `GAZP_POST_DOWNLOAD_QA_SESSION_PIPELINE.ps1`: он предназначен для первого запуска и корректно отказывается перезаписывать уже созданные output-папки. Здесь требуется только финальный независимый QA.

Не удалять и не перезаписывать `raw_m1`, `m5`, `indicators`, `coverage_audit_v01/session_aware_v021` и `coverage_audit_v01/session_indicators_v021`. Источники read-only.

К оставшимся 38 CORE переходить только после `STATUS: SESSION-AWARE INDICATORS VALIDATION PASSED`.
