# PROJECT ALPHA — Stage v0.8
## Dynamic MOEX Universe, Dynamic Scanner, News-to-Price Event Study

**Дата подготовки:** 23 ноября 2026 года  
**Пакет:** Dynamic Universe Rank v0.3 + Dynamic Scanner v0.2 + News-to-Price Event Study v0.1  
**Статус:** synthetic QA пройдены; архивный snapshot test выполнен в рабочем контейнере; локальный запуск на ПК пользователя и полный сбор M5 по 83 акциям ещё не выполнены.

## 1. Главные архитектурные требования

PROJECT ALPHA должен искать возможности на динамически обновляемой вселенной акций MOEX, а не на постоянном фиксированном списке из пяти символов. Пять тикеров GAZP/LKOH/SBER/OZON/T — только исходное историческое покрытие. Полный цикл будущего сканирования:

`MOEX discovery → instrument master → liquidity/data quality → dynamic ranked watchlist → M1/M5 collection → independent M1/M5 QA → coverage audit → session-aware overlay → indicators → dynamic scanner → ranked research candidates`.

Новостной цикл отдельный:

`news collection → deduplication → event classification/scope → exact publication-time alignment → price/volume response → peer-relative response → correlation and validation`.

Новостные факторы не допускаются в scoring до самостоятельной валидации. Корреляция не доказывает причинное влияние и не является BUY/SELL сигналом.

## 2. Dynamic Universe Rank v0.3

### Входы
- `alpha_moex_market_universe_v02.csv`
- `alpha_moex_instrument_master_v01.csv`
- `alpha_moex_liquidity_v02.csv`
- optional `alpha_orderbook_universe_v03_watchlist.csv`

Сопоставление выполняется по SECID. Все обнаруженные инструменты сохраняются в полном audit output; скан-лист содержит только инструменты, прошедшие eligibility filters. По умолчанию нет cap на количество бумаг.

### Фильтры
- common/preferred equity на TQBR;
- подтверждённая связь с instrument master;
- нет запрещающих high-risk / qualified-investor флагов;
- coverage >=95%; active-session ratio >=80%; свежесть <=3 дней;
- p25 session turnover >= RUB 10m.
- CORE: p25 turnover >= RUB 100m; EXPANDED: >=10m, но ниже CORE.

### Archive snapshot as-of 2026-11-20
| Слой | Количество |
|---|---:|
| Всего обнаруженных SECID | 531 |
| Common/preferred TQBR | 260 |
| Scan eligible | 83 |
| CORE_LIQUIDITY | 39 |
| EXPANDED_LIQUIDITY | 44 |
| Research-only below liquidity floor | 145 |
| Data build required | 17 |
| Review required | 28 |
| Non-equity or unresolved | 258 |

Это результат конкретного снимка входных таблиц и действующих порогов; состав списка меняется при обновлении MOEX discovery/liquidity. `orderbook_subscription_candidate` не подтверждает фактическую доступность стакана или подписки в QUIK/SberInvest.

## 3. Dynamic Multi-Stock Scanner v0.2

Старый scanner v0.1 содержал `DEFAULT_SYMBOLS=[GAZP,LKOH,SBER,OZON,T]` и создавал `rows_by_symbol` только для этого набора. Новый `alpha_moex_multistock_scanner_v02.py` не содержит фиксированного списка. Он:
- читает `secid`/`symbol` из ranked watchlist или принимает явные SECID;
- фильтрует indicator CSV по выбранной динамической вселенной;
- завершает работу с ошибкой, если хотя бы у одного выбранного SECID нет истории или scanner-ready последней строки;
- игнорирует и фиксирует в metadata дополнительные символы из indicator CSV, не выбранные в watchlist;
- формирует long/downside score, rank, per-symbol summary и полный output history.

Scoring пока остаётся эвристическим исследовательским ranking 0–100. Это не вероятности и не проверенный edge. Вход не учитывает исторически несопоставленный order book, комиссии/спред/проскальзывание, fill probability и portfolio exposure.

### Archive run на имеющейся истории пяти символов
Архивный файл session indicators содержал период `20260824_20261121`, пять инструментов. Новый scanner v0.2 обработал 76 909 строк; 73 714 строки имели `scanner_ready=Y`.

Последний срез на 2026-11-21:
| Ранг long | Тикер | Long | Downside | Состояние |
|---:|---|---:|---:|---|
| 1 | T | 70 | 35 | LONG_SETUP_WATCH |
| 2 | OZON | 40 | 65 | NO_CLEAR_SETUP |
| 3 | SBER | 40 | 65 | NO_CLEAR_SETUP |
| 4 | GAZP | 15 | 75 | DOWNSIDE_PRESSURE_WATCH |
| 5 | LKOH | 10 | 100 | DOWNSIDE_PRESSURE_WATCH |

Это проверка корректности работы scanner code на архивных данных, не сегодняшние цены, не инвестиционная рекомендация и не разрешение на вход.

## 4. News-to-Price Event Study v0.1

