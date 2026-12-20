# PROJECT ALPHA — EOD Calendar & Corporate Actions v0.1

## Назначение

Read-only discovery stage перед action-adjusted EOD series и портфельным backtest. Собирает календарь фондового рынка MOEX, сырые split/consolidation events, кандидатный dividend endpoint и history смены тикеров. Не меняет исходные свечи, не вычисляет adjustment factors, не подключает QUIK и не отправляет заявки.

## Почему это следующий шаг

EOD Research Engine v0.1 локально завершён: 149 517 строк / 39 инструментов; независимый QA 20/20; синтетические тесты 4/4. Остаются 44 строки volume=0/value>0 и 5 873 строк с weekend market_date. Ценовая корректировка на корпоративные действия не применена. До backtest нужно подтвердить тип каждой даты и сверить ценовые разрывы с корпоративными событиями.

## Подключаемые источники

1. **MOEX stock calendar** — официальный машиночитаемый календарь: `https://iss.moex.com/iss/calendars/stock`. Документация описывает `from`, `till`, `show_all_days=1`, `iss.only=off_days`, поля `tradedate`, `is_traded`, `trade_session_date`, `reason`, `updatetime`. Запрашивается по годам. Код reason: H=holiday, W=additional weekend session, N=normal, T=transferred trading date.
2. **MOEX splits** — `/iss/statistics/engines/stock/splits/{SECID}.json`. Ответ сохраняется сырым; фактор не выводится автоматически до проверки полей.
3. **MOEX dividends candidate** — `/iss/securities/{SECID}/dividends.json`. Маршрут встречается в неофициальных примерах; код сохраняет его как кандидат и не считает verified без проверки фактической схемы.
4. **MOEX ticker changeover** — `/iss/history/engines/stock/markets/shares/securities/changeover.json`. Исторические маршруты ISS могут требовать подписку; ошибки и пустые ответы отражаются в аудите, не трактуются как отсутствие изменений.

TLS verification остаётся включённой. На Windows при установленном `truststore` используется системное хранилище сертификатов.

## Установка и запуск

```powershell
python -m pip install pandas requests truststore
```

Распаковать архив в `C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V01`.

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V01\alpha_eod_corporate_actions_calendar_v01.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --anomalies "C:\New\TradingRobot\TradingRobotData\eod_research_v01\moex_d1_anomaly_events_v01.csv" `
  --from-date 2007-01-01 `
  --till-date 2026-12-05 `
  --output "C:\New\TradingRobot\TradingRobotData\eod_corporate_actions_calendar_v01"
```

Если дополнительный dividend route или historical changeover откажет, можно отдельно отключить:
`--skip-dividends` или `--skip-changeover`.

## Выходы

- `moex_stock_calendar_v01.csv`
- `moex_stock_splits_raw_v01.csv`
- `moex_dividends_raw_candidate_v01.csv`
- `moex_security_changeover_raw_v01.csv`
- `moex_d1_calendar_join_audit_v01.csv`
- `moex_d1_calendar_join_summary_v01.csv`
- `moex_d1_anomaly_action_alignment_v01.csv`
- `corporate_action_provider_audit_v01.csv`
- `corporate_action_calendar_run_summary_v01.json`
- `PROJECT_ALPHA_EOD_CALENDAR_CORPORATE_ACTIONS_V01.md`

## QA and safeguards

- Original `market_date` is preserved. For weekend reason W, `trade_session_date` becomes a candidate mapping only; duplicate/colliding candidate keys are flagged, not merged.
- Missing calendar rows remain unknown; they are never coerced to a holiday.
- Raw split/dividend/changeover records are preserved; there is no adjustment to OHLC or volume.
- A date-proximity match between a price anomaly and an event is not causal attribution.
- No forward fill, interpolation or synthetic observations.
- Offline synthetic tests: 5/5 PASS.

## Official documentation

- MOEX machine-readable calendar: https://www.moex.com/files/4qa0v882mt8xp7erfzs3bcjwxn
- MOEX calendar API announcement: https://www.moex.com/n89023?nt=106
- MOEX ISS interface: https://www.moex.com/a8531
- MOEX ISS reference: https://iss.moex.com/iss/reference/

## Gate before adjusted prices

Inspect actual coverage and schemas, verify effective event dates and split factors from source documentation and independent examples, and test price/volume continuity. Only then create a separately versioned adjusted-price stream. Never overwrite `moex_iss_d1.csv`.
