# PROJECT ALPHA — News Engine v0.6.0

## Назначение

v0.6.0 — отдельный read-only этап после классификатора v0.5.4. Он:

1. читает `TradingRobotData/alpha_news_classified_v054.csv`;
2. читает официальный инструментальный справочник `TradingRobotData/alpha_moex_instrument_master_v01.csv`;
3. проверяет уже найденные SECID по справочнику;
4. ищет точные ISIN / registration number и консервативные совпадения по shortname/security_name/issuer_title;
5. разделяет часть `OTHER` на явные подтипы по источнику и заголовку;
6. сохраняет методы разрешения, уровень уверенности, исходный scope и временную задержку публикация→получение;
7. оставляет неразрешённые события неразрешёнными.

**Это не sentiment model, не Risk Manager и не торговая стратегия.** `sentiment_polarity_v06`, `event_direction_v06` и `risk_state_v06` намеренно всегда `UNKNOWN`. Модуль не расширяет market-wide scope, не выдаёт торговых разрешений, не подключается к QUIK и не отправляет заявки.

## Входные файлы

Положи пакет в `C:\New\TradingRobot\_PROJECT_ALPHA_NEWS_ENGINE_V06` (или другое имя этой папки) и убедись, что в корне проекта существуют:

- `C:\New\TradingRobot\TradingRobotData\alpha_news_classified_v054.csv`
- `C:\New\TradingRobot\TradingRobotData\alpha_moex_instrument_master_v01.csv`

Исходники не изменяются. Выходы создаются в новой папке:

`TradingRobotData\alpha_news_engine_v06\`

Если выходная папка уже содержит файлы, runner остановится и ничего не перезапишет.

## Запуск Windows / Python 3.15

```powershell
$Package = "C:\New\TradingRobot\_PROJECT_ALPHA_NEWS_ENGINE_V06"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$Package\RUN_NEWS_ENGINE_V06.ps1"
```

Runner выполняет 10 self-tests, затем строит выходы и запускает независимый QA.

## Выходные файлы

- `alpha_news_events_resolved_v06.csv` — одна строка на событие, добавлены подтип, разрешённые SECID, методы, статус/полоса уверенности, UTC-время и latency.
- `alpha_news_resolution_candidates_v06.csv` — детализация event_id × SECID с полями инструментального справочника.
- `alpha_news_engine_v06_meta.json` — SHA-256 входов, объёмы, распределения, версии и safety flags.

## Ограничения и трактовка

- `HIGH/MEDIUM/NONE` — категориальная полоса уверенности именно в разрешении сущности, не вероятность правильного прогноза доходности.
- Совпадение по названию инструмента не доказывает, что новость повлияет на цену.
- Если один alias ведёт к нескольким SECID, статус — `RESOLVED_MULTIPLE_INSTRUMENTS_REVIEW`; нельзя автоматически выбирать одну бумагу.
- Сектор не выводится из названия компании: v0.1 Instrument Master не является полноценным отраслевым справочником. В поле `sector_mapping_status_v06` это явно указано.
- ISIN облигации может отсутствовать в share-only instrument master и останется unresolved. Для полноценного bond→issuer crosswalk потребуется отдельный полный MOEX security listing master.
- Подтипы `OTHER` — только маршрутизация заголовков. Это не подтверждённая семантическая разметка.
- Текущая проверка на подготовительном контуре выполнена на синтетических строках: 10/10 self-tests, end-to-end QA PASS. Реальный пользовательский CSV ещё не прогонялся этой версией.

## Следующий исследовательский этап

После локального запуска и проверки реальных распределений:

1. вручную разметить стратифицированную выборку событий, включая все ключевые классы и неоднозначные совпадения;
2. построить отдельный alias/issuer crosswalk с источником и датами действия;
3. получить полный listing crosswalk для ISIN облигаций и других неакционных инструментов;
4. проверить precision/recall entity resolution и классификации;
5. повторить News-to-Price Event Study на расширенной CORE39 M5 истории;
6. только затем исследовать polarity, novelty и surprise; не включать их в сигналы до out-of-sample проверки.
