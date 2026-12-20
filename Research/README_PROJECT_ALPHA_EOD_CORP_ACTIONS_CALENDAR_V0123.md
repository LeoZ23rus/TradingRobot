# PROJECT ALPHA — EOD Corporate Actions & Calendar v0.1.2.3

## Что исправлено по результатам реального запуска v0.1.2.2

1. Календарь: ранее тестировался `.../calendars/stock.json` на публичном ISS-хосте и APIM. APIM вернул 401, публичный stock-specific path — HTML. Теперь первым тестируется документированный общий публичный метод `/iss/calendars.json`, который содержит `off_days` и поля `stock_workday`, `stock_trade_session_date`, `stock_reason`. APIM остаётся fallback только при `MOEX_APIM_TOKEN`.
2. Дробления: GMKN 1→100 от 08.04.2024 подтверждено; полный сбор по 39 тикерам остаётся в full mode.
3. Дивиденды: публичный MOEX ISS не вернул явный `dividends` block для пяти SECID Сбербанка. Добавлен необязательный Finam Trade API `GetPastDividends`, он требует отдельный API token. Это не пакет `finam-export`.
4. Changeover: первая выдача дала 639 строк; следующий offset повторил тот же ответ. Теперь только один `start=0` запрос и локальная фильтрация дат; отчёт честно указывает, что completeness ограничена single response и отдельный server total не подтверждён.

## Установка и тесты

Python 3.15.2; нужны уже установленные `requests`, `pandas`, `truststore` (при отсутствии truststore остаётся системный CA store Python; проверка сертификатов не отключается).

```powershell
$zip = Get-ChildItem "$env:USERPROFILE\Downloads" -Filter "PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0123*.zip" -File | Select-Object -First 1
Expand-Archive -LiteralPath $zip.FullName -DestinationPath "C:\New\TradingRobot\Research" -Force

python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0123\test_eod_corporate_actions_calendar_v0123.py"
```

Ожидаемый результат: `SYNTHETIC TESTS: 26/26 PASS`.

## Ограниченная проверка четырёх endpoint

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0123\alpha_eod_corporate_actions_calendar_v0123.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --from-date 2007-01-01 `
  --till-date 2026-12-05 `
  --probe-only `
  --timeout 12 `
  --output "C:\New\TradingRobot\TradingRobotData\eod_ca_probe_v0123"
```

В probe-only:
- запускается календарь public ISS, затем APIM только при токене;
- проверяется известное дробление GMKN;
- проверяются MOEX ISS dividends и, при наличии, Finam Trade API;
- проверяется TCSG→T в одном changeover ответе;
- не производится полная загрузка 39 тикеров, коррекция цены или изменение исходных CSV.

## Необязательные токены

Не передавать токены в чат и не помещать их в исходники/аргументы командной строки. В PowerShell текущего окна можно временно задать:

```powershell
$env:MOEX_APIM_TOKEN = "ВАШ_MOEX_ALGOPACK_TOKEN"
$env:FINAM_TRADE_API_TOKEN = "ВАШ_FINAM_TRADE_API_TOKEN"
```

Обе переменные необязательны:
- без `MOEX_APIM_TOKEN` загрузчик всё равно сначала проверит публичный общий календарный маршрут;
- без `FINAM_TRADE_API_TOKEN` Finam dividends получат статус `AUTH_REQUIRED_TOKEN_NOT_SET`, а не ложное утверждение об отсутствии дивидендов.

Finam Trade API: `POST /v1/sessions` для получения JWT и `GET /v1/past-dividends` для исторических выплат. Формат symbol по документации — `ticker@mic`, здесь используется `SBER@MISX` и аналогично по CORE39.

Дата Finam сохраняется как `finam_date`. Она не назначается автоматически как ex-date или record date.

## Полный сбор

Только после успешного probe (либо отдельного решения продолжать с `AUTH_REQUIRED` календаря):

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0123\alpha_eod_corporate_actions_calendar_v0123.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --anomalies "C:\New\TradingRobot\TradingRobotData\eod_research_v01\moex_d1_anomaly_events_v01.csv" `
  --from-date 2007-01-01 `
  --till-date 2026-12-05 `
  --output "C:\New\TradingRobot\TradingRobotData\eod_corporate_actions_calendar_v0123"
```

Full mode:
- получает MOEX stock calendar по годам;
- получает splits по каждому SECID CORE39;
- запрашивает MOEX ISS dividends (явный блок только) и Finam Trade API, если задан token;
- загружает один global changeover response и отмечает границы его полноты;
- строит сопоставления с наблюдаемыми датами и аномалиями.

## Запреты и ограничения

- Не меняет исходную `moex_iss_d1.csv` и CORE39 M1/M5.
- Не выполняет price/volume adjustment.
- Не считает неизвестный календарь или не найденные дивиденды равными нулю.
- Не заявляет, что single-response changeover — независимо доказанный полный реестр.
- Не подключается к QUIK, не читает брокерские счета и не отправляет заявки.
- Все результаты остаются research-only.
