
import urllib.request
import json
import collections
from datetime import datetime

BASE_URL = (
    "https://iss.moex.com/iss/engines/stock/markets/shares/"
    "boards/TQBR/securities/SBER/candles.json"
)

DATE_FROM = "2026-08-18"
DATE_TILL = "2026-11-17"
PAGE_SIZE = 500

rows = []
start = 0

print("MOEX ISS: full M1 quality check")
print("Downloading SBER candles...")

while True:
    url = (
        f"{BASE_URL}?from={DATE_FROM}"
        f"&till={DATE_TILL}&interval=1&start={start}"
    )

    with urllib.request.urlopen(url, timeout=40) as response:
        data = json.loads(response.read().decode("utf-8"))

    page = data["candles"]["data"]
    rows.extend(page)

    print(f"Downloaded: {len(rows)}")

    if len(page) < PAGE_SIZE:
        break

    start += PAGE_SIZE

print("\nChecking data quality...")

dates = collections.Counter()
timestamps = []
errors = []
gaps_by_date = collections.defaultdict(list)

for index, row in enumerate(rows):
    try:
        if len(row) != 8:
            errors.append(f"Row {index}: invalid column count")
            continue

        open_price, close, high, low, value, volume = row[:6]
        timestamp = datetime.strptime(
            row[6], "%Y-%m-%d %H:%M:%S"
        )

        datetime.strptime(row[7], "%Y-%m-%d %H:%M:%S")

        dates[row[6][:10]] += 1
        timestamps.append(timestamp)

        if low > high:
            errors.append(f"Row {index}: LOW > HIGH")

        if low > min(open_price, close):
            errors.append(f"Row {index}: LOW exceeds OPEN/CLOSE")

        if high < max(open_price, close):
            errors.append(f"Row {index}: HIGH below OPEN/CLOSE")

        if volume < 0 or value < 0:
            errors.append(f"Row {index}: negative volume/value")

    except Exception as exc:
        errors.append(f"Row {index}: {exc}")

duplicates = len(timestamps) - len(set(timestamps))

order_issues = sum(
    timestamps[i] <= timestamps[i - 1]
    for i in range(1, len(timestamps))
)

for i in range(1, len(timestamps)):
    previous = timestamps[i - 1]
    current = timestamps[i]

    if previous.date() == current.date():
        minutes = int((current - previous).total_seconds() / 60)

        if minutes > 1:
            gaps_by_date[str(current.date())].append(minutes)

print("\n========== QUALITY RESULTS ==========")
print("TOTAL CANDLES:", len(rows))
print("FIRST:", rows[0][6] if rows else "EMPTY")
print("LAST:", rows[-1][6] if rows else "EMPTY")
print("DATES WITH DATA:", len(dates))
print("DUPLICATES:", duplicates)
print("ORDER ISSUES:", order_issues)
print("DATA ERRORS:", len(errors))

print("\nCANDLES BY DATE:")
for day in sorted(dates):
    print(day, dates[day])

print("\nGAPS BY DATE:")
for day in sorted(gaps_by_date):
    gaps = gaps_by_date[day]
    print(
        day,
        "gaps:", len(gaps),
        "max minutes:", max(gaps)
    )

if errors:
    print("\nFIRST ERRORS:")
    for error in errors[:20]:
        print(error)

print("\n=====================================")