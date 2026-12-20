# PROJECT ALPHA — EOD Source Semantics & SECID Lineage v0.1.2.8

## Назначение

Read-only QA модуль для установления раздельной семантики D1 `OHLC`, `VOLUME`, `VALUE` вокруг пяти подтверждённых сплитов/консолидаций и обогащения 17 MOEX `changeover` связей CORE39.

## Основное обнаружение

Для пяти проверенных корпоративных событий в фактической D1 выборке:
- OHLC до события уже находится в post-action цене;
- `VOLUME` до события отражает объём в старых акциях;
- исторический factor для перевода в post-action share units равен `after_shares / before_shares`;
- `VALUE` оставляется без изменений.

Это ограничено пятью проверенными действиями. Полный split/corporate-action register для CORE39 не доказан; adjustment preview и backtest не одобрены.

## 17 SECID edges

17 записей включают 15 уникальных visible old SECID labels. IRAO-003D/004D повторяются в 2008 и 2013; это может быть повторное использование строки кода для отдельных generations issue. Все price splice decisions закрыты.

## Установка / проверка

Текущие Python зависимости — `pandas`.

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_SOURCE_SEMANTICS_LINEAGE_V0128\test_source_semantics_lineage_v0128.py"
```

Ожидается `17/17 PASS`.

## Запуск на исходном MOEX D1

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_SOURCE_SEMANTICS_LINEAGE_V0128\alpha_eod_source_semantics_lineage_v0128.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --output "C:\New\TradingRobot\TradingRobotData\eod_source_semantics_lineage_v0128"
```

Скрипт по умолчанию проверяет SHA-256 входа. Если исходный CSV обновился, скрипт останавливается; новый файл нельзя подменять без отдельного review. Флаг `--allow-input-hash-mismatch` применяй только после ручной проверки изменения набора.

Полный экспериментальный файл с пересчитанным volume можно создать только с явным флагом `--write-experimental-volume-preview`. Он будет промаркирован `NOT_APPROVED_FOR_BACKTEST`; для штатной работы это не требуется.

## Выходы

- `split_price_volume_semantics_v0128.csv` — пять сводных доказательств.
- `historical_volume_factor_registry_v0128.csv` — пять экспериментальных факторов объёма.
- `split_price_volume_validation_bands_v0128.csv` — шесть баров до и шесть после каждого события.
- `security_id_lineage_enrichment_v0128.csv` — все 17 обогащённых связей, источники, пропуски и splice gate.
- `security_id_code_reuse_audit_v0128.csv` — повторные visible SECID labels.
- `source_semantics_summary_v0128.json` — машинная сводка; `core39_all_symbol_price_volume_scale_scan_v0128.csv`, `core39_scale_outlier_event_groups_v0128.csv`, `core39_scale_scan_summary_v0128.json` — полный scan 39 инструментов.

Исходный D1 CSV никогда не перезаписывается. QUIK и торговые заявки не используются.


## Дополнение v0.1.2.8 — cross-sectional scale mismatch scan

Добавлен scan всех 39 инструментов: `vwap_over_close = (VALUE / VOLUME) / CLOSE`. Валидны только строки с положительными `VOLUME`, `VALUE`, `CLOSE`. Экстремальное расхождение определяется широким диагностическим правилом ratio < 0.5 или > 2.0. Выходы: per-symbol summary, группы аномалий и JSON summary. Этот скан ищет сильные несоответствия шкал OHLC и VOLUME; он не доказывает отсутствие корпоративных событий, при которых цены и объём были приведены согласованно. Сам по себе он не даёт разрешения на price/volume adjustment или backtest.
