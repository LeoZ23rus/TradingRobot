# PROJECT ALPHA — Independent Source Semantics & Security-ID Lineage QA v0.1.2.8

**Дата:** 06.12.2026  
**Входной набор:** `moex_iss_d1.csv`, SHA-256 `8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0`  
**Покрытие:** 149,517 D1 rows / 39 CORE39 symbols / 5,134 observed market dates.

## 1. Результат

**Главный вывод:** в предоставленном MOEX ISS D1-наборе для пяти независимо подтверждённых split/consolidation событий OHLC до даты события уже приведён к post-action ценовой шкале, тогда как `volume` до события остаётся в старых share units. Это установлено не только по близости соседних close, но и по соотношению `VALUE / VOLUME` к `CLOSE` до и после события.

Для каждой проверенной даты:

- до события `(VALUE / VOLUME) / CLOSE` соответствует `after_shares / before_shares`;
- на дате события `(VALUE / VOLUME) / CLOSE` близко к 1;
- умножение предсобытийного `volume` на `after_shares / before_shares` приводит его к величине, согласующейся с `VALUE / CLOSE`.

Все пять ценовых проверок и все пять volume-scale проверок прошли с допуском 3%. Дополнительно проверены шесть доступных D1-свечей до события и шесть на/после события для каждого инструмента: 60 наблюдений. На предсобытийной стороне максимальное отклонение VWAP/Close от целевого фактора меньше 1.8%; на post-event стороне максимальное отклонение VWAP/Close от 1.0 меньше 2.9%. Объём после условной нормализации совпадает с `VALUE / CLOSE` в пределах 3% на этой выборке.

Это сильный dataset-specific вывод по пяти событиям; он **не доказывает**, что в полном CORE39 списке нет других неучтённых корпоративных событий или что та же семантика действует для всех неизвестных периодов/SECID. Ни одна корректировка не включается в backtest автоматически.

## 2. Метод — фактическое поведение данных

Локальный адаптер v0.1 скачивал MOEX ISS daily candles через:

`https://iss.moex.com/iss/engines/stock/markets/shares/securities/{SECID}/candles.json?from=...&till=...&interval=24&start=...`

