# Архивные снимки теста v0.8

Файлы в этой папке получены в тестовом окружении из содержимого ранее переданного `TradingRobot.zip` (снимок архива, а не свежий запуск на компьютере пользователя).

- `universe_rank/`: полный результат rank-теста на архивных universe/master/liquidity CSV.
- `scanner_real_5/`: report, latest cross-section, per-symbol summary и meta; полный 43MB row-by-row scanner history исключён из пакета, чтобы не раздувать архив.
- `news_price/`: event reactions, summary, mapping audit, correlations и metadata после строгого ограничения CBR policy events.

Архивный тест не заменяет локальный запуск на актуальных данных пользователя. См. `README_RU.md` для команд.
