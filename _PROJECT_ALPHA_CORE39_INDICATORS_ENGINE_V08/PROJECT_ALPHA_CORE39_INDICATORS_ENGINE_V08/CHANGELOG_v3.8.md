# CHANGELOG — PROJECT ALPHA v3.8 / CORE39 Indicators Engine v0.8

Дата: 28.11.2026

## Добавлено

- Сохранены исторические формулы PROJECT ALPHA EMA20/EMA50, RSI14, ATR14, ATR%, Momentum10.
- Добавлен CORE39 indicator calculation для 590,081 observed continuous-session M5 rows.
- Построены два независимых потока: observed M1 count 1–5 и strict 5/5 reference.
- Расчёт разделён по `symbol × session_class` для четырёх сессионных классов (156 потоков).
- Добавлены elapsed minutes, calendar-date transition flags и same-date skipped 5-minute slots.
- Никакие пропущенные бары не заполняются, не интерполируются и не синтезируются.
- Добавлен независимый QA с повторным расчётом всех значений на каждом output row.

## Проверено на загруженном v0.7 архиве

- Input / output: 590,081 / 590,081 rows.
- Observed 5/5 / sparse 1–4: 510,966 / 79,115.
- Observed indicator-ready: 582,437.
- Strict 5/5 indicator-ready: 503,322.
- Streams: 156.
- Independent QA: PASS, 0 failures.
- Input SHA256 unchanged.

## Ограничения

- Проверка выполнена в среде подготовки пакета на загруженном ZIP. Локальный запуск пользователя ещё требуется.
- Индикаторы измеряются в числе наблюдаемых баров; фактическое elapsed time может быть больше стандартного 5-минутного шага.
- Нет BUY/SELL сигналов, trade approval, profitability claims, QUIK, network или orders.
