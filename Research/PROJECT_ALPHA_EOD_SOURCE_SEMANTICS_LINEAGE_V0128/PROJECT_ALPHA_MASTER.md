# PROJECT ALPHA — TradingRobot
## Главный паспорт проекта и журнал исследований

**Актуальность документа:** 6 декабря 2026 года
**Версия главного паспорта:** v6.5 (06.12.2026: EOD Source Semantics & SECID Lineage v0.1.2.8; five verified split/consolidation events show split-normalized D1 OHLC with pre-action native VOLUME and unchanged VALUE; partial volume factors remain NOT APPROVED FOR BACKTEST; 17 changeover rows enriched / 15 unique old SECID labels / 0 price splices approved; CORE39 scale scan: 149,473 valid bars, 18,773 extreme VWAP/Close mismatches only in five known split symbols and all pre-action, zero such outliers in remaining 34 symbols; synthetic QA 17/17 PASS. This scale scan is not a complete corporate-action detector.)
**Последние завершённые блоки:** Robustness Validation v0.7; Dynamic Universe Rank v0.3; Dynamic Multi-Stock Scanner v0.2; News-to-Price Event Study v0.1; CORE39 M1/M5 history and coverage audits; Activity-Aware Review v0.7; CORE39 Indicators Engine v0.8; CORE39 Signal Research v0.1 user-local run; CORE39 Portfolio Backtest v0.1 user-local run and independent QA; News Engine v0.6.0-HF1 user-local run and independent QA; CORE39 Cross-Sectional Momentum Research v0.1 preparation-environment run and independent QA; CORE39 Volatility Breakout v0.1 and v0.2 research runs, v0.2 independent QA PASS 61/61, full signal log, 3/5/8 portfolio replay, leave-one-symbol/day and concentration analysis. Cross-sectional local Windows run remains pending. No strategy eligibility or trade approval. EOD Corporate Actions & Calendar v0.1.2.5 user-local full collection and independent QA v0.1.2.6 (14/14 PASS); EOD Source Semantics & SECID Lineage v0.1.2.8 source-semantic and full CORE39 scale-mismatch scan (17/17 PASS), partial volume-factor research registry, enriched 17 changeover edges with 0 approved price splices; 18,773 extreme ratio observations confined to five verified split-related symbols, not a complete CA register.
**Режим эксплуатации:** исследование / виртуальная торговля / paper trading. Реальные заявки не включать без отдельного решения и завершения проверок.

---

## 1.13 Снимок состояния на 05.12.2026 — Multi-Strategy Screen v0.1.1, Multi-Source History v0.1 и переход к D1 Research

### 1.13.1 Multi-Strategy Screen v0.1.1 — пользовательский запуск завершён

Пользователь локально выполнил `alpha_multi_strategy_screen_v011.py`. Запуск завершён без фатальных ошибок. Были только предупреждения Pandas4 о deprecated `inplace`; они не повлияли на экспорт результатов.

| Набор | Инструменты | Даты/сессии | Eligible M5 rows | Events |
|---|---:|---:|---:|---:|
| YEAR_5_SYMBOL_SESSION_AWARE | 5 | 252 рыночные даты / 1,256 symbol-date sessions | 135,914 | 14,462 |
| CORE39_RECENT_STRICT | 39 | 63 рыночные даты / 2,457 symbol-date sessions | 281,658 | 26,675 |
| **Всего events** | — | — | — | **41,137** |

Независимая арифметическая проверка экспортированных event-файлов подтвердила пересчёт gross return по entry/exit price, 5-минутный signal-to-entry lag, корректность указанного holding horizon, отсутствие даты входа вне session_date, duplicate event keys и overlapping positions внутри strategy × symbol × session sequence. Это проверка событий/расчётов в экспортированных таблицах, а не повторная проверка исходных M1/M5 feed.

**Экономический результат:** все 14 сочетаний strategy × dataset имеют отрицательную среднюю net expectancy в сценарии round-trip costs 5 bps. На годовом 5-symbol наборе все 7 тестируемых конфигураций имеют отрицательный gross mean ещё до расходов. В CORE39_RECENT_STRICT три конфигурации имеют небольшую положительную gross mean до расходов — `TREND_EMA_MOM_H24` (+2.3335 bps), `MR_Z40_2P0_H12` (+1.7444 bps), `TREND_EMA_MOM_H12` (+1.1246 bps), — но все становятся отрицательными после 5 bps. Эти gross-эффекты не являются одобрением стратегии.

Решение: точные семь конфигураций v0.1.1 снимаются с рассмотрения как торговые кандидаты на тестируемых выборках. Trend H24 и MR Z40 допускаются только как слабые гипотезы для заранее заблокированного внешнего holdout без подбора параметров на текущих данных. OPEN_RANGE H12/H24 приостанавливаются. Не утверждать, что целые семейства стратегий бесполезны: проверены только конкретные long-only реализации и горизонты.

Ограничения симуляции: fixed bps costs — сценарии, не подтверждённый брокерский тариф; не учтены spread/bid-ask, slippage, impact, queue/latency, partial fills, capacity, lot rounding и полноценная аллокация капитала для всех вариантов. `net_sum_trade_returns_pct_not_portfolio` нельзя трактовать как портфельный P&L. Никакая конфигурация не одобрена для QUIK/paper/live.

### 1.13.2 Multi-Source History v0.1 — фактическая пользовательская загрузка

Пользователь запустил `alpha_multi_source_history_v01.py` по 39 инструментам CORE39 с запросом периода `2007-01-01` — `2026-12-05` и источниками MOEX ISS, Finam, GitHub и MarketHistory. Отчёт создан 05.12.2026 15:42:44 UTC. Исходные файлы сохранены раздельно; `all_sources_normalized_separate.csv` — source-tagged union, а не очищенная общая цена для бэктеста.

| Источник | Таймфрейм | Инструменты | Строки | Первый timestamp | Последний timestamp | Дубли / bad OHLC |
|---|---|---:|---:|---|---|---:|
| MOEX ISS | 1d | 39 | 149,517 | 2007-01-08 21:00 UTC | 2026-12-04 21:00 UTC | 0 / 0 |
| GitHub community dataset | 1d | 27 | 25,742 | 2022-07-29 UTC | 2026-09-07 UTC | 0 / 0 |
| GitHub community dataset | 1w | 27 | 13,751 | 2015-09-21 UTC | 2026-08-31 UTC | 0 / 0 |
| MarketHistory free preview | 1d | 30 | 3,000 | 2026-08-20 21:00 UTC | 2026-12-03 21:00 UTC | 0 / 0 |
| Finam Export | 1d | 0 | 0 | — | — | не получено |
| **Всего в source-tagged union** | — | — | **192,010** | — | — | не означает уникальные наблюдения |

Фактическая глубина MOEX различается по инструментам и соответствует доступным ISS candle borders. SBER/SBERP начинаются 20.07.2007; новые листинги (например, HEAD, OZON, POSI, SVCB, X5, YDEX) имеют более поздний старт. Отсутствие ранних строк по новым тикерам не является пропуском загрузчика. Полный per-symbol audit сохранён в `provider_audit.json`.

### 1.13.3 Finam Export — два неуспешных прогона

Первый прогон пропустил источник из-за `ModuleNotFoundError: No module named 'six'`. После установки зависимости пользователь повторил Finam отдельно. Второй лог показывает многократные обращения к `https://www.finam.ru/profile/moex-akcii/gazprom/export/`, затем `MULTI-SOURCE COLLECTION COMPLETE`, `Symbols=39; rows=0`. В отдельном Finam-only повторе пользователь запустил диапазон 2007-01-01—2026-12-05; отчёт и `provider_audit` показывают `NOT_FOUND` по всем 39 тикерам и `rows_total=0`. Импорт теперь выполняется, но не получает данных. Повторяющийся URL Gazprom указывает на вероятную проблему ticker-to-provider URL mapping/адаптера, однако точная причина не доказана без raw HTTP status/body/exception per request. Finam имеет статус `FAILED_NOT_FOUND_39_OF_39`; в research dataset не включать.

### 1.13.4 Cross-source price QA

На 25,394 общих daily observations для 27 инструментов GitHub vs MOEX:
- 24,343 Close совпадают точно (с учётом floating-point tolerance);
- 25,367 из 25,394 (99.8937%) имеют абсолютное отклонение не более 0.05%;
- 27 исключений выше порога приходятся все на 10.04.2025 — по одному на каждый из 27 тикеров. Эта дата изолируется в QA; автоматически заменять цены или усреднять источники нельзя.

На 3,000 общих daily observations MarketHistory vs MOEX (30 инструментов × 100 свечей) Open, High, Low, Close и Volume совпали во всех 3,000 строках с точностью выгрузки. Такое полное тождество полезно как контроль согласованности, но не доказывает независимое происхождение данных: возможно, MarketHistory использует тот же upstream feed.

**Объёмы GitHub не стандартизированы/не подтверждены.** Медианное отношение `MOEX volume / GitHub volume` различается по бумагам: например, AFKS ≈100, AFLT ≈10, CHMF ≈1, GAZP ≈10. Эти значения нельзя сводить к единому поправочному коэффициенту. GitHub README указывает, что единицы объёма не подтверждены; применять GitHub volume как execution/liquidity proxy запрещено до отдельной сверки.

### 1.13.5 Известные аномалии MOEX D1

В `moex_iss_d1.csv` обнаружено 44 строки с `volume=0` при положительном `value`: 22 строки за market date 25.02.2008 и 22 строки за 08.05.2008. Эти наблюдения должны быть помечены в D1 research layer. Не заменять volume нулём/объёмом другого источника без установленного правила. Сами OHLC в source QA не нарушают basic OHLC inequalities.

MOEX candles сохранены с `price_adjustment_status=UNKNOWN_RAW_EXCHANGE_CANDLES`; session в нормализованной таблице обозначена `UNKNOWN`. GitHub набор помечает цены как unadjusted и volume units как unverified. MarketHistory free preview описывает цены как raw/unadjusted и объём как shares. В текущей базе нет проверенного корпоративного-action adjustment layer (dividends/splits), point-in-time ticker mapping и полнокровного исторического listing universe.

### 1.13.6 Решение по новой D1 базе

1. **Primary D1 source:** `moex_iss_d1.csv` — исходная exchange-native база для первого дневного EOD research engine. Сохранять исходную колонку `market_date`, но до signal/backtest завершить timezone/trading-calendar audit.
2. **Cross-check:** GitHub использовать для контроля цены и как отдельный недельный research input; дата 10.04.2025 требует exception handling. MarketHistory free preview — только короткая проверка пересечения, не дополнительная глубина.
3. **Finam:** статус `FAILED_NOT_FOUND_39_OF_39`; не включать в исследовательскую матрицу до исправления URL/ticker mapping и успешного аудита raw response.
4. Не объединять volume от разных источников и не использовать volume-based filters до нормализации единиц и обработки 44 zero-volume rows.
5. Не подменять пропуски forward-fill и не интерполировать отсутствующие торговые дни. Хранить source, raw timestamp, market_date, ticker, timeframe, price adjustment status и audit flags.

### 1.13.7 Следующие технические задачи — D1 Research Engine v0.1

- Отдельный daily indicator engine MOEX D1 v0.1 построен и прошёл actual-output QA 20/20 (см. раздел 1.14); следующий шаг — corporate-actions и calendar normalization.
- Провести calendar/timezone QA, проверить выходные/дополнительные сессии MOEX и привязку UTC timestamp к реальной trading date.
- Получить/собрать корпоративные действия: dividends, splits, ticker/name changes; отдельно хранить raw-price stream и adjusted-total-return research stream. Не смешивать cash dividends и сплит-корректировки.
- Исследовать low-turnover стратегии: weekly/monthly trend following, medium-term cross-sectional momentum, mean reversion на D1, breakout с daily ATR/volume regime и market breadth filters.
- Создать event-driven portfolio backtest с cash, simultaneous positions, lot size, fees, bid-ask/slippage assumptions, turnover и exposure constraints.
- Использовать chronological train/validation/untouched holdout; параметры замораживать до holdout; учитывать multiple testing, delisted instruments и survivorship bias.
- Сначала проверить базовый price-only результат и sensitivity к затратам 5/10/15/25/40 bps round-trip; это сценарии, не подтверждённый тариф.

### 1.13.8 Статус эксплуатации

Все новые выгрузки и исследования выполнены в read-only режиме. Нет подключения к QUIK, заявок брокеру или включённого real/paper execution. Ни одна стратегия не имеет статуса `APPROVED`. До прохождения point-in-time universe, corporate-actions, calendar, cost, robustness и untouched holdout gates торговый контур остаётся выключенным.

---


## 1.14 EOD Research Engine v0.1 — расчёт MOEX D1 indicators и независимый QA (05.12.2026)

### 1.14.1 Фактический input и source gate

Движок проверен на загруженном `moex_iss_d1.csv` — только `MOEX_ISS`, без смешивания с GitHub, MarketHistory или Finam. SHA-256 входа: `8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0`. Вход: 149,517 строк, 39 символов, market_date `2007-01-09`—`2026-12-05`. Дубли `symbol × market_date`: 0; null обязательных OHLCV: 0; basic OHLC violations/negative volume: 0. Исходные OHLCV сохранены без подмены.

### 1.14.2 Реализованные индикаторы и правила

- EMA20/50/100/200: SMA seed на первых n барах, затем рекурсивная EMA.
- RSI14 и ATR14: Wilder smoothing; ATR включает True Range от предыдущего close.
- Momentum10/20/60/120/252, realized volatility 20/60 без годового пересчёта.
- Prior High/Low 20/55/60/120/252 с `shift(1)`; текущий бар не входит в уровень пробоя.
- Volume/value median 20/60 и ratios относительно предыдущих баров одного тикера. Объёмы между источниками не нормализуются и не смешиваются.
- Drawdown/distance to 252-bar extrema, gap, intraday range, close location.
- Cross-sectional momentum ranks; rank скрывается при менее 15 инструментах с готовым Momentum60 на дату. Это не устраняет point-in-time universe/survivorship bias.
- Market breadth хранит число доступных инструментов и долю выше EMA50/EMA200, positive Momentum60 и положительного EMA50/200 режима.

No forward-fill, no interpolation, no synthetic candles. Grouping uses supplied `market_date`, not the UTC timestamp field. Weekend `market_date` are retained and flagged, not classified as errors or silently removed.

### 1.14.3 Реальный output и QA

| Метрика | Результат |
|---|---:|
| Indicator rows | 149,517 |
| EMA200 ready | 141,756 |
| RSI14 ready | 148,971 |
| ATR14 ready | 149,010 |
| Weekend market-date rows | 5,873 (160 distinct weekend dates) |
| Anomaly-event rows | 398 |
| Zero volume + positive value | 44 |
| Absolute open gap >=20% | 10 |
| Absolute close-to-close move >=20% | 185 |
| Intraday range >=25% of previous close | 282 |
| Infinite numeric values | 0 |

Anomaly categories overlap. The engine does not infer whether large price moves are corporate actions, denomination changes, ticker mapping changes, real market events or data errors.

Independent QA on actual output: **20/20 PASS**. Synthetic unit tests: **4/4 PASS**. This validates the exported feature layer and calculations; it does not validate corporate-action adjustment, session calendar, source economic meaning, or strategy profitability.

### 1.14.4 Exploratory setup flags (not trades)

| Diagnostic flag | Symbol-date rows |
|---|---:|
| Trend momentum (EMA50>EMA200, Close>EMA50, Momentum60>0, RSI14 45–75) | 57,317 |
| Donchian55 breakout + volume ratio >=1 | 4,765 |
| RSI14 oversold <25 | 3,545 |
| Trend pullback (EMA50>EMA200, Close>=EMA200, RSI14 35–55) | 30,028 |
| Cross-sectional Momentum60 top quintile + Close>EMA200 | 24,856 |

Flags are close-of-day observations. They are not trade counts, unique episodes, realized fills, strategy returns, or portfolio profitability. No parameter optimization/backtest was run in this step.

### 1.14.5 Ограничения и решение

`price_adjustment_status=UNKNOWN_RAW_EXCHANGE_CANDLES`; dividends/splits and total-return adjustment are not applied. Session remains UNKNOWN and the weekend/extra-session calendar is not normalized. 44 zero-volume/positive-value observations are preserved and flagged. The engine's volume ratios are within-source and within-symbol only; they are not verified liquidity capacity. Therefore **do not evaluate P&L/backtest or approve strategies on this raw stream yet**.

Next gate: (1) build and QA a historical corporate-actions table (split/nominal/ticker changes and dividends), (2) normalize exchange trading dates and weekend/extra sessions against official MOEX calendar, (3) create separate raw-price and adjusted-total-return streams with action lineage, (4) run fixed low-turnover D1 research and portfolio backtests with next-bar entry, cash/lot/cost/exposure controls, chronological holdout and multiple-testing-aware reporting.

### 1.14.6 Артефакты

Package: `PROJECT_ALPHA_EOD_RESEARCH_ENGINE_V01.zip`. Main script: `alpha_eod_research_engine_v01.py`; independent QA: `alpha_eod_indicators_independent_qa_v01.py`; synthetic tests: `test_eod_engine_v01.py`; output files include indicators, symbol summary, market breadth, anomalies and QA JSON.

Execution status remains `RESEARCH_ONLY`: `quik_connected=false`, `orders_sent=false`, no paper/live routing.

---

## 1.1 Снимок состояния на 28.11.2026 — v0.7 изучен; CORE39 Indicators Engine v0.8 подготовлен; локальный запуск ожидается

Пользователь передал `core39_m5_activity_aware_review_v07_results.zip`. Архив прочитан, показатели сверены с исходной сводкой v0.7.

### 1.1.1 Activity profile по сессиям

| Сессия | Observed M5 | Strict 5/5 | Sparse 1–4/5 | Sparse share | Missing scheduled slots |
|---|---:|---:|---:|---:|---:|
| Основная будняя | 292,376 | 281,658 | 10,718 | 3.67% | 7 |
| УДС | 58,956 | 51,770 | 7,186 | 12.19% | 12 |
| ВДС | 142,425 | 115,999 | 26,426 | 18.55% | 81 |
| ДСВД | 96,324 | 61,539 | 34,785 | 36.11% | 552 |
| **Всего** | **590,081** | **510,966** | **79,115** | **13.41%** | **652** |

Sparse означает, что в наблюдаемом M5 bucket присутствовали 1–4 M1 source rows. Причина отсутствия остальных минут остаётся `UNRESOLVED`: нельзя автоматически трактовать её ни как no-trade, ни как feed error. Отсутствующие 652 scheduled M5 slots остаются без синтетических свечей.

### 1.1.2 Инструменты с повышенной sparse-долей

| Тикер | Основная | УДС | ВДС | ДСВД |
|---|---:|---:|---:|---:|
| SNGS | 22.34% | 46.95% | 61.74% | 79.60% |
| FLOT | 11.56% | 45.86% | 56.97% | 76.57% |
| PHOR | 9.60% | 38.37% | 52.74% | 74.00% |
| POSI | 8.99% | 32.36% | 46.19% | 73.67% |
| SPBE | 21.73% | — | 45.00% | — |

Это профиль наблюдаемости данных, а не рейтинг качества компании и не автоматический список исключения из CORE39. Полный файл 39 × 4 находится в v0.7 результатах.

### 1.1.3 CORE39 Indicators Engine v0.8 — метод

Подготовлен пакет `PROJECT_ALPHA_CORE39_INDICATORS_ENGINE_V08`. Он рассчитывает два раздельных ряда по каждой группе `symbol × session_class_v06` (39 × 4 = 156 потоков):

1. `Observed stream`: все реально наблюдаемые continuous M5 строки с `m1_count=1..5`.
2. `Strict 5/5 reference`: только строки с `m1_count=5`, индикаторы рассчитываются независимо на этом подмножестве.

Классы сессий не смешиваются. Состояние индикаторов переносится между календарными датами только внутри той же сессии. Переход календарной даты отмечается отдельно; календарная ночь не считается пропущенными внутридневными M5 slots.

Формулы сохранены совместимыми с прежним проверенным PROJECT ALPHA индикаторным движком:
- EMA20/EMA50: SMA seed, затем EMA, alpha = 2/(period+1);
- RSI14: Wilder smoothing;
- ATR14: Wilder smoothing, True Range с предыдущим eligible close; первый бар потока не участвует в начальном seed;
- ATR% = ATR14 / Close × 100;
- Momentum10 = Close[t] − Close[t−10].

Все периоды — число наблюдаемых баров, а не гарантированное календарное время. Фактический elapsed time и date-transition flags сохраняются в результатах. Нет forward-fill, интерполяции или генерации свечей.

### 1.1.4 Проверка пакета в среде подготовки

Пакет был полностью исполнен на v0.7 CSV из загруженного пользователем ZIP. Это не заменяет локальный запуск пользователя. Получено:

| Метрика | Результат теста на архиве |
|---|---:|
| Observed M5 rows | 590,081 |
| M1 5/5 rows | 510,966 |
| M1 1–4/5 rows | 79,115 |
| Observed indicator-ready | 582,437 |
| Strict 5/5 indicator-ready | 503,322 |
| Symbol × session streams | 156 |
| Независимый QA | PASS, 0 failures |
| Input SHA256 unchanged | True |

В каждом из 156 observed-потоков и каждом соответствующем strict-потоке 49 warm-up баров для EMA50. Поэтому ожидаемые готовые значения: 590,081 − 156×49 = 582,437 observed-ready; 510,966 − 156×49 = 503,322 strict-ready.

Локальный запуск v0.8 на компьютере пользователя ещё не выполнен. Пока не подтверждён локальным QA, выходы не подключать к Scanner и не считать разрешением на торговлю.

### 1.1.5 Следующий шаг

Пользователь запускает v0.8 локально, присылает ZIP каталога `core39_indicators_engine_v08`. После независимой проверки анализируются indicator coverage, распределение значений по тикерам/сессиям, warm-up, gaps и отличие observed от strict. Затем можно переходить к исследованию сигналов и backtest; нет заявлений о прибыльности и нет real orders.

---

## 1.0 Снимок состояния на 28.11.2026 — Activity-Aware Review v0.7 локально завершён; следующий шаг: анализ реальных выходных таблиц

Пользователь установил зависимости в существующий CPython 3.15.2 x64:
- NumPy 2.5.5;
- pandas 3.1.1.

Установка выполнена через `py -3.15 -m pip install --only-binary=:all: "numpy==2.5.5" "pandas==3.1.1"`. Оба модуля импортируются из `C:\Users\cheap\AppData\Local\Python\pythoncore-3.15-64\python.exe`. Переустановка Python не потребовалась.

Пользователь повторно выполнил `PROJECT_ALPHA_CORE39_M5_ACTIVITY_AWARE_REVIEW_V07`. Локальный результат:

| Метрика | Фактический результат |
|---|---:|
| Все классифицированные M5 | 595,852 |
| Наблюдаемые M5 в непрерывных сессиях | 590,081 |
| Строгие 5/5 M1 source rows | 510,966 |
| Наблюдаемые M5 с 1–4 M1 source rows | 79,115 |
| Ожидаемые continuous M5 slots | 590,733 |
| Expected slots без строки | 652 |
| Symbols / calendar dates / pairs | 39 / 86 / 3,354 |
| Input SHA256 unchanged | True |
| Независимый QA | PASS, 0 failures |

Сверка: `510,966 + 79,115 = 590,081`; `590,081 + 652 = 590,733`. Missing-slot и sparse M5 причины оставлены `UNRESOLVED`; скрипт не создавал свечи, не применял forward-fill, не подключался к сети/QUIK и не отправлял заявки.

### 1.0.1 Session-level distribution

| Сессия | Expected slots | Observed M5 | Strict 5/5 | Sparse 1–4/5 | Missing slots |
|---|---:|---:|---:|---:|---:|
| УДС | 58,968 | 58,956 | 51,770 | 7,186 | 12 |
| Основная будняя | 292,383 | 292,376 | 281,658 | 10,718 | 7 |
| ВДС | 142,506 | 142,425 | 115,999 | 26,426 | 81 |
| ДСВД | 96,876 | 96,324 | 61,539 | 34,785 | 552 |
| **Всего** | **590,733** | **590,081** | **510,966** | **79,115** | **652** |

Эти счётчики показывают, что доля sparse M5 различается по сессиям; нельзя использовать единый 5/5 фильтр как единственный критерий качества для всех режимов. Сам факт 1–4 M1 source rows не доказывает потерю данных или отсутствие сделки в пропущенную минуту; требуется activity-aware интерпретация и/или дополнительный источник.

### 1.0.2 Runtime dependencies

Зафиксированное локальное окружение для текущего этапа:
- Python 3.15.2 x64;
- NumPy 2.5.5;
- pandas 3.1.1;
- pip 26.2.2 на момент установки.

Предыдущая попытка v0.7 остановилась до self-test из-за отсутствия pandas/NumPy; после установки зависимостей повторный полный запуск успешно завершился. Первый ошибочный запуск не изменял project data.

### 1.0.3 Следующий шаг

Пользователь должен передать ZIP каталога `core39_m5_activity_aware_review_v07` из датасета `20260825_20261122`. До анализа этого архива не запускать Indicators Engine. Нужно отдельно проверить distribution by symbol/session, missing/sparse intervals, уникальность ключей, входные хеши и согласованность summary с detail-файлами. После анализа подготовить session-aware indicators calculation/QA только на подтверждённых правилах; strict 5/5 оставить как reference subset, observed M5 — как отдельную выборку для сравнения.

---

## 0.9 Снимок состояния на 28.11.2026 — MOEX Raw Source Independent Audit v0.5.2 PASS; следующий этап: Session-Aware M5 Research Dataset v0.6

Пользователь передал архив результатов `moex_raw_source_audit_v05_2_results.zip`. В нём содержатся pair-level audit, per-symbol summary, flag distribution, source file manifest, meta JSON и findings. Выходные результаты аудита были прочитаны и сверены на уровне таблиц и счётчиков.

### 0.9.1 Полный source-row accounting

Все 632,662 строки четырёх официальных MOEX monthly CSV распределены без остатка по трём взаимоисключающим группам:

| Категория | Строк | Доля |
|---|---:|---:|
| Вне CORE39 universe | 554,701 | 87.68% |
| CORE39, но вне целевых 86 календарных дат | 10,100 | 1.60% |
| Точная область CORE39 × 86 дат | 67,861 | 10.73% |
| **Всего** | **632,662** | **100.00%** |

Сумма трёх категорий точно равна числу прочитанных исходных строк. Сумма `raw_source_rows` в 3,354 pair-level строках равна 67,861. В предыдущем v3.4 неоднозначность по source-row subcounts отмечалась как открытый вопрос; v0.5.2 разрешил её полным взаимоисключающим partition.

### 0.9.2 Независимая проверка всех ожидаемых пар

| Проверка | Результат |
|---|---:|
| Исходных CSV | 4/4 |
| Исходных строк | 632,662 |
| CORE39 symbols | 39 |
| Calendar dates | 86 |
| Ожидаемых symbol × calendar-date pairs | 3,354 |
| Pair audit PASS | 3,354 |
| Pairs requiring review | 0 |
| Уникальных ISIN на тикер | 1 для каждого из 39 |
| Pair-level trading-date mismatch | 0 |
| Pair-level source ISIN/flag conflicts | 0 |
| Blank/invalid flags | 0 |
| Source manifest/hash issues | 0 |
| Независимый raw-source audit | PASS |

Сверка `calendar_date`, `exchange_trading_date`, `secid`, ISIN, числа исходных строк и трёх флагов прошла на всех ожидаемых парах. SHA256 всех четырёх monthly snapshots представлены в manifest; audit meta сообщает об отсутствии hash mismatch и изменений источников.

### 0.9.3 Фактическое распределение флагов допуска

| Флаг MOEX | Y | N | Blank/invalid |
|---|---:|---:|---:|
| УДС (`allow_morning_session`) | 3,354 | 0 | 0 |
| ВДС (`allow_evening_session`) | 3,354 | 0 | 0 |
| ДСВД (`allow_weekend_session`) | 3,354 | 0 | 0 |

**Подтверждённый вывод:** на всех 86 целевых датах каждый из 39 CORE39 инструментов имеет явный `Y` по всем трём дополнительным сессиям в исходных MOEX monthly snapshots. Это уже подтверждено независимым повторным разбором исходных строк, а не только агрегированной v0.5.1 таблицей.

Ограничение смысла флагов: `Y` означает биржевой допуск инструмента к соответствующей дополнительной сессии. Это не подтверждает, что в конкретную минуту была сделка, что инструмент был ликвиден, что спред был приемлем, что брокерский счёт пользователя имеет нужный доступ или что сигнал стратегии исполним.

### 0.9.4 Календарное распределение pair audit

- 63 обычных будних торговых даты: 2,457 symbol-date pairs;
- 22 выходные даты ДСВД: 858 pairs;
- 1 праздничная дата ДСВД 04.11.2026: 39 pairs;
- итого 86 дат и 3,354 pairs.
- Для 04.11.2026 календарная дата сессии остаётся 04.11, а `exchange_trading_date` — 05.11.2026.

### 0.9.5 Официальное расписание для построения M5 partitions

Все 39 бумаг имеют `allow_morning_session=Y`, поэтому для будней применяется расписание MOEX для бумаг, допущенных к УДС:
- УДС: аукцион открытия 06:50–06:59:59; непрерывный период 07:00–08:59:59;
- основная сессия: непрерывный период 09:00–18:54:59; аукцион закрытия 18:55–18:59:30;
- ВДС: 19:00:01–23:49:59.

Для ДСВД:
- аукцион открытия 09:50–09:59:59;
- непрерывный период 10:00–18:59:59.

Официальные источники MOEX:
- расписание УДС для акций, допущенных к утренней сессии: https://www.moex.com/msn/stocks-morning
- расписание ДСВД: https://www.moex.com/s3935
- определение флагов допуска: https://www.moex.com/ru/iratraderesultsarchive

M5 `datetime` трактуется как начало пятиминутного bucket; это соответствует существующей детализации partial-M5 (`datetime` bucket и M1 offsets). Бар с началом 18:50 включает интервал основной непрерывной сессии до 18:54:59; бар с началом 18:55 относится к аукциону закрытия и не входит в strict continuous baseline.

### 0.9.6 Подготовлен следующий пакет v0.6

`PROJECT_ALPHA_CORE39_SESSION_M5_RESEARCH_DATASET_V06`:
- читает combined M5 source (ожидается 595,852 строк);
- присоединяет календарную/торговую дату и проверенный pair-level eligibility;
- присоединяет partial-M5 policy v0.4 (84,886 partial keys);
- создаёт strict weekday-main continuous complete-only baseline;
- создаёт отдельные sensitivity partitions УДС, ВДС и ДСВД;
- сохраняет аукционные, partial и unclassified бары в отдельной review таблице;
- проверяет уникальность `symbol × datetime`, полное распределение строк и SHA256 входов.

Пакет прошёл self-test и синтетический full-size pipeline; независимый QA — 28 checks, 0 failures. Это синтетическая проверка логики; фактическое распределение M5 по сессиям и строки candidate datasets станут подтверждёнными только после локального запуска на реальном M5 source пользователя.

Выходы v0.6 пишутся в `TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_session_m5_research_v06`. Исходные M1/M5, v0.4 policy, raw MOEX snapshots и v0.5.2 audit не изменяются. Не синтезируются свечи, не делается forward-fill/interpolation, не пересчитываются индикаторы, QUIK не подключается, заявки не отправляются.

**Следующий шаг:** пользователь запускает v0.6 и передаёт ZIP выходных файлов. После анализа реального распределения создаётся следующий этап независимого session-specific recalculation/QA EMA20, EMA50, RSI14, ATR14 и Momentum. До этого никакие CORE39 session partitions не передаются в scanner и не получают торгового допуска.

---

## 0. Снимок состояния на 28.11.2026 — MOEX Historical Session Eligibility v0.5.1 локально завершён и независимо проверен

### 0.0 Новый статус после v0.5.1 (28.11.2026)

Пользователь выполнил hotfix `PROJECT_ALPHA_MOEX_HISTORICAL_SESSION_ELIGIBILITY_V05_1` на четырёх официальных месячных MOEX CSV. Все четыре файла успешно разобраны; manifest и независимый QA согласовали число файлов и source rows. Получено 3,354/3,354 подтверждённых пар `symbol × calendar/trading date`, 0 unresolved. Фактические Y/N флаги УДС/ВДС/ДСВД присутствуют в подтверждённых строках; их распределение по инструментам и датам ещё не проанализировано. `Verified` означает успешное сопоставление идентичности, дат и явных флагов из источника, а не то, что значения всех флагов равны `Y`. QA не является торговым допуском.

