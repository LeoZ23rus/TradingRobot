# MOEX official-source research — historical session eligibility

**Research date:** 27 November 2026  
**Purpose:** determine an authoritative source for historical УДС / ВДС / ДСВД admission by security and date.

## Confirmed official source fields

The Moscow Exchange page titled **«Приложение к Дополнительным условиям проведения торгов на рынке акций»** describes a per-security table with:

- calendar day;
- trading day;
- trading mode and currency;
- security trading code;
- ISIN;
- `allow_morning_session` — admission to the morning additional session (УДС), Y/N;
- `allow_evening_session` — admission to the evening additional session (ВДС), Y/N;
- `allow_weekend_session` — admission to the weekend additional session (ДСВД), Y/N.

Official links:

- Daily appendix: https://www.moex.com/ru/iratraderesults
- Archive of the appendix: https://www.moex.com/ru/iratraderesultsarchive

The daily appendix's footnote defines a trading day as the calendar day on which the main session takes place and to which the additional weekend sessions conducted on preceding weekends/non-working holidays are attributed. Therefore both dates must be preserved in the data model; the weekend calendar date must not be overwritten with the next trading date.

## ISS publication notice and access caveat

MOEX's notice dated 20 January 2021 explains that the next-day securities specification was moved to ISS and gives the daily listing endpoints, pagination requirements, and dated archive naming. The notice says that the securities-listing requests became authenticated starting 20 February 2021 and recommends authentication data. This is a distinct ISS product/endpoint; this note does **not** claim that the `iratraderesultsarchive` page has identical access restrictions.

For this reason, v0.5 intentionally performs local ingestion only. It does not guess at undocumented download URLs, does not make network calls, and does not request/store credentials. The user must place actual dated official appendix snapshots in the input folder.

## Required join key

At minimum the crosswalk matches:

`calendar_day + trading_day + trading_code + ISIN`

The 39 universe symbols are expected to match official trading codes. If a ticker maps to multiple ISINs on the same date, the row is unresolved until an identity mapping is provided from the project's verified instrument master. If a duplicate instrument row appears in multiple trading modes, it is collapsed only when trading date, ISIN, and all three Y/N flags agree. Conflicting duplicates remain unresolved.

## Do not infer

- No source row is not equivalent to `N`.
- A current/latest snapshot is not evidence of eligibility in August–November 2026.
- The existence of M1/M5 candles is not proof of УДС/ВДС/ДСВД admission.
- A `Y` admission flag does not prove adequate liquidity, data completeness, or strategy suitability.
- Official admission is only one feature in the future research-quality gate, not trading approval.

## Sources

1. MOEX, daily Appendix to Additional Conditions: https://www.moex.com/ru/iratraderesults
2. MOEX, archive of Appendix: https://www.moex.com/ru/iratraderesultsarchive
3. MOEX, 20.01.2021 notice on daily securities listing and ISS authentication: https://www.moex.com/n32225
4. MOEX, ISS interface overview: https://www.moex.com/a2920
