# PROJECT ALPHA — EOD Corporate Actions & Calendar v0.1.2.5

## Что показал реальный probe v0.1.2.4

В пользовательском probe получен результат 2/4: splits и changeover подтверждены; dividends пока unresolved; calendar получил `PUBLIC_ROUTE_UNAVAILABLE_APIM_AUTH_REQUIRED`, при этом `MOEX_APIM_TOKEN` отсутствовал.

Повторная проверка официальной документации выявила важную поправку: официальный stock calendar endpoint опубликован на **`https://apim.moex.com/iss/calendars/stock.json`**, а не на `https://iss.moex.com/iss/calendars/stock.json`. Доступ к AlgoPack API использует HTTP Bearer Auth. Поэтому без авторизованного токена календарь не может быть извлечён через этот источник. v0.1.2.5 больше не делает фиктивный «public ISS» запрос: без токена сразу записывает `AUTH_REQUIRED_TOKEN_NOT_SET`; с токеном идёт только на APIM host.

Официальные источники:
- Календарь MOEX: https://moexalgo.github.io/docs/description/calendar-iss/
- Аутентификация AlgoPack (Bearer): https://moexalgo.github.io/docs/api/algopack-api/

## Результаты v0.1.2.4, которые сохраняются

- Splits: `GMKN`, 2024-04-08, before=1, after=100 — подтверждено.
- Changeover: 639 записей в одном ответе; найдено `TCSG → T`, 2024-11-27. Полнота списка не доказана independent total/cursor.
- Dividends: SBER ISIN найден, пять candidate SECID проверены без явного dividends block. Это не доказательство отсутствия выплат. Finam без токена не вызывается.
- Calendar: официально token-gated APIM; текущий компьютерский probe не имел токена.

## Установка и тесты

```powershell
$zip = Get-ChildItem "$env:USERPROFILE\Downloads" -Filter "PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0125*.zip" -File | Select-Object -First 1
Expand-Archive -LiteralPath $zip.FullName -DestinationPath "C:\New\TradingRobot\Research" -Force

python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0125\test_eod_corporate_actions_calendar_v0125.py"
```

Expected: `SYNTHETIC TESTS: 29/29 PASS`.

## Локальная настройка MOEX AlgoPack token (только если он у тебя уже есть)

```powershell
$env:MOEX_APIM_TOKEN = "ВАШ_MOEX_ALGOPACK_TOKEN"
```

Не отправляй токен в чат, не сохраняй его в `.py`, `.ps1`, ZIP или логах. Если токена нет, не нужно повторять calendar probe — он будет корректно отмечен как `AUTH_REQUIRED_TOKEN_NOT_SET`.

## Probe

```powershell
$pkg = "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0125"
python "$pkg\alpha_eod_corporate_actions_calendar_v0125.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --from-date 2007-01-01 `
  --till-date 2026-12-05 `
  --probe-only `
  --timeout 12 `
  --output "C:\New\TradingRobot\TradingRobotData\eod_ca_probe_v0125"
```

## Далее без календарного токена — полный сбор splits и changeover

Сбор splits/changeover можно проводить независимо от official calendar и dividends. Без MOEX token календарь не делает HTTP-запрос и остаётся `AUTH_REQUIRED_TOKEN_NOT_SET`; отдельно сохраняется observed D1 date set, который **не является официальным MOEX календарём**. Команда ниже выполняет полный read-only ingest для инструментов, найденных во входном D1 файле, пропуская неподтверждённый dividend provider:

```powershell
$pkg = "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0125"
python "$pkg\alpha_eod_corporate_actions_calendar_v0125.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --from-date 2007-01-01 `
  --till-date 2026-12-05 `
  --skip-dividends `
  --timeout 12 `
  --output "C:\New\TradingRobot\TradingRobotData\eod_ca_full_v0125"
```

После запуска отдельно проверяются provider audit, список сплитов и changeover matches. Никакие price adjustments не выполняются.

No price/volume adjustment, no QUIK, no orders. Только read-only research.