| Метрика v0.5.1 | Результат |
|---|---:|
| Official source files | 4 / 4 parsed |
| Parsed source rows | 632,662 |
| Expected symbols | 39 |
| Expected active dates | 86 |
| Expected symbol/date pairs | 3,354 |
| Verified pairs | 3,354 |
| Unresolved pairs | 0 |
| Independent output QA | PASS, 0 failures |
| Raw market/source files modified | Нет |

Следующий входной артефакт — ZIP верхнеуровневых выходных таблиц `moex_historical_session_eligibility_v05` без повторного включения четырёх больших `source_snapshots`. Нужно проверить частоты Y/N по каждой сессии, дату действия, полноту уникальных `secid`/ISIN и отсутствие конфликтов; только после этого сформировать policy/crosswalk для строгой основной сессии и sensitivity partitions.


**CORE39 history download и первоначальные проверки завершены; Session-Aware v0.3 output archive получен и разобран.** Датасет: `TradingRobotData\alpha_multistock_history_v01\20260825_20261122`. Состав — 39 инструментов из CORE_LIQUIDITY watchlist v0.3.

### 0.1 Базовые объёмы и QA

| Метрика | Фактический результат |
|---|---:|
| Инструментов | 39 |
| M1 records | 2,836,983 |
| M5 records | 595,852 |
| Complete M5 | 510,966 (85.75%) |
| Incomplete M5 | 84,886 (14.25%) |
| Independent history QA | 39/39 PASS, 0 errors |
| Coverage Audit v0.1 | 39/39 PASS, 0 errors |
| Coverage Classification v0.2 | PASS |
| M1 gap events, все типы | 98,291 |
| SAME_DATE M1 gap events | 94,976 |
| CROSS_DATE transitions | 3,315 |
| Classification independent QA | PASS; counts и hashes сошлись |

Исходные M1/M5/indicator архивы не изменялись. В Coverage Classification v0.2 входные SHA256 до и после совпали. Свечи не синтезировались, forward-fill/interpolation не применялись, QUIK не подключался, заявки не отправлялись.

### 0.2 Главный вывод по календарю MOEX

Период 25.08.2026–22.11.2026 содержит 90 календарных дней. По каждому из 39 инструментов в истории присутствуют 86 дат с наблюдениями. Это согласуется с календарём MOEX: в этот период проводились дополнительные сессии выходных дней, за исключением 12–13 сентября и 24–25 октября. 4 ноября 2026 года также проводилась отдельная ДСВД с 09:50 до 19:00; MOEX указывала, что эта сессия относится к торговому дню 5 ноября.

В выборке поэтому присутствуют:
- 63 обычных будних торговых дня;
- 22 субботы/воскресенья с ДСВД;
- 1 праздничная ДСВД 04.11.2026;
- 4 календарные даты без торгов: 12.09, 13.09, 24.10 и 25.10.2026.

**Это важная коррекция интерпретации:** субботние и воскресные записи нельзя считать ошибочными выходными данными. Это предусмотренные биржей сессии, их нужно анализировать отдельно от стандартного буднего режима. ДСВД выходного дня и праздничная ДСВД относятся к следующему торговому дню; календарная дата сессии и биржевая торговая дата не всегда совпадают.

Наблюдаемые границы подтверждают эту картину:
- обычные будни: наиболее частые первые/последние M1 — 06:59 и 23:49;
- ДСВД выходного дня: 09:59 и 18:59;
- 04.11.2026: 09:59 и 18:59, как у ДСВД.

В 3,315 междневных переходах по всем символам есть 78 переходов длительностью 3,310 минут: 2 закрытых выходных периода × 39 символов. Они соответствуют закрытым выходным 12–13.09 и 24–25.10, а не внутрисессионным M1-пропускам.

### 0.3 Пересмотр неполных M5 с учётом сессий

В Coverage Classification v0.2 было:
- неполных M5 — 84,886;
- `INTERIOR_M5_BUCKET` — 80,823;
- first/last edge — 4,063.

Теперь известно, что `INTERIOR_M5_BUCKET` — слишком широкая категория: в неё попадают и бары аукциона закрытия, которые не являются обычным непрерывным торговым интервалом.

Session-aware разбор того же набора 84,886 баров дал:

| Session-aware категория | Баров |
|---|---:|
| Обычная активная сессия, будний день | 43,893 |
| Активная ДСВД, выходные | 34,485 |
| Аукцион открытия буднего дня | 2,432 |
| Аукцион открытия ДСВД, включая 4 ноября | 894 |
| Аукцион закрытия в обычный будний день | 2,445 |
| Последний неполный бар обычного буднего дня | 432 |
| Последний неполный бар ДСВД | 299 |
| Первый бар после аукциона открытия / поздняя первая сделка | 6 |
| **Всего** | **84,886** |

Аукционы открытия объясняют 3,326 неполных первых баров: 2,432 в будние дни в окне 06:50–06:59 и 894 в ДСВД в окне 09:50–09:59. Аукцион закрытия объясняет 2,445 неполных M5 с началом в 18:55 в обычные будни. В выходную ДСВД тот же интервал 18:55–18:59 является концом непрерывной сессии, а не будним аукционом закрытия.

### 0.4 Пересмотр внутридневных M1 gaps

Из 94,976 SAME_DATE разрывов session-aware классификация выделяет:
- 91,078 разрывов внутри активных торговых окон, где просто нет M1-записи;
- 3,828 разрывов полностью внутри буднего аукциона закрытия;
- 70 разрывов, пересекающих границу окна аукциона закрытия и активной сессии.

Из 91,078 active-session событий не следует автоматически, что источник потерял данные. В минутном свечном ряду отсутствие M1 может быть связано с отсутствием сделок, низкой активностью, торговым режимом конкретной бумаги/сессии либо проблемой выгрузки. Для определения причины нужны данные сделок/котировок или независимый источник.

Дополнительные факты:
- 1,436 внутридневных разрывов содержат не менее 5 отсутствующих M1 минутных слотов;
- 1,136 из них (79.1%) наблюдались в субботу/воскресенье на ДСВД;
- 295 — в обычные будни, 5 — на праздничной ДСВД 4 ноября;
- всего 11 событий содержат не менее 15 отсутствующих минутных слотов; 9 приходятся на ДСВД, 2 — на обычные будни;
- максимальный интервал — 24 минуты: NLMK, 19.09.2026, 17:37–18:01 (23 отсутствующих M1 слота).

Повторяющийся переход `18:54 → 18:57` обнаружен 2,402 раза, из них 2,388 — в обычные будни. Он совпадает с окном аукциона закрытия MOEX, начинающимся в 18:55. Поэтому этот кластер нельзя трактовать как обычные разрывы непрерывной сессии или доказательство потери записей.

### 0.5 Инструменты с наибольшей долей неполных M5

| Инструмент | Неполных M5 | Доля M5 |
|---|---:|---:|
| SNGS | 6,652 | 43.91% |
| FLOT | 5,589 | 36.88% |
| SPBE | 5,234 | 34.34% |
| PHOR | 5,161 | 33.90% |
| POSI | 4,781 | 31.40% |
| SVCB | 4,576 | 30.00% |
| MGNT | 4,462 | 29.28% |
| HEAD | 4,427 | 28.96% |
| NLMK | 4,001 | 26.20% |

Высокая доля — причина отдельно проверить ликвидность и режим данных, но не автоматическое основание исключать бумагу: выходные и аукционные режимы заметно влияют на этот показатель.

### 0.6 Session-Aware Coverage v0.3 — фактический локальный результат и следующий gate

Пакет `PROJECT_ALPHA_SESSION_AWARE_COVERAGE_V03` локально запущен пользователем 27.11.2026. Runner выполнялся в отдельном процессе `powershell.exe -NoProfile -ExecutionPolicy Bypass`; глобальная execution policy не менялась. Основной self-test, QA self-test и independent output QA завершились PASS.

Фактические итоги:

| Метрика | Результат |
|---|---:|
| Символы | 39 |
| Calendar dates | 90 |
| Active dates | 86 |
| Closed/off-weekend dates в контрольном календаре | 4: 2026-09-12, 2026-09-13, 2026-10-24, 2026-10-25 |
| Incomplete M5 | 84,886 |
| M1 gap records | 98,291 |
| Active-session gaps без M1 bar | 91,078 |
| Полностью внутри closing auction window | 3,828 |
| Пересекают closing-auction/active границу | 70 |
| Cross-date session transitions | 3,315 |
| Active-session review queue | 500 строк |

Распределение incomplete M5:

| Session-aware класс | Записей |
|---|---:|
| `DSVS_ACTIVE_SESSION_PARTIAL` | 34,485 |
| `DSVS_FIRST_BAR_AFTER_OPENING_AUCTION_PARTIAL` | 1 |
| `DSVS_OPENING_AUCTION_PARTIAL` | 894 |
| `DSVS_SESSION_END_PARTIAL` | 299 |
| `WEEKDAY_ACTIVE_SESSION_PARTIAL` | 43,893 |
| `WEEKDAY_CLOSING_AUCTION_PARTIAL` | 2,445 |
| `WEEKDAY_FIRST_BAR_AFTER_OPENING_AUCTION_OR_LATE_FIRST_TRADE` | 5 |
| `WEEKDAY_MORNING_OPENING_AUCTION_PARTIAL` | 2,432 |
| `WEEKDAY_SESSION_END_PARTIAL` | 432 |
| **Всего** | **84,886** |

Распределение M1 gap records:

| Session-aware класс | Записей |
|---|---:|
| `ACTIVE_SESSION_NO_M1_BAR` | 91,078 |
| `CLOSING_AUCTION_WINDOW` | 3,828 |
| `CROSSES_CLOSING_AUCTION_AND_ACTIVE` | 70 |
| `CROSS_DATE_SESSION_TRANSITION` | 3,315 |
| **Всего** | **98,291** |

Independent output QA подтвердил: все значения сходятся с деталями; calendar rows = 90; active dates = 86; 4 указанные даты не содержат торговых записей; 04.11.2026 special session сопоставлена с exchange trading date 05.11.2026; нет partial records на closed dates; cross-date gap reconciliation прошёл; top-500 review queue содержит 500 строк; source SHA256 до/после совпадают. Все gap/partial rows сохраняют unresolved cause; QA отдельно подтверждает, что причины не заявлены как доказанные.

Пути пользователя:
- Runner package: `C:\New\TradingRobot\_PROJECT_ALPHA_SESSION_AWARE_COVERAGE_V03`
- Output: `TradingRobotData\alpha_multistock_history_v01\20260825_20261122\coverage_session_aware_v03`

**Что PASS действительно подтверждает:** согласованность количества записей, их session/calendar-классификацию, маппинг 4 ноября, целостность входных CSV и read-only / no-network / no-orders режим.

**Что PASS не подтверждает:** экономическую причину каждого отсутствующего M1, факт отсутствия сделок в каждой такой минуте, качество исходного feed в каждом gap, допуск инструмента к сигналам или прибыльность стратегии. `ACTIVE_SESSION_NO_M1_BAR` остаётся диагностическим классом, а не `FEED_ERROR` и не автоматическим запретом инструмента.

### 0.7 Следующий этап и правила допуска

Фактические CSV `coverage_session_aware_v03` получены и исследованы. Следующий gate — запустить CORE39 Data Quality Gate v0.4 локально; он формирует полную очередь из 1 420 active-session gaps с 5+ missing M1 slots, annotates 84 886 partial M5 и создаёт per-symbol session-eligibility template. После v0.4 нужно заполнить historical per-instrument DSVS/УДС/ВДС crosswalk, затем строить strict M5 candidate и индикаторы.

До завершения v0.4 и historical per-instrument session eligibility crosswalk:
1. Не объединять weekday regular, weekend DSVS и holiday DSVS в одну статистическую группу без признака режима.
2. Отделять аукционы открытия/закрытия от непрерывной торговой сессии в M5 исследовании.
3. Для дневных агрегатов использовать `exchange_trading_date`, а не только календарную дату.
4. Не forward-fill, не интерполировать и не синтезировать отсутствующие бары.
5. Не маркировать active-session gap как feed error без независимого подтверждения.
6. Не исключать инструмент только по доле incomplete M5: анализировать объём, число сделок, спред, режим сессии и доступную ликвидность.
7. Первые тесты стратегии проводить с отдельным контролем обычных будней и дополнительных сессий выходных/праздников.

Официальные страницы MOEX, использованные для календарной проверки:
- расписание торгов на рынке акций: https://www.moex.com/a1684
- расписание выходных сессий 2026: https://www.moex.com/n95564
- обновление календаря выходных сессий 2026: https://www.moex.com/n103931
- расписание ноября 2026: https://www.moex.com/n104837
- отдельное объявление о сессии 04.11.2026: https://www.moex.com/n105655
- расписание самой ДСВД: https://www.moex.com/a8920

**Граница достоверности:** calendar/session overlay — это классификация по официальному расписанию. Она не доказывает, почему отсутствовал конкретный M1 бар. `PASS` в QA подтверждает согласованность структуры, количества строк и календарной разметки, но не подтверждает качество потока сделок и не является допуском к реальной торговле.

---


### 0.8 Разбор реального Session-Aware v0.3 output archive и Data Quality Gate v0.4

Пользователь передал архив `coverage_session_aware_v03_results_20261127.zip`. В архиве 10 файлов, включая полные детализации M1 gaps (98 291 строк), partial M5 (84 886 строк), top-500 очередь, symbol summary и календарь на 90 дат.

**Независимый пересчёт v0.3 output** обнаружил, что в v0.3 хранилась только top-500 очередь. По полной M1 gap таблице:
- `ACTIVE_SESSION_NO_M1_BAR`: 91 078 событий;
- 1–4 missing M1 slots: 89 658;
- 5+ missing M1 slots: 1 420;
- 15+ missing M1 slots: 11;
- top-500 cover: 500/1 420 = 35.21%; 920 событий >=5 отсутствующих минут не попадали в старую очередь.

Ранее зафиксированное число 1 436 same-date gaps >=5 reconciles как:
- 1 420 `ACTIVE_SESSION_NO_M1_BAR`;
- 11 `CLOSING_AUCTION_WINDOW`;
- 5 `CROSSES_CLOSING_AUCTION_AND_ACTIVE`.

Для активных gaps >=5 по календарю:
- 1 136 `WEEKEND_DSVS`;
- 279 `WEEKDAY_NORMAL`;
- 5 `HOLIDAY_DSVS`.
80.35% событий относятся к выходной/праздничной ДСВД. Это распределение не доказывает отсутствие сделок или потерю feed.

11 active-session событий имеют >=15 missing M1 slots: 9 на WEEKEND_DSVS, 2 в обычные будни. Максимум — NLMK 19.09.2026 17:37–18:01 (23 слота). Очередь v0.4 включает все 1 420 активных событий с >=5 слотами; >=15 получают priority 1, 5–14 — priority 2. Эти уровни служат triage, не causal labels.

В `partial_m5_session_aware_v03.csv` — 84 886 partial M5. Из них:
- 43 893 `WEEKDAY_ACTIVE_SESSION_PARTIAL`;
- 34 485 `DSVS_ACTIVE_SESSION_PARTIAL`;
- 5 771 opening/closing auction partials;
- 737 session boundary/post-opening classes.
78 378 (92.33%) относятся к активным сессиям будних дней/ДСВД. Для strict continuous baseline они временно помечаются как не допущенные до cause review; исходные строки сохраняются для sensitivity analysis. Это не доказывает ошибочность их OHLC.

**Дополнительное обязательное ограничение:** per-security session eligibility нужно хранить отдельно от общего календаря. MOEX предоставляет по каждой ценной бумаге отдельные признаки допуска к ДСВД, утренней УДС и вечерней ВДС через SecuritiesListing/ISS. Официальный Additional Trading Conditions document, введённый с 14.09.2026, имеет отдельные колонки этих признаков; это не позволяет автоматически переносить статусы на даты до вступления документа или считать все сессии доступными каждой бумаге. До исторического crosswalk нельзя объявить weekday morning/evening/DSVS данные гарантированно активными для каждого тикера.

Подготовлен пакет `PROJECT_ALPHA_CORE39_DATA_QUALITY_GATE_V04`:
- основной read-only классификатор, который создаёт полный 1 420-row review queue;
- session class policy и отдельные labels для partial M5;
- symbol-level quality triage;
- 39-symbol historical session eligibility template (поля намеренно оставлены UNVERIFIED);
- independent QA и runner;
- актуальный `PROJECT_ALPHA_MASTER.md`.

Пакет v0.4 прошёл self-tests и локальный запуск на переданном архиве v0.3 в рабочей среде: 1 420 review rows, 84 886 partial M5 policy rows, 39 symbols; independent QA PASS; входные хеши не изменились. Это **не** подтверждение пользовательского локального запуска: его ещё предстоит выполнить.

Пути по умолчанию на компьютере пользователя:
- Input: `TradingRobotData\alpha_multistock_history_v01\20260825_20261122\coverage_session_aware_v03`
- Output: `TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_data_quality_gate_v04`

**Следующая последовательность:**
1. Запустить v0.4 локально и прислать лог/выходной ZIP.
2. Заполнить historical per-instrument DSVS/УДС/ВДС eligibility crosswalk с `valid_from`/`valid_to`, включая редакцию списка для дат до 14.09.2026.
3. Построить отдельные partitions: weekday main continuous baseline; weekday morning/evening sensitivity; DSVS/holiday sensitivity; auctions/boundaries.
4. Только после этого строить strict M5 candidate и проводить независимый QA EMA20/50, RSI14, ATR14, Momentum.

До выполнения этих пунктов ни один инструмент не получает автоматического допуска к торговым сигналам.

## 1. Назначение проекта

PROJECT ALPHA — система сбора рыночных данных, аналитики и поиска торговых возможностей на российских акциях Московской биржи. Цель текущей разработки — построить проверяемую исследовательскую систему, которая:
- собирает котировки, свечи и объёмы;
- рассчитывает технические индикаторы;
- динамически обнаруживает и ранжирует акции MOEX по ликвидности, качеству данных и пригодности к сканированию;
- собирает историю и выполняет сканирование на выбранной динамической вселенной, а не на фиксированном списке тикеров;
- формирует события-кандидаты;
- оценивает их относительно сопоставимых контрольных наблюдений;
- проверяет статистическую и экономическую устойчивость;
- после исследований проходит отдельный backtest и paper trading.

**Ключевой принцип:** найденная статистическая аномалия не равна прибыльной стратегии. Ни один сигнал не должен переходить в реальную торговлю только на основании положительного среднего результата.

## 2. Технологии и окружение

| Компонент | Текущая конфигурация |
|---|---|
| Рынок | Московская биржа (MOEX) |
| Брокерский контур | SberИнвестиции |
| Терминал | QUIK 12.8.4.9 |
| Интеграция терминала | QLua |
| Язык исследований | Python |
| Python в рабочей среде | 3.15.2 (по последним данным пользователя) |
| Библиотеки | pandas 3.1.1, NumPy 2.5.5 (установлены 23.11.2026) |
| IDE | Visual Studio Code |
| Начальный режим | виртуальная торговля / paper trading |

Версии Python и библиотек относятся к последней сообщённой конфигурации и могут меняться. Для воспроизводимости следует сохранять `python --version` и `python -m pip freeze` в отчёте окружения.

## 3. Инструменты и исследуемая стратегия

### 3.1 Динамическая вселенная инструментов

**Архитектурное требование:** робот не ограничивается SBER или фиксированным набором из пяти тикеров. Он должен обнаруживать торгуемые акции MOEX, обновлять вселенную по мере изменения рынка, исключать инструменты только по прозрачным критериям и ранжировать все прошедшие фильтры бумаги по качеству текущих возможностей.

Пять бумаг GAZP, LKOH, SBER, OZON и T — это текущий исторический пилотный набор, по которому уже есть M5/индикаторные данные. Это **не** окончательная вселенная робота и не белый список для будущего.

В проекте уже существуют:
- `alpha_moex_market_universe_v02.py` — обнаружение торгуемых инструментов MOEX ISS;
- `alpha_moex_instrument_master_v01.py` — официальный справочник и тип/класс инструмента;
- `alpha_moex_liquidity_v02.py` — исторические данные качества и ликвидности;
- `alpha_moex_universe_rank_v03.py` — динамический join, eligibility, liquidity tier и ранжирование;
- `alpha_moex_multistock_scanner_v02.py` — динамический технический сканер, принимает watchlist-файл или явный список SECID.

На архивном снимке данных (as-of 2026-11-20) получено 531 обнаруженное SECID, из них 260 common/preferred TQBR equity candidates; 83 прошли текущие фильтры сканирования: 39 CORE_LIQUIDITY и 44 EXPANDED_LIQUIDITY. Ещё 145 оставлены в research-only ниже текущего порога ликвидности, 17 требуют построения/доработки данных, 28 требуют review, 258 относятся к неакционным или пока неразрешённым типам. Эти числа зависят от текущей выборки и порогов, это не постоянный лимит и не подтверждение брокерской доступности.

Пороговый минимум v0.3: TQBR common/preferred, подтверждённый master join, приемлемые флаги риска/квалифицированного инвестора, покрытие свечами не ниже 95%, активность не ниже 80%, свежесть до 3 календарных дней, p25 дневного оборота не ниже 10 млн руб. CORE начинается с p25 >=100 млн руб.; EXPANDED — от 10 млн руб. до CORE. По умолчанию max_watchlist=0 (без жёсткого ограничения количества тикеров).

39 CORE_LIQUIDITY — это кандидаты для свечного сканирования, а не подтверждённые кандидаты стакана. В локальном запуске 23.11.2026 `orderbook_subscription_candidate_count=0`: в коде этот флаг требует более строгого набора условий, чем CORE tier (включая coverage >=99.999% и latest_candle_age_days == 0). Причину по конкретным бумагам нужно подтвердить распределением `latest_candle_age_days`/`coverage_pct` в output CSV. Это не блокирует сбор M1/M5 и candle-based scanner. Даже непустой список не подтверждал бы реальную доступность подписки в QUIK/SberInvest.

### 3.2 Основная исследовательская гипотеза
Trend Following + Momentum + volatility filter.

Индикаторы:
- EMA 20 и EMA 50;
- RSI 14;
- ATR 14;
- Momentum.

Эти индикаторы — исходный набор для исследования, а не утверждённые торговые правила. Пороговые значения, фильтры, направление и условия входа не считаются окончательными до сравнительного тестирования.

### 3.3 Риск и торговые ограничения
- В первую очередь виртуальная торговля.
- Учитывать комиссии, спред, проскальзывание и ликвидность.
- Не заявлять прибыльность без out-of-sample проверки и симуляции исполнения.
- Не отправлять реальные заявки без явного отдельного решения пользователя.
- Оценивать просадку, риск на сделку, одновременные позиции и портфельную кривую.

## 4. Рабочие каталоги

Основной каталог:
`C:\New\TradingRobot`

Основные подпапки:
- `C:\New\TradingRobot\Quik`
- `C:\New\TradingRobot\Python`
- `C:\New\TradingRobot\TradingRobotData`

Среда разработки — Visual Studio Code.

Точные имена файлов меняются по мере разработки. Не удалять исторические версии скриптов, отчётов и наборов данных до проверки зависимостей и создания архива.

## 5. Архитектура и этапы разработки

Принятая логическая последовательность:

1. Динамическое обнаружение и ранжирование universe MOEX.
2. Подключение QUIK и сбор текущих котировок.
3. Python Data Engine и сбор исторических свечей/объёмов по динамическому списку.
4. Независимый M1/M5 quality audit, coverage audit и session-aware overlay.
5. Аналитика EMA, RSI, ATR, Momentum и dynamic cross-sectional scanner.
6. Фильтрация/классификация новостей и независимое исследование News-to-Price correlation.
7. Risk Manager и защита от сбоев.
8. Portfolio backtest с издержками/исполнением.
9. Paper Trading.
10. Только после независимой проверки — отдельное решение о следующем режиме эксплуатации.

### 5.1 Сбор данных и качество
Исторически зафиксированные итоги предыдущих проверок:
- M1: 1 472 826 строк;
- M5: 298 412 строк;
- полные M5: 287 625;
- неполные M5: 10 787;
- session-aware календарь: 335 дат, включая стандартные расширенные сессии, выходные/праздничные DSWD и ожидаемые дни без торгов;
- индикаторы: 298 412 строк, 287 625 допустимых, 287 380 готовых, 245 warm-up;
- QA ошибок индикаторов: 0.

Данные значения — снимок предыдущих этапов, не гарантия текущего состояния папок. Перед повторным использованием сверять с актуальными файлами и метаданными.

### 5.2 Новости
В проекте присутствуют модули сбора и классификации новостей, включая различные версии `alpha_news*`. Новостной поток должен проходить проверку времени публикации, дублей, надёжности источника, связи с эмитентом/сектором/рынком, типа события и направления/неопределённости влияния.

**Обязательная связка:** News Engine → event identity/scope → публикация по времени → первая доступная полная M5-свеча → forward price/volume response → peer-relative return → оценка связи/корреляции. Прямая новость эмитента не распространяется на все акции; общерыночные события применяются только при явном подтверждении широкой области влияния. Неопределённые halt/restriction/regulatory notices не считаются market-wide.

В классификаторе v0.5.4 нет готовой калиброванной polarity (positive/negative/neutral). Severity и confidence нельзя подменять направлением новости. До разработки и QA polarity-функций корреляции по severity/confidence остаются описательными и не могут служить торговым фильтром.

## 6. Исследовательский конвейер

### 6.1 Scanner и события
Сканер формирует WATCH-события. События используются как исследовательские наблюдения, а не готовые торговые заявки.

### 6.2 Forward-return study v0.2
Ранее зафиксировано:
- 69 236 WATCH-вариантов;
- 287 194 из 346 180 forward outcomes доступны (82,96%);
- 58 986 пропусков;
- доходности на этом этапе валовые, до торговых издержек.

### 6.3 Matched baseline v0.3
Исходный CSV:
`alpha_matched_baseline_pairs_v03.csv`

Расположение:
`C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20251122_20261121\coverage_audit_v01\multistock_matched_baseline_v03`

Ключевые параметры построения контроля:
- 20 предыдущих торговых сессий;
- максимум 3 контроля на событие;
- не более одного контроля на предыдущую сессию;
- временной допуск 15 минут;
- контролы только из строго предшествующих сессий;
- вход — OPEN следующего полного подходящего M5-бара;
- выход — CLOSE выбранного forward-бара;
- горизонты 1/3/6/12/24 M5-бара;
- доходности до издержек.

Известные размеры:
- 69 236 WATCH-вариантов;
- 30 080 уникальных эпизодов;
- 692 360 попыток сопоставления;
- 537 192 сопоставленные строки;
- 155 168 несопоставленных строк;
- покрытие сопоставления 77,59% в общей попытке;
- покрытие валидных treatment около 93,52%.

CSV использует `;` как разделитель колонок. Внутри полей `valid_control_datetimes` и `valid_control_returns_pct` параллельные элементы разделены `|`. Эти списки нельзя разбирать через `;`.

### 6.4 Контрольные идентификаторы и зависимости
Control key в аудитах:
`symbol|horizon_minutes|control_datetime`

Один и тот же контроль может использоваться:
- в нескольких event rows;
- в разных датах treatment;
- в разных подтверждениях;
- в разных направлениях;
- в разных горизонтах / контрольных пулах, если ключ совпадает по символу, горизонту и времени.

Повторное использование означает зависимость наблюдений. Поэтому количество matched rows не равно количеству независимых статистических наблюдений.

## 6.5 Dynamic Universe Rank v0.3 и Dynamic Scanner v0.2

`alpha_moex_universe_rank_v03.py` соединяет MOEX market discovery, instrument master, liquidity table и optional order-book watchlist по SECID. Сохраняет полный audit universe, формирует отдельный сигнал-скан watchlist и предварительный order-book candidates. В архивной проверке: 531 уникальных SECID; 260 common/preferred TQBR candidates; 83 scan-eligible (39 core + 44 expanded); 145 research-only; 17 data-build-required; 28 review-required; 258 non-equity/unresolved. Источник — snapshot текущих CSV, as-of 2026-11-20.

`alpha_moex_multistock_scanner_v01.py` был ограничен `DEFAULT_SYMBOLS = [GAZP, LKOH, SBER, OZON, T]`. В v0.2 создан новый модуль `alpha_moex_multistock_scanner_v02.py` без фиксированного тикерного списка: он читает SECID из ранжированного watchlist-файла или принимает явный динамический список, проверяет полноту индикаторной истории и строит cross-sectional ranking. v0.1 сохранён без изменений.

Архивный тест v0.2 на пяти доступных исторических символах (dataset key `20260824_20261121`) обработал 76 909 строк, из них 73 714 scanner-ready. Последнее сечение на 2026-11-21: T получил long score 70/downside 35 (`LONG_SETUP_WATCH`); GAZP/LKOH были в `DOWNSIDE_PRESSURE_WATCH`; SBER/OZON — `NO_CLEAR_SETUP`. Это проверка работы кода на старом пилотном покрытии, а не рекомендация торговать T.

Полный динамический scan всех 83 кандидатов ещё не выполнен: M5 history / session overlay / indicators сейчас архивно доступны лишь для пяти акций. Следующий data build должен взять SECID из ranked watchlist, собрать данные батчем и пройти session-aware/indicator stages с одним и тем же набором символов. Любая акция без достаточной истории или без индикаторной готовности не попадает в текущий cross-sectional ranking.

## 6.6 News-to-Price Event Study v0.1

Создан read-only `alpha_news_price_event_study_v01.py`. Время публикации ISO-8601 переводится в Europe/Moscow; вход — OPEN первой полной M5-свечи, которая дополнительно имеет точное совпадение в Session-Aware v0.2 overlay с `decision_eligible=Y` и `quality_flag=COMPLETE_CONTINUOUS_BAR`, а время начала которой не раньше публикации; аукционы и частичные бары исключены. Горизонты — 1/3/6/12/24 eligible-бара (5/15/30/60/120 nominal минут). Для каждого события рассчитываются raw return, медианный peer return и peer-relative return, объём относительно trailing 20-bar median и pre-event 30m return. Market-wide correlation агрегируется до одной строки на уникальный `event_id`, чтобы одна общая новость не превращалась в пять независимых наблюдений.

Консервативная привязка: SYMBOL events идут только к SECID из классификатора; broad proxy допускается только для `MACROECONOMIC_STATISTICS` с нужным classification reason и для policy-decision CENTRAL_BANK с заголовком, начинающимся «Банк России принял». Неопределённые MARKET_SHOCK/REGULATORY и популярные статьи о фьючерсе на ключевую ставку не broadcast-ятся по всем эмитентам.

Архивный тест на данных до 2026-11-21:
- 1 201 уникальная новость и 5 доступных M5-историй (GAZP, LKOH, OZON, SBER, T);
- 78 отображённых event-symbol pairs: 75 broad proxies (15 событий × 5 бумаг) и 3 прямые symbol-specific pairs;
- 84 прямые привязки к тикерам остались без M5 истории;
- 1 099 событий не были маппированы (unresolved/неподходящий scope);
- 390/390 реакций по пяти горизонтам рассчитаны; событий без будущей свечи — 0;
- все 298 412 строк session overlay сопоставлены с M5; eligible continuous bars: GAZP 59 167, LKOH 57 847, OZON 53 479, SBER 59 447, T 57 685.

Описательная Spearman на 30-минутном горизонте и на одной записи на event_id: severity vs абсолютное peer-relative движение — rho=0,196824 (n=18); severity vs signed peer-relative движение — rho=−0,052486 (n=18). Для market-wide subset n=15: rho=0,045433 и −0,363461 соответственно. Для прямых symbol-specific событий n=3 — слишком мало наблюдений для выводов. Это **не доказательство зависимости, прогноза или причинного влияния**; даты могут быть зависимы, событий мало, polarity не размечена, окно M5 имеет только пять символов.

В v0.1 `sentiment_polarity_available=false`. Следующий этап должен создать отдельную polarity/relevance модель с human-review sample, использовать source/event category, issuer/sector mapping, direction/novelty/expectation-surprise, затем валидировать event windows на расширенной M5 вселенной. Пока новостной модуль не влияет на торговые оценки.

## 7. Журнал robustness validation

