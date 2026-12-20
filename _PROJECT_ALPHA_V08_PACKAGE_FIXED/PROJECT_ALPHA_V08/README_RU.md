# PROJECT ALPHA — пакет v0.8 (RU)

Пакет добавляет три связанных компонента:

1. `alpha_moex_universe_rank_v03.py` — формирует динамическую вселенную акций MOEX и ranked watchlist без фиксированного списка тикеров.
2. `alpha_moex_multistock_scanner_v02.py` — динамический сканер: читает SECID из ranked watchlist или явного списка и ранжирует пригодные текущие технические сетапы.
3. `alpha_news_price_event_study_v01.py` — исследует связь между новостными событиями и последующей реакцией цены/объёма, не приписывая корреляции причинность.

Все новые скрипты работают read-only относительно исходных данных. Сканер/новостной модуль не подключают QUIK и не отправляют заявки. Старые версии не удалять и не перезаписывать.

## Состав

- `scripts/` — новые Python-модули и копия главного паспорта.
- `tests/` — три synthetic QA скрипта.
- `docs/PROJECT_ALPHA_V08_STAGE.md` — отчёт и методология этапа.
- `PROJECT_ALPHA_MASTER.md` — главный паспорт проекта v1.7.
- `test_actual/` — небольшие результаты проверочного прогона на снимке данных из переданного ZIP; это не новый локальный запуск на ПК пользователя.

## 1. Установить пакет

Архив содержит верхнюю папку `PROJECT_ALPHA_V08`. После распаковки рабочая папка для QA — `$Package\PROJECT_ALPHA_V08`, а не `$Package`.

Для всех четырёх QA-тестов и новых модулей достаточно стандартной библиотеки Python; `pip`, `pandas`, `numpy` и пакет `tzdata` для этого этапа не требуются. Часовой пояс Москвы задан как фиксированный UTC+3, поэтому Windows не нужна внешняя база IANA time zones.

Распаковать ZIP в отдельную папку, запустить QA, затем скопировать новые скрипты и главный паспорт в текущий проект:

```powershell
$Root = "C:\New\TradingRobot"
$Package = "$Root\_PROJECT_ALPHA_V08_PACKAGE"
Expand-Archive -LiteralPath "$Root\PROJECT_ALPHA_V08_COMPLETE.zip" -DestinationPath $Package -Force

Set-Location "$Package\PROJECT_ALPHA_V08"
python .\tests\alpha_moex_universe_rank_v03_quality.py
python .\tests\alpha_moex_multistock_scanner_v02_quality.py
python .\tests\alpha_news_price_event_study_v01_quality.py
python .\scripts\alpha_moex_multistock_coverage_audit_v01.py --self-test

Copy-Item "$Package\PROJECT_ALPHA_V08\scripts\alpha_moex_universe_rank_v03.py" "$Root\Python\" -Force
Copy-Item "$Package\PROJECT_ALPHA_V08\scripts\alpha_moex_multistock_scanner_v02.py" "$Root\Python\" -Force
Copy-Item "$Package\PROJECT_ALPHA_V08\scripts\alpha_news_price_event_study_v01.py" "$Root\Python\" -Force
Copy-Item "$Package\PROJECT_ALPHA_V08\scripts\alpha_moex_multistock_coverage_audit_v01.py" "$Root\Python\" -Force
Copy-Item "$Package\PROJECT_ALPHA_V08\PROJECT_ALPHA_MASTER.md" "$Root\PROJECT_ALPHA_MASTER.md" -Force
```

Не заменяй `alpha_moex_multistock_scanner_v01.py`. v0.1 оставляем как историческую версию.

## 2. Пересчитать динамическую вселенную

```powershell
$Root = "C:\New\TradingRobot"
$Data = "$Root\TradingRobotData"
$RankOut = "$Data\alpha_moex_universe_rank_v03_20261123"

python "$Root\Python\alpha_moex_universe_rank_v03.py" `
  --universe "$Data\alpha_moex_market_universe_v02.csv" `
  --instrument-master "$Data\alpha_moex_instrument_master_v01.csv" `
  --liquidity "$Data\alpha_moex_liquidity_v02.csv" `
  --orderbook-watchlist "$Data\alpha_orderbook_universe_v03_watchlist.csv" `
  --output-dir $RankOut

$Watchlist = "$RankOut\alpha_moex_signal_scan_watchlist_v03.csv"
$Rows = Import-Csv -LiteralPath $Watchlist -Delimiter ';'
$CoreRows = @($Rows | Where-Object { $_.universe_tier -eq "CORE_LIQUIDITY" })
$ExpandedRows = @($Rows | Where-Object { $_.universe_tier -eq "EXPANDED_LIQUIDITY" })
$Symbols = @($Rows | Where-Object { $_.signal_scan_eligible -eq "True" } | Select-Object -ExpandProperty secid)

