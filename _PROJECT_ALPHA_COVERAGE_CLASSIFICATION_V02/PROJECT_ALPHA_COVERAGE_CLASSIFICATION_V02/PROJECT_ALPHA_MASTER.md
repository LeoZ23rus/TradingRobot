# PROJECT ALPHA — TradingRobot
## Главный паспорт проекта и журнал исследований

**Актуальность документа:** 24 ноября 2026 года
**Версия главного паспорта:** v2.5 (24.11.2026: CORE39 M1/M5 history download and independent history QA completed; Coverage Audit v0.1 passed; detailed classification of partial M5 and M1 gaps is the next stage)
**Последние завершённые блоки:** Robustness Validation v0.7; Dynamic Universe Rank v0.3; Dynamic Multi-Stock Scanner v0.2; News-to-Price Event Study v0.1; 39 CORE_LIQUIDITY: M1/M5 history download completed (2,836,983 M1; 595,852 M5); independent history QA 39/39 PASS; Coverage Audit v0.1 39/39 PASS, errors 0. Session-aware classification of the full CORE39 set is the next gate; the earlier Session-Aware v0.2.1 run applied to the GAZP pilot only. Старые GAZP-only этапы и инструкции в документе сохранены как история и superseded текущим CORE39 статусом.  
**Режим эксплуатации:** исследование / виртуальная торговля / paper trading. Реальные заявки не включать без отдельного решения и завершения проверок.

---


## 0. Снимок текущего состояния на 24.11.2026

**CORE39 history download завершён.** Датасет: `TradingRobotData\alpha_multistock_history_v01\20260825_20261122`. Список из 39 символов взят из CORE_LIQUIDITY watchlist v0.3.

| Метрика | Фактический результат |
|---|---:|
| Символов | 39 |
| M1 records | 2,836,983 |
| M5 records | 595,852 |
| Complete M5 | 510,966 (85.75%) |
| Incomplete M5 | 84,886 (14.25%) |
| Independent history QA | 39/39 PASS, 0 errors |
| Coverage Audit v0.1 | 39/39 PASS, 0 errors |
| Observed M1 gap records | 98,291 (это число gap-событий, не число отсутствующих минут) |

Загрузка завершена после network retry hotfix v0.8.9. Чекпоинты и page cache сохранены. Старые SBER-only архивы не изменялись. Источник не дополнялся синтетическими свечами; QUIK не подключался и заявки не отправлялись.

**Критически важно:** `PASS` означает прохождение структурных и математических QA-проверок, но не означает, что каждая M5 свеча полная, что все M1 разрывы объяснены или что данные уже допущены к формированию торговых сигналов. 84,886 неполных M5 остаются отдельно маркированными.

Предварительный пример GAZP: `06:55` с `FIRST_M5_OF_DAY` содержит единственную M1 `06:59` — пограничная свеча; `18:55` с `INTERIOR_M5_BUCKET` содержит M1 `18:57–18:59`, при этом в интервале отсутствуют M1 `18:55–18:56`. Это внутридневной разрыв, но сама история сделок не позволяет определить, были ли в эти минуты сделки. Междневной разрыв `23:49 → 06:59` нельзя считать внутрисессионным.

---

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

### Текущий CORE39 статус и следующий gate (24.11.2026)

Загрузка и первичная независимая проверка всех 39 CORE_LIQUIDITY завершены. Подробные итоги приведены в разделе 6.8.

Coverage Audit v0.1 выявил 84,886 incomplete M5 records и 98,291 M1 gap records. В числе символов с самой высокой долей incomplete M5: SNGS (43.91%), FLOT (36.88%), SPBE (34.34%), PHOR (33.90%), POSI (31.40%), SVCB (30.00%), MGNT (29.28%), HEAD (28.96%). Это приоритет для объяснения покрытия, но не доказательство ошибочности исторических данных: возможны отсутствие сделок, особенности сессии, приостановки/аукционы или дефект источника.

**Следующий gate — Coverage Classification v0.2:** отдельно агрегировать `FIRST_M5_OF_DAY`, `LAST_M5_OF_DAY` и `INTERIOR_M5_BUCKET`; распределить SAME_DATE M1 gaps по количеству отсутствующих минут, часу, дню недели и символу; CROSS_DATE не смешивать с внутридневными разрывами; сопоставить первые/последние M1 за день с официальным календарём сессий MOEX. Ничего не интерполировать и не создавать. До этой проверки incomplete M5 и неразобранные участки не допускать в signal-eligible набор.

После локального запуска Classification v0.2 сохранить отчёт и CSV как отдельный output directory, прислать лог/ZIP, затем обновить этот master по фактическим результатам. Не повторять скачивание CORE39 и не перестраивать сырые M1/M5 без отдельной причины.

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


| 2026-11-24 | Master v2.5 / CORE39 history + coverage audit | 39 CORE instruments downloaded; 2,836,983 M1, 595,852 M5, 510,966 complete and 84,886 incomplete; independent M1→M5/indicator QA 39/39; Coverage Audit v0.1 39/39; added explicit gap-vs-missing-minute distinction and next classification gate. |
