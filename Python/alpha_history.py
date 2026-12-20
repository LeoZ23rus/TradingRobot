
import csv
import math
from pathlib import Path
from datetime import datetime, timedelta
from collections import Counter

# ==========================================
# PROJECT ALPHA
# MODULE: HISTORICAL DATA ENGINE
# VERSION: 0.1
# SYMBOL: SBER
# TIMEFRAME: 5 MINUTES
# TARGET HISTORY: 90 CALENDAR DAYS
# MODE: READ ONLY
# ==========================================

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = BASE_DIR / "TradingRobotData" / "candles.csv"

EXPECTED_SYMBOL = "SBER"
EXPECTED_INTERVAL = 5
TARGET_HISTORY_DAYS = 90

REQUIRED_COLUMNS = {
    "datetime",
    "symbol",
    "interval",
    "open",
    "high",
    "low",
    "close",
    "volume"
}


def parse_number(value):
    """Преобразование числа с проверкой конечности."""

    if value is None or not value.strip():
        return None

    try:
        number = float(value.replace(",", "."))

        if not math.isfinite(number):
            return None

        return number

    except (ValueError, AttributeError):
        return None


def parse_datetime(value):
    """Проверка формата даты и времени."""

    return datetime.strptime(
        value.strip(),
        "%Y-%m-%d %H:%M:%S"
    )


def validate_ohlc(open_price, high, low, close):
    """Проверка логики OHLC."""

    problems = []

    if min(open_price, high, low, close) <= 0:
        problems.append("Цена должна быть положительной")

    if high < low:
        problems.append("HIGH ниже LOW")

    if high < max(open_price, close):
        problems.append("HIGH ниже OPEN или CLOSE")

    if low > min(open_price, close):
        problems.append("LOW выше OPEN или CLOSE")

    return problems


