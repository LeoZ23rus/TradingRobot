import csv
import math
from pathlib import Path
from collections import Counter
from itertools import zip_longest

# ============================================================
# PROJECT ALPHA — STRATEGY QUALITY CHECK
# Version: 0.1
# MODE: READ ONLY — NO ORDERS
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "TradingRobotData"

SOURCE_FILE = DATA_DIR / "moex_sber_m5_indicators.csv"
STRATEGY_FILE = DATA_DIR / "moex_sber_m5_strategy.csv"

STRATEGY_VERSION = "0.1"
MIN_ATR_PCT = 0.01
MAX_ATR_PCT = 0.15
ATR_TOLERANCE = 0.0000000051

REQUIRED_SOURCE_COLUMNS = [
    "datetime", "symbol", "interval",
    "open", "high", "low", "close", "volume",
    "ema20", "ema50", "rsi14", "atr14", "momentum10",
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

ALLOWED_SIGNALS = {"BUY", "SELL", "NO_SIGNAL"}


def parse_number(value, field):
    """Read a finite number. An empty indicator is None."""

    if value is None or value.strip() == "":
        return None

    try:
        number = float(value)
    except ValueError:
        raise ValueError(f"Invalid number in {field}: {value}")

    if not math.isfinite(number):
        raise ValueError(f"Non-finite number in {field}: {value}")

    return number


def independent_classification(row):
    """
    Independent implementation of strategy 0.1.
    Does not import or call alpha_moex_strategy.py.
    """

    ema20 = parse_number(row["ema20"], "ema20")
    ema50 = parse_number(row["ema50"], "ema50")
    momentum = parse_number(row["momentum10"], "momentum10")
    atr = parse_number(row["atr14"], "atr14")
    close = parse_number(row["close"], "close")

    # Trend
    if ema20 is None or ema50 is None:
        trend = "UNAVAILABLE"
    elif ema20 > ema50:
        trend = "UP"
    elif ema20 < ema50:
        trend = "DOWN"
    else:
        trend = "FLAT"

    # Momentum
    if momentum is None:
        momentum_state = "UNAVAILABLE"
    elif momentum > 0:
        momentum_state = "POSITIVE"
    elif momentum < 0:
        momentum_state = "NEGATIVE"
    else:
        momentum_state = "NEUTRAL"

    # Volatility
    if atr is None or close is None or close <= 0:
        atr_pct = None
        volatility_state = "UNAVAILABLE"
    else:
        atr_pct = atr / close * 100

        if atr_pct < MIN_ATR_PCT:
            volatility_state = "LOW"
        elif atr_pct > MAX_ATR_PCT:
            volatility_state = "HIGH"
        else:
            volatility_state = "NORMAL"

    # Signal
    signal = "NO_SIGNAL"

    if (
        trend == "UP"
        and momentum_state == "POSITIVE"
        and volatility_state == "NORMAL"
    ):
        signal = "BUY"
        reason = (
            "UPTREND_AND_POSITIVE_MOMENTUM_"
            "AND_NORMAL_VOLATILITY"
        )

    elif (
        trend == "DOWN"
        and momentum_state == "NEGATIVE"
        and volatility_state == "NORMAL"
    ):
        signal = "SELL"
        reason = (
            "DOWNTREND_AND_NEGATIVE_MOMENTUM_"
            "AND_NORMAL_VOLATILITY"
        )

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

        reason = "|".join(reasons) if reasons else (
            "ENTRY_CONDITIONS_NOT_MET"
        )

    return {
        "strategy_version": STRATEGY_VERSION,
        "trend": trend,
        "momentum_state": momentum_state,
        "atr_pct": atr_pct,
        "volatility_state": volatility_state,
        "signal": signal,
        "signal_reason": reason,
    }


def check_boundary_cases():
    """Test ATR threshold boundaries independently."""

    base = {
        "ema20": "101",
        "ema50": "100",
        "momentum10": "1",
        "close": "100",
        "atr14": "0.01",
    }

    cases = [
        ("below minimum", "0.0099", "LOW", "NO_SIGNAL"),
        ("exact minimum", "0.01", "NORMAL", "BUY"),
        ("exact maximum", "0.15", "NORMAL", "BUY"),
        ("above maximum", "0.1501", "HIGH", "NO_SIGNAL"),
    ]

    errors = 0

    for name, atr_value, expected_volatility, expected_signal in cases:
        row = dict(base)
        row["atr14"] = atr_value

        result = independent_classification(row)

        passed = (
            result["volatility_state"] == expected_volatility
            and result["signal"] == expected_signal
        )

        print(
            f"{name}: "
            f"{'PASS' if passed else 'FAIL'} "
            f"(volatility={result['volatility_state']}, "
            f"signal={result['signal']})"
        )

        if not passed:
            errors += 1

    return errors


def main():
    print("=" * 68)
    print("PROJECT ALPHA — STRATEGY QUALITY CHECK")
    print("=" * 68)

    if not SOURCE_FILE.exists():
        raise FileNotFoundError(SOURCE_FILE)

    if not STRATEGY_FILE.exists():
        raise FileNotFoundError(STRATEGY_FILE)

    total = 0
    source_mismatches = 0
    strategy_mismatches = 0
    invalid_signals = 0
    chronology_errors = 0
    input_errors = 0

    expected_counts = Counter()
    actual_counts = Counter()

    previous_datetime = None

    with SOURCE_FILE.open(
        "r", encoding="utf-8-sig", newline=""
    ) as source_file, STRATEGY_FILE.open(
        "r", encoding="utf-8-sig", newline=""
    ) as strategy_file:

        source_reader = csv.DictReader(source_file, delimiter=";")
        strategy_reader = csv.DictReader(strategy_file, delimiter=";")

        source_columns = source_reader.fieldnames or []
        strategy_columns = strategy_reader.fieldnames or []

        missing_source = [
            col for col in REQUIRED_SOURCE_COLUMNS
            if col not in source_columns
        ]

        missing_output = [
            col for col in EXTRA_COLUMNS
            if col not in strategy_columns
        ]

        if missing_source:
            raise ValueError(
                f"Source columns missing: {missing_source}"
            )

        if missing_output:
            raise ValueError(
                f"Strategy columns missing: {missing_output}"
            )

        expected_columns = source_columns + EXTRA_COLUMNS

        if strategy_columns != expected_columns:
            raise ValueError(
                "Strategy CSV columns do not match the expected "
                "source columns + strategy columns."
            )

        print("\n--- FILE STRUCTURE ---")
        print("Source columns: OK")
        print("Strategy columns: OK")

        for index, pair in enumerate(
            zip_longest(source_reader, strategy_reader),
            start=2
        ):
            source_row, output_row = pair

            if source_row is None or output_row is None:
                source_mismatches += 1
                if source_mismatches <= 5:
                    print(f"Record count mismatch near CSV row {index}")
                continue

            total += 1

            # Check that original input columns were copied unchanged.
            for field in source_columns:
                if source_row.get(field) != output_row.get(field):
                    source_mismatches += 1
                    if source_mismatches <= 5:
                        print(
                            f"Source mismatch row {index}, "
                            f"field {field}"
                        )

            # Check chronology.
            current_datetime = source_row["datetime"]

            if (
                previous_datetime is not None
                and current_datetime < previous_datetime
            ):
                chronology_errors += 1

            previous_datetime = current_datetime

            # Recalculate expected strategy result.
            try:
                expected = independent_classification(source_row)
            except (ValueError, KeyError) as error:
                input_errors += 1
                if input_errors <= 5:
                    print(f"Input error row {index}: {error}")
                continue

            expected_counts[expected["signal"]] += 1

            actual_signal = output_row.get("signal", "")
            actual_counts[actual_signal] += 1

            if actual_signal not in ALLOWED_SIGNALS:
                invalid_signals += 1

            # Compare categorical strategy fields.
            for field in (
                "strategy_version",
                "trend",
                "momentum_state",
                "volatility_state",
                "signal",
                "signal_reason",
            ):
                if output_row.get(field) != expected[field]:
                    strategy_mismatches += 1
                    if strategy_mismatches <= 10:
                        print(
                            f"Strategy mismatch row {index}, "
                            f"{field}: "
                            f"stored={output_row.get(field)!r}, "
                            f"expected={expected[field]!r}"
                        )

            # Compare ATR percentage.
            stored_atr_pct = output_row.get("atr_pct", "").strip()
            expected_atr_pct = expected["atr_pct"]

            if expected_atr_pct is None:
                if stored_atr_pct != "":
                    strategy_mismatches += 1
                    if strategy_mismatches <= 10:
                        print(
                            f"ATR% mismatch row {index}: "
                            "expected empty value"
                        )
            else:
                try:
                    actual_atr_pct = float(stored_atr_pct)

                    if (
                        not math.isfinite(actual_atr_pct)
                        or not math.isclose(
                            actual_atr_pct,
                            expected_atr_pct,
                            rel_tol=0,
                            abs_tol=ATR_TOLERANCE,
                        )
                    ):
                        strategy_mismatches += 1
                        if strategy_mismatches <= 10:
                            print(
                                f"ATR% mismatch row {index}: "
                                f"stored={actual_atr_pct}, "
                                f"expected={expected_atr_pct}"
                            )

                except (ValueError, TypeError):
                    strategy_mismatches += 1
                    if strategy_mismatches <= 10:
                        print(f"Invalid ATR% at row {index}")

    print("\n--- RECORD COUNTS ---")
    print("Records checked:", total)
    print("Source data mismatches:", source_mismatches)
    print("Strategy mismatches:", strategy_mismatches)
    print("Invalid signals:", invalid_signals)
    print("Chronology errors:", chronology_errors)
    print("Input errors:", input_errors)

    print("\n--- INDEPENDENT SIGNAL COUNTS ---")
    for signal in ("BUY", "SELL", "NO_SIGNAL"):
        print(f"{signal}: {expected_counts[signal]}")

    print("\n--- STORED SIGNAL COUNTS ---")
    for signal in ("BUY", "SELL", "NO_SIGNAL"):
        print(f"{signal}: {actual_counts[signal]}")

    print("\n--- ATR BOUNDARY TESTS ---")
    boundary_errors = check_boundary_cases()

    print("\n--- FINAL RESULT ---")

    total_errors = (
        source_mismatches
        + strategy_mismatches
        + invalid_signals
        + chronology_errors
        + input_errors
        + boundary_errors
    )

    print("Total errors:", total_errors)

    if total > 0 and total_errors == 0:
        print("STATUS: STRATEGY VALIDATION PASSED")
        print("Source data and strategy classifications match.")
    else:
        print("STATUS: STRATEGY VALIDATION FAILED")
        print("Investigation is required before backtesting.")

    print("\nBoth CSV files were read only.")
    print("No orders were sent.")
    print("=" * 68)


if __name__ == "__main__":
    main()