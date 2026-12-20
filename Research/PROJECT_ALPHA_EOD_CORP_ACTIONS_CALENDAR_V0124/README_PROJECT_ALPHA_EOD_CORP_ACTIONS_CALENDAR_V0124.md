# PROJECT ALPHA — EOD Corporate Actions & Calendar v0.1.2.4

## Что исправлено после реального probe v0.1.2.3

В пользовательском live probe v0.1.2.3 календарный запрос к `/iss/calendars.json` получил HTTP 200 с `Content-Type: text/html`. Это не JSON-календарь и не успешный результат. Причина — неверно выбран путь.

Официальное руководство MOEX описывает фондовый календарь на `https://iss.moex.com/iss/calendars/stock` с полями `tradedate`, `is_traded`, `trade_session_date`, `reason`, `updatetime`. v0.1.2.4 запрашивает JSON-представление по публичному адресу:

`https://iss.moex.com/iss/calendars/stock.json?show_all_days=1&iss.only=off_days&from=...&till=...`

Контрольный пример из документации: для 2025-03-01 ожидаются `is_traded=1`, `trade_session_date=2025-03-03`, `reason=W`. **Новый URL ещё не проверен на компьютере пользователя; PASS будет только после live probe с JSON + `off_days` + точным совпадением sample.**

Официальные источники:
- MOEX machine-readable calendar manual: https://www.moex.com/files/4qa0v882mt8xp7erfzs3bcjwxn
- MOEX AlgoPack calendar reference: https://moexalgo.github.io/docs/description/calendar-iss/

## Другие источники и решения

- Splits: контроль GMKN 1:100 от 08.04.2024 подтверждён в реальном probe.
- Dividends: для SBER найдены пять candidate SECID, но явный блок `dividends` не вернулся. Без `FINAM_TRADE_API_TOKEN` Finam не вызывается; отсутствие выплат не утверждается.
- Changeover: MOEX вернул 639 строк; sample `TCSG → T` от 27.11.2024 подтверждён. Полнота единственного ответа не доказана.
- Исходные цены не корректируются, все новые слои остаются отдельно.

## Установка и тесты

Python 3.15.2; нужны `requests`, `pandas`, `truststore` (при отсутствии truststore остаётся системный CA store; TLS verification не отключается).

```powershell
$zip = Get-ChildItem "$env:USERPROFILE\Downloads" -Filter "PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0124*.zip" -File | Select-Object -First 1
Expand-Archive -LiteralPath $zip.FullName -DestinationPath "C:\New\TradingRobot\Research" -Force

python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0124\test_eod_corporate_actions_calendar_v0124.py"
```

Ожидаемый результат: `SYNTHETIC TESTS: 27/27 PASS`.

## Ограниченный live probe (только чтение)

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0124\alpha_eod_corporate_actions_calendar_v0124.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --from-date 2007-01-01 `
  --till-date 2026-12-05 `
  --probe-only `
  --timeout 12 `
  --output "C:\New\TradingRobot\TradingRobotData\eod_ca_probe_v0124"
```

Упаковать output:

```powershell
$out = "C:\New\TradingRobot\TradingRobotData\eod_ca_probe_v0124"
Compress-Archive -Path "$out\*" `
  -DestinationPath "$env:USERPROFILE\Desktop\PROJECT_ALPHA_EOD_CA_PROBE_V0124.zip" `
  -Force
```

В probe проверяются: публичный stock calendar, известный split GMKN, MOEX ISS dividends + опциональный Finam и single-response changeover. Полный сбор CORE39 пока не запускается.

## Необязательные токены

Токены не передавать в чат и не помещать в исходники/аргументы командной строки. В текущем PowerShell-сеансе можно локально установить:

```powershell
$env:MOEX_APIM_TOKEN = "ВАШ_MOEX_ALGOPACK_TOKEN"
$env:FINAM_TRADE_API_TOKEN = "ВАШ_FINAM_TRADE_API_TOKEN"
```

Без MOEX token public ISS route всё равно проверяется первым; APIM — optional fallback. Без Finam token дивиденды получают `AUTH_REQUIRED_TOKEN_NOT_SET`, не ноль. Finam date остаётся `finam_date`, без неподтверждённой трактовки как ex-date/record date.

## Ограничения

- Не изменяет исходные D1/M1/M5 файлы.
- Не выполняет price/volume adjustment.
- Не считает недоступный календарь или отсутствие найденного dividend block равным нулю.
- Не объявляет changeover single response полным реестром.
- Не подключается к QUIK и не отправляет заявки.
- Только research/read-only.
