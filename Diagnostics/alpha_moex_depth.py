
import urllib.request
import json
from datetime import date

BASE_URL = (
    "https://iss.moex.com/iss/engines/stock/markets/shares/"
    "boards/TQBR/securities/SBER/candles.json"
)

DATE_FROM = "2026-08-18"
DATE_TILL = "2026-11-17"
PAGE_SIZE = 500

total = 0
first_date = None
last_date = None
start = 0

print("MOEX ISS: SBER M1 history depth test")
print("Period:", DATE_FROM, "-", DATE_TILL)

while True:
    url = (
        f"{BASE_URL}?from={DATE_FROM}"
        f"&till={DATE_TILL}"
        f"&interval=1&start={start}"
    )

    with urllib.request.urlopen(url, timeout=40) as response:
        data = json.loads(response.read().decode("utf-8"))

    rows = data["candles"]["data"]
    count = len(rows)

    print(f"Page {start}: {count} candles")

    if not rows:
        break

    if first_date is None:
        first_date = rows[0][6]

    last_date = rows[-1][6]

    total += count
    start += PAGE_SIZE

    if count < PAGE_SIZE:
        break

print("\n========== DEPTH RESULTS ==========")
print("TOTAL M1 CANDLES:", total)
print("FIRST CANDLE:", first_date)
print("LAST CANDLE:", last_date)
print("===================================")