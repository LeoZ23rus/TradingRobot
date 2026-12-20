
import csv
import json
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

BASE_URL = (
    "https://iss.moex.com/iss/engines/stock/markets/shares/"
    "boards/TQBR/securities/SBER/candles.json"
)

TARGET_DATE = "2026-11-16"
QUIK_FILE = "../TradingRobotData/candles.csv"

PAGE_SIZE = 500


def load_moex_m1():
    """Download M1 candles from MOEX ISS with pagination."""

    all_rows = []
    start = 0

    while True:
        params = {
            "from": TARGET_DATE,
            "till": (
                datetime.strptime(TARGET_DATE, "%Y-%m-%d")
                + timedelta(days=1)
            ).strftime("%Y-%m-%d"),
            "interval": 1,
            "start": start,
        }

        url = BASE_URL + "?" + urllib.parse.urlencode(params)

        request = urllib.request.Request(
            url,
            headers={"User-Agent": "PROJECT-ALPHA/1.0"},
        )

        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))

        block = payload["candles"]
        columns = block["columns"]
        rows = block["data"]

        if not rows:
            break

        for row in rows:
            item = dict(zip(columns, row))

            # Keep only the exact requested date.
            if str(item["begin"]).startswith(TARGET_DATE):
                all_rows.append(item)

        print(
            f"MOEX page start={start}: "
            f"{len(rows)} rows received"
        )

        start += len(rows)

        if len(rows) < PAGE_SIZE:
            break

    return all_rows


def aggregate_m1_to_m5(m1_rows):
    """Aggregate actual M1 candles into wall-clock M5 buckets."""

    buckets = defaultdict(list)

    for row in m1_rows:
        dt = datetime.strptime(
            row["begin"], "%Y-%m-%d %H:%M:%S"
        )

        minute_start = dt.replace(
            minute=(dt.minute // 5) * 5,
            second=0,
            microsecond=0,
        )

        buckets[minute_start].append({
            "time": dt,
            "open": Decimal(str(row["open"])),
            "high": Decimal(str(row["high"])),
            "low": Decimal(str(row["low"])),
            "close": Decimal(str(row["close"])),
            "volume": int(row["volume"]),
        })

    result = {}

    for bucket_time, candles in buckets.items():
        candles.sort(key=lambda x: x["time"])

        result[bucket_time] = {
            "open": candles[0]["open"],
            "high": max(x["high"] for x in candles),
            "low": min(x["low"] for x in candles),
            "close": candles[-1]["close"],
            "volume": sum(x["volume"] for x in candles),
            "m1_count": len(candles),
        }

    return result


def load_quik_m5():
    """Read existing QUIK M5 data without modifying the file."""

    result = {}

    with open(QUIK_FILE, "r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, delimiter=";")

        for row in reader:
            if row["symbol"] != "SBER":
                continue

            if row["interval"] != "5":
                continue

            if not row["datetime"].startswith(TARGET_DATE):
                continue

            dt = datetime.strptime(
                row["datetime"], "%Y-%m-%d %H:%M:%S"
            )

            result[dt] = {
                "open": Decimal(row["open"]),
                "high": Decimal(row["high"]),
                "low": Decimal(row["low"]),
                "close": Decimal(row["close"]),
                "volume": int(row["volume"]),
            }

    return result


def main():
    print("=" * 60)
    print("PROJECT ALPHA — MOEX M1 TO M5 PILOT")
    print("Instrument: SBER / TQBR")
    print("Date:", TARGET_DATE)
    print("=" * 60)

    print("\n1. Downloading MOEX M1 data...")

    m1_rows = load_moex_m1()

    print("MOEX M1 rows:", len(m1_rows))

    if not m1_rows:
        print("ERROR: No M1 data received.")
        return

    print("First M1:", m1_rows[0]["begin"])
    print("Last M1:", m1_rows[-1]["begin"])

    print("\n2. Aggregating M1 into M5...")

    moex_m5 = aggregate_m1_to_m5(m1_rows)

    print("MOEX aggregated M5:", len(moex_m5))

    print("\n3. Reading QUIK M5...")

    quik_m5 = load_quik_m5()

    print("QUIK M5 rows:", len(quik_m5))

    if not quik_m5:
        print("ERROR: No QUIK M5 candles found for this date.")
        return

    common_times = sorted(set(moex_m5) & set(quik_m5))

    only_moex = sorted(set(moex_m5) - set(quik_m5))
    only_quik = sorted(set(quik_m5) - set(moex_m5))

    print("\n4. Comparing common timestamps...")
    print("Common M5 timestamps:", len(common_times))
    print("Only MOEX:", len(only_moex))
    print("Only QUIK:", len(only_quik))

    fields = ["open", "high", "low", "close", "volume"]

    matches = 0
    mismatches = []

    for dt in common_times:
        moex = moex_m5[dt]
        quik = quik_m5[dt]

        differences = []

        for field in fields:
            if moex[field] != quik[field]:
                differences.append(
                    f"{field}: MOEX={moex[field]}, QUIK={quik[field]}"
                )

        if differences:
            mismatches.append((dt, differences, moex["m1_count"]))
        else:
            matches += 1

    print("\n5. RESULTS")
    print("-" * 60)
    print("Exact matches:", matches)
    print("Mismatches:", len(mismatches))

    partial = sum(
        1 for dt in common_times
        if moex_m5[dt]["m1_count"] < 5
    )

    print("Buckets with fewer than 5 M1 candles:", partial)

    if mismatches:
        print("\nFirst mismatches:")
        for dt, differences, count in mismatches[:20]:
            print(f"\n{dt} (M1 rows: {count})")
            for difference in differences:
                print(" ", difference)

    if only_moex:
        print("\nFirst timestamps only in MOEX:")
        for dt in only_moex[:10]:
            print(dt)

    if only_quik:
        print("\nFirst timestamps only in QUIK:")
        for dt in only_quik[:10]:
            print(dt)

    
    print("\n6. DETAIL CHECK: 23:00 AND LATE SESSION")
    print("-" * 60)

    print("\nMOEX M1 candles from 22:55 to 23:49:")

    for row in m1_rows:
        dt = datetime.strptime(row["begin"], "%Y-%m-%d %H:%M:%S")

        if dt.hour == 23 or (dt.hour == 22 and dt.minute >= 55):
            print(
                row["begin"],
                "O:", row["open"],
                "H:", row["high"],
                "L:", row["low"],
                "C:", row["close"],
                "V:", row["volume"],
            )

    print("\nQUIK M5 candles from 22:55:")

    for dt in sorted(quik_m5):
        if dt.hour == 23 or (dt.hour == 22 and dt.minute >= 55):
            candle = quik_m5[dt]
            print(
                dt,
                "O:", candle["open"],
                "H:", candle["high"],
                "L:", candle["low"],
                "C:", candle["close"],
                "V:", candle["volume"],
            )

    print("\n" + "=" * 60)
    print("PILOT FINISHED")
    print("No source files were modified.")
    print("=" * 60)


if __name__ == "__main__":
    main()