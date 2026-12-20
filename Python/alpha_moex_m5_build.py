import csv
import os
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

# ==========================================
# PROJECT ALPHA
# MODULE: MOEX M1 TO M5 ARCHIVE BUILDER
# VERSION: 0.1
# SYMBOL: SBER
# SOURCE: MOEX ISS M1 ARCHIVE
# MODE: READ SOURCE / CREATE NEW FILE
# ==========================================

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "TradingRobotData"

INPUT_FILE = DATA_DIR / "moex_sber_m1.csv"
OUTPUT_FILE = DATA_DIR / "moex_sber_m5.csv"
TEMP_FILE = DATA_DIR / "moex_sber_m5.csv.tmp"

EXPECTED_COLUMNS = [
    "open", "close", "high", "low",
    "value", "volume", "begin", "end"
]

OUTPUT_COLUMNS = [
    "datetime",
    "symbol",
    "interval",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "value",
    "m1_count",
    "first_m1",
    "last_m1"
]

SYMBOL = "SBER"
INTERVAL_MINUTES = 5


def parse_decimal(value, field_name):
    try:
        number = Decimal(value)

        if not number.is_finite():
            raise ValueError(f"Non-finite {field_name}")

        return number

    except (InvalidOperation, TypeError):
        raise ValueError(f"Invalid {field_name}: {value}")


def parse_datetime(value, field_name):
    try:
        return datetime.strptime(
            value,
            "%Y-%m-%d %H:%M:%S"
        )
    except (ValueError, TypeError):
        raise ValueError(f"Invalid {field_name}: {value}")


def format_decimal(value):
    return format(value, "f")


def get_bucket_time(timestamp):
    minute = (
        timestamp.minute // INTERVAL_MINUTES
    ) * INTERVAL_MINUTES

    return timestamp.replace(
        minute=minute,
        second=0,
        microsecond=0
    )


def validate_candle(o, h, l, c, volume, value):
    if min(o, h, l, c) <= 0:
        raise ValueError("Non-positive OHLC price")

    if h < max(o, c, l):
        raise ValueError("Invalid HIGH")

    if l > min(o, c, h):
        raise ValueError("Invalid LOW")

    if volume < 0:
        raise ValueError("Negative volume")

    if value < 0:
        raise ValueError("Negative value")


def load_m1_archive():
    buckets = defaultdict(list)

    total = 0
    previous_time = None
    seen_times = set()

    print("Reading MOEX M1 archive...")

    with INPUT_FILE.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(
            file,
            delimiter=";"
        )

        if reader.fieldnames != EXPECTED_COLUMNS:
            raise ValueError(
                f"Unexpected columns: {reader.fieldnames}"
            )

        for line_number, row in enumerate(reader, start=2):

            try:
                o = parse_decimal(row["open"], "open")
                c = parse_decimal(row["close"], "close")
                h = parse_decimal(row["high"], "high")
                l = parse_decimal(row["low"], "low")

                value = parse_decimal(
                    row["value"], "value"
                )

                volume = parse_decimal(
                    row["volume"], "volume"
                )

                begin = parse_datetime(
                    row["begin"], "begin"
                )

                end = parse_datetime(
                    row["end"], "end"
                )

                if begin.second != 0:
                    raise ValueError(
                        "M1 begin is not aligned to a minute"
                    )

                if end < begin:
                    raise ValueError(
                        "M1 end is earlier than begin"
                    )

                validate_candle(
                    o, h, l, c, volume, value
                )

                if begin in seen_times:
                    raise ValueError(
                        "Duplicate M1 timestamp"
                    )

                if (
                    previous_time is not None
                    and begin <= previous_time
                ):
                    raise ValueError(
                        "Chronology violation"
                    )

                seen_times.add(begin)
                previous_time = begin

                bucket_time = get_bucket_time(begin)

                buckets[bucket_time].append({
                    "time": begin,
                    "end": end,
                    "open": o,
                    "high": h,
                    "low": l,
                    "close": c,
                    "volume": volume,
                    "value": value
                })

                total += 1

            except Exception as error:
                raise ValueError(
                    f"Line {line_number}: {error}"
                ) from error

    if total == 0:
        raise ValueError("M1 archive is empty")

    print(f"M1 records loaded: {total}")
    print(f"M5 buckets formed: {len(buckets)}")

    return buckets, total


