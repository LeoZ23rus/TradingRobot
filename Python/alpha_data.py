
import csv
import math
from pathlib import Path
from datetime import datetime

# ==========================================
# PROJECT ALPHA
# MODULE: PYTHON DATA ENGINE
# VERSION: 0.2
# MODE: READ ONLY
# ==========================================

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = BASE_DIR / "TradingRobotData" / "quotes.csv"

EXPECTED_INTERVAL = 5
GAP_THRESHOLD = EXPECTED_INTERVAL + 1
EXPECTED_SYMBOL = "SBER"


def parse_price(value):
    """Преобразование цены с проверкой."""

    if value is None or not value.strip():
        return None

    try:
        price = float(value.replace(",", "."))

        if not math.isfinite(price) or price <= 0:
            return None

        return price

    except (ValueError, AttributeError):
        return None


def main():

    print("=" * 55)
    print("PROJECT ALPHA — PYTHON DATA ENGINE v0.2")
    print("=" * 55)

    if not DATA_FILE.exists():
        print("ОШИБКА: файл quotes.csv не найден.")
        print(DATA_FILE)
        return

    rows = []
    errors = []
    incomplete_quotes = 0
    invalid_spreads = 0
    outside_quotes = 0
    other_symbols = set()

    try:
        with DATA_FILE.open(
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as file:

            reader = csv.DictReader(file, delimiter=";")

            required = {
                "datetime", "symbol", "last", "bid", "ask"
            }

            if not required.issubset(reader.fieldnames or []):
                print("ОШИБКА: неверные столбцы CSV.")
                print("Найдены:", reader.fieldnames)
                return

            for line_number, row in enumerate(reader, start=2):

                try:
                    timestamp = datetime.strptime(
                        row["datetime"].strip(),
                        "%Y-%m-%d %H:%M:%S"
                    )

                    symbol = row["symbol"].strip()

                    if not symbol:
                        raise ValueError("Пустой символ")

                    last = parse_price(row["last"])

                    if last is None:
                        raise ValueError("Некорректная LAST")

                    bid = parse_price(row["bid"])
                    ask = parse_price(row["ask"])

                    if bid is None or ask is None:
                        incomplete_quotes += 1

                    if bid is not None and ask is not None:

                        if bid > ask:
                            invalid_spreads += 1

                        if last < bid or last > ask:
                            outside_quotes += 1

                    if symbol != EXPECTED_SYMBOL:
                        other_symbols.add(symbol)

                    rows.append({
                        "time": timestamp,
                        "symbol": symbol,
                        "last": last,
                        "bid": bid,
                        "ask": ask
                    })

                except (ValueError, TypeError, KeyError) as error:
                    errors.append(
                        f"Строка {line_number}: {error}"
                    )

    except OSError as error:
        print("ОШИБКА ЧТЕНИЯ ФАЙЛА:", error)
        return

    print(f"\nПрочитано записей: {len(rows)}")
    print(f"Ошибок данных: {len(errors)}")
    print(f"Неполных Bid/Ask: {incomplete_quotes}")
    print(f"Bid выше Ask: {invalid_spreads}")
    print(f"LAST вне Bid/Ask: {outside_quotes}")

    if not rows:
        print("\nНет данных для анализа.")
        return

    prices = [row["last"] for row in rows]

    print("\n--- MARKET DATA ---")
    print(f"Инструмент: {rows[-1]['symbol']}")
    print(f"Первая запись: {rows[0]['time']}")
    print(f"Последняя запись: {rows[-1]['time']}")
    print(f"Первая LAST: {prices[0]:.2f}")
    print(f"Последняя LAST: {prices[-1]:.2f}")
    print(f"Минимальная LAST: {min(prices):.2f}")
    print(f"Максимальная LAST: {max(prices):.2f}")

    # ======================================
    # SPREAD ANALYSIS
    # ======================================

    spreads = [
        row["ask"] - row["bid"]
        for row in rows
        if row["bid"] is not None
        and row["ask"] is not None
        and row["bid"] <= row["ask"]
    ]

    print("\n--- SPREAD ANALYSIS ---")

    if spreads:
        print(f"Корректных спредов: {len(spreads)}")
        print(f"Средний спред: {sum(spreads) / len(spreads):.4f}")
        print(f"Минимальный спред: {min(spreads):.4f}")
        print(f"Максимальный спред: {max(spreads):.4f}")
    else:
        print("Нет данных для расчёта спреда.")

    # ======================================
    # TIME ANALYSIS
    # ======================================

    duplicates = 0
    out_of_order = 0
    intervals = []
    gaps = []

    for i in range(1, len(rows)):

        difference = (
            rows[i]["time"] - rows[i - 1]["time"]
        ).total_seconds()

        if difference == 0:
            duplicates += 1

        elif difference < 0:
            out_of_order += 1

        else:
            intervals.append(difference)

            if difference > GAP_THRESHOLD:
                gaps.append(difference)

    normal_intervals = [
        value for value in intervals
        if value <= GAP_THRESHOLD
    ]

    print("\n--- TIME ANALYSIS ---")
    print(f"Повторных отметок: {duplicates}")
    print(f"Нарушений порядка: {out_of_order}")
    print(f"Длительных интервалов: {len(gaps)}")

    if normal_intervals:
        average = sum(normal_intervals) / len(normal_intervals)
        print(f"Средний обычный интервал: {average:.2f} сек.")

    if gaps:
        print(f"Максимальный разрыв: {max(gaps):.0f} сек.")

    # ======================================
    # SYMBOL CHECK
    # ======================================

    print("\n--- SYMBOL CHECK ---")

    if other_symbols:
        print("ВНИМАНИЕ: обнаружены другие инструменты:")
        for symbol in sorted(other_symbols):
            print(symbol)
    else:
        print(f"Проверяемый инструмент: {EXPECTED_SYMBOL}")

    # ======================================
    # ERRORS
    # ======================================

    if errors:
        print("\n--- FIRST DATA ERRORS ---")

        for error in errors[:10]:
            print(error)

    # ======================================
    # FINAL STATUS
    # ======================================

    print("\n" + "=" * 55)
    print("DATA ENGINE v0.2 — ANALYSIS COMPLETED")
    print("Исходный CSV не изменялся.")
    print("Торговые операции не выполнялись.")
    print("=" * 55)


if __name__ == "__main__":
    main()