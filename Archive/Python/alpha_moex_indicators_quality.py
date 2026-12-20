import csv
import math
import os
from datetime import datetime

BASE_DIR = r"C:\New\TradingRobot\TradingRobotData"
FILE = os.path.join(BASE_DIR, "moex_sber_m5_indicators.csv")

REQUIRED = [
    "datetime", "symbol", "interval",
    "open", "high", "low", "close",
    "volume", "value",
    "ema20", "ema50", "rsi14", "atr14", "momentum10"
]

INDICATORS = ["ema20", "ema50", "rsi14", "atr14", "momentum10"]

def main():
    print("=" * 65)
    print("PROJECT ALPHA — INDICATORS QUALITY CHECK")
    print("=" * 65)

    if not os.path.exists(FILE):
        raise FileNotFoundError(FILE)

    errors = 0
    empty_counts = {name: 0 for name in INDICATORS}
    valid_counts = {name: 0 for name in INDICATORS}
    rows = []
    previous_time = None

    with open(FILE, "r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f, delimiter=";")

        if not reader.fieldnames or not set(REQUIRED).issubset(reader.fieldnames):
            raise ValueError("Unexpected CSV structure")

        for line, row in enumerate(reader, start=2):
            try:
                dt = datetime.strptime(
                    row["datetime"], "%Y-%m-%d %H:%M:%S"
                )

                if previous_time is not None and dt <= previous_time:
                    raise ValueError("Duplicate or unordered timestamp")

                previous_time = dt

                if row["symbol"] != "SBER" or int(row["interval"]) != 5:
                    raise ValueError("Invalid symbol or interval")

                close = float(row["close"])
                high = float(row["high"])
                low = float(row["low"])

                if not all(math.isfinite(x) for x in [close, high, low]):
                    raise ValueError("Invalid OHLC number")

                if high < max(float(row["open"]), close, low):
                    raise ValueError("Invalid high")

                if low > min(float(row["open"]), close, high):
                    raise ValueError("Invalid low")

                for name in INDICATORS:
                    raw = row[name].strip()

                    if raw == "":
                        empty_counts[name] += 1
                        continue

                    value = float(raw)

                    if not math.isfinite(value):
                        raise ValueError(f"Invalid {name}")

                    if name == "rsi14" and not 0 <= value <= 100:
                        raise ValueError("RSI outside 0-100")

                    if name == "atr14" and value < 0:
                        raise ValueError("Negative ATR")

                    valid_counts[name] += 1

                rows.append(row)

            except Exception as exc:
                errors += 1
                print(f"Line {line}: {exc}")

    print(f"\nRecords: {len(rows)}")
    print(f"Errors: {errors}")

    print("\n--- INDICATOR COVERAGE ---")
    for name in INDICATORS:
        print(
            f"{name}: valid={valid_counts[name]}, "
            f"empty={empty_counts[name]}"
        )

    if rows:
        print("\n--- LAST RECORD ---")
        for key in ["datetime", "close"] + INDICATORS:
            print(f"{key}: {rows[-1][key]}")

    print("\n--- RESULT ---")

    if errors == 0 and rows:
        print("STATUS: BASIC INDICATOR FILE CHECK PASSED")
        print("Note: mathematical recalculation is not yet verified.")
    else:
        print("STATUS: INDICATOR FILE CHECK FAILED")

    print("=" * 65)


if __name__ == "__main__":
    main()