### 7.1 v0.1 — первичная устойчивость
- 300 групп.
- Первоначальные выводы были предварительными.
- Шесть групп GAZP SHORT имели BH q менее 0,05, все с отрицательным эффектом.
- Положительных групп после BH-коррекции не найдено.
- Издержки ещё не моделировались.
- Были ограничения по кластеризации и разнице estimand между точечной оценкой и bootstrap.

### 7.2 v0.2 — ошибочная версия
В первом парсере списки control fields ошибочно разбирались по `;`, а не `|`. Из-за этого большая доля корректных строк отбрасывалась. Результаты этой версии **не использовать**.

### 7.3 v0.2.1 — исправленная двухкластерная оценка
Исправлено чтение pipe-delimited control lists:
- прочитано 692 360 строк;
- matched source rows 537 192;
- unmatched 155 168;
- валидно использовано 537 192;
- malformed matched rows 0;
- 300 групп;
- 250 distinct matched dates;
- TEST cutoff: 2026-08-07;
- входной файл остался неизменным.

В предыдущем анализе после BH-коррекции ни одна из 300 групп не сохранила статистическую значимость. Минимальный q полной выборки был около 0,8394; минимальный q тестового семейства — около 0,8118. Эти показатели следует считать снимком предыдущего анализа, не заменой нового пересчёта.

### 7.4 v0.3 — издержки и помесячная концентрация
Проверены сценарные round-trip затраты 0,05%, 0,10%, 0,15%, 0,20%, 0,30%.
По предыдущему анализу ни одна группа не сохраняла положительный средний эффект даже после сценария 0,05%.
Выполнены помесячные leave-one-month-out проверки. Агрегаты не позволяли сделать leave-one-day-out или leave-one-control-out.

### 7.5 v0.4.2 — event-level leave-one-out
Подтверждено:
- 692 360 строк;
- matched 537 192;
- unmatched 155 168;
- malformed matched 0;
- 300 групп;
- 250 дат;
- 63 726 уникальных event_id;
- 130 542 уникальных control keys;
- 128 758 control keys используются больше одного раза;
- source hash до/после совпал.

Предыдущая сводка сообщала, что 52 положительные и 186 отрицательные группы сохранили знак после исключения любого одного дня и любого одного control key. Это проверка чувствительности, не оценка причинности и не статистическая значимость.

В исходном CSV отсутствует готовый признак рыночного режима, поэтому market-regime таблица пустая. Нельзя выводить режимы из доходностей задним числом.

### 7.6 v0.5 — reuse caps, inverse weighting, overlap purge
Версия v0.5 подготовлена для исследования:
- ограничения повторного использования контролей 1/2/3 внутри стратегической группы;
- пять фиксированных seeds для оценки зависимости greedy-selection от порядка;
- inverse reuse weighting по глобальной частоте control key;
- очистка перекрывающихся treatment окон внутри стратегической группы.

**v0.5.1 — оптимизированный парсер** заменяет медленные построчные `DataFrame.loc` обращениями через `itertuples`, сохраняя row-level validation. В каждом пакете должен присутствовать этот главный документ `PROJECT_ALPHA_MASTER.md`.

Статус v0.5.1: полный запуск и анализ проектных результатов завершены 23.11.2026. Контрольный лог:
- source rows: 692 360;
- matched candidates: 537 192;
- unmatched/incomplete: 155 168;
- valid matched rows: 537 192;
- malformed: 0 (0,000%);
- groups: 300;
- торговых дат: 250;
- уникальных event_id: 63 726;
- уникальных global control keys: 130 542;
- всех ссылок на контроли: 1 431 928;
- reuse caps: 1/2/3; 5 seeds: 11, 29, 47, 71, 101;
- input unchanged: True.

Ключевые результаты v0.5.1:
- cap 1 удержал около 44,92–44,95% matched-строк; cap 2 — 72,05–72,09%; cap 3 — 86,16–86,18%.
- Все пять seed-оценок оставались положительными у 43 групп для cap 1, 47 для cap 2 и 57 для cap 3.
- Пересечение baseline-positive + positive for all five seeds at cap 1/2/3 + positive inverse-reuse equal-event estimate + positive overlap-purged estimate составило 19 групп: OZON 9, T 7, LKOH 2, GAZP 1, SBER 0.
- Ни одна группа не имела median-over-seeds cap estimate выше 0,05%; в прежнем cost-scenario 0,05% ни один исходный валовый эффект также не проходил порог.
- В inverse weighting две группы оказались выше 0,05% при event-weighted estimator, но equal-event estimator по тем же группам дал лишь +0,03111% и +0,01897%. Это демонстрирует чувствительность к пере-взвешиванию самих событий.
- Overlap purge оставил 463 491 из 537 192 строк (86,28%); удалено 73 701 (13,72%). Retention по горизонтам: 5м 100%, 15м 97,07%, 30м 87,22%, 60м 74,79%, 120м 60,40%.
- Общий event-weighted эффект после overlap purge остался отрицательным: −0,00532% против −0,00592% до purge.
- Cap применяется внутри стратегической группы, не глобально между всеми группами. Поэтому межгрупповая зависимость от общих controls остаётся.
- Overlap purge использует приближение event timestamp + 5 минут и горизонт в wall-clock minutes; для точного purge нужен M5 bar index.

Интерпретация: есть 19 устойчивых по знаку исследовательских групп, но ни одна не подтверждена как прибыльная после издержек. Наиболее устойчивые кандидаты по сочетанию cap 1/2/3, inverse equal-event и overlap purge — OZON SHORT (C2/120 ALL_NON_WATCH; C3/60 NO_CLEAR_SETUP), T LONG (C1/30 ALL_NON_WATCH) и OZON SHORT (C1/15 NO_CLEAR_SETUP). Это исследовательские кандидаты, не торговые сигналы.

### 7.7 v0.6 — точные M5 интервалы и cluster-aware inference
Пакет v0.6 подготовлен 23.11.2026; синтетический QA пройден.
В отличие от v0.5.1, v0.6 использует уже сохранённые в matched baseline поля `treatment_entry_datetime` и `treatment_exit_datetime` и сопоставляет их с реальными строками:
- `m5/<SYMBOL>_m5.csv`;
- `coverage_audit_v01/session_aware_v02/alpha_multistock_session_m5_overlay_v02.csv`.

Для каждого matched outcome проверяются:
- точное наличие entry/exit баров;
- единая дата и session phase;
- стандартная continuous phase;
- `decision_eligible=Y`;
- `COMPLETE_M1_5_OF_5`;
- точное количество forward M5 bars;
- шаг ровно 5 минут внутри окна;
- пересчёт side-adjusted доходности из entry OPEN и exit CLOSE.

Overlap purge использует закрытые интервалы индексов M5 `[entry_bar_index, exit_bar_index]` внутри каждой стратегической группы.

Inference воспроизводит подход v0.2.1: Cameron-Gelbach-Miller two-way cluster sandwich по treatment session date и повторно используемому control observation key, с date×control intersection, finite-cluster correction, normal-reference p-values и отдельной BH-коррекцией baseline и exact non-overlap семейств.

Статус: полный пользовательский запуск и первичный анализ завершены 23.11.2026. Контроль:
- pairs rows: 692 360; matched: 537 192; unmatched: 155 168;
- valid matched parsed: 537 192; malformed: 0;
- M5 bars loaded: 298 412 по пяти инструментам;
- overlay misses: 0 по каждому инструменту; bar quality mismatches: 0; duplicate M5 rows: 0;
- exact M5 mapping: 537 192 / 537 192 (100%); mapping failures: 0; exceptions CSV пустой;
- максимальное расхождение пересчитанной treatment доходности и исходной: 0,000000005 процентного пункта;
- точный overlap purge: 463 491 оставлено (86,28%), 73 701 удалено (13,72%);
- BH q < 0,05: 0/300 в baseline и 0/300 после exact purge;
- inputs unchanged: True для pairs, overlay и пяти M5 файлов.

Ключевые статистические результаты:
- baseline: 87 положительных средних из 300; 15 raw p < 0,05; minimum BH q = 0,8394;
- exact non-overlap: 86 положительных средних; 12 raw p < 0,05 (все отрицательные); minimum BH q = 0,8156;
- знак между baseline и exact purge совпал у 281/300 групп; у 19 изменился (10 positive→negative, 9 negative→positive);
- event-weighted общий mean excess: −0,005918% до purge и −0,005321% после purge;
- две группы OZON LONG C3/120m после purge превысили +0,05% валового excess, но обе имеют CI, включающий ноль, p=0,1459/0,2041 и BH q=0,8156. Не считать их доказанным преимуществом.

Cross-group dependence:
- 128 413 из 130 542 control keys (98,37%) используются более чем в одной стратегической группе; медиана — 6 групп на control key, максимум — 12;
- 27 987 из 28 015 episode_id (99,90%) повторяются между группами; медиана — 20 групп на episode_id, максимум — 30.
Это связано с вариантами одного эпизода по горизонту, подтверждению и control pool. Текущая двухсторонняя inference внутри каждой группы кластеризует по session_date и control key, но НЕ включает episode_id третьим измерением и не моделирует ковариацию между 300 гипотезами.

Вывод: точное M5 сопоставление подтвердило корректность исходных entry/exit returns и overlap purge. Но статистически подтверждённых групп после BH нет. Два валово сильных OZON LONG эффекта неустойчивы статистически и в v0.5.1 зависели от weighting/cap сценариев. Ни один сигнал не допускается в торговлю.

Ограничения: controls не overlap-purged отдельно; greedy earliest-start purge не оптимизирует число/вес событий; p-values используют normal reference без wild cluster bootstrap; cluster inference не включает episode cluster и cross-group covariance полностью; нет costs/fill simulation, portfolio equity curve или drawdown.

### 7.8 v0.7 — episode-aware inference и cross-group dependence

Пакет v0.7 прошёл synthetic QA и полный пользовательский запуск 23.11.2026. Входы: matched pairs v0.3 и exact M5 mapping audit v0.6. Полный прогон обработал 537 192 matched rows, malformed rows — 0, 300 стратегических групп. Exact M5 non-overlap purge оставил 463 491 строку (86,28%), удалено 73 701.

**Контроль целостности:** обе входные SHA-256 суммы до и после запуска совпали (`inputs_unchanged: true`); в mapping audit было 537 192 строки, невалидных mappings — 0, matched rows без mapping — 0.

Рассчитаны baseline и exact non-overlap семейства: CGM date×control×episode компоненты, 95% интервалы, normal-reference p-values, BH FDR, Holm FWER, Bonferroni, общий episode bootstrap с maxT для 300 групп и cross-group audits.

Результаты baseline:
- 87 положительных средних из 300; 15 сырых three-way/cluster p-values < 0,05;
- минимальный BH q = 0,839405; Holm < 0,05 — 0 групп; Bonferroni < 0,05 — 0;
- 36 сырых episode-bootstrap p-values < 0,05, но shared episode maxT < 0,05 — 0; минимальный maxT p = 0,140.

Результаты exact non-overlap:
- 86 положительных средних из 300; 12 сырых p-values < 0,05;
- минимальный BH q = 0,815591; Holm < 0,05 — 0; Bonferroni < 0,05 — 0;
- 31 сырой episode-bootstrap p-value < 0,05, но shared episode maxT < 0,05 — 0; минимальный maxT p = 0,226.

**Ключевая диагностика вложенности кластеров:** ни один `episode_id` не встречается на нескольких `session_date` (`episode_ids_with_multiple_dates: 0`). Во всех 300 группах и в baseline, и после purge число `date_episode_clusters` равно числу episode clusters, а число `control_episode_clusters` равно числу `date_control_episode_clusters`. Поэтому inclusion-exclusion компоненты по episode сокращаются как вложенные в date: `three_way_se_pct` в точности совпала с `two_way_date_control_se_pct` во всех 300/300 группах обоих семейств (максимальная абсолютная разница 0). Это не ошибка запуска, а свойство структуры данных. Следовательно, нельзя трактовать v0.7 как новое усиление marginal SE относительно v0.6; его дополнительная ценность — проверка общей episode-зависимости между 300 группами через shared bootstrap.

**Межгрупповая зависимость:** всего 28 015 уникальных episode IDs; 27 987 (99,90%) встречаются более чем в одной стратегической группе; медиана — 20 групп на эпизод, максимум — 30. Из 130 542 control keys 128 413 (98,37%) используются более чем в одной группе; медиана — 6 групп, максимум — 12. Shared episode maxT учитывает общие episode IDs между группами, но не делает совместный resampling control keys. Это остаётся важным ограничением.

Наиболее высокое положительное среднее после exact purge: OZON LONG, confirmation 3, horizon 120m, `HISTORICAL_ALL_NON_WATCH`: +0,084020% на 562 наблюдениях; raw p=0,145861; BH q=0,815591; episode-bootstrap CI95 [−0,002991%; +0,174492%]; shared maxT p=1,000. Это не подтверждённый edge.

Показательный baseline-кандидат T LONG C1/30m `HISTORICAL_ALL_NON_WATCH` имел +0,015365%, raw p=0,048316 и bootstrap CI выше нуля, но после exact purge его среднее снизилось до +0,013389%, CI пересёк ноль, raw p=0,097150, bootstrap p=0,072, maxT p=1,000. Это показывает, почему нельзя принимать решение по единичному сырому p-value.

**Вывод v0.7:** ни одна из 300 групп не подтверждена после коррекции множественных сравнений и shared episode maxT. Ни одну группу не назначать торговой стратегией; торговые правила не менять; реальные заявки не включать. Данные валовые, без комиссий, spread, slippage, исполнения, ликвидности, sizing, equity curve и drawdown.

**Ограничения:** (1) marginal three-way CGM в этой выборке свёлся к двухкластерной date×control оценке из-за вложенности episode в date; (2) shared maxT resamples episode IDs, но не resamples control keys совместно; (3) historical control outcome windows отдельно не overlap-purge-ятся; (4) контролы уже выбраны на предыдущем этапе; (5) 499 bootstrap replicates дают шаг p-value около 0,002; (6) нет costs/fill simulation/portfolio backtest. Следующая статистическая версия должна решать joint date/control/episode dependence и cross-group maxT, а не увеличивать число исследуемых вариантов без заранее заданной гипотезы.

## 8. Ограничения исследования, которые нельзя забывать

1. Matched baseline — наблюдательное сопоставление, не рандомизированный эксперимент.
2. Повторно используемые controls создают зависимость строк.
3. Контрольные наборы в исходнике уже отобраны; без полного пула альтернатив нельзя полностью перестроить matching после исключений.
4. Перекрывающиеся forward horizons создают зависимость между событиями.
5. Отсутствие market regime в исходнике требует присоединить календарные и рыночные признаки, а не угадывать режим.
6. Валовые доходности нельзя считать реализуемыми без спреда, комиссий и проскальзывания.
7. Нет завершённой портфельной симуляции: equity curve, concurrent positions, position sizing, exposure, drawdown.
8. Множественные сравнения требуют поправки (например, BH), а отбор кандидатов — отдельного неизменяемого future holdout.
9. Положительный mean effect и устойчивый знак не гарантируют прибыльность.
10. Никаких обещаний доходности.

## 9. Текущий статус и ближайшие задачи

### Подтверждено
- Сбор котировок QUIK/SBER на раннем этапе.
- Историческая сборка M1/M5 и контроль качества.
- Индикаторы и их математическая проверка.
- Scanner и WATCH события.
- Matched baseline v0.3.
- Robustness Validation v0.2.1, v0.3, v0.4.2, v0.5.1 и v0.6.
- v0.7: полный пользовательский запуск, 0 malformed, входы неизменны; statistical review завершён.
- Dynamic Universe Rank v0.3: archive snapshot test; 531 SECIDs, 83 scan-eligible.
- Dynamic Multi-Stock Scanner v0.2: synthetic QA и archive test на пяти доступных символах; входная логика уже не содержит фиксированного набора тикеров.
- News-to-Price Event Study v0.1: synthetic QA и archive event study; методика готова к расширению после наращивания M5 history.

### Завершено по v0.6–v0.8.1 preparation
- Exact M5 mapping: 537 192/537 192 (100%), 0 failures.
- Exact overlap purge: 463 491 retained, 73 701 purged.
- v0.7 обработал 537 192 matched rows и 300 групп; 0 malformed; input hashes unchanged.
- Ни одна группа не прошла BH, Holm, Bonferroni или shared episode maxT на уровне 0,05 — как до, так и после exact non-overlap.
- Установлено, что episode_id вложен в session_date, поэтому marginal CGM three-way SE совпала с date×control SE во всех 300 группах.
- Shared episode maxT min p: 0,140 baseline и 0,226 exact; при этом joint control-key resampling не выполнен.
- v0.8 dynamic universe archive snapshot: 531 discovered; 260 TQBR common/preferred; 83 scan-eligible (39 core, 44 expanded).
- Dynamic Scanner v0.2 archive test: 76 909 rows, 73 714 scanner-ready across five historic symbols; dynamic 3-symbol synthetic test passed.
- News event study: 1 201 unique events; 78 mapped event-symbol pairs; 390/390 horizon reactions valid; 84 direct issuer-symbol links lacked M5 coverage; market-wide unresolved notices were not broadcast.
- 30m severity/absolute peer-relative rho=0,196824 for 18 unique events (descriptive only); polarity not available and no causal conclusion is supported.

### Локальный запуск на втором компьютере: QA + Dynamic Universe Rank (23.11.2026)
Пользовательский PowerShell-лог подтверждает:
- четыре проверки на Windows/Python 3.15.2 завершились `SELF-TEST PASSED`: Universe Rank v0.3; Multi-Stock Scanner v0.2; News-to-Price Event Study v0.1.1 (UTC-to-Moscow fallback); Coverage Audit self-test.
- Четыре модуля скопированы в `C:\New\TradingRobot\Python`; прежние файлы предварительно сохранены в `C:\New\TradingRobot\_backup_before_v08_20261123_193216`. Главный паспорт скопирован в корень проекта.
- Все четыре входных CSV существуют: `alpha_moex_market_universe_v02.csv`, `alpha_moex_instrument_master_v01.csv`, `alpha_moex_liquidity_v02.csv`, `alpha_orderbook_universe_v03_watchlist.csv`. Исторический сборщик `alpha_moex_multistock_history_v01.py` также найден.
- Локальный Dynamic Universe Rank v0.3 завершился `COMPLETED`, `as_of_date=2026-11-23`, `Inputs unchanged: True (read-only)`.
- Фактический результат: 531 обнаруженный SECID (531 уникальный); 260 common/preferred TQBR; 83 scan-eligible; tiers: CORE_LIQUIDITY=39, EXPANDED_LIQUIDITY=44, RESEARCH_ONLY_BELOW_LIQUIDITY_FLOOR=145, DATA_BUILD_REQUIRED=17, REVIEW_REQUIRED=28, NON_EQUITY_OR_UNRESOLVED=258.
- `orderbook_subscription_candidate_count=0`. Код определяет orderbook candidate строже, чем CORE tier: CORE-кандидат должен дополнительно иметь не менее 99.999% coverage и `latest_candle_age_days == 0`. Рядовая детализация из CSV ещё не предоставлена, поэтому точный лимитирующий атрибут на каждом SECID не подтверждён. Нулевой список стакана не является блокером свечной истории.
- Output: `TradingRobotData\alpha_moex_universe_rank_v03_20261123`. Лог локального запуска приложен пользователем 23.11.2026.

### Локальная проверка CORE history dry-run (23.11.2026)
Пользовательский лог от 23.11.2026 подтверждает:
- CORE-список содержит ровно 39 SECID: `GAZP, LKOH, SBER, OZON, T, ROSN, NVTK, VTBR, YDEX, PLZL, TATN, SMLT, GMKN, X5, ALRS, VKCO, MAGN, SNGSP, AFLT, AFKS, SIBN, MGNT, TRNFP, CHMF, SPBE, RUAL, MOEX, SVCB, NLMK, SNGS, MTSS, POSI, PHOR, HEAD, SBERP, IRAO, MTLR, TATNP, FLOT`.
- Для всех 39: `coverage_pct=100.0`, `latest_candle_date=2026-11-20`, `latest_candle_age_days=3`, `orderbook_subscription_candidate=False`.
- Возраст 3 календарных дня на понедельник 23.11.2026 соответствует последней имеющейся пятничной дате 20.11.2026 и сам по себе не доказывает пропуск торговой сессии. Для свежести следует использовать MOEX trading calendar / last completed session, а не только разницу календарных дат.
- Причина нулевого списка стакана по текущей реализации определена: внутренний строгий флаг `orderbook_subscription_candidate` требует `stale_days == 0` (дополнительно к CORE/coverage). Поэтому все 39 с age=3 получают False. Это не блокирует M1/M5 candle history и candle scanner. Отдельно следует улучшить календарную логику допуска для стакана; нельзя вручную подменять False на True.
- `alpha_moex_multistock_history_v01.py --dry-run` успешно принял все 39 тикеров, board `TQBR`, M1 interval, период `2026-08-25`—`2026-11-22`; целевая папка: `TradingRobotData\alpha_multistock_history_v01\20260825_20261122`.
- Dry-run сообщил: no web requests, downloads, file writes, or trading operations. Значит, папка истории не была создана этим dry-run и M1 история ещё не загружена.

**Следующий gate — только `--probe`:** выполнить по одному read-only запросу MOEX на каждый из 39 SECID; проверить HTTP/ISS schema, наличие M1 строк, валидность числовых полей и порядок/уникальность первой страницы. Probe не сохраняет историю. Полный `--run` разрешать только при успешном результате 39/39.

**Критичное замечание по пайплайну:** history engine v0.1 строит первичные M5 и базовые индикаторы по M1, но не применяет session-aware eligibility. Эти `indicators\*_m5_indicators.csv` нельзя подавать в scanner как финальный источник. После успешной загрузки нужно последовательно выполнить `alpha_moex_session_aware_v02.py` → `alpha_moex_session_indicators_v02.py`; scanner должен читать только session-aware indicator output с `scanner_input_eligible=Y`. Исходные M1/M5 и промежуточные индикаторы сохраняются для аудита.

### Локальный MOEX probe 39/39 (23.11.2026)
Полный PowerShell-лог подтверждает, что все 39 CORE прошли read-only probe на MOEX ISS. По каждой бумаге: `HTTP OK`; columns OK; первая страница содержит 500 M1 строк; ошибки отсутствуют. Probe проверяет только первую страницу каждого SECID — это smoke-test доступности, а не полная история. Итог: `Successful symbols: 39/39`; `No historical files were changed`.

**Решение по следующему этапу:** вместо одновременного первого полного запуска на 39 бумагах выполнить GAZP pilot на том же диапазоне 2026-08-25—2026-11-22. При успехе запустить все 39 CORE; GAZP должен быть восстановлен из законченного page cache. Сохранённые page checkpoints не удалять. Первичные M5/индикаторы history engine не использовать как финальный scanner input до Session-Aware v0.2 и Session Indicators v0.2.

### Локальный QA после первого запуска v0.8 и исправление v0.8.1 (23.11.2026)
Пользовательский QA-лог показал:
- Dynamic Universe Rank v0.3 synthetic QA — PASSED.
- Dynamic Multi-Stock Scanner v0.2 synthetic QA — PASSED.
- Coverage Audit self-test — PASSED.
- News-to-Price QA завершился ошибкой `ZoneInfoNotFoundError: 'Europe/Moscow'`: в установленной Windows-сборке Python отсутствовала IANA timezone database/tzdata.
- Отдельно `Expand-Archive` не нашёл ZIP по пути `C:\New\TradingRobot\PROJECT_ALPHA_V08_COMPLETE.zip`; это ошибка пути к архиву, а не ошибка распаковки его содержимого.

В пакете v0.8.1 исправлен timezone handling: сначала используется IANA `Europe/Moscow`; при `ZoneInfoNotFoundError` применяется фиксированный UTC+03:00 fallback, предназначен только для текущего проверяемого диапазона 2025–2026. Источник timezone записывается в metadata. Для дат до 2014 и для будущей переносимости при возможном изменении правил следует установить `python -m pip install tzdata`.

Повторные synthetic QA после патча: Universe Rank — PASSED; Scanner — PASSED; News-to-Price, включая принудительно смоделированное отсутствие tzdata — PASSED; Coverage Audit self-test — PASSED. Это проверка в среде сборки и тест fallback, а не подтверждение запуска нового патча на ПК пользователя.

### Следующий исследовательский этап (план на 23.11.2026; исторический, обновлённый статус см. ниже)

> Этот план был составлен до завершения CORE39 загрузки. Пункты о повторном запуске CORE download для CORE39 уже закрыты; текущий gate — Coverage Classification v0.2 и session/calendar review.

1. Выполнить локальный запуск v0.8 пакета и пересчитать dynamic universe на актуальных MOEX/quality/liquidity CSV, не перезаписывая исторические источники.
2. Использовать rank watchlist для построения M1/M5 истории сначала для CORE_LIQUIDITY universe, затем добавить EXPANDED_LIQUIDITY. Перед полным download выполнить `--dry-run` и `--probe`; исходный архив из пяти символов не перезаписывать.
3. Для каждого нового набора SECID последовательно выполнить history → session-aware overlay → session-aware indicators → Dynamic Scanner v0.2. Один и тот же набор символов должен пройти все этапы; отсутствующие/неготовые символы не должны silently выпадать.
4. Расширить News-to-Price Event Study на новые M5 файлы; улучшить issuer/sector resolution, добавить вручную проверяемую polarity/impact labels и независимую выборку для проверки news-price response.
5. Разработать v0.9 joint multiway resampling/validation, которая одновременно сохраняет общие session dates, reused control keys и episode IDs между всеми 300 группами; провести synthetic stress QA.
6. Добавить independent future holdout после 2026-11-21 с заранее зафиксированными гипотезами и правилами.
7. Только если появится устойчивый net-of-cost кандидат — portfolio backtest со spread, commission, slippage, fills, liquidity, sizing, exposure, equity curve и drawdown. Затем Risk Manager, QUIK paper order lifecycle и длительный paper trading.

### Текущий CORE39 статус и следующий gate (27.11.2026)

Загрузка и независимая проверка CORE39 завершены. Coverage Audit v0.1, Coverage Classification v0.2 и Session-Aware Coverage v0.3 локально завершены; фактические результаты v0.3 приведены в разделе 6.10 и в снимке состояния раздела 0.

Session-Aware v0.3 обработал 39 символов, 90 calendar dates (86 active), 84,886 partial M5 и 98,291 M1 gap records. Independent output QA сверил каждую классификацию, 4 закрытые календарные даты и mapping специальной сессии 04.11 к exchange trading date 05.11. Source SHA256 до/после совпали; нет изменённых исходников, сетевого соединения или заявок.

**Анализ output directory `coverage_session_aware_v03` завершён.** Выявлено 1 420 active-session gap events с 5+ missing M1 slots; top-500 v0.3 покрывал 35.21% полной очереди. Подготовлен Data Quality Gate v0.4 с полной очередью и provisional policy. Пользовательский запуск v0.4 ещё не выполнен. Не путать `ACTIVE_SESSION_NO_M1_BAR` с доказанной потерей данных: все причины остаются unresolved. Не присваивать `FEED_ERROR` без независимого подтверждения.

До пользовательского запуска v0.4 и заполнения исторического per-instrument session eligibility crosswalk не утверждать signal eligibility на основании одного Session-Aware QA; не интерполировать и не создавать свечи; не повторять CORE39 download и не менять сырые M1/M5 без отдельной причины.


### Режим эксплуатации
Только исследование / виртуальная торговля. Paper execution можно использовать для проверки инфраструктуры без утверждения торгового edge. Реальные заявки выключены до независимой net-of-cost проверки, Risk Manager и успешного paper run.

## 10. Правила работы с версиями и файлами

1. Не перезаписывать исходные CSV и предыдущие версии результатов.
2. Каждый новый этап писать в отдельную папку `...\\robustness_validation_v0X...`.
3. Каждый пакет должен содержать:
   - основной `.py`;
   - QA `.py`;
   - stage `.md`;
   - этот `PROJECT_ALPHA_MASTER.md`.
4. В скриптах проверять source hash до/после и не продолжать при превышении допустимой доли malformed matched rows.
5. До запуска на полном проектном наборе проходить synthetic QA.
6. Для долгих процессов добавлять progress output и избегать повторных DataFrame `.loc` в больших циклах.
7. После пользовательского запуска собирать весь output directory в ZIP, проверять фактические результаты и затем обновлять этот master document.
8. Не менять торговые правила до завершения исследования и отдельного решения пользователя.

---

## 11. Журнал изменений главного документа

| Дата | Версия | Изменения |
|---|---|---|
| 2026-12-05 | Master v4.8 / EOD Research Engine v0.1 | На MOEX ISS D1 выполнено 149,517 строк/39 бумаг; EMA/RSI/ATR, momentum, prior highs/lows, realized volatility, volume ratios, cross-sectional ranks и breadth. Independent QA 20/20, synthetic tests 4/4. 44 zero-volume/positive-value и 5,873 weekend market-date rows сохранены/помечены. Finam-only retry дал NOT_FOUND 39/39; источник исключён до исправления adapter. P&L backtest отложен до corporate-action и market-calendar gates. |
| 2026-11-27 | Master v3.2 / MOEX session eligibility v0.5.1 hotfix | По результатам диагностики четырёх реальных monthly CSV обнаружен пропущенный alias: `tradedate` и `trade_session_date`; файлы имеют преамбулу `dra_trade_params`, пустую строку и затем header. В v0.5.1 добавлен full-schema header scan и alias mapping; QA теперь сверяет source manifest, parsed row totals, parse issue counts и hash manifest. Синтетический E2E 39×86: 3,354/3,354 verified, QA PASS; empty-source и malformed-source states также PASS. Реальные snapshots ожидают повторного запуска на компьютере пользователя; реальные флаги ещё не проверены. |
| 2026-11-27 | Master v3.0 / CORE39 Data Quality Gate v0.4 | Пользовательский запуск v0.4 завершён: 39 symbols, 91,078 active gaps, 1,420 active gaps >=5, 11 >=15, 84,886 partial M5 policy rows; полный review queue и independent output QA PASS (0 failures); source SHA256 unchanged; historical per-symbol eligibility остаётся UNVERIFIED. |
| 2026-11-27 | Master v2.9 / CORE39 Data Quality Gate v0.4 | Разобран реальный output ZIP v0.3: из 91 078 active-session gaps 1 420 содержат 5+ missing M1 slots; top-500 v0.3 покрывал 35,21%, 920 событий не попадали в review. Разница с ранее отмеченными 1 436 same-date >=5 — 11 closing-auction и 5 cross-boundary событий. Подготовлен v0.4 с полным queue, partial M5 policy, 39-symbol session eligibility template; package tests и independent QA прошли на переданном архиве; пользовательский запуск ещё ожидается. |\n| 2026-11-27 | Master v2.8 / Session-Aware Coverage v0.3 | Локальный запуск CORE39 прошёл: 39 symbols, 90 calendar dates, 86 active; 84,886 partial M5 распределены по 9 session-aware классам; 98,291 M1 gaps распределены на 91,078 active-session, 3,828 closing-auction, 70 cross-boundary и 3,315 cross-date; 500 top review queue; independent QA сверил count/calendar/mapping/source hashes; причины отдельных gaps/partial остаются unresolved. Следующий gate — review реальных output CSV. |
| 2026-11-24 | Master v2.6 / Coverage Classification v0.2 | Локальный классификатор прошёл на 39/39 CORE: 84,886 partial M5 (80,823 interior; 4,063 day-edge), 94,976 SAME_DATE и 3,315 CROSS_DATE gap records, 3,354 daily rows; SHA256 источников не изменился; independent output QA PASS по всем сверкам. Причины gap-ов и signal eligibility не утверждены; следующий gate — анализ output CSV и session/calendar review. |
| 2026-11-23 | Master v1.0 | Сведены архитектура, каталоги, инструменты, data pipeline, matched baseline, robustness v0.1–v0.5, контрольные размеры, ограничения и ближайшие задачи. |
| 2026-11-23 | v0.5.1 | Парсер переведён на `itertuples`; synthetic QA и полный проектный запуск пройдены; 537 192 matched, 0 malformed, 300 групп. Выполнен анализ reuse caps, inverse weighting и overlap purge; 19 групп устойчивы по знаку, но ни одна не проходит доказанный net-of-cost фильтр. |
| 2026-11-23 | v0.6 | Synthetic QA и полный проектный запуск пройдены: 537 192/537 192 точных M5 mapping, 0 failures; 463 491 оставлено после exact overlap purge; BH q<0,05 — 0 baseline и 0 exact. Выявлена сильная episode/cross-group dependence; детальный анализ завершён. |
| 2026-11-23 | v0.7 | Полный запуск: 537 192 matched, 0 malformed, 463 491 exact non-overlap. BH/Holm/Bonferroni/maxT значимых групп не нашли. Установлено точное сокращение CGM three-way до date×control из-за episode⊂date; shared episode maxT не resamples control keys. Master обновлён по фактическим результатам. |
| 2026-11-23 | Master v1.6 | Добавлены фактические результаты v0.7, nested-cluster finding, cross-group reuse audit и план joint multiway validation. |
| 2026-11-23 | v0.8 | Подготовлены dynamic universe rank, динамический scanner v0.2 и news-to-price event study; synthetic QA пройдены, архивные снимки разобраны. Полный 83-symbol M5 refresh и локальный пользовательский run ещё впереди. |
| 2026-11-23 | Master v1.7 | Зафиксировано, что пять исходных акций — только пилотное покрытие, утверждено требование динамической вселенной MOEX и отдельный новостной контур; добавлены измеренные ограничения и следующий план сбора данных. |
| 2026-11-23 | Package v0.8.1 / Master v1.8 | Исправлен `ZoneInfoNotFoundError` на Windows: IANA Europe/Moscow + UTC+03 fallback для дат >=2014, добавлены metadata и QA fallback. Исправлена инструкция поиска ZIP перед `Expand-Archive`. Все 4 synthetic QA проверки пройдены после патча. |
| 2026-11-23 | Master v1.9 / local run | На втором ПК четыре QA прошли; Dynamic Universe Rank на пользовательских CSV завершился: 531/531 SECID, 260 TQBR common/preferred, 83 scan-eligible (39 CORE + 44 EXPANDED), входы неизменны. |
| 2026-11-23 | Master v2.0 / CORE dry-run | Проверены все 39 CORE: coverage 100%, latest date 20.11.2026, age 3 calendar days. Dry-run истории прошёл без сети/записи. Выяснена причина 0 orderbook candidates — строгий `stale_days==0`; отмечено, что после history run обязателен session-aware overlay и session-aware indicator rebuild. |
| 2026-11-23 | Master v2.1 / MOEX probe | Read-only MOEX probe успешно прошёл для всех 39 CORE: HTTP/schema/поля/порядок первой страницы, 500 строк на SECID, 0 ошибок. История не сохранялась. Следующий этап — полная пагинационная загрузка одного GAZP как пилот; затем полный набор 39 CORE с использованием сохранённого GAZP checkpoint. |
| 2026-11-23 | Master v2.4 / QA JSON hotfix | Добавлен отсутствовавший `import json` в независимый QA-скрипт; устранено затенение дублирующегося `run_self_test`; добавлен JSON round-trip в self-test. `py_compile` и self-test прошли в среде сборки; локальная повторная финальная QA пользователя ожидается. История GAZP и рассчитанные overlay/indicators не перезапускаются. |
| 2026-11-24 | Master v2.5 / CORE39 history + coverage audit | 39 CORE instruments downloaded; 2,836,983 M1, 595,852 M5, 510,966 complete and 84,886 incomplete; independent M1→M5/indicator QA 39/39; Coverage Audit v0.1 39/39; added explicit gap-vs-missing-minute distinction and next classification gate. |