def build_m5(buckets):
    result = []

    for bucket_time in sorted(buckets):

        candles = sorted(
            buckets[bucket_time],
            key=lambda item: item["time"]
        )

        first = candles[0]
        last = candles[-1]

        m5 = {
            "datetime": bucket_time,
            "open": first["open"],
            "high": max(
                item["high"] for item in candles
            ),
            "low": min(
                item["low"] for item in candles
            ),
            "close": last["close"],
            "volume": sum(
                (item["volume"] for item in candles),
                Decimal("0")
            ),
            "value": sum(
                (item["value"] for item in candles),
                Decimal("0")
            ),
            "m1_count": len(candles),
            "first_m1": first["time"],
            "last_m1": last["time"]
        }

        validate_candle(
            m5["open"],
            m5["high"],
            m5["low"],
            m5["close"],
            m5["volume"],
            m5["value"]
        )

        result.append(m5)

    return result


def save_m5(rows):
    if OUTPUT_FILE.exists():
        raise FileExistsError(
            f"Output already exists: {OUTPUT_FILE}\n"
            "Existing file will not be overwritten."
        )

    if TEMP_FILE.exists():
        raise FileExistsError(
            f"Temporary file already exists: {TEMP_FILE}\n"
            "Inspect it before continuing."
        )

    try:
        with TEMP_FILE.open(
            "w",
            encoding="utf-8-sig",
            newline=""
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=OUTPUT_COLUMNS,
                delimiter=";"
            )

            writer.writeheader()

            for row in rows:
                writer.writerow({
                    "datetime": row["datetime"].strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                    "symbol": SYMBOL,
                    "interval": INTERVAL_MINUTES,
                    "open": format_decimal(row["open"]),
                    "high": format_decimal(row["high"]),
                    "low": format_decimal(row["low"]),
                    "close": format_decimal(row["close"]),
                    "volume": format_decimal(row["volume"]),
                    "value": format_decimal(row["value"]),
                    "m1_count": row["m1_count"],
                    "first_m1": row["first_m1"].strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                    "last_m1": row["last_m1"].strftime(
                        "%Y-%m-%d %H:%M:%S"
                    )
                })

            file.flush()
            os.fsync(file.fileno())

        os.replace(TEMP_FILE, OUTPUT_FILE)

    except Exception:
        if TEMP_FILE.exists():
            TEMP_FILE.unlink()
        raise


def main():
    print("=" * 65)
    print("PROJECT ALPHA — MOEX M1 TO M5 ARCHIVE BUILDER")
    print("=" * 65)

    if not INPUT_FILE.exists():
        print("ERROR: M1 archive not found:")
        print(INPUT_FILE)
        return

    try:
        buckets, m1_total = load_m1_archive()

        print("\nAggregating M1 into M5...")

        m5_rows = build_m5(buckets)

        if not m5_rows:
            raise ValueError("No M5 candles generated")

        save_m5(m5_rows)

        counts = [
            row["m1_count"] for row in m5_rows
        ]

        fewer_than_five = sum(
            count < 5 for count in counts
        )

        exactly_five = sum(
            count == 5 for count in counts
        )

        more_than_five = sum(
            count > 5 for count in counts
        )

        print("\n--- M5 ARCHIVE SUMMARY ---")
        print("Source M1 candles:", m1_total)
        print("Generated M5 candles:", len(m5_rows))
        print("First M5:", m5_rows[0]["datetime"])
        print("Last M5:", m5_rows[-1]["datetime"])

        print("\n--- SOURCE CANDLE COUNTS ---")
        print("Buckets with 5 M1 rows:", exactly_five)
        print("Buckets with fewer than 5:", fewer_than_five)
        print("Buckets with more than 5:", more_than_five)

        print("\n--- OUTPUT ---")
        print("File:", OUTPUT_FILE)
        print("File size:", OUTPUT_FILE.stat().st_size)

        print("\n--- RESULT ---")
        print("STATUS: M5 ARCHIVE CREATED")
        print("Original M1 archive was not modified.")
        print("QUIK candles.csv was not modified.")
        print("No synthetic candles were created.")
        print("No trading operations were performed.")

    except Exception as error:
        print("\nERROR:", error)
        print("M5 archive was not finalized.")
        return

    print("=" * 65)


if __name__ == "__main__":
    main()