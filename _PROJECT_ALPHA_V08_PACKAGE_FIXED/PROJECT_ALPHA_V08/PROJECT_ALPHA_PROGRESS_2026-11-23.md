# PROJECT ALPHA — Progress 23.11.2026

## Завершено в этом пакете

- Dynamic MOEX Universe Rank v0.3: архивный snapshot 531 SECID → 260 common/preferred TQBR → 83 scan eligible (39 CORE, 44 EXPANDED).
- Dynamic Multi-Stock Scanner v0.2: больше нет фиксированного тикерного списка; watchlist-driven cross-sectional scan; archive test на 5 доступных акциях обработал 76 909 строк и 73 714 scanner-ready строк.
- News-to-Price Event Study v0.1: 1 201 news events, 78 mapped event-symbol pairs, 390 валидных горизонтов; strict Session-Aware continuous-bar gate, direct ticker news coverage неполная; strict mapping gate для общерыночных событий.
- Coverage Audit v0.1 bundled for preparing the session-aware inputs after new M1/M5 data collection.
- Synthetic QA всех трёх компонентов: PASSED.

## Важные ограничения

- Полная история/индикаторы в архиве пока покрывают лишь GAZP/LKOH/SBER/OZON/T. Полный динамический scan на 83 SECID ещё впереди.
- В 87 symbol-specific news mappings только 3 имели совпадающий M5 ticker; 84 без M5 истории.
- News polarity отсутствует, n для корреляций — 18 событий overall (15 market-wide, 3 symbol-specific). Коэффициенты только описательные, не причинные.
- Ни scanner score, ни correlation не являются validated trading edge.
- Robustness v0.7 не подтвердил ни одну из 300 стратегических групп после множественных корректировок.

## Следующие действия

1. Пользователь запускает QA и пересчитывает dynamic universe по актуальным локальным CSV.
2. Проверить ranked CORE/EXPANDED списки; выполнить history `--dry-run` и `--probe`.
3. Построить динамическую M1/M5 history в новой папке, не перезаписывая старые наборы.
4. Выполнить session-aware overlay, indicators, dynamic scanner и расширенный News-to-Price Event Study.
5. В следующей версии улучшить новостную polarity/scope classification и robust event inference.
