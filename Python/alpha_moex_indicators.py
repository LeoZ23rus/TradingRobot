import csv
import math
import os
from datetime import datetime

BASE_DIR = r"C:\New\TradingRobot\TradingRobotData"

INPUT_FILE = os.path.join(BASE_DIR, "moex_sber_m5.csv")
OUTPUT_FILE = os.path.join(
    BASE_DIR, "moex_sber_m5_indicators.csv"
)

EMA_FAST = 20
EMA_SLOW = 50
RSI_PERIOD = 14
ATR_PERIOD = 14
MOMENTUM_PERIOD = 10

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def ema_series(values, period):
    result = [None] * len(values)

    if len(values) < period:
        return result

    alpha = 2.0 / (period + 1)

    current = sum(values[:period]) / period
    result[period - 1] = current

    for i in range(period, len(values)):
        current = (
            values[i] * alpha
            + current * (1.0 - alpha)
        )
        result[i] = current

    return result


def rsi_series(closes, period):
    result = [None] * len(closes)

    if len(closes) <= period:
        return result

    gains = []
    losses = []

    for i in range(1, period + 1):
        change = closes[i] - closes[i - 1]
        gains.append(max(change, 0.0))
        losses.append(max(-change, 0.0))

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    def calculate_rsi(gain, loss):
        if gain == 0 and loss == 0:
            return 50.0
        if loss == 0:
            return 100.0
        if gain == 0:
            return 0.0

        rs = gain / loss
        return 100.0 - (100.0 / (1.0 + rs))

    result[period] = calculate_rsi(avg_gain, avg_loss)

    for i in range(period + 1, len(closes)):
        change = closes[i] - closes[i - 1]

        gain = max(change, 0.0)
        loss = max(-change, 0.0)

        avg_gain = (
            avg_gain * (period - 1) + gain
        ) / period

        avg_loss = (
            avg_loss * (period - 1) + loss
        ) / period

        result[i] = calculate_rsi(avg_gain, avg_loss)

    return result


def atr_series(highs, lows, closes, period):
    result = [None] * len(closes)

    if len(closes) <= period:
        return result

    true_ranges = []

    for i in range(len(closes)):
        if i == 0:
            true_range = highs[i] - lows[i]
        else:
            true_range = max(
                highs[i] - lows[i],
                abs(highs[i] - closes[i - 1]),
                abs(lows[i] - closes[i - 1])
            )

        true_ranges.append(true_range)

    current_atr = sum(true_ranges[1:period + 1]) / period
    result[period] = current_atr

    for i in range(period + 1, len(closes)):
        current_atr = (
            current_atr * (period - 1)
            + true_ranges[i]
        ) / period

        result[i] = current_atr

    return result


def momentum_series(closes, period):
    result = [None] * len(closes)

    for i in range(period, len(closes)):
        result[i] = closes[i] - closes[i - period]

    return result


def fmt(value):
    if value is None:
        return ""

    return f"{value:.8f}"


