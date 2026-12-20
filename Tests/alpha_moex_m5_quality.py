import csv
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path

# ==========================================
# PROJECT ALPHA
# MODULE: MOEX M5 ARCHIVE QUALITY
# VERSION: 0.2
# MODE: READ ONLY
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "TradingRobotData"

M1_FILE = DATA_DIR / "moex_sber_m1.csv"
M5_FILE = DATA_DIR / "moex_sber_m5.csv"

M1_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
M5_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

TOLERANCE = 1e-7


def parse_number(value, field):
    try:
        number = float(value)
        if not math.isfinite(number):
            raise ValueError()
        return number
    except (TypeError, ValueError):
        raise ValueError(f"Invalid numeric value in {field}: {value}")


def parse_integer(value, field):
    try:
        number = int(value)
        if str(number) != str(value).strip():
            raise ValueError()
        return number
    except (TypeError, ValueError):
        raise ValueError(f"Invalid integer in {field}: {value}")


def close_enough(a, b):
    return math.isclose(
        a,
        b,
        rel_tol=TOLERANCE,
        abs_tol=TOLERANCE
    )


def load_m1():
    print("\nReading M1 source archive...")

    if not M1_FILE.exists():
        raise FileNotFoundError(M1_FILE)

    groups = defaultdict(list)
    errors = 0
    previous_time = None
    total = 0

    with M1_FILE.open("r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file, delimiter=";")

        required = {
            "open", "close", "high", "low",
            "value", "volume", "begin", "end"
        }

        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError(f"Unexpected M1 columns: {reader.fieldnames}")

        for line_number, row in enumerate(reader, start=2):
            total += 1

            try:
                candle_time = datetime.strptime(
                    row["begin"], M1_TIME_FORMAT
                )
                end_time = datetime.strptime(
                    row["end"], M1_TIME_FORMAT
                )

                open_price = parse_number(row["open"], "open")
                close_price = parse_number(row["close"], "close")
                high_price = parse_number(row["high"], "high")
                low_price = parse_number(row["low"], "low")
                value = parse_number(row["value"], "value")
                volume = parse_integer(row["volume"], "volume")

                if volume < 0 or value < 0:
                    raise ValueError("Negative volume or value")

                if high_price < max(open_price, close_price, low_price):
                    raise ValueError("Invalid high")

                if low_price > min(open_price, close_price, high_price):
                    raise ValueError("Invalid low")

                if end_time < candle_time:
                    raise ValueError("End time precedes begin time")

                if previous_time is not None and candle_time <= previous_time:
                    raise ValueError("Duplicate or unordered M1 timestamp")

                previous_time = candle_time

                bucket_time = candle_time.replace(
                    minute=(candle_time.minute // 5) * 5,
                    second=0,
                    microsecond=0
                )

                groups[bucket_time].append({
                    "time": candle_time,
                    "open": open_price,
                    "high": high_price,
                    "low": low_price,
                    "close": close_price,
                    "volume": volume,
                    "value": value
                })

            except Exception as error:
                errors += 1
                print(f"M1 line {line_number}: {error}")

    print(f"M1 records read: {total}")
    print(f"M1 buckets reconstructed: {len(groups)}")
    print(f"M1 errors: {errors}")

    return groups, total, errors


def load_m5():
    print("\nReading generated M5 archive...")

    if not M5_FILE.exists():
        raise FileNotFoundError(M5_FILE)

    records = []
    errors = 0
    previous_time = None
    seen = set()

    required = {
        "datetime", "symbol", "interval",
        "open", "high", "low", "close",
        "volume", "value", "m1_count",
        "first_m1", "last_m1"
    }

    with M5_FILE.open("r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file, delimiter=";")

        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError(f"Unexpected M5 columns: {reader.fieldnames}")

        for line_number, row in enumerate(reader, start=2):
            try:
                candle_time = datetime.strptime(
                    row["datetime"], M5_TIME_FORMAT
                )

                if row["symbol"] != "SBER":
                    raise ValueError("Unexpected symbol")

                if parse_integer(row["interval"], "interval") != 5:
                    raise ValueError("Unexpected interval")

                if candle_time.minute % 5 != 0 or candle_time.second != 0:
                    raise ValueError("M5 timestamp is not aligned to 5 minutes")

                if candle_time in seen:
                    raise ValueError("Duplicate M5 timestamp")

                if previous_time is not None and candle_time <= previous_time:
                    raise ValueError("M5 chronology violation")

                record = {
                    "time": candle_time,
                    "open": parse_number(row["open"], "open"),
                    "high": parse_number(row["high"], "high"),
                    "low": parse_number(row["low"], "low"),
                    "close": parse_number(row["close"], "close"),
                    "volume": parse_integer(row["volume"], "volume"),
                    "value": parse_number(row["value"], "value"),
                    "m1_count": parse_integer(row["m1_count"], "m1_count"),
                    "first_m1": datetime.strptime(
                        row["first_m1"], M1_TIME_FORMAT
                    ),
                    "last_m1": datetime.strptime(
                        row["last_m1"], M1_TIME_FORMAT
                    )
                }

                if record["volume"] < 0 or record["value"] < 0:
                    raise ValueError("Negative volume or value")

                if record["high"] < max(
                    record["open"], record["close"], record["low"]
                ):
                    raise ValueError("Invalid high")

                if record["low"] > min(
                    record["open"], record["close"], record["high"]
                ):
                    raise ValueError("Invalid low")

                seen.add(candle_time)
                previous_time = candle_time
                records.append(record)

            except Exception as error:
                errors += 1
                print(f"M5 line {line_number}: {error}")

    print(f"M5 records read: {len(records)}")
    print(f"M5 errors: {errors}")

    return records, errors


def compare_archives(groups, m5_records):
    print("\nComparing M5 candles with original M1 data...")

    errors = 0
    warnings = 0
    compared = 0

    m5_by_time = {record["time"]: record for record in m5_records}

    missing = set(groups) - set(m5_by_time)
    extra = set(m5_by_time) - set(groups)

    if missing:
        errors += len(missing)
        print(f"M5 buckets missing from output: {len(missing)}")

    if extra:
        errors += len(extra)
        print(f"M5 buckets without M1 source: {len(extra)}")

    for bucket_time, candles in groups.items():
        actual = m5_by_time.get(bucket_time)

        if actual is None:
            continue

        compared += 1

        expected = {
            "open": candles[0]["open"],
            "high": max(c["high"] for c in candles),
            "low": min(c["low"] for c in candles),
            "close": candles[-1]["close"],
            "volume": sum(c["volume"] for c in candles),
            "value": sum(c["value"] for c in candles),
            "m1_count": len(candles),
            "first_m1": candles[0]["time"],
            "last_m1": candles[-1]["time"]
        }

        for field in ("open", "high", "low", "close", "value"):
            if not close_enough(actual[field], expected[field]):
                errors += 1
                print(
                    f"{bucket_time} — {field} mismatch: "
                    f"M5={actual[field]}, expected={expected[field]}"
                )

        for field in ("volume", "m1_count"):
            if actual[field] != expected[field]:
                errors += 1
                print(
                    f"{bucket_time} — {field} mismatch: "
                    f"M5={actual[field]}, expected={expected[field]}"
                )

        for field in ("first_m1", "last_m1"):
            if actual[field] != expected[field]:
                errors += 1
                print(
                    f"{bucket_time} — {field} mismatch: "
                    f"M5={actual[field]}, expected={expected[field]}"
                )

        if len(candles) < 5:
            warnings += 1

    print(f"Buckets compared: {compared}")
    print(f"Buckets with fewer than 5 M1 rows: {warnings}")
    print(f"Comparison errors: {errors}")

    return errors, warnings


def main():
    print("=" * 70)
    print("PROJECT ALPHA — MOEX M5 ARCHIVE QUALITY CHECK")
    print("=" * 70)
    print("Project root:", PROJECT_ROOT)
    print("M1 source:", M1_FILE)
    print("M5 archive:", M5_FILE)

    groups, m1_count, m1_errors = load_m1()
    m5_records, m5_errors = load_m5()

    comparison_errors, partial_buckets = compare_archives(
        groups, m5_records
    )

    total_errors = m1_errors + m5_errors + comparison_errors

    print("\n" + "=" * 70)
    print("FINAL M5 ARCHIVE QUALITY REPORT")
    print("=" * 70)

    print(f"M1 source records: {m1_count}")
    print(f"M1 reconstructed buckets: {len(groups)}")
    print(f"M5 output records: {len(m5_records)}")

    if m5_records:
        print(f"First M5: {m5_records[0]['time']}")
        print(f"Last M5: {m5_records[-1]['time']}")

        total_volume = sum(r["volume"] for r in m5_records)
        total_value = sum(r["value"] for r in m5_records)

        print(f"Total M5 volume: {total_volume}")
        print(f"Total M5 value: {total_value:.2f}")

    print(f"Partial M5 buckets: {partial_buckets}")
    print(f"Total errors: {total_errors}")

    print("\n--- RESULT ---")

    passed = total_errors == 0 and len(groups) == len(m5_records)

    if passed:
        print("STATUS: M5 ARCHIVE VALIDATION PASSED")
        print("All generated M5 candles match the original M1 archive.")
    else:
        print("STATUS: M5 ARCHIVE VALIDATION FAILED")
        print("Do not use this archive for indicator calculations yet.")

    print("\nOriginal M1 archive was not modified.")
    print("M5 archive was not modified.")
    print("=" * 70)

    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
