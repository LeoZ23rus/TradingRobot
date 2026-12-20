import csv
import math
import os

BASE = r"C:\New\TradingRobot\TradingRobotData"

SOURCE = os.path.join(BASE, "moex_sber_m5.csv")
RESULT = os.path.join(BASE, "moex_sber_m5_indicators.csv")

TOL = 1e-7


def read_csv(path):
    with open(path, "r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=";"))


def ema(values, period):
    result = [None] * len(values)

    if len(values) < period:
        return result

    current = sum(values[:period]) / period
    result[period - 1] = current
    alpha = 2.0 / (period + 1)

    for i in range(period, len(values)):
        current = values[i] * alpha + current * (1 - alpha)
        result[i] = current

    return result


def rsi(values, period):
    result = [None] * len(values)

    if len(values) <= period:
        return result

    changes = [
        values[i] - values[i - 1]
        for i in range(1, len(values))
    ]

    gains = [max(x, 0.0) for x in changes]
    losses = [max(-x, 0.0) for x in changes]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    def calculate(gain, loss):
        if gain == 0 and loss == 0:
            return 50.0
        if loss == 0:
            return 100.0
        if gain == 0:
            return 0.0

        rs = gain / loss
        return 100.0 - 100.0 / (1.0 + rs)

    result[period] = calculate(avg_gain, avg_loss)

    for i in range(period + 1, len(values)):
        j = i - 1

        avg_gain = (
            avg_gain * (period - 1) + gains[j]
        ) / period

        avg_loss = (
            avg_loss * (period - 1) + losses[j]
        ) / period

        result[i] = calculate(avg_gain, avg_loss)

    return result


def atr(highs, lows, closes, period):
    result = [None] * len(closes)

    if len(closes) <= period:
        return result

    tr = []

    for i in range(len(closes)):
        if i == 0:
            current = highs[i] - lows[i]
        else:
            current = max(
                highs[i] - lows[i],
                abs(highs[i] - closes[i - 1]),
                abs(lows[i] - closes[i - 1])
            )

        tr.append(current)

    current_atr = sum(tr[1:period + 1]) / period
    result[period] = current_atr

    for i in range(period + 1, len(closes)):
        current_atr = (
            current_atr * (period - 1) + tr[i]
        ) / period

        result[i] = current_atr

    return result


def momentum(values, period):
    result = [None] * len(values)

    for i in range(period, len(values)):
        result[i] = values[i] - values[i - period]

    return result


def compare_indicator(name, stored, calculated):
    errors = 0
    valid = 0
    empty = 0

    for i, (raw, expected) in enumerate(
        zip(stored, calculated)
    ):
        raw = raw.strip()

        if expected is None:
            if raw == "":
                empty += 1
            else:
                errors += 1
            continue

        if raw == "":
            errors += 1
            continue

        try:
            actual = float(raw)
        except ValueError:
            errors += 1
            continue

        if not math.isclose(
            actual,
            expected,
            rel_tol=0,
            abs_tol=TOL
        ):
            errors += 1
            if errors <= 3:
                print(
                    f"{name} mismatch at row {i + 2}: "
                    f"stored={actual}, expected={expected}"
                )
        else:
            valid += 1

    print(
        f"{name}: valid={valid}, "
        f"empty={empty}, errors={errors}"
    )

    return errors


def main():
    print("=" * 65)
    print("PROJECT ALPHA — INDEPENDENT INDICATOR RECALCULATION")
    print("=" * 65)

    source = read_csv(SOURCE)
    output = read_csv(RESULT)

    print(f"\nSource M5 records: {len(source)}")
    print(f"Indicator records: {len(output)}")

    if len(source) != len(output):
        raise ValueError("Record counts differ")

    errors = 0

    text_fields = ["datetime", "symbol", "interval"]
    numeric_fields = [
        "open", "high", "low", "close", "value"
    ]
    integer_fields = ["volume"]

    print("\n--- SOURCE DATA COMPARISON ---")

    source_errors = 0

    for i, (a, b) in enumerate(zip(source, output)):
        for field in text_fields:
            if a[field] != b[field]:
                source_errors += 1
                if source_errors <= 5:
                    print(
                        f"Text mismatch row {i + 2}: {field}"
                    )

        for field in numeric_fields:
            original = float(a[field])
            exported = float(b[field])

            if not math.isclose(
                original,
                exported,
                rel_tol=1e-12,
                abs_tol=1e-8
            ):
                source_errors += 1
                if source_errors <= 5:
                    print(
                        f"Numeric mismatch row {i + 2}: {field}"
                    )

        for field in integer_fields:
            if int(a[field]) != int(b[field]):
                source_errors += 1
                if source_errors <= 5:
                    print(
                        f"Integer mismatch row {i + 2}: {field}"
                    )

    print(f"Source data mismatches: {source_errors}")
    errors += source_errors

    closes = [float(r["close"]) for r in source]
    highs = [float(r["high"]) for r in source]
    lows = [float(r["low"]) for r in source]

    calculated = {
        "ema20": ema(closes, 20),
        "ema50": ema(closes, 50),
        "rsi14": rsi(closes, 14),
        "atr14": atr(highs, lows, closes, 14),
        "momentum10": momentum(closes, 10)
    }

    print("\n--- MATHEMATICAL COMPARISON ---")

    for name, values in calculated.items():
        stored = [r[name] for r in output]
        errors += compare_indicator(name, stored, values)

    print("\n--- FINAL RESULT ---")
    print(f"Total mismatches: {errors}")

    if errors == 0:
        print("STATUS: MATHEMATICAL VALIDATION PASSED")
        print("Source data and all indicators match.")
    else:
        print("STATUS: MATHEMATICAL VALIDATION FAILED")

    print("=" * 65)


if __name__ == "__main__":
    main()