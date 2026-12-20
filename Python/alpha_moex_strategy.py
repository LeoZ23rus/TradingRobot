import csv
import math
from pathlib import Path


# ============================================================
# PROJECT ALPHA — STRATEGY ENGINE
# Version: 0.1
# Mode: ANALYSIS ONLY — NO ORDERS
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "TradingRobotData"

INPUT_FILE = DATA_DIR / "moex_sber_m5_indicators.csv"
OUTPUT_FILE = DATA_DIR / "moex_sber_m5_strategy.csv"

STRATEGY_VERSION = "0.1"

# Preliminary volatility limits.
# These values must be evaluated during backtesting.
MIN_ATR_PCT = 0.01
MAX_ATR_PCT = 0.15

REQUIRED_COLUMNS = [
    "datetime",
    "symbol",
    "interval",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "ema20",
    "ema50",
    "rsi14",
    "atr14",
    "momentum10",
]

EXTRA_COLUMNS = [
    "strategy_version",
    "trend",
    "momentum_state",
    "atr_pct",
    "volatility_state",
    "signal",
    "signal_reason",
]


def parse_number(value):
    """Convert a CSV value to float. Empty values become None."""
    if value is None or value.strip() == "":
        return None

    number = float(value)

    if not math.isfinite(number):
        raise ValueError(f"Non-finite numeric value: {value}")

    return number


def classify_row(row):
    """Classify trend, momentum and volatility without placing orders."""

    ema20 = parse_number(row["ema20"])
    ema50 = parse_number(row["ema50"])
    momentum = parse_number(row["momentum10"])
    atr = parse_number(row["atr14"])
    close = parse_number(row["close"])

    # Trend classification
    if ema20 is None or ema50 is None:
        trend = "UNAVAILABLE"
    elif ema20 > ema50:
        trend = "UP"
    elif ema20 < ema50:
        trend = "DOWN"
    else:
        trend = "FLAT"

    # Momentum classification
    if momentum is None:
        momentum_state = "UNAVAILABLE"
    elif momentum > 0:
        momentum_state = "POSITIVE"
    elif momentum < 0:
        momentum_state = "NEGATIVE"
    else:
        momentum_state = "NEUTRAL"

    # Relative volatility: ATR as a percentage of close
    if atr is None or close is None or close <= 0:
        atr_pct = None
        volatility_state = "UNAVAILABLE"
    else:
        atr_pct = (atr / close) * 100

        if atr_pct < MIN_ATR_PCT:
            volatility_state = "LOW"
        elif atr_pct > MAX_ATR_PCT:
            volatility_state = "HIGH"
        else:
            volatility_state = "NORMAL"

    # Signal generation
    signal = "NO_SIGNAL"

    if (
        trend == "UP"
        and momentum_state == "POSITIVE"
        and volatility_state == "NORMAL"
    ):
        signal = "BUY"
        reason = "UPTREND_AND_POSITIVE_MOMENTUM_AND_NORMAL_VOLATILITY"

    elif (
        trend == "DOWN"
        and momentum_state == "NEGATIVE"
        and volatility_state == "NORMAL"
    ):
        signal = "SELL"
        reason = "DOWNTREND_AND_NEGATIVE_MOMENTUM_AND_NORMAL_VOLATILITY"

    else:
        reasons = []

        if trend == "UNAVAILABLE":
            reasons.append("TREND_DATA_UNAVAILABLE")
        elif trend == "FLAT":
            reasons.append("NO_CLEAR_TREND")

        if momentum_state == "UNAVAILABLE":
            reasons.append("MOMENTUM_DATA_UNAVAILABLE")
        elif momentum_state == "NEUTRAL":
            reasons.append("NEUTRAL_MOMENTUM")

        if volatility_state == "UNAVAILABLE":
            reasons.append("VOLATILITY_DATA_UNAVAILABLE")
        elif volatility_state == "LOW":
            reasons.append("VOLATILITY_TOO_LOW")
        elif volatility_state == "HIGH":
            reasons.append("VOLATILITY_TOO_HIGH")

        if trend == "UP" and momentum_state == "NEGATIVE":
            reasons.append("MOMENTUM_CONFLICTS_WITH_UPTREND")

        if trend == "DOWN" and momentum_state == "POSITIVE":
            reasons.append("MOMENTUM_CONFLICTS_WITH_DOWNTREND")

        reason = "|".join(reasons) if reasons else "ENTRY_CONDITIONS_NOT_MET"

    return {
        "strategy_version": STRATEGY_VERSION,
        "trend": trend,
        "momentum_state": momentum_state,
        "atr_pct": "" if atr_pct is None else f"{atr_pct:.8f}",
        "volatility_state": volatility_state,
        "signal": signal,
        "signal_reason": reason,
    }