## 6.7 CORE GAZP history pilot — raw download completed (2026-11-23)

Dataset key: `20260825_20261122`

Локально выполнен полный постраничный MOEX ISS M1 download только для GAZP, TQBR, за 2026-08-25—2026-11-22. Read-only/no-orders режим. Результат консоли и meta:

- M1: **75,961** строк; 152 сохранённые страницы API (151 × 500 + последняя 461).
- M5: **15,296** строк; полных 5-of-5: **15,114**; неполных: **182**. Неполные строки сохранены с `bar_quality` и не должны использоваться как decision-eligible.
- Валидные первичные индикаторы сборщика: EMA20 15,277; EMA50 15,247; RSI14 15,282; ATR14 15,282; Momentum10 15,286. Это первичный результат history engine, а не финальные session-aware показатели.
- M1 range: `2026-08-25 06:59:00` — `2026-11-22 18:59:00`; M5 range: `2026-08-25 06:55:00` — `2026-11-22 18:55:00`.
- Итоговые файлы находятся в `TradingRobotData\alpha_multistock_history_v01\20260825_20261122`. Старые SBER-only архивы не изменялись; synthetic candles не создавались; заявки не отправлялись.

**Календарная проверка 22.11.2026:** воскресенье 22 ноября включено в официальный торговый календарь MOEX как дополнительная торговая сессия выходного дня (ДСВД/WS); сессия 21–22 ноября отмечена в календаре MOEX. Поэтому наличие M1 за 22.11 само по себе не является дефектом. В календаре также явно отмечено, что 28–29 ноября торги не проводятся. Source: official MOEX November–December 2026 Securities Market Calendar.

**Статус gate:** raw download completed; independent M1→M5/indicator quality audit **NOT YET RUN**; Session-Aware overlay **NOT YET RUN**; session-aware indicators **NOT YET RUN**; scanner eligibility **NOT APPROVED**. До прохождения всех gates не расширять загрузку на остальные 38 CORE и не использовать первичные индикаторы history engine в scanner.

### 6.7.1 Next commands / GAZP only (историческая инструкция, superseded 24.11.2026)

> Эти команды относились к первоначальному GAZP-only пилоту. После этого пользователь завершил CORE39 download, independent history QA и Coverage Audit v0.1. Не запускать старую GAZP-only последовательность повторно.


1. Independent historical engine audit:
`python C:\New\TradingRobot\Python\alpha_moex_multistock_history_v01_quality.py 20260825_20261122 GAZP`
2. If PASS, run Session-Aware v0.2 for `--date-key 20260825_20261122 --symbols GAZP`.
3. Then run the patched Session-Aware Indicators v0.2.1 module and its independent QA. The v0.2.1 patch accepts the permission audit string emitted by Session-Aware when historical M1 evidence is present; the earlier v0.2 indicator implementation expected only the shorter flag label and can reject the valid historical-evidence form. Old v0.2 files are retained; v0.2.1 writes a separate output directory.
4. Only if all stages pass, repeat full download for the remaining 38 CORE symbols.


## 5.3 GAZP history pilot — фактический результат 23.11.2026

- M1 rows: 75,961; M5 rows: 15,296; complete M5: 15,114; incomplete M5: 182.
- Independent M1→M5 + initial indicator audit: PASS, errors 0.
- Coverage Audit: PASS; 182 partial M5 (86 opening-auction boundary, 63 closing-auction boundary, 33 continuous-session partial); 196 timestamp gaps classified, not automatically called feed defects.
- Session-Aware v0.2.1: PASS; 15,296 overlay rows; 15,114 decision-eligible; unresolved intraday gaps remain explicitly reported.
- Session Indicators v0.2.1: 15,114 eligible rows; 15,065 indicator-ready; 49 warm-up; 182 non-eligible.
- Final independent session-indicator QA stopped because the QA script expected the old `alpha_session_aware_meta_v02.json` / version `0.2`, whereas the actual v0.2.1 producer writes `alpha_session_aware_meta_v021.json` / version `0.2.1`. This is a validator contract mismatch, not a data calculation failure. The filename/version contract was patched in the QA checker, but the user run then exposed a second defect: `json` was used for metadata parsing without importing the module. Hotfix v2.4 adds `import json`, merges previously shadowed self-tests into a single test function, and adds a real `json.dumps`/`json.loads` round-trip to self-test. Rerun only the final QA against existing outputs. Do not rerun overlay/indicator generation and do not start the remaining 38 CORE downloads until final QA reports PASS.


### 6.7.2 QA hotfix v2.4 — missing JSON import (23.11.2026; историческая инструкция superseded 24.11.2026)

> Финальная GAZP-only QA-инструкция ниже относится к предыдущему этапу. После этого пользователь завершил CORE39 download, independent history QA и Coverage Audit v0.1. Не выполнять старую команду повторно без отдельной необходимости.

The user's final QA run after the metadata filename/version patch reported `NameError: name 'json' is not defined` while loading Session-Aware and Session Indicators metadata. This is a defect in the QA validator only; all upstream GAZP outputs remain intact and read-only.

Hotfix v2.4 changes:
- add the missing standard-library `import json`; no pip installation is required;
- merge duplicated `run_self_test()` definitions (the later definition had shadowed the earlier formula tests);
- retain EMA20/EMA50/RSI14/ATR14/Momentum10 and warm-up boundary assertions;
- add a JSON encode/decode round-trip so the metadata parser dependency is explicitly exercised by `--self-test`;
- preserve the v0.2.1 metadata contract: `alpha_session_aware_meta_v021.json`, version `0.2.1`, dataset key; and `alpha_session_indicators_meta_v021.json`, version `0.2.1`, date_key.

Build-environment checks: `py_compile` passed; QA `--self-test` passed. These do not constitute a completed read of the user's local output files.

**User action:** replace only `alpha_moex_session_indicators_v021_quality.py`, run `--self-test`, then rerun the final QA command for `20260825_20261122 GAZP`. Do not rerun history download, Coverage Audit, Session-Aware overlay, or Session Indicators. Do not proceed to the remaining 38 CORE until the final independent QA prints `STATUS: SESSION-AWARE INDICATORS VALIDATION PASSED`.


## 6.8 CORE39 history + independent QA + Coverage Audit — completed (2026-11-24)

Dataset key: `20260825_20261122`; source universe: 39 symbols in CORE_LIQUIDITY watchlist v0.3.

### Download result
- Total M1: **2,836,983** rows.
- Total M5: **595,852** rows.
- Complete M5: **510,966** rows.
- Incomplete M5: **84,886** rows.
- Combined files: `combined\alpha_multistock_m5_v01.csv` and `combined\alpha_multistock_m5_indicators_v01.csv`.
- Summary: `alpha_multistock_history_v01_summary.csv`.
- Network retry log: `logs\core39_retry_20261124_081809.txt`.
- All 39 symbols completed pagination. Original SBER archives were not modified; no synthetic candles; no orders.

### Independent historical QA
- Symbols passed: **39/39**; errors: **0**.
- Reconciliation: M1→M5 aggregation and indicator calculations independently validated.
- Result: `INDEPENDENT M1->M5 + INDICATOR VALIDATION PASSED`.
- This validates data construction and calculations, not that every five-minute bucket is complete or every interval has a known economic explanation.

### Coverage Audit v0.1
Output directory: `coverage_audit_v01`. Files include:
- `alpha_multistock_coverage_summary_v01.csv`
- `alpha_multistock_partial_m5_v01.csv`
- `alpha_multistock_m1_gaps_v01.csv`
- `alpha_multistock_daily_coverage_v01.csv`
- `PROJECT_ALPHA_MULTISTOCK_COVERAGE_AUDIT_V01.md`

Audit result: **39/39 passed, errors 0**. Incomplete M5: **84,886**. Observed M1 gap records: **98,291**. The gap-record count is not the count of missing minute slots. A gap from 18:54 to 18:57, for example, is one gap record and implies two absent M1 timestamps (18:55 and 18:56); it does not by itself prove lost feed data. Cross-date transitions must be excluded from intraday missing-minute statistics.

Examples inspected in the user output for GAZP:
- 2026-08-25 06:55, `FIRST_M5_OF_DAY`: 1 M1 row, offset 4 only; first M1 06:59. This is a day-edge candidate and should be compared to session timing.
- 2026-08-25 18:55, `INTERIOR_M5_BUCKET`: 3 M1 rows at offsets 2,3,4; prior M1 at 18:54 and next at 18:57. This is an interior partial interval; its cause is unresolved.
- 23:49 to next day 06:59, 430 minutes, `CROSS_DATE`: not an intraday feed-gap measurement.
- Typical weekday GAZP sample shown: 1,009 M1 rows, 203 M5 buckets, 201 complete and 2 partial (1 first-edge and 1 interior). Saturday 2026-08-29 differed; do not impose weekday session assumptions without the official calendar.

### Interpretation / gate
Coverage Audit v0.1 checks structure, counts and consistency. It does not prove the cause of every gap. `FIRST_M5_OF_DAY` and `LAST_M5_OF_DAY` should be reviewed against the trading calendar; `INTERIOR_M5_BUCKET` remains a review category, not an automatic data failure. Do not fill, interpolate or synthesize missing bars. Signal eligibility should be decided only after session-aware classification.

### Coverage Classification v0.2 prepared
A read-only standard-library Python script is prepared in `Python\alpha_multistock_coverage_classify_v02.py`. It reads only the three Coverage Audit v0.1 CSVs and creates a separate `coverage_classification_v02` output directory. It provides breakdowns by partial-bar edge/quality/hour/weekday/symbol, M1 gap scope/class/hour/weekday/symbol, a same-date gap review queue, and observed daily session-edge profiles. It hashes inputs before/after. Main script self-test, QA self-test, synthetic end-to-end classification and independent output QA passed in the build environment using a small fixture that reproduces the logged GAZP cases; local execution against the real CORE39 CSVs by user is pending.

No scanner candidate is approved by this milestone. No profitability inference is made.

## 6.9 CORE39 Coverage Classification v0.2 — локальный запуск и independent QA PASS (2026-11-24)

Локальный запуск пользователя завершён на исходных Coverage Audit v0.1 CSV для всех 39 CORE symbols. Использован пакет `PROJECT_ALPHA_COVERAGE_CLASSIFICATION_V02`; source data каталог — `TradingRobotData\alpha_multistock_history_v01\20260825_20261122`.

### Фактический запуск

- Classifier self-test: `SELF-TEST: PASSED`.
- Coverage classification: `STATUS: COVERAGE CLASSIFICATION V0.2 PASSED`.
- Обработано symbols: **39**.
- Partial M5: **84,886**; из них `INTERIOR_M5_BUCKET`: **80,823**, day-edge: **4,063**.
- M1 gap records: `SAME_DATE` **94,976**; `CROSS_DATE` **3,315**.
- Daily coverage rows: **3,354**.
- `Source CSV SHA256 unchanged: True`.
- Output: `TradingRobotData\alpha_multistock_history_v01\20260825_20261122\coverage_classification_v02`.
- Сообщение скрипта: свечи не создавались; сеть и QUIK не использовались; заявки не отправлялись.

### Independent output QA

- QA self-test: `SELF-TEST: PASSED`.
- `metadata_version`: PASS (`0.2`).
- `source_unchanged`: PASS (`True`).
- no network/orders metadata flags: PASS.
- partial detail count: **84,886 vs 84,886** — PASS.
- gap detail count: **98,291 vs 98,291** — PASS.
- gap scope reconciliation: **98,291 vs 98,291** — PASS.
- partial edge reconciliation: **84,886 vs 84,886** — PASS.
- review queue limit: PASS (`rows=500`).
- no automatic feed-error label: PASS; diagnostic classes remain non-causal.
- Symbols in metadata: **39**.
- Финальный статус: `COVERAGE CLASSIFICATION V0.2 VALIDATION PASSED`.

### Интерпретация и ограничения

1. 80,823 внутренних incomplete M5 — это количество неполных пятиминутных bucket-ов с признаком `INTERIOR_M5_BUCKET`; не следует трактовать это как 80,823 доказанных потерь данных.
2. 4,063 day-edge records — объединённая категория пограничных записей по результату классификатора. Без изучения breakdown CSV не приписывать их все только открытию или только закрытию.
3. 94,976 SAME_DATE gap records — внутридневные gap-события, а не количество отсутствующих минут. Количество отсутствующих timestamp slots отдельно классифицировано в выходных таблицах.
4. 3,315 CROSS_DATE gap records сохранены для справки и не смешиваются с внутридневными gap buckets.
5. Independent QA подтверждает структуру, count reconciliation и read-only свойства. Он прямо **не** подтверждает экономическую причину пропусков, отсутствие/наличие сделок в пропущенные минуты или допуск инструмента к торговым сигналам.
6. Для следующего этапа нужен просмотр реальных выходных таблиц breakdown и top-500 review queue. Консольный лог не содержит распределений, необходимых для содержательного анализа.

**Статус gate:** Coverage Classification v0.2 — **локально завершён и независимо структурно подтверждён**. Причины gap-ов не установлены; session/calendar review и signal eligibility для CORE39 **не пройдены / не утверждены**.

### Выходные файлы v0.2

Каталог: `coverage_classification_v02`. По контракту пакета в нём создаются:
- `partial_m5_by_edge_v02.csv`, `partial_m5_by_quality_v02.csv`, `partial_m5_by_hour_v02.csv`, `partial_m5_by_weekday_v02.csv`, `partial_m5_by_symbol_v02.csv`;
- `partial_m5_detail_classified_v02.csv`;
- `m1_gaps_by_scope_v02.csv`, `m1_gaps_by_class_v02.csv`, `m1_gaps_by_hour_v02.csv`, `m1_gaps_by_weekday_v02.csv`, `m1_gaps_by_symbol_v02.csv`;
- `m1_gaps_detail_classified_v02.csv`, `m1_intraday_gap_review_queue_top500_v02.csv`;
- `daily_session_edge_profile_v02.csv`, `PROJECT_ALPHA_COVERAGE_CLASSIFICATION_V02.md`, `alpha_multistock_coverage_classification_meta_v02.json`.

Перед следующим этапом эти файлы следует получить и просмотреть. Не делать выводов по распределениям, которых нет в пользовательском логе.


## 6.10 CORE39 Session-Aware Coverage v0.3 — локальный запуск и independent output QA PASS (2026-11-27)

Пакет: `PROJECT_ALPHA_SESSION_AWARE_COVERAGE_V03`. Пользователь распаковал пакет в `C:\New\TradingRobot\_PROJECT_ALPHA_SESSION_AWARE_COVERAGE_V03`. Из-за локальной PowerShell Execution Policy runner запускался отдельным процессом `powershell.exe -NoProfile -ExecutionPolicy Bypass -File ...`; глобальная execution policy не изменялась.

### Фактический запуск

- Session-aware classifier self-test: `SELF-TEST: PASSED`; тест не читал и не записывал файлы.
- Main run: `STATUS: SESSION-AWARE COVERAGE V0.3 COMPLETED`.
- Symbols: **39**.
- Calendar dates: **90**; active: **86**; closed/off-weekend: **4**.
- Partial M5: **84,886**.
- M1 gaps: **98,291**.
- Active-session review queue (`>=5 missing M1`): **500**, top 500 saved.
- Source SHA256 unchanged: **True**.
- Output: `TradingRobotData\alpha_multistock_history_v01\20260825_20261122\coverage_session_aware_v03`.
- No network/QUIK connection; no orders sent.

### M1 gap classes

| Класс | Records |
|---|---:|
| `ACTIVE_SESSION_NO_M1_BAR` | 91,078 |
| `CLOSING_AUCTION_WINDOW` | 3,828 |
| `CROSSES_CLOSING_AUCTION_AND_ACTIVE` | 70 |
| `CROSS_DATE_SESSION_TRANSITION` | 3,315 |
| **Всего** | **98,291** |

### Incomplete M5 classes

| Класс | Records |
|---|---:|
| `DSVS_ACTIVE_SESSION_PARTIAL` | 34,485 |
| `DSVS_FIRST_BAR_AFTER_OPENING_AUCTION_PARTIAL` | 1 |
| `DSVS_OPENING_AUCTION_PARTIAL` | 894 |
| `DSVS_SESSION_END_PARTIAL` | 299 |
| `WEEKDAY_ACTIVE_SESSION_PARTIAL` | 43,893 |
| `WEEKDAY_CLOSING_AUCTION_PARTIAL` | 2,445 |
| `WEEKDAY_FIRST_BAR_AFTER_OPENING_AUCTION_OR_LATE_FIRST_TRADE` | 5 |
| `WEEKDAY_MORNING_OPENING_AUCTION_PARTIAL` | 2,432 |
| `WEEKDAY_SESSION_END_PARTIAL` | 432 |
| **Всего** | **84,886** |

### Independent output QA

Self-test и независимая output QA завершились PASS. Проверено:
- metadata version `0.3` и 39 symbols;
- 84,886 partial M5 и 98,291 M1 gap detail rows сверены с исходными counts;
- 90 календарных дат и 86 active dates;
- closed/off-weekend dates: `2026-09-12`, `2026-09-13`, `2026-10-24`, `2026-10-25`;
- специальная сессия 04.11.2026 сопоставлена с `exchange_trading_date` 05.11.2026;
- каждая из четырёх M1 gap classes и всех девяти partial M5 classes сверена по count;
- review queue содержит 500 строк;
- source metadata hashes совпадают; SHA256 до/после запуска равны;
- отсутствуют partial M5 на закрытых датах;
- cross-date gaps reconciled;
- все gap и partial rows сохраняют unresolved cause; QA подтверждает, что причины не представлены как доказанные;
- no network / no orders flags подтверждены.

Финальный статус: `SESSION-AWARE COVERAGE V0.3 VALIDATION PASSED`.

### Интерпретация и ограничения

1. Session-aware классификация разделяет календарные/сессионные режимы и корректно согласует количество записей, но сама по себе не доказывает причину конкретного отсутствующего M1.
2. `ACTIVE_SESSION_NO_M1_BAR` — отсутствие M1 записи в активном временном окне. Возможны отсутствие сделок, низкая активность, особенности конкретного инструмента/торгового режима или пропуск источника; эти причины пока не различены.
3. `CLOSING_AUCTION_WINDOW` и `CROSSES_CLOSING_AUCTION_AND_ACTIVE` не следует смешивать с обычными внутрисессионными gap-ами без отдельной модели аукционного периода.
4. `DSVS_*` и `WEEKDAY_*` нужно хранить раздельно для анализа. Календарная дата сессии не всегда равна exchange trading date.
5. Ни один класс не является автоматическим основанием для `FEED_ERROR`, исключения инструмента или допуска в стратегию.
6. QA подтверждает структуру, календарную разметку, reconciliation и сохранность источников; он не устанавливает market microstructure cause, не подтверждает liquidity/trade eligibility и не оценивает profitability.

### Следующий этап

Получить ZIP фактического output directory `coverage_session_aware_v03` и проанализировать распределения по символам, часам, дням недели и session classes, а также top-500 review queue. Затем разработать отдельный session-aware data-quality gate для indicators/scanner, не изменяя сырой history. Повторный CORE39 download не требуется.

## 6.11 CORE39 Data Quality Gate v0.4 — user-side run and independent output QA PASS (2026-11-27)

Пакет: `PROJECT_ALPHA_CORE39_DATA_QUALITY_GATE_V04`. Пользователь выполнил локальный запуск на Windows из `C:\New\TradingRobot\_PROJECT_ALPHA_CORE39_DATA_QUALITY_GATE_V04`. Runner вызван отдельным процессом PowerShell с `-NoProfile -ExecutionPolicy Bypass`; глобальная execution policy не менялась.

### Фактический запуск на стороне пользователя

- Main self-test: `SELF-TEST: PASSED`; проектные файлы self-test не читал и не изменял.
- Основная обработка: `STATUS: CORE39 DATA QUALITY GATE V0.4 COMPLETED`.
- Symbols: **39**.
- Active-session M1 gap records: **91,078**.
- Active-session gaps с 5+ отсутствующими M1 slots: **1,420**.
- Active-session gaps с 15+ отсутствующими M1 slots: **11**.
- Доля полного списка 5+ событий, покрытая прежним v0.3 top-500: **35.21%**.
- Partial M5 policy rows: **84,886**.
- `Source inputs unchanged: True`.
- Output: `TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_data_quality_gate_v04`.
- В ходе этапа сеть/QUIK не использовались, свечи не создавались, заявки не отправлялись.

### Распределение active-session gaps >=5 missing M1 slots

| Calendar type | Events >=5 | Events >=15 |
|---|---:|---:|
| `HOLIDAY_DSVS` | 5 | 0 |
| `WEEKDAY_NORMAL` | 279 | 2 |
| `WEEKEND_DSVS` | 1,136 | 9 |
| **Всего** | **1,420** | **11** |

Полная очередь `m1_active_session_gap_review_all_5plus_v04.csv` содержит 1,420 строк и расширяет прежний top-500 на **920** событий.

### Independent output QA

- QA self-test: `SELF-TEST: PASSED`.
- Все 10 входных файлов обнаружены; все 8 выходных файлов обнаружены.
- Metadata version `0.4`; symbols 39; calendar rows 90.
- Входные детали: 98,291 M1 gap rows и 84,886 partial M5 rows — count reconciliation PASS.
- Expanded review queue: 1,420 строк; порог >=5 missing slots подтверждён; duplicate review keys отсутствуют.
- Review causes остаются `UNRESOLVED_FROM_CANDLE_ARCHIVE`; автоматической маркировки `FEED_ERROR` нет.
- `v03_top500_coverage_pct`: 35.2113% — PASS.
- Partial M5 policy: 84,886 строк; причины всех incomplete buckets остаются unresolved.
- Historical instrument session eligibility template: 39 строк, все `UNVERIFIED_HISTORICAL_SNAPSHOT_REQUIRED`.
- `trading_eligibility_approved=False`; no network/QUIK/orders; no candles created — PASS.
- SHA256 входов до/после совпадает; хэши текущих входов совпадают с metadata — PASS.
- Самостоятельная сверка same-date gaps >=5: **1,436**, включая **1,420 active-session**, **11 closing-auction** и **5 cross-auction/active boundary** событий.
- Calendar summary reconciles; all source gap causes unresolved; partial bars are not approved for strict continuous baseline.
- Финальный статус: `PASS (0 failures)`.

### Созданные выходные файлы v0.4

Каталог: `core39_data_quality_gate_v04`:
- `m1_active_session_gap_review_all_5plus_v04.csv`;
- `m1_active_gap_triage_by_calendar_v04.csv`;
- `symbol_data_quality_triage_v04.csv`;
- `partial_m5_policy_v04.csv`;
- `session_class_policy_v04.csv`;
- `instrument_session_eligibility_template_v04.csv`;
- `core39_data_quality_gate_meta_v04.json`;
- `CORE39_DATA_QUALITY_GATE_FINDINGS_V04.md`.

### Интерпретация и ограничения

1. Это успешный локальный прогон на пользовательском Windows-компьютере и независимая структурная QA-проверка выходов. В отличие от предварительного package test, статус v0.4 теперь не pending.
2. 1,420 — это число active-session gap events с >=5 отсутствующими M1 timestamp slots, а не число потерянных сделок/минут и не доказанное число ошибок поставщика.
3. Распределение по `WEEKEND_DSVS`, `WEEKDAY_NORMAL`, `HOLIDAY_DSVS` описывает календарный класс события; не доказывает конкретную причину отсутствующих данных.
4. 84,886 partial M5 остаются в policy-таблице с quality labels. Для строгого непрерывного baseline provisional policy не допускает incomplete buckets до выяснения причин; в sensitivity-подходе они могут сохраняться с явным quality flag. Исходные файлы не удалялись и не редактировались.
5. Все 39 исторических session eligibility записей пока `UNVERIFIED_HISTORICAL_SNAPSHOT_REQUIRED`. Нельзя считать, что каждый тикер в каждую дату имел доступ к УДС/ВДС/ДСВД только потому, что биржевая сессия была открыта.
6. QA подтверждает структуру, reconciliations, SHA256 и provisional policy labels. Он не устанавливает причину каждого gap/partial, не подтверждает исторический допуск конкретной бумаги, не доказывает ликвидность и не утверждает стратегию.
7. Ни очищенный M5 dataset, ни пересчёт EMA/RSI/ATR/Momentum, ни торговый допуск не являются результатом v0.4.

### Следующий этап — обновлён по результатам локального запуска 28.11.2026

1. CORE39 Data Quality Gate v0.4, включая полную очередь 1,420 active-session gaps и policy 84,886 partial M5, — **выполнено**, independent output QA PASS.
2. Получение четырёх официальных месячных MOEX snapshots за август–ноябрь 2026 — **выполнено**.
3. Обработка snapshots через MOEX Historical Session Eligibility v0.5.1 — **выполнено**: 4/4 файлов, 632,662 parsed rows, 3,354/3,354 пар verified, 0 unresolved, independent QA PASS.
4. **Текущая задача:** изучить реальные выходные таблицы v0.5.1; построить распределения `allow_morning_session`, `allow_evening_session`, `allow_weekend_session` по 39 тикерам и 86 датам; проверить identity, календарную/торговую дату, повторные записи и возможные изменения статуса.
5. После review crosswalk сформировать strict weekday-main-session M5 candidate и отдельные UDS/VDS/DSVS sensitivity datasets; raw M1/M5 не изменять.
6. Затем независимо проверить M5 aggregation и EMA20/50, RSI14, ATR14, Momentum. Ни один тикер или стратегия не получают торгового допуска автоматически.

**Статус gate:** MOEX Historical Session Eligibility v0.5.1 — **локально завершён, 3,354/3,354 verified, independent output QA PASS (0 failures)**. Экономические причины gaps/partial остаются unresolved; само наличие `Y` в сессионном флаге не утверждает ликвидность, пригодность стратегии или готовность к реальным заявкам.


## 6.12 CORE39 Data Quality Gate v0.4 — actual output archive review (2026-11-27)

The user supplied `core39_data_quality_gate_v04_results_20261127.zip`. All 8 expected files were present and their actual contents were independently parsed.

### Full review findings

| Metric | Actual value |
|---|---:|
| Symbols | 39 |
| Active M1 gap events | 91,078 |
| Active gaps with 5+ missing M1 slots | 1,420 |
| Active gaps with 15+ missing M1 slots | 11 |
| Missing M1 slots summed over 1,420 review events | 8,914 |
| Partial M5 rows | 84,886 |
| Active-session partial M5 | 78,378 |
| Auction/session-boundary partial M5 | 6,508 |
| Symbols with at least one active gap >=5 | 23 |

The 1,420-event review queue consists of 1,336 events with 5–9 missing slots, 73 events with 10–14, and 11 events with 15+. By calendar type: WEEKEND_DSVS 1,136, WEEKDAY_NORMAL 279, HOLIDAY_DSVS 5. Total missing slots across the queue: 8,914. The 10 symbols with the highest 5+ gap event counts account for 1,320/1,420 (92.96%); the top 5 account for 951/1,420 (66.97%). This concentration is a triage observation, not a causal diagnosis.

### Per-symbol high-priority group

| Symbol | Partial M5 | Partial M5 % | Active gaps 5+ |
|---|---:|---:|---:|
| SNGS | 6,652 | 43.9134% | 259 |
| FLOT | 5,589 | 36.8838% | 258 |
| PHOR | 5,161 | 33.9026% | 152 |
| SPBE | 5,234 | 34.3416% | 123 |
| POSI | 4,781 | 31.3982% | 159 |
| SVCB | 4,576 | 29.9948% | 93 |
| MGNT | 4,462 | 29.2840% | 110 |
| HEAD | 4,427 | 28.9611% | 26 |
| NLMK | 4,001 | 26.2000% | 67 |
| AFKS | 3,532 | 23.1334% | 73 |

Partial M5 percentage and 5+ gap count must remain separate quality dimensions. GAZP has 182 partial M5 (1.19%) and no active gaps >=5; SBER has 149 (0.97%) and no active gaps >=5. A single aggregate score would hide distinct patterns.

The 11 largest gaps are listed in `Docs/CORE39_V04_OUTPUT_REVIEW.md`. Their causes remain unresolved; none is classified as a feed error. v0.4 does not delete raw bars, create cleaned M5, recalculate indicators, or approve trading.

### Policy reconciliation

All 84,886 incomplete M5 rows are retained in the policy output. 78,378 active-session partials are provisionally excluded from a strict continuous-session baseline pending cause review and retained in sensitivity work with a quality flag. 6,508 opening/closing auction or session-boundary rows are kept in separate research buckets. Raw inputs remain unchanged.

## 6.13 Official MOEX historical session-eligibility source identified; intake v0.5 prepared

MOEX's official page `https://www.moex.com/ru/iratraderesults` describes an Appendix to Additional Conditions for Stock Market Trading. The page specifies, by security and date, calendar day, trading day, trading code, ISIN and three Y/N admission flags: `allow_morning_session` (УДС), `allow_evening_session` (ВДС), and `allow_weekend_session` (ДСВД). The official archive page is `https://www.moex.com/ru/iratraderesultsarchive`. The daily appendix footnote distinguishes the calendar date from the trading day to which a prior weekend/holiday additional session belongs.

