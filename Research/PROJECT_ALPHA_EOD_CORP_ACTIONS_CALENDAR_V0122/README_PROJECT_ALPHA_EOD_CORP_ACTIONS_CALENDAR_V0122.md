# PROJECT ALPHA — EOD Corporate Actions & Calendar v0.1.2.2

## Назначение

Исправленная диагностическая/исследовательская версия для проверки календаря MOEX, дроблений, дивидендов и changeover по имеющейся MOEX D1 базе CORE39.

**Это не торговый модуль.** Не подключается к QUIK, не отправляет заявки, не изменяет исходные CSV и не корректирует цены/объёмы.

## Что исправлено после реального запуска v0.1.2.1

Фактические результаты предыдущего probe:

- Календарь APIM: HTTP 401 Unauthorized — требуется Bearer token.
- Публичный `iss.moex.com` fallback: HTTP 200, но `Content-Type: text/html`, не JSON.
- Splits GMKN: PASS, найдено 1 событие на 08.04.2024.
- Dividends SBER: JSON без явного блока `dividends`; ответ содержит только `description` и `boards`.
- Changeover: probe продолжал пагинацию до 827-й страницы и был остановлен внешним timeout (exit 124).

## Изменения v0.1.2.2

1. Календарь использует только документированный APIM route. Если `MOEX_APIM_TOKEN` отсутствует/неверен, статус будет `AUTH_REQUIRED`. Неподходящий HTML fallback больше не используется.
2. При отсутствии официального календаря сохраняется отдельная таблица наблюдаемых D1 дат `moex_d1_observed_trade_dates_v0122.csv`, помеченная `NOT_CONFIRMED`. Она не присваивает `W`, `T`, `H` или `N`.
3. Проверка дивидендов теперь сначала получает ISIN из security description, ищет SECID с тем же ISIN и проверяет явный блок `dividends` у текущего и найденных исторических SECID. Каждая запись хранит `source_secid` и `source_isin`.
4. Changeover больше не отправляет неподтверждённые `from/till` фильтры. Страницы скачиваются с `start/limit`, имеют жёсткий лимит и fingerprint-проверку повторов; нужный интервал `action_date` применяется локально.
5. Probe ограничен максимум 10 страницами changeover. Никакой бесконечной пагинации в диагностическом режиме.
6. 19 синтетических тестов проверяют парсинг ISS, схемы, ISIN discovery helper, observed dates и остановку на повторяющейся странице.

## Установка

Твои предыдущие зависимости уже должны быть установлены: `requests`, `pandas`, `truststore`. Если чего-то нет:

```powershell
python -m pip install requests pandas truststore
```

TLS certificate verification остаётся включённой. Если Windows trust store нужен для Python, скрипт использует `truststore`.

## Запуск

Распакуй ZIP в `C:\New\TradingRobot\Research`, затем выполни тесты:

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0122\test_eod_corporate_actions_calendar_v0122.py"
```

Ожидаемый результат:

```text
SYNTHETIC TESTS: 19/19 PASS
```

Затем запусти ограниченный live probe:

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0122\alpha_eod_corporate_actions_calendar_v0122.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --from-date 2007-01-01 `
  --till-date 2026-12-05 `
  --probe-only `
  --timeout 12 `
  --output "C:\New\TradingRobot\TradingRobotData\eod_ca_probe_v0122"
```

Probe-only делает небольшое число запросов:
- 1 запрос календаря;
- 1 запрос дроблений GMKN;
- description + поиск SECID по ISIN + запросы dividends по найденным SECID (не более 25 кандидатов);
- не более 10 страниц changeover, с остановкой при повторении страницы.

## Если имеется токен MOEX AlgoPack

Не вставляй токен в скрипт или в чат. Установи его только в локальной PowerShell-сессии:

```powershell
$env:MOEX_APIM_TOKEN = "YOUR_TOKEN"
```

После этого повтори probe. Если токена нет, календарь честно останется `AUTH_REQUIRED`; остальной probe продолжится.

## Результаты

В `eod_ca_probe_v0122` появятся:
- `probe_endpoint_diagnostics_v0122.json`
- `PROJECT_ALPHA_EOD_CA_PROBE_V0122.md`

Для передачи результата можно заархивировать папку:

```powershell
$out = "C:\New\TradingRobot\TradingRobotData\eod_ca_probe_v0122"
Compress-Archive -Path "$out\*" -DestinationPath "$env:USERPROFILE\Desktop\PROJECT_ALPHA_EOD_CA_PROBE_V0122.zip" -Force
```

## Условия допуска к полной загрузке

Не запускай полный CORE39 сбор и не корректируй цены до просмотра live probe:
- дробление должно совпасть по дате, SECID и коэффициенту;
- дивиденды должны иметь явный блок, дату события и сумму;
- changeover должен иметь валидные `action_date`, `old_secid`, `new_secid`, а пагинация не должна повторять строки;
- отсутствие календарного токена не означает нулевые торговые дни — observed D1 dates остаются только вспомогательным рядом.

Исходная MOEX D1 (149 517 строк) и CORE39 M1/M5 остаются нетронутыми.