def main():
    print("=" * 65)
    print("PROJECT ALPHA — STRATEGY ENGINE")
    print("=" * 65)

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Input file not found: {INPUT_FILE}"
        )

    if OUTPUT_FILE.exists():
        raise FileExistsError(
            "Output file already exists. It will not be overwritten:\n"
            f"{OUTPUT_FILE}"
        )

    temp_file = OUTPUT_FILE.with_suffix(".csv.tmp")

    if temp_file.exists():
        raise FileExistsError(
            f"Temporary file already exists: {temp_file}"
        )

    with INPUT_FILE.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as source:
        reader = csv.DictReader(source, delimiter=";")

        if reader.fieldnames is None:
            raise ValueError("Input CSV has no header.")

        missing = [
            column for column in REQUIRED_COLUMNS
            if column not in reader.fieldnames
        ]

        if missing:
            raise ValueError(
                f"Required columns are missing: {missing}"
            )

        output_columns = reader.fieldnames + EXTRA_COLUMNS

        total = 0
        buy_count = 0
        sell_count = 0
        no_signal_count = 0
        previous_datetime = None

        try:
            with temp_file.open(
                "x",
                encoding="utf-8-sig",
                newline=""
            ) as target:
                writer = csv.DictWriter(
                    target,
                    fieldnames=output_columns,
                    delimiter=";",
                    extrasaction="ignore"
                )

                writer.writeheader()

                for row in reader:
                    total += 1

                    current_datetime = row["datetime"]

                    if (
                        previous_datetime is not None
                        and current_datetime < previous_datetime
                    ):
                        raise ValueError(
                            "Input data is not chronological at row "
                            f"{total}: {current_datetime}"
                        )

                    previous_datetime = current_datetime

                    result = classify_row(row)
                    row.update(result)

                    writer.writerow(row)

                    if result["signal"] == "BUY":
                        buy_count += 1
                    elif result["signal"] == "SELL":
                        sell_count += 1
                    else:
                        no_signal_count += 1

            if total == 0:
                raise ValueError("Input file contains no data rows.")

            # Rename without overwriting an existing output file.
            temp_file.rename(OUTPUT_FILE)

        except Exception:
            if temp_file.exists():
                temp_file.unlink()
            raise

    print()
    print("--- STRATEGY PARAMETERS ---")
    print(f"Version: {STRATEGY_VERSION}")
    print(f"Minimum ATR %: {MIN_ATR_PCT}")
    print(f"Maximum ATR %: {MAX_ATR_PCT}")
    print("Execution mode: ANALYSIS ONLY")

    print()
    print("--- PROCESSING RESULT ---")
    print(f"Input records: {total}")
    print(f"BUY signals: {buy_count}")
    print(f"SELL signals: {sell_count}")
    print(f"NO_SIGNAL records: {no_signal_count}")
    print(f"Total classified: {buy_count + sell_count + no_signal_count}")

    print()
    print("--- OUTPUT ---")
    print(OUTPUT_FILE)
    print()
    print("STATUS: STRATEGY ANALYSIS COMPLETED")
    print("No orders were sent.")
    print("=" * 65)


if __name__ == "__main__":
    main()