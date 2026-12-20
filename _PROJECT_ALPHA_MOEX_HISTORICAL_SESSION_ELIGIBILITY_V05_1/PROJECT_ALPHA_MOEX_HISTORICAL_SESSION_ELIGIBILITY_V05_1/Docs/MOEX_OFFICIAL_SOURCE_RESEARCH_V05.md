# MOEX official-source research — historical session eligibility

**Research date:** 27 November 2026  
**Purpose:** determine an authoritative source for historical УДС / ВДС / ДСВД admission by security and date.

## Official source and field semantics

The Moscow Exchange page titled **«Приложение к Дополнительным условиям проведения торгов на рынке акций»** includes security/date information and the three Y/N admission flags:

- `tradedate` — calendar day;
- `trade_session_date` — trading day;
- `secid` — security trading code;
- `isin` — ISIN;
- `allow_morning_session` — admission to the morning additional session (УДС), Y/N;
- `allow_evening_session` — admission to the evening additional session (ВДС), Y/N;
- `allow_weekend_session` — admission to the weekend additional session (ДСВД), Y/N.

Official archive page and field descriptions:
- https://www.moex.com/ru/iratraderesults
- https://www.moex.com/ru/iratraderesultsarchive

MOEX archive documentation describes `tradedate` as the calendar date and `trade_session_date` as the trading date. Preserve both fields; do not overwrite the calendar date with the trading date.

## Observed real monthly CSV structure

The user inspected four downloaded monthly files. Each begins with a table-name line `dra_trade_params`, followed by a blank line, then a semicolon-delimited field header. The exact header names include the seven fields above. This preamble is a real input characteristic, not a guess.

v0.5.1 supports this preamble by scanning the first 50 physical lines for the complete required header schema. The parser recognizes `tradedate` and `trade_session_date` as aliases for calendar and exchange trading dates.

## Join and verification rule

Expected crosswalk: 39 symbols × 86 active calendar dates = 3,354 symbol/date rows.

A row is verified only when:
1. `tradedate` matches the expected calendar date;
2. `trade_session_date` matches the expected exchange trading date;
3. `secid` matches the target security;
4. one unique ISIN is identified (or an explicit expected ISIN is supplied);
5. all three session flags are explicit Y/N;
6. duplicate source rows do not conflict on identity, trading date, or flags.

A missing source row, blank flag, invalid date, multiple ISINs, or conflicting duplicate stays unresolved. It is never converted into `N`.

## Access caveat

The package performs local ingestion only. It does not guess download URLs, make network requests, or store credentials. The presence of an ISS authentication notice for separate securities-listing endpoints is not treated as proof that the appendix archive itself has the same access restrictions.

## Do not infer

- No source row is not equivalent to `N`.
- A current/latest snapshot is not evidence of eligibility in August–November 2026.
- The existence of M1/M5 candles is not proof of УДС/ВДС/ДСВД admission.
- A `Y` admission flag does not prove adequate liquidity, data completeness, or strategy suitability.
- Official admission is only one feature in the future research-quality gate, not trading approval.