Write-Host "All scan candidates: $($Symbols.Count)"
Write-Host "Core: $($CoreRows.Count); expanded: $($ExpandedRows.Count)"
```

Число тикеров пересчитывается динамически. Не подставлять вручную список из пяти исходных бумаг. Если текущая таблица даст другой состав/число, использовать именно новый результат.

## 3. Построить историю для динамического списка (сначала CORE)

Чтобы не затронуть существующий архив `20260824_20261121`, для нового 90-дневного data build используется отдельный ключ `20260825_20261122`:

```powershell
$History = "$Data\alpha_multistock_history_v01\20260825_20261122"
$CoreSymbols = @($CoreRows | Select-Object -ExpandProperty secid)

if (Test-Path $History) {
    Write-Host "ОСТАНОВКА: новая папка уже существует, сначала проверь её содержимое: $History" -ForegroundColor Yellow
} else {
    python "$Root\Python\alpha_moex_multistock_history_v01.py" `
      --dry-run --symbols $CoreSymbols --board TQBR `
      --date-from 2026-08-25 --date-till 2026-11-22
}
```

Если dry-run показывает правильный список и новую папку, выполнить probe:

```powershell
python "$Root\Python\alpha_moex_multistock_history_v01.py" `
  --probe --symbols $CoreSymbols --board TQBR `
  --date-from 2026-08-25 --date-till 2026-11-22
```

Только если probe завершился `Successful symbols: N/N`, запускать сбор данных:

```powershell
python "$Root\Python\alpha_moex_multistock_history_v01.py" `
  --run --symbols $CoreSymbols --board TQBR `
  --date-from 2026-08-25 --date-till 2026-11-22
```

Ожидаемая задержка между MOEX запросами по умолчанию — 0,35 сек. Не отключать её ради ускорения. Скрипт сохраняет checkpoints; при прерывании следующий `--run` продолжает загрузку.

## 4. Добавить EXPANDED и собрать общий dataset

После успешной сборки CORE (39 бумаг в архивном тесте) добавить EXPANDED список в ту же новую папку:

```powershell
$ExpandedSymbols = @($ExpandedRows | Select-Object -ExpandProperty secid)
python "$Root\Python\alpha_moex_multistock_history_v01.py" `
  --probe --symbols $ExpandedSymbols --board TQBR `
  --date-from 2026-08-25 --date-till 2026-11-22

# После успешного probe:
python "$Root\Python\alpha_moex_multistock_history_v01.py" `
  --run --symbols $ExpandedSymbols --board TQBR `
  --date-from 2026-08-25 --date-till 2026-11-22
```

Когда CORE и EXPANDED собраны, восстановить единые combined/coverage outputs для всей выборки из page cache:

```powershell
$AllSymbols = @($CoreSymbols + $ExpandedSymbols | Sort-Object -Unique)
python "$Root\Python\alpha_moex_multistock_history_v01.py" `
  --build-only --symbols $AllSymbols --board TQBR `
  --date-from 2026-08-25 --date-till 2026-11-22
```

`--build-only` использует уже скачанные page cache и не делает сетевые запросы. Не переходить к следующим командам, если список символов/папка/количество файлов не совпадают с ожиданиями.

## 5. Session-aware overlay → индикаторы → dynamic scanner

```powershell
$DateKey = "20260825_20261122"
$AllSymbols = @($CoreSymbols + $ExpandedSymbols | Sort-Object -Unique)

python "$Root\Python\alpha_moex_session_aware_v02.py" `
  --date-key $DateKey --symbols $AllSymbols

python "$Root\Python\alpha_moex_session_indicators_v02.py" `
  --date-key $DateKey --symbols $AllSymbols

$Indicators = "$History\coverage_audit_v01\session_indicators_v02\alpha_multistock_session_indicators_v02.csv"
$ScannerOut = "$History\coverage_audit_v01\multistock_scanner_v02_dynamic"
python "$Root\Python\alpha_moex_multistock_scanner_v02.py" `
  --indicators $Indicators --symbols-file $Watchlist `
  --output-dir $ScannerOut --date-key $DateKey
```

Если `--symbols-file` содержит больше SECID, чем есть в indicator CSV, сканер завершится ошибкой о недостающей истории. Если indicator CSV содержит дополнительные бумаги вне выбранного watchlist, сканер безопасно их пропустит и сохранит их список в metadata.

## 6. Расширить новостной event study

```powershell
$NewsOut = "$Data\alpha_news_price_event_study_v01_dynamic"
$SessionOverlay = "$History\coverage_audit_v01\session_aware_v02\alpha_multistock_session_m5_overlay_v02.csv"
python "$Root\Python\alpha_news_price_event_study_v01.py" `
  --news "$Data\alpha_news_classified_v054.csv" `
  --m5-dir "$History\m5" `
  --session-overlay $SessionOverlay `
  --output-dir $NewsOut
```

Полученные `alpha_news_price_event_correlations_v01.csv`, `summary`, `mapping_audit` и `meta` сохранить в ZIP. Текущая polarity-разметка отсутствует; корреляции severity/confidence — только описательные, не торговый фактор.

## 7. Безопасность и ограничения

- Все новые скрипты работают без QUIK и без заявок.
- Скрипты не являются готовым сигналом BUY/SELL.
- Не менять риск/позиционирование на основании score или correlation.
- Не удалять старые архивы.
- Если какой-либо этап выдаёт ошибку, остановиться на нём и передать лог, не запускать следующие этапы поверх неполных данных.