MOEX's 20.01.2021 notice about daily security-listing distribution via ISS states that the listing endpoint became authenticated from 20.02.2021. The v0.5 package therefore does not guess at URLs or use credentials; it consumes actual dated snapshots placed by the user in a local input folder. The ISS notice is not treated as proof that the separate appendix archive has identical access restrictions.

### v0.5 input and output contract

- Expected universe: 39 symbols × 86 active calendar dates = 3,354 symbol/date rows.
- Source snapshots: official dated CSV/TXT/XML/XLSX/XLSM or ZIP containers in `moex_historical_session_eligibility_v05\source_snapshots`. A consolidated export is accepted.
- Match: calendar day + expected trading day + official trading code + unique ISIN.
- Duplicate rows collapse only if all session flags and identity/date agree. Conflicts remain unresolved.
- All three flags must parse as Y/N to mark a symbol/date verified.
- Missing official rows/flags remain blank and unresolved; they are never converted to N.
- v0.5 performs local intake only; no network, credentials, raw data changes, candles, or orders.
- Current/latest eligibility is not accepted as evidence for the historic 2026 period.

Package: `PROJECT_ALPHA_MOEX_HISTORICAL_SESSION_ELIGIBILITY_V05.zip`. The user successfully ran it with four official monthly source files present, but v0.5 reported 0 parsed rows. The 3,354 pairs remained unresolved; the parser root cause was subsequently identified from the real file headers and is documented in section 6.14. No real eligibility flags were verified by v0.5.

### Next milestone

Reprocess the four downloaded official snapshots with the v0.5.1 parser hotfix. Only after 3,354 expected symbol/date pairs are reconciled (or unresolved cases explicitly documented) can the project create a verified per-instrument session eligibility table. Then build strict weekday-main-session M5 candidates and separate UDS/VDS/DSVS sensitivity datasets. Indicator calculations and strategy tests remain downstream. No ticker receives trading approval automatically.


## 6.14 MOEX monthly CSV header diagnosis and v0.5.1 parser hotfix (2026-11-27)

### User-side evidence

The user inspected all four actual monthly source files: `stock_dra_trade_params_2026-08.csv`, `stock_dra_trade_params_2026-09.csv`, `stock_dra_trade_params_2026-10.csv`, and `stock_dra_trade_params_2026-11.csv`. Their first bytes are ASCII and all four files have the same preamble:

1. physical line 1: `dra_trade_params` (table name);
2. physical line 2: blank;
3. physical line 3: actual semicolon-delimited field header.

The header includes `tradedate;trade_session_date;...;secid;isin;...;allow_morning_session;allow_evening_session;allow_weekend_session;...`. File sizes reported by the user: 6,544,932; 30,020,638; 49,463,559; and 46,312,019 bytes, respectively.

MOEX's official archive documentation defines `tradedate` as the calendar day and `trade_session_date` as the trading day. These are distinct fields and both are retained. Reference: https://www.moex.com/ru/iratraderesultsarchive.

### Exact v0.5 root cause

The v0.5 `ALIASES` registry did not include `tradedate` for `calendar_day` or `trade_session_date` for `trading_day`. Header discovery requires both date fields plus ticker and ISIN, so it failed to identify the true third-line header. The first line was then treated as the header candidate; source file manifest reported zero parsed rows across four files. Because the files existed, v0.5 labeled the state `OFFICIAL_SNAPSHOT_INGEST_PARTIAL`. No flags were inferred; all 3,354 expected pairs remained unresolved. The previous QA failed to reconcile manifest parsed rows and therefore passed a structurally safe but ineffective zero-row ingestion.

### v0.5.1 hotfix contents

- Add exact aliases: `tradedate` → `calendar_day`; `trade_session_date` → `trading_day`. `secid` and `isin` were already supported. All three `allow_*` fields were already supported.
- Scan the first 50 physical lines for the complete required header schema; support the table-name line and blank line.
- If source files exist but parsed row count is zero, use explicit status `OFFICIAL_SOURCE_FILES_UNPARSEABLE`, not a generic partial-ingest status.
- Extend independent QA to reconcile source manifest file count, per-file successful/failed parse counts, parsed-row totals, and source hash manifest count.
- Keep `_v05` output filenames for compatibility; metadata version is `0.5.1`.
- Reuse the user's existing `source_snapshots` and identity mapping. No re-download is needed.

### Build-environment tests (synthetic only)

- Main parser self-test with exact MOEX monthly preamble/header: PASS.
- Synthetic full pipeline: 39 symbols × 86 active dates = 3,354 rows; 3,354 parsed and verified; 0 unresolved; `OFFICIAL_SNAPSHOT_INGEST_COMPLETE`; independent QA PASS (0 failures).
- Empty source folder: `WAITING_FOR_OFFICIAL_SOURCE_SNAPSHOTS`; independent QA PASS.
- Malformed file with zero parseable rows: `OFFICIAL_SOURCE_FILES_UNPARSEABLE`; manifest preserves the parse issue; independent QA PASS.

These tests validate mechanics and schema handling only. Synthetic ISINs/flags are not official data. Actual four-file ingestion was subsequently completed on the user's Windows computer on 2026-11-28; factual results are recorded in section 6.15.

### User-side actual run — 2026-11-28

The user placed four official monthly exports in the existing `source_snapshots` folder and ran `RUN_MOEX_HISTORICAL_SESSION_ELIGIBILITY_V05_1.ps1` in a child PowerShell process using `-NoProfile -ExecutionPolicy Bypass`. Actual console evidence:

- Source files found: **4**; successfully parsed: **4**; parse/schema issues: **0**.
- Parsed source rows: **632,662**.
- Expected symbol/date pairs: **3,354**; verified: **3,354**; unresolved: **0**.
- Status: `OFFICIAL_SNAPSHOT_INGEST_COMPLETE`.
- Independent QA: **PASS (0 failures)**; all 3,354 rows have identity, dates and explicit Y/N-or-blank flag schema; unique symbol/date keys; source manifest file count, parse counts, row totals and four source hashes reconcile.
- No network/credentials were used by the runner; raw market data and snapshots were not modified; no candles or orders were created.

This is now a real-source ingestion result, not the earlier synthetic 39×86 test. However, QA checks structure and reconciliation; it does not independently certify MOEX's upstream correctness, explain missing market candles, approve instruments for trading, or establish strategy profitability.

### Current state and next action

Package: `PROJECT_ALPHA_MOEX_HISTORICAL_SESSION_ELIGIBILITY_V05_1.zip`. The user-side run is complete. The output folder is `TradingRobotData\alpha_multistock_history_v01\20260825_20261122\moex_historical_session_eligibility_v05`; source snapshots remain in its `source_snapshots` child folder.

Next acceptance step: inspect actual output tables and produce per-symbol/per-date distributions for `allow_morning_session`, `allow_evening_session`, and `allow_weekend_session`; inspect exact trading-date/calendar-date mappings (especially DSVS), identity continuity and duplicates/conflicts; compare 39 instruments without assuming all should share the same session flags. Only after this review can the project freeze a historical session eligibility crosswalk and build strict M5 research datasets. No scanner admission, indicator refresh, strategy approval or real trading is authorized by the ingestion step alone.

## 6.15 MOEX Historical Session Eligibility v0.5.1 — actual four-file ingestion completed (2026-11-28)

### User-side run evidence

The user ran the v0.5.1 package on Windows against the four downloaded official monthly files already stored at:
`TradingRobotData\alpha_multistock_history_v01\20260825_20261122\moex_historical_session_eligibility_v05\source_snapshots`.

Files reported by the user:
- `stock_dra_trade_params_2026-08.csv` — 6,544,932 bytes;
- `stock_dra_trade_params_2026-09.csv` — 30,020,638 bytes;
- `stock_dra_trade_params_2026-10.csv` — 49,463,559 bytes;
- `stock_dra_trade_params_2026-11.csv` — 46,312,019 bytes.

All four files have the MOEX monthly CSV preamble: `dra_trade_params`, a blank line, then the semicolon-delimited header. v0.5.1 correctly discovers the actual header and recognizes `tradedate`, `trade_session_date`, `secid`, `isin` and the three `allow_*` session flags.

### Actual ingestion results

| Metric | User-side result |
|---|---:|
| Expected symbols | 39 |
| Expected active dates | 86 |
| Expected symbol/date pairs | 3,354 |
| Official source files | 4 |
| Files parsed successfully | 4 |
| Files with parse/schema issues | 0 |
| Parsed source rows | 632,662 |
| Verified pairs | 3,354 |
| Unresolved pairs | 0 |
| Main self-test | PASS |
| Independent QA self-test | PASS |
| Independent output QA | PASS, 0 failures |
| Final status | `OFFICIAL_SNAPSHOT_INGEST_COMPLETE` |

### What independent QA confirmed

- 39 expected symbols, 86 active dates, 3,354 daily rows, 39 symbol summary rows and 86 calendar summary rows;
- unique symbol/date keys: 3,354/3,354;
- all verified rows contain identity, dates and explicit flag fields; flag values are constrained to Y/N/blank;
- unresolved rows reconcile to zero;
- source manifest file count = 4, successful parses = 4, parse issues = 0;
- source manifest parsed-row total = metadata total = 632,662;
- source hash manifest contains four source file hashes;
- no inferred `N` values for unverified rows; no trading approval; no network, credentials, raw mutation, candle creation or orders.

### Interpretation boundary

`Verified: 3,354/3,354` means each expected `symbol × calendar/trading date` pair was successfully reconciled with a source record containing identity, date fields and explicit session-flag schema. It does **not** mean all 39 instruments are admitted to all sessions: actual Y/N values must be profiled per symbol and date. A `N` is a valid negative admission flag; a blank/missing flag must not be silently converted to `N`. QA validates parser/output structure and source-manifest reconciliation, not MOEX upstream semantic correctness, liquidity, signal quality or trade readiness.

### Current next action

Request and inspect a ZIP of the v0.5.1 output files at `moex_historical_session_eligibility_v05` excluding the large `source_snapshots` directory. Required analyses: counts of Y/N/blank for each session flag; symbol × session summaries; date-level coverage; calendar/trading-date mismatches; identity/ISIN continuity; duplicate or conflicting source records; and per-symbol changes in session eligibility. After reviewing these outputs, prepare the historical crosswalk and strict M5/sensitivity data policy. Raw M1/M5 remain immutable. No instrument or strategy receives trade approval automatically.



## 6.16 MOEX v0.5.1 output-table review and independent raw-source audit preparation (2026-11-28)

### Supplied archive
The user uploaded `moex_historical_session_eligibility_v05_results_20261128.zip`. It contained the v0.5.1 derived CSV/JSON/MD outputs, not the four original monthly snapshots. The output tables were parsed and reconciled in the analysis environment.

### Observed output-table findings

| Check | Result |
|---|---:|
| Daily output rows | 3,354 |
| Unique `(calendar_date, symbol)` keys | 3,354; no duplicates |
| Expected symbols | 39 |
| Calendar dates | 86 |
| Date coverage | 86/86 dates have 39/39 symbols |
| Observed ISIN count | 1 per symbol for all 39 symbols |
| UDS flag | Y=3,354; N=0; blank=0 |
| VDS flag | Y=3,354; N=0; blank=0 |
| DSVS flag | Y=3,354; N=0; blank=0 |

Calendar type split: 63 `WEEKDAY_NORMAL` dates (2,457 symbol/date pairs), 22 `WEEKEND_DSVS` dates (858 pairs) and 1 `HOLIDAY_DSVS` date (39 pairs). Every date has `FULL_39_SYMBOL_COVERAGE`. `eligibility_by_symbol_v05.csv` reports 86/86 verified dates and zero unresolved dates for each ticker. `core39_identity_observed_v05.csv` shows one observed ISIN per symbol.

The official MOEX schema defines `tradedate` as calendar date, `trade_session_date` as trading date, and `allow_morning_session`, `allow_evening_session`, `allow_weekend_session` as Y/N admission flags for UDS, VDS and DSVS, respectively. Official schema reference: https://www.moex.com/ru/iratraderesultsarchive.

### Interpretation boundary
The output indicates that all three session admission flags are Y for every expected CORE39 pair in the derived v0.5.1 table. This is an observation about the derived output, not yet an independently verified statement about every raw source record. Admission flags do not prove that a security traded in every session, that minute data should exist continuously, that liquidity is sufficient, or that a broker/account can route orders in the session.

### Source-row accounting item to reconcile
The v0.5.1 metadata reports `source_rows_parsed=632,662`, `source_rows_in_expected_universe_period=67,861` and `source_rows_outside_expected_calendar_or_universe=64,019`. The latter two sum to 131,880, leaving 500,782 rows outside those two named counts. The definitions might refer to narrower subsets rather than a full partition, but the metadata labels do not make that clear. A new audit must classify every parsed row into mutually exclusive buckets and reconcile the total 632,662. The sum of `source_record_count` in the 3,354 daily output rows is 67,861, matching `source_rows_in_expected_universe_period`.

### v0.5.2 independent raw-source audit package prepared
A local, standard-library Python audit re-reads the four original `stock_dra_trade_params_*.csv` files directly from the existing `source_snapshots` folder. It independently checks:
- exact MOEX two-line preamble and actual header;
- raw record counts and SHA256 hashes against the v0.5.1 manifest;
- all CORE39 × 86 expected calendar-date pairs;
- `secid`, ISIN uniqueness, `tradedate`, `trade_session_date`;
- all three raw Y/N flags across repeated source rows per pair;
- raw source row count and file membership against `source_record_count` and `source_files` in v0.5.1;
- mutually exclusive full raw-row accounting buckets.

Any missing pair, missing/invalid flag, flag conflict, ISIN conflict, date mismatch, row-count mismatch or SHA256 mismatch produces `REVIEW_REQUIRED`. Missing flags are never converted to N. The output is written to a new folder and all raw files remain read-only.

### Package self-tests
The v0.5.2 main self-test passed. A synthetic end-to-end fixture using the full 39 × 86 expected dimensions passed the main audit and independent output QA (0 failures). This is a synthetic mechanics test only; real raw snapshots have not yet been independently re-parsed in this environment.

### Next step
Run `PROJECT_ALPHA_MOEX_RAW_SOURCE_AUDIT_V05_2` on the user's Windows computer against the four existing snapshots. Review the new source audit results. If raw rows confirm the all-Y flag distribution, freeze the historical session eligibility crosswalk and then build a session-aware M5 research candidate. Do not grant trading approval from session admission flags alone.


---

## 0.10 Снимок состояния на 28.11.2026 — Session-Aware M5 Research Dataset v0.6 independently reviewed; next: Activity-Aware Review v0.7

Пользователь передал `core39_session_m5_research_v06_results.zip`. Архив распакован и все CSV/JSON/MD прочитаны. Независимая проверка выполнена над `core39_m5_all_classified_v06.csv` и четырьмя кандидатными наборами, review-файлом и символ-сессионной сводкой.

### 0.10.1 Точная сверка разделения v0.6

| Раздел | Строк |
|---|---:|
| Weekday main strict 5/5 | 281,658 |
| Weekday UDS sensitivity 5/5 | 51,770 |
| Weekday VDS sensitivity 5/5 | 115,999 |
| DSVS sensitivity 5/5 | 61,539 |
| Auction/partial/unclassified review | 84,886 |
| **Всего** | **595,852** |

Пять выходных файлов образуют точное непересекающееся разбиение `all_classified`: 595,852 уникальных ключа `(symbol, datetime)`, 0 дубликатов, 0 пересечений между разделами, 0 пропущенных/лишних ключей.

Состав 84,886 review rows: 79,115 continuous-session bars с 1–4 M1 source rows плюс 5,771 auction bars. Аукционные бары сохранены в review и не передаются в непрерывные candidate sets.

### 0.10.2 Структурные проверки на загруженном реальном output

- 595,852 строки; 39 тикеров; 86 календарных дат; 3,354 пар `symbol × calendar_date`.
- Нет повторов `(symbol, datetime)`.
- Все `interval=5`; все datetime выровнены по 5 минутам; календарная дата совпадает с датой datetime.
- Все `first_m1`/`last_m1` лежат внутри соответствующего 5-минутного интервала.
- Все 510,966 строк, помеченных v0.6 как complete complement, имеют `m1_count=5`, первый M1 offset 0 и последний offset 4.
- Все 84,886 строк, помеченных v0.6 как partial, имеют `m1_count` 1–4. Это доказывает количество имеющихся M1 source rows, но не доказывает причину отсутствия остальных minute rows.
- OHLC inequalities проходят на всех строках; volume/value неотрицательны; все требуемые numeric поля заполнены.
- Все строки имеют `eligibility_pair_status_v06=PASS` и явные Y для УДС/ВДС/ДСВД.
- Calendar type и временной диапазон session class согласованы.

### 0.10.3 Ожидаемые continuous M5 slots и фактическое покрытие

| Сессия | Ожидаемые слоты | Наблюдаемые M5 rows | Нет M5 строки | M1 5/5 | M1 1–4 | Доля наблюдаемых M1 1–4 |
|---|---:|---:|---:|---:|---:|---:|
| Weekday UDS | 58,968 | 58,956 | 12 | 51,770 | 7,186 | 12.19% |
| Weekday main | 292,383 | 292,376 | 7 | 281,658 | 10,718 | 3.67% |
| Weekday VDS | 142,506 | 142,425 | 81 | 115,999 | 26,426 | 18.55% |
| DSVS | 96,876 | 96,324 | 552 | 61,539 | 34,785 | 36.11% |
| **Total** | **590,733** | **590,081** | **652** | **510,966** | **79,115** | **13.41%** |

Observed bucket coverage is 99.8896% overall. The 652 absent scheduled slots are not automatically labelled feed errors or no-trade; no synthetic M5 rows are generated.

### 0.10.4 Методологическое уточнение v0.6

В v0.6 правило `COMPLETE_M5_BY_V04_POLICY_COMPLEMENT` фактически означает `m1_count=5`: в bucket присутствуют все пять минутных source rows. Это строгий критерий плотности minute sub-bars, но сам по себе он не доказывает, что observed M5 с `m1_count=1..4` повреждён.

MOEX ISS manual определяет `/candles` как предварительно рассчитанные свечи для построения графиков, но сам по себе не закрепляет здесь точное поведение пустых minute intervals: https://www.moex.com/files/4be999zbzp80bx2bgmwayrtyx0.
Техническая статья Tradeonia от 09.09.2026, опирающаяся на прямые запросы ISS, сообщает, что MOEX ISS не возвращает пустую нулевую свечу за минуту без сделок, а вообще не возвращает строку: https://tradeonia.com/blog/gde-brat-dannye-dlya-torgovogo-robota/.
Это полезное внешнее свидетельство, но не основание автоматически объявлять каждый разреженный M1 bucket чистым no-trade: возможная потеря источника для конкретного интервала не исключена.

Поэтому обновлённая терминология:
- `m1_count=5`: 5/5 M1 source rows present;
- `m1_count=1..4`: 1–4 M1 source rows present, cause unresolved;
- отсутствие самого M5 row в ожидаемом schedule slot: unresolved no-row observation.

Старый 5/5 strict subset сохраняется как консервативный reference/sensitivity, но не должен быть единственным baseline для сравнения сессий и инструментов. Его retention от observed bars: weekday main 96.33%, UDS 87.81%, VDS 81.45%, DSVS 63.89%. Следовательно, 5/5 filter существенно меняет выборку вторичных сессий.

### 0.10.5 Package v0.7

Подготовлен `PROJECT_ALPHA_CORE39_M5_ACTIVITY_AWARE_REVIEW_V07`:
- all-observed continuous M5 view (590,081 строк), включая 1–4 M1 source rows;
- сохранение отдельного strict 5/5 flag;
- M1 sub-bar coverage ratio и unresolved cause label;
- elapsed minutes since prior observed M5 внутри symbol/session/calendar date;
- scheduled continuous 5-minute slots without a row (652), без создания OHLC;
- activity profile по 39 инструментам и 4 continuous session classes;
- independent QA с заранее заданными реальными count expectations.

Main self-test и QA self-test прошли. Пакет прогнан на загруженном реальном v0.6 CSV в analysis environment: output 590,081 observed continuous rows, 652 absent scheduled slots; independent QA 0 failures. Это не является ещё локальным запуском пользователя.

### 0.10.6 Следующий этап

Пользователь запускает v0.7 локально и присылает output ZIP. После проверки можно рассчитывать два набора индикаторов: observed-bar/activity-aware и строгий 5/5 reference. EMA/RSI/ATR/Momentum должны учитывать фактическое elapsed time и отсутствие баров; нельзя forward-fill или создавать нулевые свечи без отдельного формального решения. Paper/live trading approval отсутствует.


---

## 1.2 Снимок состояния на 28.11.2026 — полная инвентаризация загруженных архивов и повторный независимый QA v0.8

Пользователь передал полный комплект архивов проекта, включая `Python.zip`, `Quik.zip`, `Tests.zip`, `Diagnostics.zip`, `Archive.zip`, пакет v0.8, результаты этапов v0.2–v0.8 и три исторических датасета. Отдельный отчёт: `PROJECT_ALPHA_INVENTORY_2026-11-28.md`.

### 1.2.1 Инвентаризация программных компонентов

- `Python.zip`: 84 файла, в том числе 74 `.py` и 10 `.pyc`. В наборе присутствуют сбор данных, MOEX universe/instrument master/liquidity, M1/M5 history, coverage, indicators, scanner, forward-return, matched-baseline, robustness, news и order-book preparation modules.
- `Quik.zip`: 7 Lua-файлов: quotes, history, проверки, order-book probe и watchlist/universe.
- `Tests.zip`: 26 файлов, из них 21 Python QA/test script и 5 `.pyc`.
- `Diagnostics.zip`: 8 Python diagnostics scripts.
- `Archive.zip`: 16 файлов, включая архивные Python QA и прежние news CSV.
- В извлечённых исходниках Python выполнен AST parse: 153 `.py` файла, 0 синтаксических ошибок. Это статическая проверка синтаксиса, не выполнение всех тестов и не доказательство runtime-корректности каждого модуля.
- `1.zip` содержит 328 файлов с несколькими историческими пакетами, backup-каталогами и копиями master-документов. Исторические версии сохранены; выбирать актуальные файлы следует по версии и changelog, а не по одному лишь имени папки.

### 1.2.2 Исторические датасеты

| Архив | Инструменты | M1 rows | M5 rows | M5 5/5 | M5 1–4/5 |
|---|---:|---:|---:|---:|---:|
| `20251122_20261121.zip` | 5 | 1,472,826 | 298,412 | 287,625 | 10,787 |
| `20260824_20261121.zip` | 5 | 380,999 | 76,909 | 75,214 | 1,695 |
| `20260825_20261122.zip` | 39 | 2,836,983 | 595,852 | 510,966 | 84,886 |

Суммы по 39 строкам `alpha_multistock_history_v01_summary.csv` совпали с агрегатами JSON metadata: 2,836,983 M1 и 595,852 M5. Три датасета имеют разные периоды и/или состав universe; их нельзя механически конкатенировать без проверки пересечения дат, ключей и методологии.

### 1.2.3 Независимая повторная проверка загруженного результата v0.8

QA-скрипт из пакета v0.8 был повторно запущен в read-only среде на исходном `core39_m5_observed_continuous_all_v07.csv` из пользовательского v0.7 output archive и загруженном `core39_m5_indicators_observed_and_strict_v08.csv` из v0.8 result archive. Получено:

| Проверка | Результат |
|---|---:|
| Input / output rows | 590,081 / 590,081 |
| Symbols / symbol-session streams | 39 / 156 |
| M1 5/5 / sparse 1–4 | 510,966 / 79,115 |
| Observed indicator-ready | 582,437 |
| Strict indicator-ready | 503,322 |
| Независимый пересчёт EMA20/EMA50/RSI14/ATR14/ATR%/Momentum10 | PASS |
| Source fields one-to-one preserved | PASS |
| Session separation and date-transition semantics | PASS |
| Summary reconciliation | PASS |
| Input SHA256 unchanged | PASS |
| QA errors | 0 |

Итог: `CORE39 INDICATORS INDEPENDENT QA PASSED (0 failures)` на загруженных файлах. Это независимая проверка предоставленного результата в текущей среде. Отдельный Windows runner log в составе result ZIP отсутствует, поэтому место выполнения исходного прогона не устанавливается только по этим файлам.

### 1.2.4 Наблюдаемость по сессиям — важное следствие для исследований

Доля sparse M5 (1–4 M1 source rows) в сводке v0.8 различается существенно: DSVS — 36.11%, weekday UDS — 12.19%, weekday VDS — 18.55%, weekday main — 3.67%. В основной сессии наиболее высокая sparse-доля у SNGS (22.34%) и SPBE (21.73%); в DSVS — SNGS (79.60%), FLOT (76.57%), PHOR (74.00%), POSI (73.67%) и SVCB (72.49%). Это характеристики наблюдаемости выборки, а не торговый рейтинг и не автоматическое основание исключения бумаг.

### 1.2.5 Текущий статус и следующий этап

1. Загруженный output v0.8 прошёл повторный независимый математический QA; его можно использовать как исследовательский feature layer при сохранении исходных файлов и версий.
2. До разработки сигналов не объединять session classes. Начальный baseline исследования — `WEEKDAY_MAIN_CONTINUOUS`; UDS, VDS и DSVS исследовать отдельными sensitivity partitions.
3. Сравнивать Observed и Strict 5/5 как две заранее определённые выборки; не выбирать вариант постфактум по лучшей доходности.
4. Зафиксировать гипотезы и правила формирования событий до просмотра результатов; исключить look-ahead, повторное использование зависимых событий и пересечение forward windows.
5. Исследовать объём/оборот и качество наблюдений; не выдавать volume/value за стаканную ликвидность. В имеющихся исторических M5 данных не следует предполагать наличие исторического bid/ask spread, если он отдельно не сохранён. До подтверждения фактических тарифов и spread использовать явно обозначенные сценарии издержек, не произвольную единственную комиссию.
6. После этого подготовить отдельный Signal Research / forward outcome study и независимый QA. Затем — portfolio backtest с комиссиями, spread, slippage, fills, position sizing, exposure, equity curve и drawdown.
7. Risk Manager и полный QUIK order lifecycle остаются отдельными будущими этапами. Реальные заявки выключены.

Статус v0.8 означает готовность и проверку индикаторного слоя, но не означает, что найдена прибыльная стратегия, что все 39 инструментов допущены к сигналам или что система готова к реальному исполнению.


---

## 1.3 Снимок состояния на 28.11.2026 — CORE39 Signal Research v0.1 создан и протестирован

### 1.3.1 Вход и область исследования

Использован загруженный output `core39_m5_indicators_observed_and_strict_v08.csv` из датасета `20260825_20261122`. Исходный файл содержит 590,081 строк. В baseline включены только строки `session_class_v06=WEEKDAY_MAIN_CONTINUOUS` и `strict_weekday_main_candidate_v06=Y`, то есть strict 5/5 M1 candidate bars. Получено 281,658 candidate bars для 39 символов. Период наблюдений: 2026-08-25 09:00 — 2026-11-20 18:50.

Observed и Strict indicator streams сравниваются на одинаковом наборе strict 5/5 main-session свечей. Различаются только значения индикаторов: Observed включает предшествующие sparse M5 наблюдения в собственном расчётном потоке; Strict рассчитывает индикаторы только по 5/5 барам. Это sensitivity comparison, а не две разные выборки исполнения.

### 1.3.2 Зафиксированные правила сигналов

- Сигнал определяется на закрытии текущего M5 бара; вход моделируется по OPEN следующего бара, только если он начинается ровно через 5 минут.
- Вход и все бары удержания должны оставаться в одном `exchange_trading_date`; пропуск любого 5-минутного интервала блокирует соответствующий outcome. Никаких overnight позиций.
- Горизонты: 1, 3, 6, 12, 24 бара (номинально 5, 15, 30, 60, 120 минут). Выход — CLOSE соответствующего бара удержания.
- События edge-triggered: setup должен перейти false→true; не создаётся новая сделка на каждом баре, пока условие остаётся истинным.
- Только LONG; SHORT в v0.1 не исследуется.
- `TREND_ONLY`: EMA20 > EMA50 и Close > EMA20.
- `TREND_RSI_50_70`: TREND_ONLY + RSI14 в диапазоне [50,70].
- `TREND_RSI_MOMENTUM`: предыдущие условия + Momentum10 > 0.
- `TREND_RSI_MOMENTUM_ATR_P10_P95`: предыдущие условия + trailing ATR% percentile в диапазоне [10,95]. ATR percentile рассчитывается на trailing 252 strict-main candidate bars, включая текущий бар.
- Round-trip cost sensitivity: 5/10/15/20/30 bp. Это сценарии, не подтверждённые тарифы СберИнвестиции; spread, slippage, market impact, очередь и частичное исполнение отдельно не моделируются.

### 1.3.3 Результаты запуска и QA

| Метрика | Результат |
|---|---:|
| Исходных строк v0.8 | 590,081 |
| Strict weekday-main candidate bars | 281,658 |
| Символов | 39 |
| Valid event × horizon rows | 437,204 |
| Aggregate stream × strategy × horizon groups | 40 |
| Symbol × stream × strategy × horizon groups | 1,560 |
| Независимый QA | PASS, 0 failures |
| Input SHA256 unchanged | True |

QA проверил уникальность event keys, наличие signal/entry/exit bars в source, точный next-bar entry timing, same exchange trading date, точную длительность горизонта, пересчёт gross returns и cost scenarios, symbol-level non-overlap последовательности.

### 1.3.4 Первый экономический вывод — осторожный

На горизонте 24 баров (номинально 120 минут) `TREND_RSI_MOMENTUM` показал один из лучших gross агрегатов. Для Strict: 9,473 raw outcomes со средним gross +0.05075%; после symbol-level non-overlap осталось 3,736 событий со средним +0.03764%. После иллюстративных 5 bp round-trip затрат среднее стало −0.01236%; после 10 bp — −0.06236%. Для Observed соответствующие значения: 9,486 raw outcomes, gross +0.05099%; 3,733 symbol-nonoverlap outcomes, gross +0.03618%; после 5 bp — −0.01382%.

Среди всех 40 агрегированных сочетаний stream/strategy/horizon лучшая средняя symbol-level non-overlap доходность после 5 bp также отрицательная: −0.01131% (Observed `TREND_RSI_50_70`, 24 бара). Следовательно, в этой фиксированной выборке не обнаружено положительной средней доходности после даже минимального иллюстративного cost scenario. Это не доказывает, что все варианты стратегии бесперспективны: тест ограничен одним историческим окном, long-only и упрощённой моделью затрат. Он не является portfolio backtest и не учитывает фактический bid/ask spread, slippage, impact, брокерские тарифы, портфельную одновременность и исполнение.

### 1.3.5 Артефакты v0.1 и следующий шаг

Пакет `PROJECT_ALPHA_CORE39_SIGNAL_RESEARCH_V01` содержит основной скрипт, отдельный независимый QA, PowerShell runner и методику. Выходы: event detail, aggregate summary, per-symbol summary, daily summary, metadata, QA JSON и findings. Пакет протестирован в подготовительной среде на полном v0.8 CSV. Пользовательский Windows запуск завершён; SHA-256 локального исходника AF014184…65FBA5AD совпал с meta, QA локального запуска PASS.

Следующий этап — изучить распределения по символам/датам и режимам, проверить концентрацию эффекта, добавить bootstrap/cluster-aware inference и walk-forward/out-of-sample разбиение без подбора на тестовом периоде. Затем расширить модель реалистичными spread/commission/slippage сценариями и перейти к portfolio-level backtest только после подтверждения методики. Не переводить результаты v0.1 в scanner eligibility и не включать реальные заявки.


---

## 1.4 Снимок состояния на 28.11.2026 — CORE39 Portfolio Backtest v0.1 подготовлен и протестирован

### 1.4.1 Вход и воспроизводимость

Использован `core39_m5_indicators_observed_and_strict_v08.csv`, dataset `20260825_20261122`, SHA-256 `af014184d7fce853f4a264c2cbbdf5209353c60cd390c6d45fe405ba65fba5ad`. Этот хеш совпадает с результатом `Get-FileHash` на пользовательском Windows-компьютере и с `input_sha256_before/after` из Signal Research v0.1. Подготовительный прогон Portfolio Backtest использовал тот же точный файл. Локальный Windows запуск Portfolio Backtest пока ожидается.

