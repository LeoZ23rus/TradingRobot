
import urllib.request
import json
import collections
import datetime

BASE_URL = (
    "https://iss.moex.com/iss/engines/stock/markets/shares/"
    "boards/TQBR/securities/SBER/candles.json"
)

rows = []

print("MOEX ISS: checking SBER M1 history...")

for start in (0, 500, 1000, 1500):
    url = (
        f"{BASE_URL}?from=2026-09-18"
        f"&till=2026-09-19&interval=1&start={start}"
    )

    with urllib.request.urlopen(url, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))

    page = data["candles"]["data"]
    print(f"Page start={start}: {len(page)} candles")
    rows.extend(page)

dates = collections.Counter(row[6][:10] for row in rows)

print("\n========== RESULTS ==========")
print("TOTAL CANDLES:", len(rows))
print("BY DATE:", dict(dates))

print("\nWEEKDAYS:")
for date in sorted(dates):
    day = datetime.date.fromisoformat(date)
    print(date, day.strftime("%A"), "candles:", dates[date])

timestamps = [row[6] for row in rows]

print("\nFIRST 5:", timestamps[:5])
print("LAST 5:", timestamps[-5:])

print("DUPLICATES:", len(timestamps) - len(set(timestamps)))

order_issues = sum(
    timestamps[i] <= timestamps[i - 1]
    for i in range(1, len(timestamps))
)

print("ORDER ISSUES:", order_issues)
print("=============================")
from datetime import datetime

print("\n========== TIME GAP CHECK ==========")

for date in sorted(dates):
    day_rows = [
        row for row in rows
        if row[6][:10] == date
    ]

    times = [
        datetime.strptime(row[6], "%Y-%m-%d %H:%M:%S")
        for row in day_rows
    ]

    gaps = []

    for i in range(1, len(times)):
        minutes = int(
            (times[i] - times[i - 1]).total_seconds() / 60
        )

        if minutes > 1:
            gaps.append(minutes)

    print("\nDATE:", date)
    print("FIRST:", times[0])
    print("LAST:", times[-1])
    print("CANDLES:", len(times))
    print("GAPS:", len(gaps))
    print("MAX GAP MINUTES:", max(gaps) if gaps else 0)

print("\n====================================")