def main():

    print("=" * 60)
    print("PROJECT ALPHA — HISTORICAL DATA ENGINE v0.1")
    print("=" * 60)

    if not DATA_FILE.exists():
        print("\nОШИБКА: candles.csv не найден.")
        print(DATA_FILE)
        return

    rows = []
    errors = []
    warnings = []

    symbol_counter = Counter()

    invalid_ohlc = 0
    invalid_volume = 0
    invalid_interval = 0
    invalid_timestamps = 0

    try:
        with DATA_FILE.open(
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as file:

            reader = csv.DictReader(file, delimiter=";")

            if not REQUIRED_COLUMNS.issubset(
                reader.fieldnames or []
            ):
                print("\nОШИБКА: неверная структура CSV.")
                print("Найдены столбцы:", reader.fieldnames)
                print("Требуются:", sorted(REQUIRED_COLUMNS))
                return

            for line_number, row in enumerate(reader, start=2):

                try:
                    timestamp = parse_datetime(row["datetime"])

                    symbol = row["symbol"].strip()

                    if not symbol:
                        raise ValueError("Пустой символ")

                    symbol_counter[symbol] += 1

                    interval = parse_number(row["interval"])

                    if interval is None or interval != EXPECTED_INTERVAL:
                        invalid_interval += 1
                        errors.append(
                            f"Строка {line_number}: неверный интервал"
                        )
                        continue

                    open_price = parse_number(row["open"])
                    high = parse_number(row["high"])
                    low = parse_number(row["low"])
                    close = parse_number(row["close"])
                    volume = parse_number(row["volume"])

                    if any(value is None for value in [
                        open_price, high, low, close
                    ]):
                        raise ValueError("Некорректные OHLC")

                    if volume is None or volume < 0:
                        invalid_volume += 1
                        errors.append(
                            f"Строка {line_number}: некорректный Volume"
                        )
                        continue

                    if timestamp.minute % EXPECTED_INTERVAL != 0:
                        warnings.append(
                            f"Строка {line_number}: "
                            "время не соответствует границе 5 минут"
                        )

                    ohlc_problems = validate_ohlc(
                        open_price,
                        high,
                        low,
                        close
                    )

                    if ohlc_problems:
                        invalid_ohlc += 1
                        errors.append(
                            f"Строка {line_number}: "
                            + "; ".join(ohlc_problems)
                        )
                        continue

                    rows.append({
                        "time": timestamp,
                        "symbol": symbol,
                        "interval": int(interval),
                        "open": open_price,
                        "high": high,
                        "low": low,
                        "close": close,
                        "volume": volume,
                        "line": line_number
                    })

                except (ValueError, TypeError, KeyError) as error:
                    invalid_timestamps += 1
                    errors.append(
                        f"Строка {line_number}: {error}"
                    )

    except OSError as error:
        print("\nОШИБКА ЧТЕНИЯ:", error)
        return

    print(f"\nВсего корректных записей: {len(rows)}")
    print(f"Ошибок и отклонённых записей: {len(errors)}")
    print(f"Предупреждений: {len(warnings)}")
    print(f"Ошибок OHLC: {invalid_ohlc}")
    print(f"Ошибок Volume: {invalid_volume}")
    print(f"Ошибок интервала: {invalid_interval}")
    print(f"Ошибок даты/структуры: {invalid_timestamps}")

    if not rows:
        print("\nНет корректных свечей для анализа.")
        return

    # ======================================
    # SYMBOL CHECK
    # ======================================

    print("\n--- SYMBOL CHECK ---")

    for symbol, count in sorted(symbol_counter.items()):
        print(f"{symbol}: {count} записей")

    wrong_symbols = [
        symbol for symbol in symbol_counter
        if symbol != EXPECTED_SYMBOL
    ]

    # ======================================
    # CHRONOLOGY CHECK
    # ======================================

    duplicates = 0
    out_of_order = 0
    seen_timestamps = set()

    for i, row in enumerate(rows):

        timestamp = row["time"]

        if timestamp in seen_timestamps:
            duplicates += 1

        seen_timestamps.add(timestamp)

        if i > 0:
            previous = rows[i - 1]["time"]

            if timestamp < previous:
                out_of_order += 1

    print("\n--- CHRONOLOGY CHECK ---")
    print(f"Дублирующихся отметок: {duplicates}")
    print(f"Нарушений порядка: {out_of_order}")

    # ======================================
    # MARKET DATA
    # ======================================

    timestamps = [row["time"] for row in rows]
    closes = [row["close"] for row in rows]
    volumes = [row["volume"] for row in rows]

    first_time = min(timestamps)
    last_time = max(timestamps)

    actual_days = (
        last_time - first_time
    ).total_seconds() / 86400

    print("\n--- MARKET DATA ---")
    print(f"Инструмент: {EXPECTED_SYMBOL}")
    print(f"Первая свеча: {first_time}")
    print(f"Последняя свеча: {last_time}")
    print(f"Количество свечей: {len(rows)}")
    print(f"Первая цена Close: {closes[0]:.2f}")
    print(f"Последняя цена Close: {closes[-1]:.2f}")
    print(f"Минимальная цена Low: {min(r['low'] for r in rows):.2f}")
    print(f"Максимальная цена High: {max(r['high'] for r in rows):.2f}")

    # ======================================
    # HISTORY DEPTH
    # ======================================

    print("\n--- HISTORY DEPTH ---")
    print(f"Целевая глубина: {TARGET_HISTORY_DAYS} дней")
    print(f"Фактический диапазон: {actual_days:.2f} дней")

    expected_start = last_time - timedelta(
        days=TARGET_HISTORY_DAYS
    )

    if first_time > expected_start:
        missing_days = (
            first_time - expected_start
        ).total_seconds() / 86400

        print("СТАТУС: ИСТОРИЯ КОРОЧЕ ЦЕЛЕВЫХ 90 ДНЕЙ")
        print(
            f"До целевого начала не хватает примерно "
            f"{missing_days:.1f} календарных дней."
        )
    else:
        print("СТАТУС: ВРЕМЕННОЙ ДИАПАЗОН НЕ МЕНЬШЕ 90 ДНЕЙ")

    # ======================================
    # TIME GAPS
    # ======================================

    intervals = []

    sorted_times = sorted(set(timestamps))

    for i in range(1, len(sorted_times)):
        difference = (
            sorted_times[i] - sorted_times[i - 1]
        ).total_seconds() / 60

        intervals.append(difference)

    large_gaps = [
        value for value in intervals
        if value > EXPECTED_INTERVAL
    ]

    print("\n--- TIME GAP ANALYSIS ---")
    print(f"Промежутков между свечами: {len(intervals)}")
    print(f"Промежутков больше 5 минут: {len(large_gaps)}")

    if intervals:
        print(f"Минимальный интервал: {min(intervals):.1f} мин.")
        print(f"Максимальный интервал: {max(intervals):.1f} мин.")

    if large_gaps:
        print(
            "Примечание: разрывы могут быть связаны "
            "с торговыми перерывами, выходными или отсутствием сделок."
        )

    # ======================================
    # VOLUME ANALYSIS
    # ======================================

    print("\n--- VOLUME ANALYSIS ---")
    print(f"Общий объём: {sum(volumes):.0f}")
    print(f"Средний объём свечи: {sum(volumes) / len(volumes):.2f}")
    print(f"Максимальный объём свечи: {max(volumes):.0f}")
    print(f"Свечей с нулевым объёмом: {sum(v == 0 for v in volumes)}")

    # ======================================
    # WARNINGS
    # ======================================

    if wrong_symbols:
        print("\nВНИМАНИЕ: обнаружены другие инструменты:")
        for symbol in sorted(wrong_symbols):
            print(symbol)

    if warnings:
        print("\n--- FIRST WARNINGS ---")
        for warning in warnings[:10]:
            print(warning)

    if errors:
        print("\n--- FIRST DATA ERRORS ---")
        for error in errors[:10]:
            print(error)

    # ======================================
    # FINAL STATUS
    # ======================================

    print("\n" + "=" * 60)

    if errors or duplicates or out_of_order or wrong_symbols:
        print("STATUS: DATA QUALITY ISSUES FOUND")
    else:
        print("STATUS: BASIC DATA CHECK PASSED")

    print("Исходный candles.csv не изменялся.")
    print("Торговые операции не выполнялись.")
    print("=" * 60)


if __name__ == "__main__":
    main()