В адаптере поля были размечены как `price_adjustment_status=UNKNOWN_RAW_EXCHANGE_CANDLES` и `volume_unit_status=MOEX_ISS_NATIVE_UNIT_KEEP_RAW`. Эти две метки были осторожными локальными status labels, а не подтверждением фактической методики биржи. Внешняя реализация `moexapi` отдельно документирует наблюдаемое поведение MOEX ISS: split-adjusted candle OHLC могут уже быть на новой шкале, а candle volumes в ответе сохраняют исходные единицы. Это независимое стороннее подтверждение; оно не является нормативной спецификацией MOEX. [MOEX ISS description](https://www.moex.com/a8531) · [moexapi documentation](https://pypi.org/project/moexapi/1.7.27/)

### Пять подтверждённых событий

| Инструмент | Дата события | `before → after` | `new shares / old share` | Предыдущий `VALUE/VOLUME ÷ CLOSE` | На/после события `VALUE/VOLUME ÷ CLOSE` | Предсобытийный volume factor |
|---|---:|---:|---:|---:|---:|---:|
| GMKN | 08.04.2024 | 1 → 100 | 100 | 100.5673 | 1.0059 | ×100 |
| PLZL | 27.03.2025 | 1 → 10 | 10 | 10.0166 | 1.0040 | ×10 |
| T | 17.04.2026 | 1 → 10 | 10 | 9.9808 | 0.9999 | ×10 |
| TRNFP | 21.02.2024 | 1 → 100 | 100 | 99.9897 | 1.0084 | ×100 |
| VTBR | 15.07.2024 | 5,000 → 1 | 0.0002 | 0.000202 | 1.0136 | ÷5,000 |

Формула provisional historical volume factor:

`volume_post_action_units = volume_native × (after_shares / before_shares)`

Применять её только к строкам **до** даты соответствующего события. На дату события и после неё фактор равен 1. `VALUE` (денежный оборот) не меняется. OHLC не умножается и не делится повторно.

### Контрольные денежные тождества

`turnover_implied_post_action_volume = VALUE / CLOSE`

`volume_preview = VOLUME × (after_shares / before_shares)` для предсобытийных свечей.

По одному ближайшему предсобытийному бару `volume_preview / (VALUE / CLOSE)` составил:

| GMKN | PLZL | T | TRNFP | VTBR |
|---:|---:|---:|---:|---:|
| 0.9944 | 0.9983 | 1.0019 | 1.0001 | 0.9920 |

Это согласует масштаб цены, оборота и объёма. Для VTBR коэффициент является обратной консолидацией: 87.537 млрд старых акций соответствуют примерно 17.507 млн post-consolidation акций.

### Решение по данным

1. **OHLC:** оставить без дополнительного split factor по этим пяти событиям — риск double adjustment практически подтверждён.
2. **VALUE:** сохранить как получено; денежный оборот подтверждает приведённую шкалу цены.
3. **VOLUME:** для исследовательской нормализации в post-action share units использовать фактор `after/before` на датах строго до события, но только как provisional factor registry.
4. **Backtest gate:** не включать нормализованный volume в текущие стратегии, пока не доказана полнота corporate action register и не закрыты другие data-quality риски.
5. **Исходный CSV:** не переписывался. Полный preview-файл нормализованного объёма не создавался по умолчанию. Скрипт умеет создать его только при явном флаге `--write-experimental-volume-preview`, и добавляет к каждой строке `data_use_gate=NOT_APPROVED_FOR_BACKTEST`.

## 3. Changeover: обогащение 17 записей / 15 видимых старых кодов

MOEX описывает changeover как изменения идентификаторов бумаг в торговой системе и задаёт поля `action_date`, `old_secid`, `new_secid`. Это не гарантирует, что каждая строка — простой переименованный ticker. [MOEX changeover specification](https://www.moex.com/s842)

В 17 строках присутствуют 15 уникальных `old_secid` labels. Два значения повторяются в два разных года:

- `IRAO-003D`: 11.12.2008 и 08.02.2013;
- `IRAO-004D`: 11.12.2008 и 08.02.2013.

В 2013 году это уже отдельная генерация дополнительных выпусков с регистрационными номерами `1-03-33498-E-003D` и `1-03-33498-E-004D`; поэтому одних строковых SECID недостаточно, чтобы идентифицировать выпуск. Не дедуплицировать такой ряд только по `old_secid`.

### Обогащённая классификация

- **4 старых SECID с совпадающим ISIN основного инструмента:** SBER-001D, VTBR-001D, VTBR-002D, IRAO-001D. Регистрационные номера различаются, но доступные сведения указывают на одинаковый ISIN и соответствующий класс акций.
- **1 дополнительный candidate для Magnit retail:** MGNT-004D. Документы эмитента указывают на временный торговый код дополнительных акций; есть совпадение с ISIN основных акций, но даты issuer notice и changeover отличаются. Оставить в candidate status.
- **7 дополнительных выпусков, прекращённых вследствие консолидации в основной выпуск:** MGNT-006D и шесть IRAO выпусков 003D–008D в 2013 году. MOEX сообщает об отмене индивидуальных кодов и объединении выпусков. Это issuer/share-class continuity, но не автоматически непрерывный price series с проверенным коэффициентом.
- **1 выпуск MGNT-005D с другим ISIN:** old `RU000A0JQGM3` против current MGNT `RU000A0JKQU8`; считать отдельным выпуском, не склеивать напрямую.
- **1 MAGN-002D:** это MMK / Магнитогорский металлургический комбинат, а не розничная сеть «Магнит». Старый дополнительный выпуск найден в стороннем справочнике, старый ISIN в этой проверке не установлен.
- **1 RU14TRNF1015:** старый код привилегированных акций Транснефти. Для старого выпуска найдено 1,554,875 акций номиналом RUB 1; текущая MOEX карточка TRNFP показывает 155,487,500 акций номиналом RUB 0.01. Это согласуется с возможным 100× изменением номинала/количества, но old ISIN/официальная цепочка преобразования не установлены.
- **2 IRAO старой генерации 2008 года:** у IRAO-003D и IRAO-004D идентичность конкретных выпусков, старые регистрационные номера и ISIN пока не доказаны. Не переносить на них данные об одноимённых выпусках 2012 года.

**Price-splice decision: 0 из 17 строк допущены к склейке.** Все записи сохранены как разные уровни идентификационного соответствия; даже same-ISIN candidates требуют проверки исходной истории котировок, дат и масштаба до соединения.

## 4. Что установлено внешними документами

- MOEX changeover data structure: `action_date`, `old_secid`, `new_secid` ([MOEX](https://www.moex.com/s842)).
- Inter RAO additional issues 003D–006D: MOEX подтверждает прекращение торгов с 08.02.2013 вследствие консолидации и аннулирования индивидуальных кодов ([MOEX n2563](https://www.moex.com/n2563)).
- Inter RAO additional issues 007D–008D: аналогичное прекращение с 21.03.2013 ([MOEX n2826](https://www.moex.com/n2826)).
- Inter RAO annual report: выпусковые ISIN для IRAO-003D–008D и включение выпусков в основной выпуск после консолидации ([annual report page 121](https://reportcollection.inion.ru/reports/download/?reportId=3003#page=121); [page 122](https://reportcollection.inion.ru/reports/download/?reportId=3003#page=122)).
- Magnit MGNT-006D: MOEX confirms cessation from 23.04.2012 for consolidation and cancellation of individual code ([MOEX n585](https://www.moex.com/n585?nt=104)).
- Magnit MGNT-005D: issuer states the 005D individual code was annulled and trading ceased from 21.04.2010 ([issuer notice](https://www.magnit.com/en/media/press-releases/ojsc_magnit_announces_the_exclusion_of_its_securities_from_the_list_of_securities_admitted_to_tradin_14469/)).
- Magnit issuer share document register lists annulment notices/prospectuses for 004D, 005D and 006D ([Magnit issue documents](https://www.magnit.com/ru/disclosure/issue-documents/)); current ordinary share ISIN is shown on the issuer site ([Magnit shares](https://www.magnit.com/en/shareholders-and-investors/shares-and-gdrs/)).
- Current SBER official MOEX page gives ISIN RU0009029540; old SBER-001D secondary registry entry gives same ISIN ([MOEX SBER](https://www.moex.com/ru/issue.aspx?board=tqbr&code=sber); [Finmarket old issue](https://www.finmarket.ru/database/fintool/?id=26627)).
- MOEX old IRAO-001D and current IRAO pages show the same ISIN RU000A0JPNM1 ([old issue](https://www.moex.com/ru/stocks/irao-001d); [current issue](https://www.moex.com/ru/stocks/irao)).
- MOEX current VTBR page gives ISIN RU000A0JP5V6; old issue secondary records for 001D/002D show the same ISIN ([MOEX VTBR](https://www.moex.com/en/stocks/vtbr); [old 001D registry](https://www.finmarket.ru/database/fintool/?id=27249); [old 002D listing](https://preqveca.ru/placements/135/)).
- Current MOEX TRNFP page identifies it as preferred stock, ISIN RU0009091573, 155,487,500 shares, nominal RUB 0.01; legacy RU14TRNF1015 listing source shows preferred class and older share count/nominal ([MOEX TRNFP](https://www.moex.com/en/stocks/trnfp); [legacy listing](https://vsluh.ru/novosti/tek/privilegirovannye-aktsii-oao-ak-transneft-vklyucheny-v-kotirovochnyy-list-mmvb-pervogo-urovnya_7940/)).
- For MAGN-002D, secondary data identify MMK additional issue registration 1-03-00078-A-002D, while the current symbol MAGN refers to MMK ([FinViewer](https://finviewer.ru/mmk/shares/); [MFD](https://mfd.ru/marketdata/ticker/?id=716)).

Evidence tiers are recorded per row in `qa/security_id_lineage_enrichment_v0128.csv`; secondary sources are labelled as such. Missing old ISINs are intentionally blank, not inferred.


## 5. CORE39 cross-sectional scale-mismatch scan

После проверки пяти известных действий выполнен дополнительный скан всех 39 инструментов. Для каждой валидной дневной строки рассчитано:

`vwap_over_close = (VALUE / VOLUME) / CLOSE`

Валидными считались строки с `VOLUME > 0`, `VALUE > 0`, `CLOSE > 0`: 149,473 из 149,517. Экстремальным mismatch для этого скрининга считалось только очень широкое расхождение `vwap_over_close < 0.5` или `> 2.0`. Это диагностический порог, а не формальная проверка корректности каждой свечи.

Результат: **18,773 экстремальных строки принадлежат ровно пяти инструментам**, для которых уже есть независимо подтверждённые действия. Все экстремальные строки этих пяти групп датированы строго раньше соответствующего события. Для остальных 34 CORE39 символов экстремальных строк по этому критерию нет.

| Инструмент | Число экстремальных баров | Первый бар | Последний бар | Диапазон VWAP/Close | Подтверждённое действие |
|---|---:|---:|---:|---:|---|
| GMKN | 4,308 | 2007-01-09 | 2024-04-01 | 90.73–113.28 | 2024-04-08, 1→100 |
| PLZL | 4,561 | 2007-01-09 | 2025-03-21 | 8.68–12.25 | 2025-03-27, 1→10 |
| T | 1,675 | 2019-10-28 | 2026-04-10 | 8.54–10.99 | 2026-04-17, 1→10 |
| TRNFP | 4,026 | 2008-01-14 | 2024-02-14 | 88.58–114.54 | 2024-02-21, 1→100 |
| VTBR | 4,203 | 2007-05-28 | 2024-07-08 | 0.000174–0.000235 | 2024-07-15, 5000→1 |

Распределение `vwap_over_close` для всех валидных строк: median 1.000519; 10-й перцентиль 0.988138; 90-й 1.049004; 99-й 100.646845; 0.1-й 0.000196. Сильные хвосты образованы этими пятью предсобытийными группами.

**Ограничение интерпретации:** это не доказывает, что по остальным 34 бумагам не было сплитов, консолидаций, деноминаций или иных corporate actions. Если OHLC и volume были приведены к согласованным единицам, либо действие не создаёт сильного отношения `VALUE/VOLUME` к `CLOSE`, этот тест его не обнаружит. Результат означает только, что в данном D1 наборе не найдено дополнительных экстремальных несоответствий шкал по указанному широкому правилу. Поэтому факторный реестр остаётся частичным и NOT APPROVED FOR BACKTEST.

Файлы: `qa/core39_all_symbol_price_volume_scale_scan_v0128.csv`, `qa/core39_scale_outlier_event_groups_v0128.csv`, `qa/core39_scale_scan_summary_v0128.json`.

## 6. QA / reproducibility

`test_source_semantics_lineage_v0128.py` checks 17 assertions covering:

- 17 event rows / 15 unique old SECID labels;
- repeated IRAO code labels across distinct event dates;
- all 17 price splice decisions remain gated;
- five action ratios;
- pre/post VWAP-to-close scale relationships;
- volume-factor-to-turnover relationship;
- different MGNT-005D vs current MGNT ISIN;
- MAGN-002D issuer mapping;
- six 2013 IRAO consolidated issues.

Expected: `SYNTHETIC TESTS: 17/17 PASS`.

The actual local run over the 149,517-row source input returned 5/5 price-scale PASS and 5/5 volume-scale PASS; 17 lineage rows / 15 unique old SECID labels; 149,473 valid bars and 18,773 extreme scale mismatches in exactly five already-verified split symbols (all strictly pre-action). The other 34 symbols have no extreme mismatch by this diagnostic. No source rows were modified and no full experimental adjusted-volume preview was written.

## 7. Decisions / next steps

1. Preserve MOEX D1 OHLC unchanged; do not apply additional split factors for the five verified actions.
2. Create only a **partial factor registry** for historical volume: factor = `after_shares / before_shares` on rows strictly before each event, with explicit `NOT_APPROVED_FOR_BACKTEST` gate.
3. Do not adjust `VALUE`.
4. Do not use the factor registry in backtests until all CORE39 actions and any unreported ISS price normalizations are catalogued.
5. Keep all 17 SECID edges; never collapse by visible old SECID alone. All 17 price-splice decisions remain `DO_NOT_SPLICE_PENDING_PRICE_HISTORY_AND_RATIO_QA`.
6. Next research pass: obtain issue-level old SECID metadata / old price observations, complete the full corporate-action register (including events where the present scale screen is silent), then validate normalized volume and liquidity inputs across all symbols.

No QUIK connection, no orders, no input-data mutation, no strategy approval.