def main():
    print("=" * 70)
    print("PROJECT ALPHA — TECHNICAL INDICATORS ENGINE")
    print("=" * 70)

    if not os.path.exists(INPUT_FILE):
        raise FileNotFoundError(INPUT_FILE)

    if os.path.exists(OUTPUT_FILE):
        raise FileExistsError(
            "Output already exists. It will not be overwritten:\n"
            + OUTPUT_FILE
        )

    rows = []

    print("\nReading validated M5 archive...")

    with open(
        INPUT_FILE,
        "r",
        newline="",
        encoding="utf-8-sig"
    ) as file:

        reader = csv.DictReader(file, delimiter=";")

        required = {
            "datetime", "symbol", "interval",
            "open", "high", "low", "close",
            "volume", "value"
        }

        if not reader.fieldnames or not required.issubset(
            reader.fieldnames
        ):
            raise ValueError(
                f"Unexpected columns: {reader.fieldnames}"
            )

        previous_time = None

        for line_number, row in enumerate(reader, start=2):
            try:
                timestamp = datetime.strptime(
                    row["datetime"], TIME_FORMAT
                )

                if row["symbol"] != "SBER":
                    raise ValueError("Unexpected symbol")

                if int(row["interval"]) != 5:
                    raise ValueError("Unexpected interval")

                if previous_time is not None:
                    if timestamp <= previous_time:
                        raise ValueError(
                            "Duplicate or unordered timestamp"
                        )

                previous_time = timestamp

                candle = {
                    "datetime": row["datetime"],
                    "symbol": row["symbol"],
                    "interval": row["interval"],
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": int(row["volume"]),
                    "value": float(row["value"]),
                    "m1_count": row.get("m1_count", ""),
                    "first_m1": row.get("first_m1", ""),
                    "last_m1": row.get("last_m1", "")
                }

                numbers = [
                    candle["open"],
                    candle["high"],
                    candle["low"],
                    candle["close"],
                    candle["value"]
                ]

                if not all(math.isfinite(x) for x in numbers):
                    raise ValueError("Non-finite numeric value")

                if candle["high"] < max(
                    candle["open"],
                    candle["close"],
                    candle["low"]
                ):
                    raise ValueError("Invalid high")

                if candle["low"] > min(
                    candle["open"],
                    candle["close"],
                    candle["high"]
                ):
                    raise ValueError("Invalid low")

                if candle["volume"] < 0 or candle["value"] < 0:
                    raise ValueError("Negative volume or value")

                rows.append(candle)

            except Exception as error:
                raise ValueError(
                    f"Input error at line {line_number}: {error}"
                ) from error

    if not rows:
        raise ValueError("M5 archive is empty")

    print(f"M5 records loaded: {len(rows)}")

    opens = [r["open"] for r in rows]
    highs = [r["high"] for r in rows]
    lows = [r["low"] for r in rows]
    closes = [r["close"] for r in rows]

    print("\nCalculating indicators...")

    ema20 = ema_series(closes, EMA_FAST)
    ema50 = ema_series(closes, EMA_SLOW)

    rsi14 = rsi_series(closes, RSI_PERIOD)
    atr14 = atr_series(highs, lows, closes, ATR_PERIOD)

    momentum10 = momentum_series(
        closes, MOMENTUM_PERIOD
    )

    output_fields = [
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
        "last_m1",
        "ema20",
        "ema50",
        "rsi14",
        "atr14",
        "momentum10"
    ]

    temp_file = OUTPUT_FILE + ".tmp"

    print("\nWriting indicator archive...")

    try:
        with open(
            temp_file,
            "w",
            newline="",
            encoding="utf-8"
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=output_fields,
                delimiter=";"
            )

            writer.writeheader()

            for i, candle in enumerate(rows):
                output_row = dict(candle)

                output_row["ema20"] = fmt(ema20[i])
                output_row["ema50"] = fmt(ema50[i])
                output_row["rsi14"] = fmt(rsi14[i])
                output_row["atr14"] = fmt(atr14[i])
                output_row["momentum10"] = fmt(momentum10[i])

                writer.writerow(output_row)

        if os.path.exists(OUTPUT_FILE):
            raise FileExistsError(OUTPUT_FILE)

        os.replace(temp_file, OUTPUT_FILE)

    except Exception:
        if os.path.exists(temp_file):
            print(
                "\nTemporary file retained for inspection:",
                temp_file
            )
        raise

    valid_ema20 = sum(x is not None for x in ema20)
    valid_ema50 = sum(x is not None for x in ema50)
    valid_rsi = sum(x is not None for x in rsi14)
    valid_atr = sum(x is not None for x in atr14)
    valid_momentum = sum(x is not None for x in momentum10)

    print("\n--- INDICATOR SUMMARY ---")
    print(f"EMA 20 valid: {valid_ema20}")
    print(f"EMA 50 valid: {valid_ema50}")
    print(f"RSI 14 valid: {valid_rsi}")
    print(f"ATR 14 valid: {valid_atr}")
    print(f"Momentum 10 valid: {valid_momentum}")

    print("\n--- LAST CANDLE ---")

    last = len(rows) - 1

    print(f"Datetime: {rows[last]['datetime']}")
    print(f"Close: {closes[last]:.4f}")
    print(f"EMA 20: {ema20[last]:.8f}")
    print(f"EMA 50: {ema50[last]:.8f}")
    print(f"RSI 14: {rsi14[last]:.8f}")
    print(f"ATR 14: {atr14[last]:.8f}")
    print(f"Momentum 10: {momentum10[last]:.8f}")

    print("\n--- OUTPUT ---")
    print(f"File: {OUTPUT_FILE}")
    print(f"Records: {len(rows)}")
    print(f"File size: {os.path.getsize(OUTPUT_FILE)} bytes")

    print("\nSTATUS: INDICATORS CALCULATED")
    print("Source M5 archive was not modified.")
    print("No synthetic candles were created.")
    print("No trading signals or orders were generated.")
    print("=" * 70)


if __name__ == "__main__":
    main()