В портфельный тест вошли 281,658 strict weekday-main candidate M5 bars по 39 инструментам. Сравниваются два индикаторных потока OBSERVED и STRICT, четыре long-only стратегии и горизонты 1/3/6/12/24 баров. Сессии не смешиваются. Сигнал формируется на close, вход — open следующего точного 5-минутного бара, выход — close бара горизонта; позиции не переносятся через exchange trading date.

### 1.4.2 Портфельные правила

- Начальный капитал: 1,000,000 RUB; максимум 5 одновременных позиций; плечо запрещено.
- Целевой номинал одной позиции: до 200,000 RUB; если свободного cash недостаточно, размер уменьшается. Плавающая будущая прибыль не используется для расчёта размера следующей позиции.
- Один открытый лот на инструмент в каждой конфигурации. Если сигналов одновременно больше свободных слотов, приоритет определяется score, рассчитанным только из индикаторов на момент сигнала: `0.4 * EMA spread % + 0.3 * ((RSI - 50) / 20) + 0.3 * (Momentum10 / ATR14)`. Это исследовательская эвристика; веса не обучены и не валидированы.
- Cost scenarios: 0/5/10/15/20/30 bps round-trip. Ноль — только gross baseline. Платные сценарии делятся пополам между входом и выходом; это не фактический тариф и не измеренный spread/slippage.
- Исправлен временной порядок: вход по OPEN бара происходит до выхода по CLOSE этого же бара. Слот/деньги от позиции освобождаются только после close; это предотвращает преждевременное повторное использование капитала на одном timestamp.

### 1.4.3 Результаты и независимый QA

| Метрика | Результат |
|---|---:|
| Исходных строк / candidate bars | 590,081 / 281,658 |
| Инструментов | 39 |
| Stream × strategy × horizon combinations | 40 |
| Summary rows (6 cost scenarios) | 240 |
| Fill detail rows (5 bps) | 198,601 |
| Daily equity rows | 15,000 |
| Max concurrent positions | 5 из 5 |
| Cash ledger | Неотрицательный |
| Same-symbol overlap | Не обнаружен |
| Input SHA-256 unchanged | PASS |
| Independent QA | PASS |

| Round-trip cost | Положительных конфигураций | Лучший результат |
|---:|---:|---|
| 0 bps | 32/40 | STRICT `TREND_RSI_MOMENTUM`, 12 баров: +17.22%, MDD −4.46% |
| 5 bps | 0/40 | STRICT `TREND_RSI_50_70`, 24 бара: −2.17%, MDD −10.03% |
| 10 bps | 0/40 | STRICT `TREND_RSI_MOMENTUM`, 24 бара: −13.63% |
| 15 bps | 0/40 | STRICT `TREND_RSI_MOMENTUM`, 24 бара: −22.81% |
| 20 bps | 0/40 | STRICT `TREND_RSI_MOMENTUM`, 24 бара: −32.48% |
| 30 bps | 0/40 | STRICT `TREND_RSI_MOMENTUM_ATR_P10_P95`, 24 бара: −45.77% |

В 24-барном горизонте лучший вариант STRICT `TREND_RSI_50_70` имеет +9.75% при 0 bps, но −2.17% при 5 bps. Средняя gross доходность сделки 0.0418%, что ниже сценарных 0.05% round-trip costs. Для горизонта 6 баров STRICT `TREND_RSI_MOMENTUM` даёт +14.94% при 0 bps и −26.06% при 5 bps. На этой выборке ни одна из 40 конфигураций не остаётся положительной при 5 bps и выше.

### 1.4.4 Ограничения и решение

Это результат одного исторического окна и исследовательской модели. Нет фактического bid/ask, исторического спреда, очереди, частичных исполнений, market impact, налогов, дивидендов и корпоративных действий. Стоимости 5–30 bps — сценарии, не утверждение о тарифе СберИнвестиции. Score ranking не валидирован и может влиять на выбор бумаг при конкуренции за позиции. Max drawdown считается по дневной реализованной кривой; внутридневная mark-to-market просадка не моделируется. 0 bps — не исполнимый прогноз.

Вывод: текущий baseline демонстрирует существенную чувствительность к транзакционным затратам; положительный gross результат не переживает 5 bps в этом наборе конфигураций. Ни одна стратегия не получает scanner eligibility или trade approval. Следующие обязательные шаги: пользовательский Windows run, проверка фактических тарифов и реалистичных спред/проскальзывания, sensitivity к score/лимитам капитала, независимый временной holdout и walk-forward. Только затем — liquidity filters, Risk Manager и QUIK paper execution. Реальные заявки выключены.


## 1.4 CORE39 Portfolio Backtest v0.1 — пользовательский локальный запуск проверен (28.11.2026)

Получен архив `core39_portfolio_backtest_v01_results.zip` от пользователя. Архив SHA-256: `b9381a083a7e77464ca9ab60c52aa6c2fd4151128051fbcf1ca69f0521d2fc0b`.

### Воспроизводимость и QA
- Входной CSV: `core39_m5_indicators_observed_and_strict_v08.csv`.
- `input_sha256_before` и `input_sha256_after`: `af014184d7fce853f4a264c2cbbdf5209353c60cd390c6d45fe405ba65fba5ad`; `input_hash_unchanged=true`.
- 590,081 исходная строка; 281,658 strict main candidate bars; 39 инструментов.
- 240 строк summary (40 stream/strategy/horizon configurations × 6 cost scenarios).
- 198,601 детализация fills для сценария 5 bps; 15,000 дневных equity rows.
- Независимый QA: PASS; 198,601 fills проверены; max concurrent positions observed=5; cash ledger nonnegative; same-bar entry/exit ordering passed; `orders_sent=false`.

### Экономический результат
- При нулевых издержках положительны 32 из 40 конфигураций.
- При условных 5 bps round-trip положительны 0 из 40; при 10/15/20/30 bps также 0 из 40.
- Лучшая конфигурация при 5 bps: STRICT `TREND_RSI_50_70`, горизонт 24 бара; net return `−2.172989%`, max daily drawdown `−10.032052%`, 1,165 сделок, daily annualized Sharpe `−0.392184`.
- Это не доказательство, что все будущие стратегии неработоспособны. Это свидетельство, что четыре простые price-only комбинации на данном коротком историческом окне не показали положительного портфельного результата при условной стоимости 5 bps.

### Ограничения
- 5 bps — сценарий, не подтверждённый тариф брокера; спред, фактическое проскальзывание, биржевые сборы, глубина стакана, market impact, partial fills и lot constraints не моделировались отдельно.
- Исторический интервал короткий; конфигурации не прошли независимый будущий holdout.
- Ранжирование сигналов — детерминированная эвристика, не обученная и не доказавшая прогнозную силу.
- Не считать конфигурацию допущенной к торговле. Все результаты — исследовательские, заявки не отправлялись.

## 1.5 News Engine v0.6.0 — пакет подготовлен (28.11.2026)

Создан `PROJECT_ALPHA_NEWS_ENGINE_V06.zip`. v0.6.0 работает поверх двух существующих локальных входов: `alpha_news_classified_v054.csv` и `alpha_moex_instrument_master_v01.csv`. Он выполняет read-only entity resolution по проверенным SECID, точным ISIN/registration number и консервативным alias из `shortname/security_name/issuer_title`; разбивает часть `OTHER` на source-aware подтипы; сохраняет методы разрешения, временные отметки и latency.

Подготовительные проверки: syntax compilation PASS; 10/10 self-tests PASS; synthetic end-to-end independent QA PASS; input hashes unchanged. Реальный CSV пользователя этой версией пока не обработан.

Строгие ограничения: `risk_state`, `sentiment_polarity`, `event_direction` остаются `UNKNOWN`; сектор не выводится из названия; неразрешённые события не broadcast-ятся; облигационные ISIN могут требовать отдельного полного MOEX listing crosswalk; QUIK и ордера не используются.

## 1.6 Принцип поиска стратегии — утверждённая исследовательская методика

Не считать EMA/RSI/Momentum конечной стратегией. Исследовать несколько независимых семейств гипотез: (1) time-series trend/momentum; (2) cross-sectional momentum и relative strength; (3) volatility breakout/volatility contraction; (4) mean reversion с фильтром режима; (5) event-driven реакции на подтверждённые корпоративные/макро/биржевые события; (6) взаимодействия price × news; (7) режимные/секторные модели. Сначала прозрачные правила и экономическая логика, затем регуляризованные статистические модели; сложные ML-модели не применять до появления достаточной качественной выборки.

Каждая гипотеза проходит: формальное описание до теста → train/validation/untouched chronological holdout → purging/embargo для перекрывающихся горизонтов → walk-forward → поправки на множественные проверки → реалистичные издержки и ограничения ликвидности → проверка устойчивости по режимам и инструментам. News Engine может добавить инкрементальную информацию, но не является гарантией прибыльности. Обязательное сравнение на одинаковых инструментах/датах: price-only baseline vs news-only vs price+news, после издержек.

**Следующий шаг:** пользовательский запуск News Engine v0.6.0; затем анализ фактического entity-resolution coverage, ручная разметка эталонной выборки и расширенный News-to-Price study на CORE39. После этого — поиск и сравнение новых price-only и price+news гипотез на одинаковом out-of-sample протоколе.


## 1.7 Управление проектом и параллельные исследовательские потоки — 28.11.2026

Пользователь передал стратегические пожелания и ожидания от проекта; они не являются командой менять техническую последовательность или отказываться от ранее утверждённой методики. Управление последовательностью, приоритетами, критериями приёмки и следующими техническими действиями ведёт ассистент. Пользователь выполняет локальные запуски, передаёт результаты и сообщает замечания.

### Управленческое решение

Не ставить поиск ценовой стратегии в зависимость от завершения News Engine. Вести три связанных, но самостоятельных потока:

1. **Price-only Strategy Research** — немедленно продолжить исследование ценовых семейств на текущей CORE39 M5 базе. News Engine не является блокирующим условием.
2. **News Data Quality & Event Study** — исправленный локальный запуск News Engine v0.6.0-HF1, entity-resolution аудит, ручная эталонная разметка, расширение issuer/scope crosswalk и отдельное исследование реакции цены/объёма.
3. **Integration & Portfolio Validation** — только после независимого подтверждения обоих потоков сравнить price-only, news-only и price+news на одинаковых инструментах, датах, правилах исполнения и chronological holdout.

### План Price-only Strategy Research v0.1

Не расширять механически сетку EMA/RSI. Проверить заранее формализованные гипотезы из разных экономических семейств:
- cross-sectional momentum / relative strength: ранжирование бумаг по доходности на нескольких заранее фиксированных lookback windows;
- volatility contraction → breakout: сжатие реализованной волатильности/диапазона, затем выход из локального диапазона;
- mean reversion: экстремальное отклонение от rolling reference, отдельно в трендовом и боковом режиме;
- time-series trend/momentum: альтернативные окна и нормировка движения на ATR/волатильность;
- regime-conditioned variants: режим рынка строится только по доступной на тот момент информации;
- volume/turnover confirmation: только после проверки качества и сопоставимости объёмных данных.

Сначала провести data feasibility audit: доступность истории на одновременных временных срезах, пропуски и сессии, корпоративные события/сплиты, достаточность ликвидности и фактическая исполнимость входа. Не считать все 39 бумаг автоматически одновременно торгуемыми.

### Протокол против переобучения

- Гипотезы, параметры, primary metric и критерии остановки фиксируются до прогона.
- Хронологическое разделение train / validation / untouched holdout; никакого случайного shuffle временных рядов.
- Purging/embargo перекрывающихся outcome windows и учёт общих дат/инструментов.
- Ограниченное число заранее заданных вариантов; регистрация всех прогонов и неудачных результатов.
- Поправка на множественные проверки; bootstrap/block bootstrap с временной зависимостью; оценка стабильности по инструментам и режимам.
- Исполнение: следующий доступный бар, spread/commission/slippage/impact, лимиты ликвидности, задержки, partial fills и cash constraints. Не использовать close как гарантированную цену исполнения.
- Главные критерии: net expectancy, Sharpe/Sortino с оговорками, max drawdown, tail loss, turnover, capacity, exposure, стабильность по временным срезам; доходность не рассматривается отдельно от риска.

### Приоритет ближайшей разработки

Следующий исследовательский пакет — **CORE39 Cross-Sectional & Multi-Family Strategy Research v0.1**. Начать с синхронизируемого cross-sectional momentum baseline, затем на том же протоколе добавить volatility breakout и mean reversion. Сравнить с текущим TREND baseline, не меняя исторические источники и не используя holdout для настройки. News Engine v0.6.0-HF1 выполняется параллельно, но не блокирует этот этап.

### Безусловные ограничения

Ни одна гипотеза не считается рабочей из-за положительного результата на in-sample. Никакого обещания прибыли, автоматического scanner eligibility или реальных заявок. Переход к paper trading допускается только после положительного net-of-cost out-of-sample результата, независимого QA, проверки ликвидности/исполнения и отдельного Risk Manager gate.


## 1.8 News Engine v0.6.0-HF1 — локальный запуск пользователя PASS (28.11.2026)

Пользователь выполнил исправленный runner `RUN_NEWS_ENGINE_V06.ps1` из `PROJECT_ALPHA_NEWS_ENGINE_V06_HOTFIX`. Консольный результат: 10/10 self-tests PASS; статус `COMPLETED_READ_ONLY`; 1,201 строк новостей; 531 строк instrument master; 442 candidate rows. Entity resolution: 251 `RESOLVED_SINGLE_INSTRUMENT`, 46 `RESOLVED_MULTIPLE_INSTRUMENTS_REVIEW`, 904 `UNRESOLVED`. Подтипы: BONDS 259, MARKET_PARAMETERS 270, EXCHANGE_RESTRICTION 86, MOEX_LISTING_CHANGE 59, MARKET_SHOCK 42, MOEX_DERIVATIVES_NOTICE 19, MACROECONOMIC_STATISTICS 13, остальные классы отражены в консольном выводе. Independent QA: PASS; входные хеши не изменены; QUIK не подключался; заявки не отправлялись.

Интерпретация: успешный технический запуск не означает высокое качество entity resolution. 904/1,201 события остались unresolved (75.3%); 46 событий требуют ручного разрешения нескольких инструментов. Следующий News поток — стратифицированная ручная разметка, alias/issuer crosswalk и precision/recall audit, затем расширенный News-to-Price. `sentiment_polarity`, `event_direction`, `risk_state` остаются UNKNOWN.

## 1.9 CORE39 Cross-Sectional Momentum Research v0.1 — первый новый price-only baseline (28.11.2026)

Создан пакет `PROJECT_ALPHA_CORE39_CROSS_SECTIONAL_MOMENTUM_V01.zip`. Вход — тот же CORE39 v0.8 файл с подтверждённым SHA-256 `af014184d7fce853f4a264c2cbbdf5209353c60cd390c6d45fe405ba65fba5ad`. Использованы 590,081 исходная строка, 281,658 strict weekday-main 5/5 M5 bars, 39 инструментов и 63 exchange trading dates. Исследование ранжирует бумаги по положительной trailing доходности за 6/12/24 точных M5 баров; вход на следующем точном M5 OPEN, выход по CLOSE через 6/12/24 баров; до 3 или 5 новых входов на timestamp, не более 5 открытых позиций; long-only, cash-only, без overnight и forward-fill. Начальный капитал 1 млн ₽. Проверено 18 комбинаций lookback × holding horizon × per-timestamp entry cap при шести сценариях затрат.

Подготовительный прогон: 108 summary rows, 51,240 fill rows для 5 bps, 6,804 daily equity rows; self-test PASS; independent QA PASS; 51,240 fill feature/timing/return checks; max 5 simultaneous positions; cash ledger nonnegative; входной хеш не изменился. Локальный Windows запуск пользователя ожидается.

### Результаты
- При 0 bps положительны 13/18 конфигураций; лучший gross/no-cost портфельный результат: lookback 24, holding 6, max 5 новых позиций/timestamp: +7.80%, 4,464 сделок, max daily drawdown −5.51%.
- При 5 bps положительны 0/18; лучший результат: lookback 24, holding 24, max 5 новых позиций/timestamp: −3.03%, 941 сделка, max daily drawdown −7.92%. Средняя gross доходность сделки +0.0343%, ниже условных 0.05% round-trip costs; средняя net доходность сделки −0.0157%.
- При 10/15/20/30 bps положительных конфигураций также 0/18 на каждом уровне.

Решение: не допускать Cross-Sectional Momentum v0.1 к paper/live. Это простой baseline, а не найденная торговая стратегия. Окно короткое (63 торговые даты), не является untouched holdout; есть риск multiple testing; 5 bps не подтверждён тарифом; spread/slippage/market impact/partial fills/liquidity capacity не моделировались. Не оптимизировать повторно на этом же отрезке.

## 1.10 Следующие технические действия — решение управляющего потока

1. **Price-only:** следующий пакет — CORE39 Volatility Contraction → Breakout Research v0.1 с заранее зафиксированными условиями сжатия и выхода, без бесконтрольного grid search. После него — Mean Reversion v0.1. Затем единый chronological train/validation/untouched holdout и multiple-testing-aware comparison всех baseline семейств.
2. **News:** вручную разметить стратифицированную выборку по subtype/scope/resolution status; отдельно проверить 251 single-resolved и 46 multiple-review, а также unresolved; расширить issuer/ISIN/sector crosswalk; только после этого повторить event study.
3. **Execution/economics:** получить подтверждённый брокерский тариф и наблюдаемые bid/ask/стакан; построить cost model с spread, commission, slippage, impact, liquidity cap и partial fills. Не считать условные 5 bps реалистичным фактом.
4. **Integration:** price-only vs news-only vs price+news на одних и тех же датах/инструментах и на независимом holdout.

Ни один модуль не получил торгового допуска; QUIK order path остаётся отключённым.


## 1.11 CORE39 Volatility Contraction → Breakout Research v0.1 — 28.11.2026

### Методология
- Источник: CORE39 Indicators Engine v0.8; SHA-256 `af014184d7fce853f4a264c2cbbdf5209353c60cd390c6d45fe405ba65fba5ad`.
- 590,081 исходных строк; 279,747 strict weekday-main indicator-ready M5 bars; 39 инструментов; 63 торговые даты; 2026-08-25 — 2026-11-20.
- Только `WEEKDAY_MAIN_CONTINUOUS`, `strict_weekday_main_candidate_v06=Y`, `strict_indicator_ready_v08=Y`.
- Compression: strict ATR% текущего бара не выше 30-го процентиля предыдущих 252 strict main bars; минимум 60 наблюдений.
- Breakout: close выше максимума high предыдущих 12/24/48 баров.
- Volume confirmation: текущий volume / median предыдущих 20 баров >= 1.0 или 1.5.
- Сигнал на close; вход на OPEN следующего точного M5-бара; выход на CLOSE 12-го holding bar (60 минут); только та же exchange trading date.
- Long-only; стартовый капитал 1 млн ₽; максимум 5 позиций; слот до 200 тыс. ₽; при совпадении времени входы ранжируются по breakout excess / ATR%.
- Round-trip sensitivity: 0/5/10 bps. Всего 3 lookbacks × 2 volume thresholds × 1 holding horizon × 3 cost scenarios = 18 конфигураций.
- Входы на OPEN обрабатываются до выходов на CLOSE того же timestamp: закрывающаяся позиция ещё занимает слот при открытии.

### Подготовительный результат
- Fills across cost/configuration scenarios: 15,498; daily equity rows: 1,134; summary rows: 18.
- Independent QA: **PASS**; 18 checks PASS; maximum observed simultaneous positions: 5; input hash unchanged; no QUIK/no orders.
- At 0 bps: positive 6/6 parameter combinations; best `LB48_VOL1.0_H12_C0`: +6.71%, max daily drawdown -1.88%, PF 1.343, 586 fills.
- At 5 bps: positive 2/6; best `LB48_VOL1.0_H12_C5`: +0.83%, max daily drawdown -3.01%, PF 1.037, 586 fills; average net trade return 0.0073% (approximately 0.73 bps).
- At 10 bps: positive 0/6; best `LB48_VOL1.0_H12_C10`: -5.02%, max daily drawdown -6.46%, PF 0.804.

### Решение
Volatility Breakout v0.1 is a **promising but unconfirmed research baseline**, not an approved strategy. The best 5 bps result is marginal (+0.83% over the sample, average net trade about 0.73 bps, daily Sharpe about 0.435), and all configurations fail at 10 bps. Sample length is only 63 sessions; this is not an untouched holdout and multiple testing has not been corrected. Costs are fixed-bps scenarios, not verified SberInvest tariffs. Bid/ask spread, slippage, market impact, partial fills, lot-size rounding, and full liquidity capacity are not modeled. No paper/live trading approval.

### Next action (historical snapshot as of 28.11.2026)
На тот момент планировались user-local Windows execution v0.1, расширение истории, realistic execution-cost model и затем следующие pre-registered tests. Проверка воспроизводимости v0.1 и расширенный robustness/concentration этап выполнены в следующем разделе 1.12. Оставшиеся задачи по расширению истории, независимому holdout и execution-cost model остаются открытыми.



## 1.12 CORE39 Volatility Breakout Research v0.2 — полный replay и robustness/concentration audit (01.12.2026)

### 1.12.1 Вход и воспроизводимость

v0.2 рассчитан на исходном CORE39 Indicators Engine v0.8 `core39_m5_indicators_observed_and_strict_v08.csv`; исходный файл не изменялся. SHA-256 до/после: `af014184d7fce853f4a264c2cbbdf5209353c60cd390c6d45fe405ba65fba5ad`. Вход содержит 590,081 M5 строки; strict weekday-main indicator-ready subset — 279,747 баров; 39 инструментов; 63 exchange trading dates, 25.08.2026–20.11.2026.

Воспроизведён baseline v0.1. Для LB48 / VOL1.0 / H12 / 5 bps лимит 5 дал те же 586 выбранных сделок и ту же дневную equity серию на 63 датах; цены входа/выхода совпадают, численные расхождения notional/P&L находятся на уровне машинной точности. Это подтверждает, что v0.2 использует прежний signal/selection convention, а не новую трактовку стратегии.

### 1.12.2 Замороженные параметры и метод

- Lookback `LB48`: Close сигнального бара строго выше максимума High предыдущих 48 eligible strict bars.
- Volatility compression: текущий ATR% не выше Q30 предыдущих 252 strict weekday-main bars; минимум 60 прошлых observations.
- Volume filter `VOL1.0`: текущий volume / median volume предыдущих 20 strict bars ≥ 1.0.
- Сигнал на close; вход на OPEN следующего точного M5 бара (+5 минут); выход на CLOSE 12-го holding bar (+60 минут от сигнала).
- Все 12 holding bars должны быть точными последовательными M5 timestamp в пределах одной exchange trading date; long-only, overnight запрещён.
- Round-trip cost — фиксированные 5 bps (0.05 процентного пункта доходности сделки).
- Начальный капитал 1,000,000 ₽; slot notional = capital / position limit; лимиты 3/5/8; без leverage.
- При совпадающем entry timestamp ранжирование по breakout strength descending, затем symbol ascending. Входы обрабатываются до exits на этом timestamp; та же бумага не открывается повторно до закрытия предыдущей позиции.

Параметры LB48 / VOL1.0 / H12 / 5 bps не оптимизировались и не менялись в v0.2.

### 1.12.3 Полный поток сигналов

Все ценовые/волатильностные/объёмные триггеры сохранены в `core39_volatility_breakout_signal_events_all_v02.csv`:

| Статус | Количество |
|---|---:|
| `ELIGIBLE_COMPLETE_12_BAR_HORIZON` | 1,248 |
| `HORIZON_GAP_OR_MISSING_BAR` | 337 |
| `ENTRY_NOT_NEXT_5M` | 31 |
| **Всего raw triggers** | **1,616** |

Только 1,248 событий с точным следующим M5 входом и полным последовательным 12-барным outcome образуют candidate set. 368 событий не были превращены в синтетические исходы. Статусы `HORIZON_GAP_OR_MISSING_BAR` и `ENTRY_NOT_NEXT_5M` — диагностические; они не доказывают feed error или отсутствие сделок.

### 1.12.4 Портфельные лимиты 3/5/8

Стартовый капитал 1 млн ₽; slot target рассчитывается как капитал / число разрешённых позиций. Поэтому слот составляет 333,333.33 ₽ для cap3, 200,000 ₽ для cap5 и 125,000 ₽ для cap8. Это сравнение лимитов вместе с изменением notional на сделку, а не чистое сравнение одной и той же позиции.

| Лимит | Сделок | Конечный капитал | Net P&L | Доходность | Max DD | Net PF | Win rate | Avg net trade | Daily Sharpe ann. |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 3 | 470 | 1,031,425.28 ₽ | +31,425.28 ₽ | +3.1425% | −4.4076% | 1.1081 | 46.60% | +2.0919 bps | 1.1072 |
| 5 | 586 | 1,008,332.62 ₽ | +8,332.62 ₽ | +0.8333% | −3.0094% | 1.0370 | 46.25% | +0.7261 bps | 0.4345 |
| 8 | 668 | 1,002,042.50 ₽ | +2,042.50 ₽ | +0.2043% | −2.2755% | 1.0127 | 45.36% | +0.2653 bps | 0.1631 |

Результат cap3 выше по доходности, но max drawdown также выше; размер позиции у cap3 в 1.67 раза выше cap5 и в 2.67 раза выше cap8. Ни один cap не может считаться однозначно лучшим по одному короткому историческому окну.

### 1.12.5 Полный execution-decision log

Создано 3,744 уникальных решений `signal_id × position_limit` (1,248 кандидатов × 3 лимита). В каждой строке сохранены время, rank, количество занятых слотов, доступный cash и назначенный notional.

| Лимит | SELECTED_FULL_SLOT | SELECTED_PARTIAL_AVAILABLE_CASH | REJECTED_POSITION_LIMIT | REJECTED_SYMBOL_ALREADY_OPEN |
|---:|---:|---:|---:|---:|
| 3 | 412 | 58 | 623 | 155 |
| 5 | 542 | 44 | 377 | 285 |
| 8 | 649 | 19 | 177 | 403 |

Выборы в decision log совпадают с signal ID в итоговых simulated fills для каждого лимита.

### 1.12.6 Leave-one-symbol-out

Для каждого из 39 тикеров его candidate events исключались, затем оставшийся полный поток заново ранжировался и распределялся по слотам. Выполнено 39 × 3 = 117 повторных портфельных симуляций.

| Лимит | Положительных прогонов | Min return | Тикер в min | Median return | Max return | Тикер в max |
|---:|---:|---:|---|---:|---:|---|
| 3 | 39/39 | +1.3964% | NVTK | +2.8156% | +4.6903% | ROSN |
| 5 | 37/39 | −0.1631% | PHOR | +0.7625% | +1.7305% | SMLT |
| 8 | 27/39 | −0.4611% | PHOR | +0.1276% | +0.9027% | SMLT |

### 1.12.7 Leave-one-day-out с перераспределением слотов

Для каждой из 63 торговых дат удалялись все candidate events этой даты; остальные 62 даты переигрывались с полным ранжированием и перераспределением доступных слотов на оставшихся торговых срезах. Выполнено 63 × 3 = 189 повторных симуляций. Кандидаты удалённой даты не переносятся на другие даты.

| Лимит | Положительных прогонов | Min return | Исключённая дата в min | Median return | Max return | Исключённая дата в max |
|---:|---:|---:|---|---:|---:|---|
| 3 | 63/63 | +0.6548% | 2026-08-31 | +3.1555% | +5.1146% | 2026-09-03 |
| 5 | 58/63 | −0.9758% | 2026-11-05 | +0.8719% | +2.3179% | 2026-09-03 |
| 8 | 50/63 | −1.1815% | 2026-11-05 | +0.2448% | +1.5765% | 2026-09-03 |

### 1.12.8 Зависимость от лучших сделок и торговых дней

Прямой атрибуционный анализ cap5 показывает: лучшая сделка (T, сигнал 01.10.2026 09:20) дала 5,078.30 ₽ — 60.94% всего net P&L; три лучшие сделки дали 14,830.56 ₽ — 177.98%. Лучший день 05.11.2026 дал 18,195.99 ₽ — 218.37%; три лучших дня — 46,222.26 ₽ — 554.71% итогового чистого P&L. Значение выше 100% означает отрицательный вклад остальных сделок/дней в сумме.

Контрфактическое удаление лучших кандидатов с повторным распределением:

| Лимит 5: сценарий | Сделок после отбора | Net P&L после | Доходность после | PF после |
|---|---:|---:|---:|---:|
| Удалить топ-1 сделку | 586 | +9,135.58 ₽ | +0.9136% | 1.0405 |
| Удалить топ-3 сделки | 586 | +8,590.03 ₽ | +0.8590% | 1.0381 |
| Удалить топ-5 сделок | 584 | +72.64 ₽ | +0.0073% | 1.0003 |
| Удалить топ-10 сделок | 581 | −16,720.55 ₽ | −1.6721% | 0.9257 |
| Удалить лучший день | 571 | −9,757.94 ₽ | −0.9758% | 0.9565 |
| Удалить топ-3 дня | 530 | −37,626.27 ₽ | −3.7626% | 0.8242 |
| Удалить топ-5 дней | 495 | −57,552.08 ₽ | −5.7552% | 0.7235 |

Для всех лимитов удаление топ-5 сделок с перераспределением даёт: cap3 +2.2078%, cap5 +0.0073%, cap8 −0.3096%. Удаление топ-1 прибыльного дня: cap3 +0.6548%, cap5 −0.9758%, cap8 −1.1815%. Удаление топ-3 прибыльных дней: cap3 −3.6032%, cap5 −3.7626%, cap8 −2.8069%. Это свидетельствует о выраженной временной и сделочной концентрации результата.

### 1.12.9 Независимая QA

Независимый скрипт `alpha_core39_volatility_breakout_v02_independent_qa.py` выполнил **61/61 checks PASS**. Проверены: source SHA, 279,747 strict rows, 1,616 raw triggers, 1,248 eligible events, точные signal IDs, event horizon filters, отсутствие forward lookahead во входе, 60-минутный holding horizon и одна exchange date; повтор базовых cap3/5/8 и fills/daily equity/P&L/costs/position limits/no symbol overlap; все 117 symbol-LOO и 189 day-LOO; полное совпадение cap5 с 586 v0.1 fills; все 3,744 decision rows; concentration и slot-reallocated counterfactuals. QA JSON: `core39_volatility_breakout_independent_qa_v02.json`.

### 1.12.10 Вывод, ограничения и статус

Volatility Breakout v0.2 остаётся **RESEARCH_ONLY — NOT APPROVED**. Cap3 имеет наилучший headline return, но более высокий drawdown и зависимость от нескольких сильных дней. Cap5 почти теряет весь результат после удаления top-5 сделок с перераспределением; cap5/cap8 становятся отрицательными после исключения одной наиболее прибыльной даты. Следовательно, на данном 63-дневном окне устойчивое net-of-cost преимущество не доказано.

Ограничения: 63 торговые даты, не untouched holdout; 5 bps — сценарий, а не подтверждённый тариф СберИнвестиции; отсутствуют spread, slippage, impact, lot rounding, order-book queue, latency, partial-fill и liquidity-capacity модели; исследуется только strict weekday-main complete M5 и long-only. LOO — sensitivity checks, а не тест статистической независимости или причинности. Позиционный размер меняется как CAPITAL/N при изменении cap.

Следующий этап: расширить историю и заранее зафиксировать chronological untouched holdout; не менять LB48/VOL1.0/H12 на этом же тестовом отрезке; подключить наблюдаемые стакан/сделки и проверенный тариф в execution-cost simulator; затем провести holdout, stressed-market и multiple-testing-aware validation. До прохождения этих gates — не подключать стратегию к paper/live и не активировать QUIK order path.

Расчёт выполнен read-only: `quik_connected=false`, `orders_sent=false`, `network_access=false`.


## 1.15 EOD Calendar & Corporate Actions v0.1 — первый пользовательский Windows-запуск (05.12.2026)

### 1.15.1 Фактический запуск

