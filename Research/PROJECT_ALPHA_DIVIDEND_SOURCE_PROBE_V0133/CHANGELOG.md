# Changelog

## 0.1.3.3
- Added read-only MOEX ISS dividend endpoint probe for all 39 CORE39 symbols.
- Captures raw JSON responses, HTTP/status outcomes, row counts, and returned columns.
- Empty responses and request/schema errors remain distinct; missing events are never converted to zero.
- No total-return calculation, price adjustment, or market-data mutation.
