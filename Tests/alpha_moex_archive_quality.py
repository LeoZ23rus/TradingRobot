import csv
from collections import Counter
from datetime import datetime
from pathlib import Path

# ==========================================
# PROJECT ALPHA
# MODULE: MOEX M1 ARCHIVE QUALITY
# VERSION: 0.2
# MODE: READ ONLY
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "TradingRobotData"
FILE_PATH = DATA_DIR / "moex_sber_m1.csv"

EXPECTED_COLUMNS = [
    "open", "close", "high", "low",
    "value", "volume", "begin", "end"
]


def number(value):
    result = float(value)
    if result != result or result in (float("inf"), float("-inf")):
        raise ValueError("Non-finite number")
    return result


def main():
    print("=" * 60)
    print("PROJECT ALPHA — MOEX M1 ARCHIVE QUALITY")
    print("=" * 60)
    print("Project root:", PROJECT_ROOT)
    print("Archive:", FILE_PATH)

    if not FILE_PATH.exists():
        print("ERROR: Archive not found.")
        return 1

    total = 0
    errors = 0
    duplicates = 0
    order_issues = 0
    ohlc_errors = 0
    volume_errors = 0
    date_errors = 0

    timestamps = Counter()
    first_time = None
    last_time = None
    previous_time = None

    min_price = float("inf")
    max_price = float("-inf")
    total_volume = 0.0

    with FILE_PATH.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:
        reader = csv.DictReader(file, delimiter=";")

        if reader.fieldnames != EXPECTED_COLUMNS:
            print("ERROR: Unexpected CSV columns.")
            print("Found:", reader.fieldnames)
            return 1

        for row in reader:
            total += 1

            try:
                o = number(row["open"])
                c = number(row["close"])
                h = number(row["high"])
                l = number(row["low"])
                value = number(row["value"])
                volume = number(row["volume"])

                begin = datetime.strptime(
                    row["begin"],
                    "%Y-%m-%d %H:%M:%S"
                )
                end = datetime.strptime(
                    row["end"],
                    "%Y-%m-%d %H:%M:%S"
                )

                if min(o, c, h, l) <= 0:
                    raise ValueError("Non-positive price")

                if value < 0 or volume < 0:
                    volume_errors += 1
                    errors += 1

                if h < max(o, c, l) or l > min(o, c, h):
                    ohlc_errors += 1
                    errors += 1

                if end < begin:
                    date_errors += 1
                    errors += 1

                if begin in timestamps:
                    duplicates += 1

                timestamps[begin] += 1

                if previous_time is not None and begin < previous_time:
                    order_issues += 1

                previous_time = begin

                if first_time is None:
                    first_time = begin

                last_time = begin
                min_price = min(min_price, l)
                max_price = max(max_price, h)
                total_volume += volume

            except Exception as error:
                errors += 1
                print(f"Record {total}: {error}")

    print("\n--- ARCHIVE SUMMARY ---")
    print("Total records:", total)
    print("File size:", FILE_PATH.stat().st_size)
    print("First candle:", first_time)
    print("Last candle:", last_time)

    print("\n--- QUALITY CHECK ---")
    print("Errors:", errors)
    print("OHLC errors:", ohlc_errors)
    print("Volume errors:", volume_errors)
    print("Date errors:", date_errors)
    print("Duplicate timestamps:", duplicates)
    print("Chronology violations:", order_issues)

    print("\n--- MARKET DATA ---")
    print("Minimum Low:", min_price if total else "N/A")
    print("Maximum High:", max_price if total else "N/A")
    print("Total Volume:", total_volume)

    print("\n--- RESULT ---")
    passed = (
        total > 0
        and errors == 0
        and duplicates == 0
        and order_issues == 0
    )

    if passed:
        print("STATUS: BASIC ARCHIVE CHECK PASSED")
    else:
        print("STATUS: CHECK FAILED — INVESTIGATION REQUIRED")

    print("\nOriginal archive was not modified.")
    print("No trading operations were performed.")
    print("=" * 60)

    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