Пользователь выполнил `alpha_eod_corporate_actions_calendar_v01.py` для исходного MOEX D1 набора:
- Input rows: 149,517; instruments: 39.
- Input SHA-256: `8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0`.
- Period requested: 2007-01-01 — 2026-12-05.
- TLS: Windows native truststore, certificate verification ON.
- Run completed with `calendar=0`, `splits=5`, `dividends=1057`, `changeover=639`.
- Split endpoint returned one row each for GMKN, PLZL, T, TRNFP and VTBR; zero for the other 34 tickers. This is raw endpoint output only; no split ratio/effective date was independently verified in this log.
- Candidate dividend endpoint returned 27 rows for nearly every instrument, and 28 rows for MOEX, SBER, SBERP and YDEX (total 1,057). This highly repetitive count pattern is a data-quality warning. Do not assume all 1,057 rows are issuer-specific dividend events until raw schemas, identifiers, dates and payload fingerprints are inspected.
- Changeover endpoint returned 639 rows from one history route response. Pagination/completeness and schema have not yet been independently verified.

### 1.15.2 Calendar failure / blocking issue

`moex_stock_calendar_v01.csv` was reported as 0 rows (`calendar=0`). This is not evidence that there were no non-trading days or no weekend sessions. Calendar mapping must remain `UNKNOWN`; no weekend session may be merged, shifted or classified as a holiday based on this empty response.

MOEX documentation describes the stock calendar endpoint `/iss/calendars/stock?show_all_days=1&iss.only=off_days` and the `off_days` fields `tradedate`, `is_traded`, `trade_session_date`, `reason`, `updatetime`. It defines `H`=holiday, `W`=additional weekend trading session, `N`=normal, `T`=transferred trading date. See MOEX machine-readable calendar documentation and API announcement. The module needs a diagnostic retry against the all-markets `/iss/calendars/` endpoint and/or the current stock-calendar route, with explicit per-year HTTP status, response block names, returned row counts and error text.

### 1.15.3 Corporate-action interpretation gate

No adjusted prices were generated. The 5 split rows, 1,057 candidate dividend rows and 639 changeover rows remain raw references only. Before use:
1. inspect `corporate_action_provider_audit_v01.csv` and `corporate_action_calendar_run_summary_v01.json`;
2. inspect raw split, dividend and changeover CSV columns and representative records;
3. validate dividend SECID/ISIN/issuer matching, date semantics (record/registry close/ex/effective date), amount, currency and duplicates;
4. validate split/consolidation factors, dates and share-class mapping;
5. validate changeover pagination, old/new SECID mapping and effective dates;
6. only then build a new, separately versioned adjusted-price layer with complete action lineage. Never overwrite `moex_iss_d1.csv` or original raw OHLCV.

### 1.15.4 Current decision

EOD Corporate Actions & Calendar v0.1 = `COMPLETED_WITH_SOURCE_AUDIT`, but **calendar and corporate-action data are NOT APPROVED FOR PRICE ADJUSTMENT**. EOD backtest remains blocked pending calendar recovery and raw event validation. The Finam retry run separately returned 0 rows and `NOT_FOUND` for all 39 requested tickers; Finam remains disabled as an active data source until the adapter/ticker mapping is fixed.

No QUIK connection, no orders, no price adjustment, no source mutation. Next requested artifact from the user is a ZIP of the local output directory `eod_corporate_actions_calendar_v01` containing all CSV/JSON/MD outputs for independent audit.


## 1.16 EOD Calendar & Corporate Actions v0.1 — независимая проверка пользовательского ZIP и исправление v0.1.1 (05.12.2026)

### 1.16.1 Реальный ZIP проверен построчно

Пользователь предоставил `PROJECT_ALPHA_EOD_CA_RUN_V01.zip`. Архив содержит 9 результатов: run summary, provider audit, календарный join audit/summary, candidate dividend CSV, split CSV, changeover CSV, anomaly alignment CSV и MD report. Input SHA-256 в архиве: `8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0`, input rows=149,517, symbols=39.

Результаты:
- `moex_stock_calendar_v01.csv`: 0 строк.
- `moex_stock_splits_raw_v01.csv`: 5 записей.
- `moex_dividends_raw_candidate_v01.csv`: 1,057 строк.
- `moex_security_changeover_raw_v01.csv`: 639 строк.
- `moex_d1_calendar_join_audit_v01.csv`: 149,517 строк; все 149,517 со статусом `CALENDAR_NOT_AVAILABLE`; 5,873 выходных `market_date`; collision rows=0.
- `moex_d1_anomaly_action_alignment_v01.csv`: 0 строк.
- Provider audit: 45 `ROWS_RETURNED`, 34 `EMPTY_NO_ROWS`, 20 `REQUEST_OR_SCHEMA_ERROR`.

### 1.16.2 Существенная ошибка dividend parsing обнаружена и локализована

Файл `moex_dividends_raw_candidate_v01.csv` содержит только block `description`. Это не записи дивидендов: в строках находятся `SECID`, `ISSUENAME`, `NAME`, `SHORTNAME`, `ISIN`, `REGNUMBER`, `ISSUEDATE`, `LISTLEVEL`, `EMITTER_ID` и другие характеристики инструмента. Поэтому одинаковые 27/28 строк на тикер — это количество полей карточки ценной бумаги, а не дивидендные выплаты.

Root cause в v0.1: универсальный `pick_block()` при отсутствии ожидаемого `dividends` block молча выбирал первый доступный табличный block. Значение `ROWS_RETURNED=27` ложно выглядело как успешная выгрузка. Все 1,057 строк переклассифицируются как security-description metadata и исключаются из любых dividend/event/backtest расчётов. Никакой dividend adjustment не допускается.

### 1.16.3 Календарный endpoint: исправление запроса

В v0.1 использовался `/iss/calendars/stock.json`. Ответ от MOEX имел HTTP 200, но тело не разбиралось как JSON во все 20 лет; `moex_stock_calendar_v01.csv` остался пустым. Официальное описание MOEX определяет endpoint `/iss/calendars/stock` (без `.json`), таблицу `off_days`, запрос всех календарных дат через `show_all_days=1&iss.only=off_days` и поля `tradedate`, `is_traded`, `trade_session_date`, `reason`, `updatetime`. Для маршрута без суффикса `.json` v0.1.1 задаёт явный параметр `iss.json=extended`.

Коды: `H` — праздник/нет торгов; `W` — дополнительная сессия выходного дня; `N` — обычный торговый день; `T` — перенесённый торговый день. До успешной загрузки календаря все выходные и потенциальные session mappings остаются неизвестными. Исходный `market_date` не меняется.

### 1.16.4 Changeover: полезные совпадения CORE39

Все 639 строк changeover — глобальный реестр, поэтому поле `symbol` в исходной выгрузке пустое. Независимое сопоставление `old_secid`/`new_secid` с 39 CORE39 ticker codes дало 40 совпадающих записей. Примеры подтверждённых кодовых переходов в исходном register: `TCSG → T` (2024-11-27), `MAIL → VKCO` (2021-12-13), `NOTK → NVTK` (2011-11-21), `MTSI → MTSS` (2011-11-21), `AFKC → AFKS` (2011-11-21), `SBER03 → SBER` (2011-11-21). Это идентификаторные changeovers/переименования кода, а не автоматическое доказательство экономической непрерывности или корректировки цены. Полная история требует валидации effective dates и контекста.

### 1.16.5 Splits: полученные raw records

Получено пять сырых записей:
- GMKN — `before=1`, `after=100`, date 2024-04-08.
- PLZL — `before=1`, `after=10`, date 2025-03-27.
- T — `before=1`, `after=10`, date 2026-04-17.
- TRNFP — `before=1`, `after=100`, date 2024-02-21.
- VTBR — `before=5000`, `after=1`, date 2024-07-15.

Сохраняются как raw references. До применения к ценам/объёмам необходимо независимо подтвердить направление коэффициента, effective date, область действия (security/share class) и согласованность с историческими ценами. Отсутствие строки в endpoint не является доказательством отсутствия корпоративного действия.

### 1.16.6 EOD Calendar & Corporate Actions v0.1.1 — corrective package

Подготовлен `PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V011.zip`:
- календарь запрашивается по официальному пути `/iss/calendars/stock` без `.json` suffix и с `iss.json=extended`;
- принимается только явный `off_days` block с требуемыми колонками;
- dividend parser принимает только явный `dividends` block и проверяет наличие event-date и amount fields; `description` fallback запрещён;
- добавлены подробные diagnostics: content-type, block names, request route, body preview и причина rejected schema;
- changeover register остаётся глобальным, отдельный output показывает совпадения с CORE39;
- никакие цены/объёмы не корректируются; `quik_connected=false`, `orders_sent=false`.

Синтетический QA пакета v0.1.1: **7/7 PASS** (ISS block parsing, calendar normalization, rejection of description-as-dividends, dividend date extraction, preservation of original market_date and candidate `W` session date, CORE39 changeover matching, non-causal anomaly/action alignment). Это synthetic QA, не подтверждение живого MOEX endpoint. Пользовательский live run v0.1.1 остаётся обязательным следующим шагом.

### 1.16.7 Текущие решения

1. Полностью исключить 1,057 v0.1 “dividend” metadata rows из dividend data.
2. Календарь v0.1 считать не загруженным; не классифицировать weekends автоматически.
3. Сохранить пять split rows и 639 global changeover records только как raw references; CORE39 match subset=40.
4. Запустить v0.1.1 и проверить фактические calendar rows, dividend block schema, split/changeover records и audit JSON.
5. Не строить adjusted-price layer, пока effective dates/factors, share-class mappings и dividend dates/amounts не подтверждены.
6. Не запускать EOD backtest с adjusted returns до прохождения corporate-action and calendar gates.

Finam остаётся отключённым: retry по всем 39 инструментам вернул 0 строк и `NOT_FOUND`. MOEX D1 149,517 rows остаётся основной дневной исследовательской базой без adjustment. M1/M5 CORE39 данные не затрагиваются. QUIK и реальные заявки выключены.


## 1.17 EOD Calendar & Corporate Actions v0.1.1 — пользовательский live-run не пройден (05.12.2026)

Пользователь повторно запустил тесты и live-скрипт `alpha_eod_corporate_actions_calendar_v011.py`. Синтетические тесты модуля: **7/7 PASS**. Это проверяет локальную логику parser/normalizer, но не подтверждает доступность и корректность реальных MOEX endpoints.

Фактическая строка завершения live-run: `calendar=0 splits=0 dividends=0 changeover=0 changeover_core39=0`. В отличие от v0.1 (5 split records и 639 global changeover rows), v0.1.1 не вернул ни одной строки ни из одного источника событий. `COMPLETE` означает только завершение процесса; нулевые строки не трактуются как отсутствие корпоративных событий.

В консольном логе нет per-endpoint HTTP status, content-type, response body preview или ISS block names. Эти данные находятся в выходных файлах v0.1.1, которые ещё не переданы для независимого анализа: `corporate_action_provider_audit_v011.csv`, `dividend_route_diagnostics_v011.json`, `corporate_action_calendar_run_summary_v011.json`. Без них нельзя установить, связана ли регрессия с endpoint path/format, HTTP/WAF/entitlement response, parser block selection или сетью.

**Gate:** не создавать adjusted-price layer; не запускать дневной backtest на corporate-action adjusted returns; не классифицировать выходные даты. Сохранить исходные MOEX D1 и результаты v0.1 отдельно. Следующее действие — получить весь пользовательский output folder `eod_corporate_actions_calendar_v011` ZIP-архивом, изучить endpoint audit/diagnostics и подготовить corrective v0.1.2 с живой проверкой одного позитивно известного примера на каждый endpoint до полной загрузки 39 бумаг. QUIK не подключался, заявки не отправлялись.

## 1.18 EOD Calendar & Corporate Actions v0.1.1 — независимая диагностика реального API и corrective v0.1.2 (05.12.2026)

### 1.18.1 Проверен пользовательский `PROJECT_ALPHA_EOD_CA_RUN_V011.zip`

Архив содержит run summary, provider audit, dividend route diagnostics, calendar join, сырые split/dividend/changeover CSV и отчёт. Вход: 149,517 строк MOEX D1, 39 инструментов, SHA-256 `8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0`.

Результат v0.1.1: `calendar=0 splits=0 dividends=0 changeover=0`, а календарный join пометил все 149,517 D1 строк как `CALENDAR_NOT_AVAILABLE`; 5,873 weekend dates сохранены без переклассификации. Эти нули не означают отсутствия календаря или корпоративных действий.

### 1.18.2 Установленный root cause split/dividend/changeover parsing

В `get_json()` v0.1.1 безусловно добавлялся `iss.json=extended` к каждому JSON-запросу. ISS при этом возвращал extended JSON с корнем типа list, например:

```json
[
  {"charsetinfo": {"name": "utf-8"}},
  {"splits": {"columns": ["tradedate", "secid", "before", "after"],
               "data": [["2024-04-08", "GMKN", 1, 100]]}}
]
```

`iss_blocks()` v0.1.1 принимал только dict-root. Provider audit показывает HTTP 200 и `UNEXPECTED_ROOT: list` для всех 39 split-запросов и global changeover; dividend diagnostics также показывают HTTP 200 JSON list roots. Поэтому parser не доходил до проверки именованного блока. Это ошибка формата/декодера, а не свидетельство отсутствия данных.

### 1.18.3 Установленная причина календарного нуля

Все 20 годовых календарных запросов завершились HTTP 200, но `Content-Type=text/html`, `X-MicexPassport-Marker=denied`, и HTML body. Следовательно, HTTP 200 не был ответом ISS API. v0.1.1 использовал `https://iss.moex.com/iss/calendars/stock` без `.json`.

Актуальная машинно-читаемая документация MOEX указывает `https://apim.moex.com/iss/calendars/stock.json?show_all_days=1&iss.only=off_days`, блок `off_days` и поля `tradedate`, `is_traded`, `trade_session_date`, `reason`, `updatetime`. Коды: `H` — holiday, `W` — дополнительная сессия выходного дня, `N` — normal, `T` — transferred trading date. Ссылка: https://moexalgo.github.io/docs/description/calendar-iss/.

### 1.18.4 Corrective release v0.1.2

Подготовлен `PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V012.zip`.

- `iss_blocks()` поддерживает стандартный dict-root и extended list-root.
- `request_json()` больше не добавляет `iss.json=extended` автоматически к `.json` endpoints.
- Calendar использует документированный `apim.moex.com/.../stock.json` и fallback `iss.moex.com/.../stock.json`; HTML отвергается даже при HTTP 200. APIM route может требовать Bearer token; v0.1.2 читает его только из локальной переменной `MOEX_APIM_TOKEN`, а токен не следует отправлять в чат.
- Audit сохраняет HTTP status, Passport marker, content type, root type, blocks, request ID, URL, error и response preview.
- `--probe-only` проверяет известный календарный `W` день 2025-03-01 → 2025-03-03, ранее полученный split GMKN 2024-04-08, explicit SBER dividends block и changeover `TCSG → T` на 2024-11-27. Полная выгрузка всех 39 инструментов отделена от probe.
- Dividend gate не ослаблен: только explicit `dividends` block плюс дата и сумма. `description` metadata запрещена.
- Исходные цены/объёмы не меняются; никакой adjusted-price layer не создаётся.

Synthetic QA: **11/11 PASS**; Python compile: PASS. Live probe v0.1.2 ещё не запускался, поэтому модуль не считается live-validated.

### 1.18.5 Следующее действие и текущий запрет

Сначала пользователь запускает `--probe-only` и передаёт `probe_endpoint_diagnostics_v012.json` / компактный ZIP результата. При успешном подтверждении endpoint схем запускается полный сбор CORE39. До этого не выполнять adjusted-price build и дневной бэктест на adjusted returns. Исходная MOEX D1 и CORE39 M1/M5 остаются read-only; QUIK не подключался, заявки не отправлялись.


## 1.19 EOD Calendar & Corporate Actions v0.1.2 — synthetic QA прошёл, live probe следующий (05.12.2026)

Пользователь распаковал `PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V012.zip` в `C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V012` и выполнил:

`test_eod_corporate_actions_calendar_v012.py` → **SYNTHETIC TESTS: 11/11 PASS**.

После запуска пользователь вручную ввёл строку `SYNTHETIC TESTS: 11/11 PASS` в PowerShell как команду и получил `CommandNotFoundException`. Это безвредно: данная строка является текстом ожидаемого результата, а не командой. Сам тест уже успешно завершился.

**Следующее действие:** запустить только `--probe-only` по четырём известным endpoint-примерам (календарь выходной сессии 2025-03-01 → 2025-03-03; split GMKN 2024-04-08; явный блок dividends для SBER; changeover TCSG → T 2024-11-27). Полный CORE39 сбор пока не запускать.

Команда:

```powershell
python "C:\New\TradingRobot\Research\PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V012\alpha_eod_corporate_actions_calendar_v012.py" `
  --input "C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" `
  --from-date 2007-01-01 `
  --till-date 2026-12-05 `
  --probe-only `
  --output "C:\New\TradingRobot\TradingRobotData\eod_ca_probe_v012"
```

Ожидаемые выходы: `probe_endpoint_diagnostics_v012.json` и `PROJECT_ALPHA_EOD_CA_PROBE_V012.md`. При передаче результатов анализировать HTTP status, content-type, JSON root type, ISS block names и known-event match по каждому endpoint. Успех синтетических тестов не равен live endpoint validation.

Состояние данных неизменно: MOEX D1 149,517 строк и CORE39 M1/M5 не изменены; corporate-action adjustment не выполнялся; QUIK не подключался, ордера не отправлялись.


## 1.20 EOD Corporate Actions v0.1.2 — добавлена диагностика длительного probe и fail-fast режим (05.12.2026)

Пользователь запустил `--probe-only` v0.1.2. На экране после стартового сообщения `TLS=WINDOWS_NATIVE_TRUSTSTORE ..., mode=PROBE_ONLY` не было дальнейшего вывода. Причина — в `run_probe()` отсутствовали промежуточные INFO-логи между стартом и финальным сообщением. Сама программа последовательно выполняла запросы календаря (до двух host-кандидатов), split GMKN, до двух маршрутов dividends SBER и changeover. HTTP-сессия наследовала retry policy полного режима: до трёх повторов с backoff и timeout 25 секунд. Это делало диагностику непрозрачной и могло создавать видимость зависания.

Подготовлен corrective patch `PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0121.zip` (v0.1.2.1):
- `--timeout` по умолчанию сокращён до 12 секунд.
- В `--probe-only` отключены HTTP retries (`HTTPAdapter(max_retries=0)`), чтобы каждый endpoint завершался быстро и предсказуемо. TLS certificate verification остаётся включённой; Windows native truststore сохранён.
- Добавлены INFO-логи до и после каждого теста календаря, split, dividend route и changeover: host/path, elapsed time, HTTP status, content type, JSON root, blocks и error.
- В полном режиме `retries_enabled=True` сохранена прежняя retry policy для устойчивости сбора.
- Тесты дополнены проверкой retry-политик. Synthetic QA: **13/13 PASS**; `py_compile`: PASS.

**Статус реальной проверки:** пользовательское изображение показывает только стартовую строку v0.1.2.1 ещё не запускался. Live endpoints не подтверждены. Следующий шаг — остановить текущий диагностический процесс `Ctrl+C` (он read-only, никаких файлов источника не меняет), распаковать v0.1.2.1, выполнить 13/13 тестов, повторить `--probe-only` с `--timeout 12`, проверить четыре endpoint по промежуточным логам и ZIP результата. Полный CORE39 fetch, adjusted prices и D1 backtest запрещены до прохождения live probe.

Исходная MOEX D1 149,517 строк и CORE39 M1/M5 не изменены. QUIK не подключался; заявки не отправлялись.


## 1.14 Исправление запуска PROBE_ONLY v0.1.2.1 — 06.12.2026

Пользователь подтвердил `SYNTHETIC TESTS: 13/13 PASS`, но PowerShell launcher завершился после первой строки `INFO TLS=...` с `NativeCommandError`. Диагноз: Python logging пишет INFO в stderr; старый launcher направлял native stderr в pipeline (`2>&1 | Tee-Object`) при `$ErrorActionPreference = 'Stop'`, что вызвало PowerShell-ошибку, не доказывающую отказ самого MOEX endpoint. Подготовлен `RUN_PROJECT_ALPHA_EOD_CA_PROBE_V0121_FIXED.ps1`: Python запускается через `Start-Process` с отдельными stdout/stderr файлами, полный лог сохраняется, важные строки показываются в терминале, после завершения ZIP собирается на Desktop. Сертификатная проверка TLS не отключается. На дату записи сетевой результат PROBE_ONLY ещё не получен; календарь/сплиты/дивиденды/changeover не считаются подтверждёнными. Исходные D1 и M1/M5 не изменялись; QUIK и заявки выключены.


## 1.14 Снимок состояния на 06.12.2026 — EOD CA Probe Launcher FIXED2 подготовлен

Пользователь успешно скачал/запустил PowerShell launcher FIXED v0.1.2.1, однако Python завершился с `can't open file 'C:\\New\\TradingRobot\\stderr'`. Это происходит до получения видимого результата endpoint probe и указывает на некорректную передачу аргументов/перенаправления между PowerShell и native process, а не на ошибку MOEX. Предыдущий launcher использовал `Start-Process -RedirectStandardOutput/-RedirectStandardError` с собранной строкой `-ArgumentList`; этот путь больше не применяется.

Подготовлен FIXED2: PowerShell вызывает Python capture-wrapper; wrapper запускает тесты и probe через `subprocess.run` с массивом аргументов, `capture_output=True`, `shell=False` по умолчанию, пишет полные stdout/stderr в отдельные UTF-8 файлы и объединённый лог; в терминал выводит только компактные диагностические строки ASCII-safe. Результаты упаковываются в `PROJECT_ALPHA_EOD_CA_PROBE_V0121.zip` на рабочем столе. В пакет включены исходный пакет EOD CA v0.1.2.1, тесты, актуальный главный паспорт и readme.

Синтетические тесты исходной версии 13/13 PASS подтверждены пользователем. FIXED2 runner прошёл локальную компиляцию Python wrapper; фактический probe через него ещё ожидается. Он не меняет TLS-проверку, исходную D1/M1/M5, не корректирует цены, не подключается к QUIK и не отправляет заявки.

**Следующий шаг:** пользователь распаковывает `PROJECT_ALPHA_EOD_CA_PROBE_LAUNCHER_V0121_FIXED2.zip` в `C:\New\TradingRobot\Research` и запускает `RUN_PROJECT_ALPHA_EOD_CA_PROBE_V0121_CAPTURED.ps1`. После получения ZIP результатов провести разбор четырёх endpoint: календарь, дробления, дивиденды и changeover.


## 1.15 Реальный EOD CA Probe FIXED3: endpoint diagnosis и v0.1.2.2 — 06.12.2026

Пользователь выполнил `RUN_PROJECT_ALPHA_EOD_CA_PROBE_V0121_FIXED3.ps1`. Синтетические тесты v0.1.2.1 прошли: **13/13 PASS**. Live probe запущен; `MOEX_PROBE` завершился кодом `124` после длительного цикла changeover pagination.

### Подтверждённые ответы MOEX из лога

| Endpoint | Фактический ответ | Решение |
|---|---|---|
| `https://apim.moex.com/iss/calendars/stock.json` | HTTP 401 JSON `Unauthorized` | Официальный machine-readable calendar требует действительный Bearer token APIM |
| `https://iss.moex.com/iss/calendars/stock.json` fallback | HTTP 200, `Content-Type: text/html` | Не считать ответ календарём; fallback убран |
| Splits GMKN | HTTP 200, явный блок `splits`, 1 строка | Известное событие GMKN 2024-04-08 подтверждено |
| Dividends SBER | HTTP 200, блоки `description`,`boards`, блока `dividends` нет | Не считать 0 дивидендов: текущий SECID не предоставил явный dividends block |
| Changeover | HTTP 200, явный блок `changeover`; probe дошёл до page 827 | В v0.1.2.1 был цикл пагинации без hard cap и fingerprint guard; runner прервал процесс с code 124. По имеющемуся логу нельзя доказать, что страницы были одинаковыми, т.к. количество строк/хэши страниц в логе не сохранялись |

### Контекст API

- MOEX описывает stock calendar на `apim.moex.com/iss/calendars/stock.json`; APIM использует Bearer authentication. Без токена `HTTP 401` означает отсутствие авторизации, а не нулевое число торговых дат.
- Официальная справка changeover: `https://iss.moex.com/iss/reference/477`; структура включает `action_date`, `old_secid`, `new_secid`.
- Для дивидендной истории конкретного SECID используется `/iss/securities/{SECID}/dividends`. Поскольку SBER endpoint не вернул блок, v0.1.2.2 расширяет поиск на SECID, связанные с текущей бумагой через общий ISIN. Эта гипотеза требует live-подтверждения, не считается подтверждённой до получения блока и строк.

### Решения по исправлению

Подготовлен **EOD Corporate Actions & Calendar v0.1.2.2**:
1. Использует только документированный APIM stock-calendar route. При отсутствии токена создаётся `AUTH_REQUIRED`; не подставляется HTML-ответ как JSON.
2. При недоступности официального календаря создаётся отдельный `moex_d1_observed_trade_dates_v0122.csv`, основанный только на датах фактических D1 наблюдений. Каждая строка помечена `official_calendar_status=NOT_CONFIRMED`; причины H/W/N/T не присваиваются.
3. Дивиденды: извлекается ISIN из `description`, выполняется поиск связанных SECID, запрашивается явный `dividends` block каждого кода. В данных сохраняются `source_secid` и `source_isin`; блок `description` не принимается за выплаты.
4. Changeover: запросы ограничены `max_pages`, страницы сравниваются по SHA-256 fingerprint, неподтверждённые `from/till` фильтры не посылаются, нужный `action_date` фильтруется локально после загрузки.
5. Probe-only ограничен максимум 10 страницами changeover, повторная страница останавливает цикл.
6. QA v0.1.2.2: **19/19 синтетических тестов PASS** в сборочной среде. Это unit/synthetic QA, не live QA.

### Следующий этап

Пользователь запускает v0.1.2.2 тесты и ограниченный `--probe-only`. По полученному JSON проверить:
- calendar: `AUTH_REQUIRED` ожидаем без MOEX APIM token; если токен есть — валидный `off_days` и sample `2025-03-01 reason=W -> 2025-03-03`;
- splits: точные `before/after` для GMKN;
- dividends: найденные SECID по ISIN и явные поля даты/суммы;
- changeover: ограниченная пагинация, число строк, `action_date` и match `TCSG -> T`.

До успешной проверки не запускать полную загрузку CORE39 корпоративных событий и не строить adjusted-price слой. MOEX D1 149,517 строк и CORE39 M1/M5 не изменялись; QUIK не подключался; заявки не отправлялись.


## 1.15 Снимок состояния на 06.12.2026 — EOD Corporate Actions & Calendar v0.1.2.3

### Фактический результат пользовательского probe v0.1.2.2

Пользователь выполнил ограниченную проверку MOEX endpoint с сохранением JSON diagnostics. Итог `PARTIAL_ENDPOINT_RESULTS_REVIEW_REQUIRED`, 2/4 подтверждённых endpoint-примера:

- **Календарь:** APIM `https://apim.moex.com/iss/calendars/stock.json` вернул HTTP 401 (`AUTH_REQUIRED`). Предыдущий public fallback `/iss/calendars/stock.json` возвращал HTML с HTTP 200; это не JSON-календарь.
- **Дробления:** MOEX ISS вернул явную запись `GMKN`, `tradedate=2024-04-08`, `before=1`, `after=100`; известное событие совпало.
- **Дивиденды:** по SBER обнаружен ISIN `RU0009029540`; поиск по ISIN вернул пять кандидатов `SBER`, `RU0009029540`, `SBER-001D`, `SBER-2007`, `SBER03`. Ни один из опрошенных SECID не вернул явный блок `dividends`; в ответе были `description` и `boards`. Это не доказывает отсутствие выплат.
- **Changeover:** первый ответ вернул 639 записей (период action_date в ответе 2003-07-10..2026-07-24). Из requested-date slice найден `TCSG → T`, `2024-11-27`. Запрос offset=639 вернул идентичный fingerprint, поэтому цикл остановлен. `rows_in_date_range=1`, sample match подтверждён. Независимый общий total/cursor в probe diagnostics не подтверждён.

Полный реальный JSON-снимок сохранён в `probe_endpoint_diagnostics_v0122.json`; аналитическая интерпретация — `EOD_CA_V0122_ACTUAL_PROBE_REVIEW.md`. Никакие цены не корректировались; исходная D1 и CORE39 M1/M5 сохранены; QUIK/orders off.

### Решения и v0.1.2.3

Подготовлен `PROJECT_ALPHA_EOD_CORP_ACTIONS_CALENDAR_V0123`:

1. **Календарь:** v0.1.2.2 ранее не проверил документированный публичный общий маршрут MOEX `/iss/calendars/`. В v0.1.2.3 первым тестируется `https://iss.moex.com/iss/calendars.json` с блоком `off_days`. Поля фондового рынка `stock_workday`, `stock_trade_session_date`, `stock_reason` приводятся к нормализованной схеме. APIM `/iss/calendars/stock.json` остаётся fallback только при локально настроенном `MOEX_APIM_TOKEN`. Сам новый public route на компьютере пользователя ещё не проверен; не считать calendar pass до реального результата.
2. **Дробления:** сохранён MOEX ISS collector по CORE39; probe GMKN sample подтверждён. Данные пишутся отдельно, коэффициенты не применяются к ценам автоматически.
3. **Дивиденды:** публичный MOEX ISS не дал явного блока `dividends` для пяти SBER SECID. Добавлен необязательный Finam Trade API `GET /v1/past-dividends`, после локальной авторизации `POST /v1/sessions`, только если доступен `FINAM_TRADE_API_TOKEN`. Это отдельный API от библиотеки `finam-export`. Токен не записывается в файлы/логи и не передаётся аргументом командной строки. При отсутствии токена итог `AUTH_REQUIRED_TOKEN_NOT_SET`, а не «дивидендов нет».
4. **Семантика Finam:** ответная дата сохраняется как `finam_date`; не переименовывается в ex-date или record date без подтверждения семантики провайдера. Finam events пока не используются для price adjustment или anomaly alignment.
5. **Changeover:** с учётом live наблюдения 639 строк на start=0 и идентичной страницы на start=639 collector v0.1.2.3 делает один `start=0` запрос без offset-loop. Аудит указывает, что полнота ограничена единственным наблюдённым ответом; нет заявления о независимой проверке общего total.
6. **Исходные данные:** `moex_iss_d1.csv` и CORE39 M1/M5 не меняются. Нет price/volume adjustment, QUIK connection или order submission.

### QA v0.1.2.3 (пакет разработки)

- `alpha_eod_corporate_actions_calendar_v0123.py` — синтаксическая компиляция PASS.
- `test_eod_corporate_actions_calendar_v0123.py` — **26/26 synthetic tests PASS**.
- CLI `--help` — PASS.
- Live probe v0.1.2.3 ещё не запускался пользователем; публичный all-market calendar и опциональный Finam Trade API пока не считаются live-подтверждёнными.

### Следующий шаг

Пользователь распаковывает v0.1.2.3, запускает 26/26 тестов и `--probe-only`. После live probe:
- если общий public calendar route подтверждён — выполнить полный calendar/splits/changeover collection CORE39;
- если календарь снова недоступен — сохранить `AUTH_REQUIRED/UNKNOWN`, продолжить splits/changeover и не приписывать D1 observed dates официальный статус;
- если имеется Finam Trade API token — задать `FINAM_TRADE_API_TOKEN` локально и получить отдельные candidate dividend records; секрет не передавать в чат;
- после аудита дат и коэффициентов подготовить отдельный adjusted-price layer, не перезаписывая исходные OHLCV.

Официальные описания источников, использованные при проектировании:
- MOEX машинно-читаемый календарь: https://www.moex.com/files/4rkd3yjkghfhqz4h7g8rewetx4
- Finam Trade REST API, GetPastDividends: https://api.finam.ru/docs/rest/

**Текущий статус:** EOD D1 Indicators Engine готов; corporate actions/calendars остаётся исследовательским ingest-этапом. Торговая пригодность стратегий не подтверждена. QUIK и реальные заявки остаются выключенными.

## 1.16 Снимок состояния на 06.12.2026 — EOD Corporate Actions & Calendar v0.1.2.4: исправление stock calendar route

### 1.16.1 Фактический пользовательский probe v0.1.2.3

Пользователь выполнил v0.1.2.3 `--probe-only`; диагностический JSON создан 06.12.2026 16:03:31 UTC. Итог `PARTIAL_ENDPOINT_RESULTS_REVIEW_REQUIRED`, 2/4 проверки подтверждены. В архиве были диагностический JSON и короткий MD status; независимая интерпретация: 