### Правила маппинга и расчётов
- News timestamp должен быть ISO-8601 timezone-aware; он переводится в Europe/Moscow.
- Entry — OPEN первой полной M5-свечи, начало которой равно или позже времени публикации.
- Входные свечи отбираются только при `bar_quality=COMPLETE_M1_5_OF_5` **и** точном join с Session-Aware v0.2 overlay, где `decision_eligible=Y` и `quality_flag=COMPLETE_CONTINUOUS_BAR`; аукционы и неполные бары исключаются.
- Горизонты 1/3/6/12/24 полных M5-свечей (5/15/30/60/120 минут).
- Выходы: raw return, peer median, peer-relative return, volume ratio к trailing 20-bar median, pre-event 30m return.
- SYMBOL-specific news mapping only explicit classified SECID.
- Market-wide proxy allowed only macro statistics with classifier reason `MACRO_STATISTICS_TERM_OR_STEM`, and explicit Central Bank decision with reason `CENTRAL_BANK_POLICY_DECISION` and title prefix `Банк России принял`.
- Unresolved MARKET_SHOCK, exchange halt/restriction and regulatory items are not broadcast to every ticker.
- For correlation, each `event_id` contributes one aggregate observation at 30-minute horizon, not one observation per symbol. This reduces pseudo-replication but not common-date dependence.

### Archive snapshot
| Метрика | Значение |
|---|---:|
| Уникальные новости | 1 201 |
| M5 symbols covered | 5 (GAZP, LKOH, OZON, SBER, T) |
| Session overlay rows joined | 298 412 |
| Eligible continuous M5 bars | GAZP 59 167; LKOH 57 847; OZON 53 479; SBER 59 447; T 57 685 |
| Mapped event-symbol pairs | 78 |
| Market-wide proxy pairs | 75 (15 events × 5 symbols) |
| Direct ticker-specific mapped pairs | 3 |
| Direct ticker-specific mappings without M5 history | 84 |
| Events not mapped | 1 099 |
| Valid returns | 390 / 390 |

### Описательные корреляции (30 минут)
| Scope | n unique event_id | Severity vs absolute peer-relative return | Severity vs signed peer-relative return |
|---|---:|---:|---:|
| ALL | 18 | 0.196824 | −0.052486 |
| MARKET_WIDE_PROXY | 15 | 0.045433 | −0.363461 |
| SYMBOL_SPECIFIC | 3 | 0.000000* | 0.866025* |

`*` При n=3 это неинформативная описательная статистика; выводы делать нельзя. Также n=15/18 недостаточно для устойчивой оценки, events могут зависеть по датам, а корреляции не являются причинностью.

### Что пока отсутствует
- Polarity positive/negative/neutral: классификатор v0.5.4 не отдаёт проверенную направленность; `sentiment_polarity_available=false`.
- Actual-versus-consensus surprise (для статистики/макро); ожидания рынка и novelty.
- Глубокая привязка эмитента/сектора и ручной эталонный audit sample.
- Достаточное количество direct symbol events и расширенный M5 охват.
- Проверка out-of-sample, event-day dependence, placebo windows и after-cost tradability.

Поэтому новости пока не изменяют long/downside score и не фильтруют сигналы. Для следующей версии нужен независимый polarity/relevance classifier, секторная карта и более широкая история акций.

## 5. QA и воспроизводимость

Synthetic QA scripts:
- `alpha_moex_universe_rank_v03_quality.py`
- `alpha_moex_multistock_scanner_v02_quality.py`
- `alpha_news_price_event_study_v01_quality.py`

Проверены: dynamic SECID joins, common/preferred filters, liquidity tiers, отсутствие hard-coded ticker list, произвольные dynamic scanner symbols, отбор подмножества из более широкого indicator CSV, timezone conversion, first complete bar alignment, mapping gate for macro/policy vs symbol news, reject of futures commentary, forward returns, one event observation per event_id for descriptive Spearman.

Архивные project inputs не изменены. Новые коды — local read-only, без QUIK, без network и без orders (кроме старого исторического data collector, который пользователь запускает отдельно для MOEX history refresh).

## 6. Следующий шаг

1. Локально запустить QA и universe rank на актуальных CSV пользователя.
2. Получить свежие ranked CORE/EXPANDED symbol lists.
3. Сделать history dry-run и MOEX probe, затем собирать history в отдельную новую папку, не перезаписывая пятисимвольный архив.
4. Пропустить согласованный набор тикеров через session-aware overlay и session indicators.
5. Запустить Dynamic Scanner v0.2 с ranked watchlist file.
6. Запустить News-to-Price v0.1 на расширенной M5 директории.
7. Только после достаточной событийной выборки разрабатывать polarity model и статистическую проверку новостного эффекта.
8. Следующая robustness version — v0.9: joint multiway resampling of trading dates, reused control keys and episode IDs.

**Торговое решение:** ни dynamic ranking, ни news correlations, ни scanner score не являются подтверждённой торговой стратегией. Реальные заявки и включение order execution остаются выключенными.


## Patch v0.8.1 — переносимость Windows
Устранена зависимость от локальной IANA timezone database: Europe/Moscow использует фиксированный UTC+03:00, что корректно для периода данных проекта (после отмены сезонного перевода часов в России). Исправлены инструкции README для ZIP со вложенной папкой `PROJECT_ALPHA_V08`. Для QA не требуется pip или сторонние библиотеки.
