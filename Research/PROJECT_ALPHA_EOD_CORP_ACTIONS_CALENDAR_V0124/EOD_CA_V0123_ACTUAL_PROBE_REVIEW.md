# PROJECT ALPHA — EOD CA v0.1.2.3: разбор фактического probe

**Дата запуска:** 06.12.2026, 16:03:31 UTC  
**Результат:** `PARTIAL_ENDPOINT_RESULTS_REVIEW_REQUIRED`, 2/4 проверки подтверждены.  
**Режим:** read-only; цены не корректировались; QUIK не подключался; заявки не отправлялись.

## Фактические результаты

| Endpoint | Статус | Фактическое наблюдение |
|---|---|---|
| Календарь | `PUBLIC_ROUTE_UNAVAILABLE_APIM_AUTH_REQUIRED` | HTTP 200, но `Content-Type: text/html`; `/iss/calendars.json` — неправильный маршрут для фондового календаря |
| Сплиты | `PASS` | `GMKN`, 2024-04-08, `before=1`, `after=100`, контроль совпал |
| Дивиденды | `MOEX_ISS_NO_ROWS_FINAM_TOKEN_REQUIRED` | ISIN SBER найден; опрошены пять SECID, явного блока `dividends` нет; Finam не запрашивался без token |
| Changeover | `PASS` | 639 строк одним ответом; найден `TCSG → T`, 2024-11-27; total/полнота не подтверждены независимо |

## Исправление календарного маршрута

В v0.1.2.3 код использовал `https://iss.moex.com/iss/calendars.json`. MOEX machine-readable calendar manual документирует отдельный stock endpoint `https://iss.moex.com/iss/calendars/stock` и поля `tradedate`, `is_traded`, `trade_session_date`, `reason`, `updatetime`. Для ответа JSON в v0.1.2.4 используется URL `https://iss.moex.com/iss/calendars/stock.json`. Это корректировка маршрута по официальной спецификации; **успех нового URL пока не подтверждён live-запуском**.

Для контрольной даты 2025-03-01 документация приводит `is_traded=1`, `trade_session_date=2025-03-03`, `reason=W`. Это sample check в новом probe.

Источники:
- MOEX machine-readable calendar manual: https://www.moex.com/files/4qa0v882mt8xp7erfzs3bcjwxn (раздел «Фондовый рынок», endpoint `/iss/calendars/stock`, строки данных для 2025-03-01).
- MOEX AlgoPack calendar reference: https://moexalgo.github.io/docs/description/calendar-iss/ (stock calendar resource `/iss/calendars/stock.json`; APIM route requires bearer authentication).

## Решения

1. Не использовать HTTP 200 как признак успеха без JSON content type и ожидаемого `off_days` block.
2. Исправить только публичный календарный path и schema validation; повторно проверить sample 2025-03-01.
3. Не объявлять дивиденды отсутствующими; без Finam token статус остаётся `AUTH_REQUIRED_TOKEN_NOT_SET`.
4. Разрешить splits/changeover ingest только с сохранением provider audit и без adjusted-price output.
5. Changeover 639 строк остаётся ограниченным single-response результатом, а не доказанным полным реестром.
6. Исходные D1/M1/M5 OHLCV не менять; price/volume adjustment, QUIK и заявки выключены.