| Endpoint | Live result | QA / трактовка |
|---|---|---|
| Stock calendar | `PUBLIC_ROUTE_UNAVAILABLE_APIM_AUTH_REQUIRED`; HTTP 200, `text/html`, root `NON_JSON_CONTENT` для `/iss/calendars.json` | Путь неверный; HTML не принят за календарь; нового успешного календарного источника пока нет |
| Splits | `PASS`; MOEX ISS block `splits`, `GMKN`, `2024-04-08`, before=1, after=100 | Известный split sample подтвердился |
| Dividends | `MOEX_ISS_NO_ROWS_FINAM_TOKEN_REQUIRED`; SBER ISIN `RU0009029540`; 5 candidate SECID; явного `dividends` block нет; Finam `AUTH_REQUIRED_TOKEN_NOT_SET` | Выплаты не считаются нулевыми или отсутствующими; provider path unresolved |
| Changeover | `PASS`; 639 rows in one response; matched `TCSG → T`, 2024-11-27; `rows_in_requested_date_range=1` | Sample совпал; полнота single response не доказана независимым total/cursor |

Никакие source OHLCV не менялись, adjusted prices не создавались, QUIK не подключался, заявки не отправлялись.

### 1.16.2 Root cause календаря и документальная проверка

В v0.1.2.3 был реализован `/iss/calendars.json` с ожиданием общего `off_days` block и полей `stock_workday`, `stock_trade_session_date`, `stock_reason`. Реальный ответ HTTP 200 имел `Content-Type: text/html`; поэтому ошибка относится к endpoint route, а не к отсутствию торговых дат.

Сверка с актуальным руководством MOEX по машиночитаемому календарю выявила отдельный stock endpoint `https://iss.moex.com/iss/calendars/stock`. Руководство описывает для него таблицу `off_days` с полями `tradedate`, `is_traded`, `trade_session_date`, `reason`, `updatetime`, а для 2025-03-01 показывает торговый выходной `W`: `is_traded=1`, `trade_session_date=2025-03-03`. АлгоПак документация отдельно показывает JSON form `/iss/calendars/stock.json` для stock calendar. Поэтому v0.1.2.4 запрашивает публичный JSON URL `https://iss.moex.com/iss/calendars/stock.json`.

Источники:
- MOEX machine-readable calendar manual: https://www.moex.com/files/4qa0v882mt8xp7erfzs3bcjwxn (раздел фондового рынка, stock endpoint и sample 2025-03-01).
- MOEX AlgoPack machine-readable calendar reference: https://moexalgo.github.io/docs/description/calendar-iss/ (JSON route `/iss/calendars/stock.json`; APIM authorization is separate).

**Важно:** корректность URL подтверждается спецификацией, но его фактическая доступность без токена ещё не подтверждена пользовательским live run. До нового `--probe-only` нельзя отмечать calendar PASS.

### 1.16.3 v0.1.2.4 изменения

1. Публичный календарный запрос заменён с `/calendars.json` на `/calendars/stock.json`.
2. Stock schema теперь ожидает `is_traded`, `trade_session_date`, `reason` и optional `updatetime`; generic all-market `stock_*` normalization остаётся совместимой функцией для синтетических/альтернативных данных, но больше не является предпосылкой публичного stock request.
3. APIM fallback остаётся только при локально установленном `MOEX_APIM_TOKEN`; без токена секрет не спрашивается и не логируется.
4. Probe продолжает проверять sample 2025-03-01 = `W`, mapped session date 2025-03-03; HTTP 200 без JSON / без `off_days` / без matching sample не считается PASS.
5. Split, dividend, Finam semantics and single-response changeover policies are retained.
6. Finam date remains `finam_date`; no unverified ex-date/record-date mapping.
7. No adjusted prices, no source mutations, no QUIK, no orders.

### 1.16.4 QA и пакет

- Python compile: PASS.
- CLI `--help`: PASS.
- Synthetic tests: **27/27 PASS** (включая HTTP 200 + `text/html` -> rejection, public stock calendar route assertion and schema tests).
- Live probe v0.1.2.4: **NOT YET RUN**.
- `PROJECT_ALPHA_MASTER.md` обновлён до v6.1 и включён в пакет.

### 1.16.5 Следующий шаг

Пользователь устанавливает пакет v0.1.2.4, запускает `27/27` tests, затем bounded `--probe-only`. Если public `stock.json` подтверждён: только тогда разрешить полный сбор календаря и независимые splits/changeover по CORE39 с source audit. Если календарь опять HTML/401/ошибка schema: сохранить статус UNKNOWN и не выводить официальный календарь из observed D1 weekdays. Dividends остаются unresolved до явного dividends endpoint или авторизованного Finam Trade API. В любом случае оригинальные D1/M1/M5 и prices остаются неизменными; никакого adjustment, QUIK или заявок.

## 1.17 Снимок состояния на 06.12.2026 — EOD Corporate Actions & Calendar v0.1.2.5: APIM calendar auth gate

### 1.17.1 Фактический пользовательский probe v0.1.2.4

Пользователь передал `PROJECT_ALPHA_EOD_CA_PROBE_V0124.zip`; JSON сформирован `2026-12-06T16:34:23+00:00`. Результат `PARTIAL_ENDPOINT_RESULTS_REVIEW_REQUIRED`, 2/4:

| Endpoint | Фактический результат | Вывод |
|---|---|---|
| Stock calendar | `PUBLIC_ROUTE_UNAVAILABLE_APIM_AUTH_REQUIRED`; HTTP 200 + `text/html` на `https://iss.moex.com/iss/calendars/stock.json`; `MOEX_APIM_TOKEN` не настроен | Календарь не получен. Не считать endpoint публичным/доступным без токена. |
| Splits | `PASS`; `GMKN`, `2024-04-08`, `before=1`, `after=100` | Контрольный split sample совпал. |
| Dividends | `MOEX_ISS_NO_ROWS_FINAM_TOKEN_REQUIRED`; SBER ISIN `RU0009029540`, 5 SECID candidates, no explicit dividends block; Finam token absent | История выплат не подтверждена; нельзя интерпретировать как отсутствие дивидендов. |
| Changeover | `PASS`; 639 rows in single response; sample `TCSG -> T` on `2024-11-27` | Sample совпал; полнота списка не доказана independent total/cursor. |

### 1.17.2 Correction: official stock calendar is APIM-only

Повторная сверка с официальной документацией MOEX изменила трактовку v0.1.2.4. Машиночитаемый stock calendar опубликован по адресу `https://apim.moex.com/iss/calendars/stock.json`. Официальная инструкция AlgoPack указывает HTTP Bearer authentication (`Authorization: Bearer <APIKEY>`). Следовательно, попытка `https://iss.moex.com/iss/calendars/stock.json` была неверным предположением об анонимном публичном fallback. В пользовательском probe токен отсутствовал, поэтому APIM endpoint вообще не вызывался.

Официальные ссылки: https://moexalgo.github.io/docs/description/calendar-iss/ ; https://moexalgo.github.io/docs/api/algopack-api/ .

### 1.17.3 v0.1.2.5 решения

1. Calendar collector использует только `https://apim.moex.com/iss/calendars/stock.json`.
2. `MOEX_APIM_TOKEN` читается только из локальной переменной среды; передаётся как Bearer token; нигде не записывается и не логируется.
3. Без токена код вообще не делает календарный HTTP-запрос и записывает `AUTH_REQUIRED_TOKEN_NOT_SET`; это не пустой календарь, не нулевой торговый календарь, а недоступность защищённого источника.
4. При наличии токена календарный endpoint обязан вернуть JSON `off_days` и контрольный пример 2025-03-01: `is_traded=1`, `reason=W`, `trade_session_date=2025-03-03`.
5. Read-only сбор splits/changeover можно запускать отдельно, даже если calendar/dividends unresolved. В observed D1 date set нельзя приписывать официальный calendar статус.
6. SBER dividend endpoints остаются unresolved; без Finam token не делается вывод о количестве выплат. `finam_date` сохраняется без неподтверждённой семантики.
7. Single response 639 changeover rows остаётся ограниченным результатом без заявления о полноте.
8. Никаких изменений OHLCV, price adjustment, QUIK connection или orders.

### 1.17.4 QA и пакет v0.1.2.5

- Compile: PASS.
- CLI `--help`: PASS.
- Synthetic tests: 29/29 PASS (проверяется APIM route, Bearer header, no-token no-network behavior и отказ от HTML даже при HTTP 200).
- Live calendar APIM check с реальным токеном: не выполнен, так как токен не был настроен в пользовательском probe.
- Package includes updated `PROJECT_ALPHA_MASTER.md` v6.2 and standalone versioned copy.

### 1.17.5 Следующий шаг

Если у пользователя уже есть авторизованный MOEX AlgoPack token — локально задать `MOEX_APIM_TOKEN` и выполнить v0.1.2.5 probe. Не передавать токен в чат. Если токена нет, не повторять calendar probe: считать official calendar `AUTH_REQUIRED/UNKNOWN` и продолжить read-only full splits/changeover collection с `--skip-dividends`; observed D1 dates остаются только inferred. До независимого аудита dividends/splits/changeover нельзя строить adjusted-price layer.



## 1.18 Снимок состояния на 06.12.2026 — EOD Corporate Actions v0.1.2.5: пользовательская полная выгрузка и независимый QA v0.1.2.6

### 1.18.1 Фактический полный запуск пользователя

Пользователь выполнил `alpha_eod_corporate_actions_calendar_v0125.py` в режиме FULL по `moex_iss_d1.csv`, диапазон `2007-01-01` — `2026-12-05`, с `--skip-dividends`. Запуск завершился `COMPLETE`, SHA-256 исходного D1 совпал с ранним Multi-Source History snapshot:

`8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0`

Вход: 149,517 строк, 39 CORE39 инструментов. Результаты выгрузки:

| Набор | Строк | Независимый QA / статус |
|---|---:|---|
| MOEX stock calendar | 0 | `AUTH_REQUIRED_TOKEN_NOT_SET`; календарные запросы не отправлялись |
| MOEX splits | 5 | Все пять записей сверены с MOEX/issuer notices |
| MOEX dividends | 0 | `SKIPPED_BY_USER`; это не вывод об отсутствии дивидендов |
| Finam dividends | 0 | `SKIPPED_BY_USER` |
| MOEX changeover, requested date range | 444 | Один ответ start=0; completeness не доказана |
| CORE39 matches (original file) | 29 | 28 unique edges после удаления повтора `SBER → SBER` |
| Observed D1 trade dates | 5,134 | Наблюдаемые даты из D1, не официальный календарь |
| D1 calendar join audit | 149,517 | Все `CALENDAR_NOT_AVAILABLE`, mapped rows = 0 |

По changeover endpoint первая и единственная выгрузка содержала 639 строк; 444 попали в запрошенный период. Ввиду ранее повторявшейся страницы при `start=639` v0.1.2.5 не делает пагинационный цикл. В ответе нет независимого total/cursor; абсолютная полнота 639-строчного массива или 444 строк date window не доказана.

### 1.18.2 Независимый структурный QA

По экспортированному `moex_d1_calendar_join_audit_v0125.csv` независимо пересчитаны:
- 149,517 строк / 39 инструментов / 5,134 уникальных `market_date`;
- ноль дубликатов ключа `symbol + market_date + timeframe`;
- ноль базовых OHLC inequality violations;
- ноль candidate session-key collisions;
- 5,873 строк отмечены как weekend rows; они сохранены;
- ноль строк сопоставлено с официальным календарём, так как календарь недоступен.

Пять split records и 444 changeover rows не имеют дублирующихся ключей. В исходном `core39_matches` 29 строк содержали повтор одной и той же записи `SBER → SBER`, потому что она совпала по old и new сторонам; после дедупликации остаётся 28 уникальных связей.

### 1.18.3 Split / consolidation register — 5 из 5 внешне подтверждены

| Инструмент | MOEX action date | Коэффициент | Внешняя проверка |
|---|---|---:|---|
| GMKN | 08.04.2024 | 1 → 100 | MOEX notice n68799 подтверждает дробление 1:100 |
| PLZL | 27.03.2025 | 1 → 10 | Polyus подтверждает 1:10; операции регистратора 25.03.2025, возобновление торгов 27.03.2025 |
| T | 17.04.2026 | 1 → 10 | MOEX notice n99355 подтверждает дробление 1:10 с 17.04.2026 |
| TRNFP | 21.02.2024 | 1 → 100 | MOEX notice n67684 подтверждает дробление 1:100 с 21.02.2024 |
| VTBR | 15.07.2024 | 5,000 → 1 | MOEX notice n71160 подтверждает консолидацию 5,000:1 с 15.07.2024 |

Источники:
- GMKN: https://www.moex.com/n68799
- PLZL: https://polyus.com/en/media/press-releases/results-of-share-split-procedure/
- T: https://www.moex.com/n99355
- TRNFP: https://www.moex.com/n67684
- VTBR: https://www.moex.com/n71160

Сырой `tradedate` MOEX и внешняя дата проведения операции/возобновления торгов сохраняются отдельно. Для PLZL регистратор выполнил конвертацию 25 марта, тогда как торговля на MOEX возобновилась 27 марта.

### 1.18.4 Критическое ограничение: D1 цены могут быть уже скорректированы на сплиты

Проверены ближайшие доступные закрытия до и на дату события/первую дату после него:

| Инструмент | Предыдущая дата / Close | Дата события / Close | Предыдущий Close ÷ Close события |
|---|---|---|---:|
| GMKN | 01.04.2024 / 150.54 | 08.04.2024 / 152.96 | 0.9842 |
| PLZL | 21.03.2025 / 1,901.70 | 27.03.2025 / 1,867.60 | 1.0183 |
| T | 10.04.2026 / 319.60 | 17.04.2026 / 326.26 | 0.9796 |
| TRNFP | 14.02.2024 / 1,668.50 | 21.02.2024 / 1,583.50 | 1.0537 |
| VTBR | 08.07.2024 / 99.65 | 15.07.2024 / 92.95 | 1.0721 |

При необработанных ценах с обеих сторон сплит/консолидация с множителями 10x, 100x или 5,000:1 должна давать резкий масштабный переход, хотя рыночное движение может добавлять шум. В D1 выборке все пять соседних close ratios близки к единице. Для T это дополнительно согласуется с тем, что MOEX публиковала предыдущую цену закрытия 319.68 на post-split scale при возобновлении торгов 17.04.2026.

**Решение:** вероятно, D1 ряд уже split-normalized/back-adjusted на upstream слое, однако точный механизм и единицы объёма не установлены. Статус: `POSSIBLY_ALREADY_SPLIT_ADJUSTED_NEEDS_SOURCE_LEVEL_CONFIRMATION`. Не применять коэффициенты из split registry к ценам и не корректировать volume, чтобы не получить двойную корректировку. Политику источника необходимо установить по endpoint/исходному сборщику, включая отдельную проверку volume semantics.

### 1.18.5 Changeover: 28 уникальных CORE39 ID edges, не все являются ticker rename

Официальная справка MOEX описывает changeover как «изменения идентификаторов ценных бумаг в торговой системе» (`action_date`, `old_secid`, `new_secid`), а не как исчерпывающую ленту изменений тикеров акций: https://www.moex.com/s842

Распределение 28 уникальных CORE39-связей:
- 2 подтверждены первичными уведомлениями MOEX: `TCSG → T` (дата применения 28.11.2024, API action_date 27.11.2024) и `MAIL → VKCO` (дата применения 14.12.2021, API action_date 13.12.2021).
- 8 документированы в табличном источнике о унификации кодов MICEX/RTS с 21.11.2011: `AFKC → AFKS`, `IUES → IRAO`, `MTSI → MTSS`, `NOTK → NVTK`, `SBER03 → SBER`, `SBERP03 → SBERP`, `RU14TATN3006 → TATN`, `RU14TATN3014 → TATNP`. Для IUES → IRAO также доступен MOEX-hosted Inter RAO annual report, который указывает использование IUES до 18.11.2011.
- 17 записей остаются `UNRESOLVED_SECURITY_ID_LINK`; их нельзя автоматически считать тикерными переименованиями, облигациями или подтверждённой непрерывностью одного и того же актива до сверки класса инструмента, эмитента и ISIN.
- 1 `SBER → SBER` — self-link, не является сменой тикера.

Внешние ссылки:
- TCSG → T: https://www.moex.com/n74886?nt=101
- MAIL → VKCO: https://www.moex.com/n38263?nt=101
- Таблица унификации восьми кодов 2011 года: https://www.finam.ru/publications/item/mmvb-i-rts-unificiruyut-torgovye-kody-cennyx-bumag-dopushhennyx-k-torgam-na-obeix-birzhax-21-noyabrya-2011-goda-20111021-1857/
- IUES → IRAO: https://fs.moex.com/content/annualreports/1609/4/inter-rao-annual-report-2013-en.pdf#page=136
- MTSI / MTSS: https://fs.moex.com/content/annualreports/685/2/annual-report-2010-eng.pdf#page=50

Идентификаторная связь сама по себе не является разрешением склеить ценовой ряд. Перед splice необходимо проверить ISIN, тип ценной бумаги, эмитента, валюту, share class, effective date и scale/adjustment semantics.

### 1.18.6 Calendar и dividends

Calendar provider audit содержит 20 годовых записей `AUTH_REQUIRED_TOKEN_NOT_SET`; `MOEX_APIM_TOKEN` не был задан и календарные HTTP-запросы не отправлялись. Нулевой календарный CSV не означает нулевую торговую активность. 5,134 observed dates и 5,873 weekend-flagged rows остаются свойствами исходной D1 базы, но не заменяют официальный календарь.

Дивиденды были явно пропущены флагом `--skip-dividends`. Результат `0 rows` — это `SKIPPED_BY_USER`, а не отсутствие выплат.

### 1.18.7 Независимый QA и файлы

Подготовлен пакет `PROJECT_ALPHA_EOD_CORPORATE_ACTIONS_QA_V0126`:
- `INDEPENDENT_QA_PROJECT_ALPHA_EOD_CA_V0126.md` — отчёт;
- `qa/split_registry_verified_v0126.csv` — пять проверенных split/consolidation records;
- `qa/split_price_continuity_check_v0126.csv` — анализ scale возле событий;
- `qa/documented_code_transitions_v0126.csv` — десять документированных SECID/code transitions;
- `qa/unresolved_security_id_links_v0126.csv` — семнадцать unresolved edges;
- `qa/changeover_core39_review_v0126.csv` — все 28 unique CORE39 edges;
- `qa/independent_qa_summary_v0126.json` — machine-readable summary;
- `test_qa_v0126.py` — воспроизводимый тест;
- `source_evidence/PROJECT_ALPHA_EOD_CA_FULL_V0125.zip` — исходный пользовательский архив без изменений.

Локальная независимая проверка пакета: **14/14 PASS**. Это QA экспортированных результатов и сверка событий по внешним источникам, но не повторный live download, не доказательство полноты changeover endpoint и не утверждение семантики исходной price adjustment.

### 1.18.8 Решения и следующие действия

1. Принять пять splits/consolidation в raw event register с внешними ссылками и отдельными operational dates.
2. Принять десять документированных code transitions как справочные ID/code mappings; не использовать их для price splice без security-level metadata.
3. Сохранить 17 неизвестных ID edges в unresolved queue.
4. Не корректировать D1 prices или volume: split-adjacent observations показывают признаки уже скорректированной шкалы.
5. Не считать observed dates официальным календарём; calendar остаётся `AUTH_REQUIRED/UNKNOWN`.
6. Не выводить дивидендную историю из этого запуска; dividends были пропущены пользователем.
7. Следующий технический блок: определить upstream MOEX D1 adjustment semantics и volume treatment; затем инструментально обогатить 17 ID edges; отдельно получить complete changeover pagination proof и авторизованный calendar/dividend source.

QUIK не подключался, заявки не отправлялись, исходные цены и объёмы не менялись. Стратегии и торговый допуск не утверждены.

## 1.19 Снимок состояния на 06.12.2026 — EOD Source Semantics & SECID Lineage v0.1.2.7

### 1.19.1 Исходный файл и происхождение

Проверен тот же файл `moex_iss_d1.csv`, который использовался для пользовательской полной EOD CA выгрузки:

- rows: 149,517;
- symbols: 39 (CORE39);
- observed market dates: 5,134;
- SHA-256: `8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0`.

Исходный adapter `alpha_multi_source_history_v01.py` собирает дневные свечи MOEX ISS через `.../securities/{SECID}/candles.json` с `interval=24`. В локальном CSV поля были помечены `price_adjustment_status=UNKNOWN_RAW_EXCHANGE_CANDLES` и `volume_unit_status=MOEX_ISS_NATIVE_UNIT_KEEP_RAW`; это были осторожные локальные ярлыки, а не доказанная биржевая семантика. Описание MOEX ISS подтверждает, что интерфейс предоставляет свечные/chart и исторические данные: https://www.moex.com/a8531. Сторонняя реализация `moexapi` отдельно описывает split-adjusted OHLC при сохранении исходных единиц candle volume: https://pypi.org/project/moexapi/1.7.27/. Последний источник — независимое стороннее подтверждение, а не официальная спецификация MOEX.

### 1.19.2 Критическое уточнение D1 price/volume semantics

В v0.1.2.6 был выявлен только close continuity. В v0.1.2.7 дополнительно сопоставлены `VALUE / VOLUME` и `CLOSE` до/после каждого из пяти проверенных событий. Для каждого события проверены последние шесть предсобытийных свечей и первые шесть свечей на/после события — всего 60 наблюдений.

| Инструмент | Дата | Before → after | Ожидаемый `after/before` | До события `(VALUE/VOLUME)/CLOSE` | На/после события | Фактор для старого объёма |
|---|---:|---:|---:|---:|---:|---:|
| GMKN | 08.04.2024 | 1 → 100 | 100 | 100.5673 | 1.0059 | ×100 |
| PLZL | 27.03.2025 | 1 → 10 | 10 | 10.0166 | 1.0040 | ×10 |
| T | 17.04.2026 | 1 → 10 | 10 | 9.9808 | 0.9999 | ×10 |
| TRNFP | 21.02.2024 | 1 → 100 | 100 | 99.9897 | 1.0084 | ×100 |
| VTBR | 15.07.2024 | 5,000 → 1 | 0.0002 | 0.000202 | 1.0136 | ÷5,000 |

На ближайшем предсобытийном баре отношение `adjusted_volume_preview / (VALUE/CLOSE)` составило соответственно 0.9944, 0.9983, 1.0019, 1.0001 и 0.9920. В 60-строчном validation band максимальное отклонение post-action VWAP/Close от 1.0 составило 2.83%; max deviation normalized-volume vs `VALUE/CLOSE` — 2.92%. По предсобытийным шести барам для каждого инструмента max deviation VWAP/Close от целевого фактора `after/before` — менее 1.8%.

**Вывод для данного набора и проверенных пяти действий:** OHLC исторических баров до даты события уже приведён к post-action price scale; исторический VOLUME остаётся в старых share units; после применения коэффициента `after_shares / before_shares` старый объём совпадает по порядку и масштабу с `VALUE / CLOSE`. `VALUE` оставляется без изменения.

Это сильное эмпирическое подтверждение для пяти событий; не глобальная гарантия для всех 39 инструментов и всех возможных/неучтённых корпоративных событий. Полнота корпоративных действий ещё не доказана. Не менять OHLC повторно; volume factor пока не включать в backtest.

Формула partial research factor для строк строго до события:

`volume_post_action_units = volume_native × (after_shares / before_shares)`.

Для событийных и последующих строк фактор не применяется. `VALUE` не меняется. Скрипт умеет по отдельному opt-in флагу писать полный экспериментальный preview, но такой preview в текущем запуске не создавался; исходный CSV не изменён.

### 1.19.3 Обогащение changeover: 17 event rows / 15 unique old labels

Официальная страница MOEX описывает changeover полями `action_date`, `old_secid`, `new_secid` и называет их изменениями идентификаторов ценных бумаг: https://www.moex.com/s842. Следовательно, changeover нельзя автоматически считать лентой простых ticker renames.

В 17 строках обнаружено 15 уникальных `old_secid`. `IRAO-003D` и `IRAO-004D` повторяются 11.12.2008 и 08.02.2013. Строковый label сам по себе не определяет поколение выпуска: 2013 generation имеет иные государственные регистрационные номера `1-03-33498-E-003D/004D` и отдельные ISIN. Старые 2008 issue-level регистрационные номера и ISIN в этой проверке не установлены. Не дедуплицировать идентификаторы только по SECID label.

Результат обогащения всех 17 записей:
- 4 old issues с совпадающим ISIN с основным текущим инструментом: SBER-001D, VTBR-001D, VTBR-002D, IRAO-001D;
- 1 candidate MGNT-004D с документированным временным code/offer context и ISIN основного выпуска, но с несовпадением даты issuer document и MOEX action_date;
- 7 дополнительных выпусков, где MOEX подтверждает консолидацию в основной выпуск: MGNT-006D и IRAO-003D–008D для 2013 generation;
- 1 MGNT-005D с другим ISIN (old RU000A0JQGM3 vs current MGNT RU000A0JKQU8) — не склеивать;
- 1 MAGN-002D — MMK / Магнитогорский металлургический комбинат, а не retail Magnit; old additional issue registration found, old ISIN not established;
- 1 RU14TRNF1015 — old Transneft preferred share code; same issuer/class as current TRNFP is plausible, but old ISIN/official continuity not verified; old/new share quantity and face value differ by 100×;
- 2 IRAO-003D/004D 2008 generation edges remain issue-level unresolved.

Для всех 17 edge rows `price_splice_eligible=false`. Same ISIN or issuer-level consolidation is not, by itself, approval to stitch prices. Before stitching, old data, dates, class, ISIN, conversion ratio and price scale must be checked.

Внешние ключевые источники:
- MOEX primary notice: IRAO-003D–006D consolidated from 08.02.2013: https://www.moex.com/n2563;
- MOEX primary notice: IRAO-007D–008D consolidated from 21.03.2013: https://www.moex.com/n2826;
- Inter RAO annual report: issue-specific ISINs and consolidation description: https://reportcollection.inion.ru/reports/download/?reportId=3003#page=121 and `#page=122`;
- MOEX primary notice: MGNT-006D consolidation: https://www.moex.com/n585?nt=104;
- Magnit issuer primary notice for MGNT-005D annulment: https://www.magnit.com/en/media/press-releases/ojsc_magnit_announces_the_exclusion_of_its_securities_from_the_list_of_securities_admitted_to_tradin_14469/;
- old/current same-ISIN checks and weaker evidence are itemized in the v0.1.2.7 lineage table and external-source register.

### 1.19.4 QA and files

Independent local run over exact input SHA returned:
- input rows/symbols/dates: 149,517 / 39 / 5,134;
- price-scale tests: 5/5 PASS;
- volume-scale tests: 5/5 PASS;
- validation bands: 60 rows (six pre + six post per split);
- lineage rows / unique old code labels: 17 / 15;
- reused labels: IRAO-003D and IRAO-004D;
- approved price splices: 0.

Synthetic tests: **14/14 PASS**; Python compilation PASS; CLI `--help` PASS. Input file unchanged. No experimental full volume-adjusted copy written.

Package `PROJECT_ALPHA_EOD_SOURCE_SEMANTICS_LINEAGE_V0127` contains:
- `INDEPENDENT_SOURCE_SEMANTICS_AND_LINEAGE_QA_V0127.md` — full report;
- `EXTERNAL_SOURCE_REGISTER_V0127.md` — source list and evidence tiers;
- `alpha_eod_source_semantics_lineage_v0127.py` — reproducible read-only analyzer;
- `test_source_semantics_lineage_v0127.py` — 14 assertions;
- `qa/run_local/` — exact factor registry, per-event results, validation bands, enriched 17-edge table, code-reuse audit and JSON summary;
- `source_evidence/` — source CSVs and D1 SHA-256 marker.

### 1.19.5 Решения и следующий этап

1. Для пяти проверенных корпоративных действий не применять split factors повторно к OHLC.
2. `VALUE` сохранять.
3. Сохранить volume factor `after/before` в отдельном частичном реестре, не в backtest feed.
4. Все 17 changeover rows оставить без price splice; два повторяющихся IRAO SECID labels связывать с конкретными generation/date, а не по одному строковому коду.
5. Следующий блок — не генерация скорректированного файла, а закрытие полноты corporate-action register для остальных 34 CORE39 symbols, проверка unreported historical splits/redenominations и issue-level price-history for unresolved edges. Только после этого возможно сформировать candidate adjusted-volume layer и отдельный validation gate.

QUIK не подключался, заявки не отправлялись. Исходный D1 файл не переписывался. Стратегиям и торговому допуску этот этап одобрения не даёт.


## 1.20 Снимок состояния на 06.12.2026 — CORE39 Cross-sectional Price/Volume Scale Scan v0.1.2.8

### 1.20.1 Методика и выборка

Повторно проанализирован тот же `moex_iss_d1.csv`, SHA-256 `8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0`: 149,517 строк / 39 инструментов. Для валидных строк (`VOLUME > 0`, `VALUE > 0`, `CLOSE > 0`) рассчитано `vwap_over_close = (VALUE / VOLUME) / CLOSE`. Валидных строк 149,473. Для поиска только экстремальных расхождений использован широкий диагностический критерий: ratio < 0.5 или > 2.0.

### 1.20.2 Результат по всему CORE39

Найдено 18,773 экстремальные строки. Все они относятся только к пяти уже подтверждённым split/consolidation symbol groups; все строки этих групп имеют дату строго до соответствующего корпоративного события. По остальным 34 символам не найдено ни одной экстремальной строки по этому правилу.

| Symbol | Outlier bars | First | Last | VWAP/Close range | Verified action |
|---|---:|---|---|---:|---|
| GMKN | 4,308 | 2007-01-09 | 2024-04-01 | 90.73–113.28 | 2024-04-08, 1→100 |
| PLZL | 4,561 | 2007-01-09 | 2025-03-21 | 8.68–12.25 | 2025-03-27, 1→10 |
| T | 1,675 | 2019-10-28 | 2026-04-10 | 8.54–10.99 | 2026-04-17, 1→10 |
| TRNFP | 4,026 | 2008-01-14 | 2024-02-14 | 88.58–114.54 | 2024-02-21, 1→100 |
| VTBR | 4,203 | 2007-05-28 | 2024-07-08 | 0.000174–0.000235 | 2024-07-15, 5000→1 |

Остальные 34 инструмента имеют медианные значения `vwap_over_close` вблизи 1.0 и ноль строк за диагностическими пределами. Вся выборка: median 1.000519; q10 0.988138; q90 1.049004; q99 100.646845; q0.1 0.000196.

### 1.20.3 Границы вывода

Это **скан расхождений шкал**, а не исчерпывающий детектор corporate actions. Он не доказывает, что по остальным 34 инструментам не было корпоративных событий: действие может быть не видно, если price и volume приведены согласованно, если оно не создаёт сильного расхождения или если оно не оставило следа в использованных полях. Корректный вывод: в текущем D1 наборе не обнаружены дополнительные экстремальные несоответствия `VALUE/VOLUME` к `CLOSE` за пределами пяти известных split-related групп по критерию 0.5–2.0.

### 1.20.4 QA и артефакты

- 149,473 валидные строки; 18,773 extreme rows; ровно пять символов с outliers; 34 прочих symbols без outliers по критерию.
- Все пять outlier-групп строго предшествуют своим подтверждённым событиям.
- Синтетические тесты: 17/17 PASS; compile PASS; CLI help PASS.
- Дополнительные outputs: `core39_all_symbol_price_volume_scale_scan_v0128.csv`, `core39_scale_outlier_event_groups_v0128.csv`, `core39_scale_scan_summary_v0128.json`.
- Источник не изменён; полный preview с поправкой volume не создавался. Ни OHLC, ни VOLUME, ни VALUE не корректировались.

### 1.20.5 Решение / следующий этап

1. Сохранить прежнее правило: не применять split factors повторно к OHLC; `VALUE` не менять.
2. Считать исторический volume factor частным provisional исследовательским реестром по пяти событиям, не использовать в backtest.
3. Использовать cross-sectional scan как QA screen, но не в качестве доказательства полноты корпоративных действий.
4. Следующий этап — независимый поиск полных issue-level corporate actions/redenominations по каждому CORE39 инструменту и сверка с historical D1 semantics; отдельно продолжить верификацию незакрытых SECID lineage edges.

QUIK не подключался, торговые заявки не отправлялись. Стратегии и торговый допуск не утверждены.
