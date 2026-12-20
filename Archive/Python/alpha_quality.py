
import csv
from pathlib import Path
from datetime import datetime

# PROJECT ALPHA
# Data Quality Checker v0.1
# Только чтение. Исходный CSV не изменяется.

DATA_FILE = Path(
    r"C:\New\TradingRobot\TradingRobotData\quotes.csv"
)

EXPECTED_INTERVAL = 5


def main():
    print("=" * 50)
    print("PROJECT ALPHA — DATA QUALITY CHECKER v0.1")
    print("=" * 50)

    if not DATA_FILE.exists():
        print("ОШИБКА: файл quotes.csv не найден.")
        return

    rows = []
    errors = []
    suspicious = []
    intervals = []
    duplicates = 0
    out_of_order = 0

    with DATA_FILE.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file, delimiter=";")

        required = {"datetime", "symbol", "last", "bid", "ask"}

        if not required.issubset(reader.fieldnames or []):
            print("ОШИБКА: неверные столбцы CSV.")
            print("Найдены:", reader.fieldnames)
            return

        for line_number, row in enumerate(reader, start=2):
            try:
                timestamp = datetime.strptime(
                    row["datetime"],
                    "%Y-%m-%d %H:%M:%S"
                )

                last = float(row["last"])
                bid = float(row["bid"])
                ask = float(row["ask"])

                if not all(map(
                    lambda value: value > 0 and value < float("inf"),
                    [last, bid, ask]
                )):
                    errors.append(
                        f"Строка {line_number}: некорректная цена"
                    )
                    continue

                if bid > ask:
                    suspicious.append(
                        f"Строка {line_number}: Bid выше Ask"
                    )

                if last < bid or last > ask:
                    suspicious.append(
                        f"Строка {line_number}: LAST вне диапазона Bid/Ask"
                    )

                rows.append({
                    "time": timestamp,
                    "symbol": row["symbol"],
                    "last": last,
                    "bid": bid,
                    "ask": ask
                })

            except (ValueError, TypeError, KeyError):
                errors.append(
                    f"Строка {line_number}: ошибка формата данных"
                )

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

    print(f"\nКорректно прочитано записей: {len(rows)}")
    print(f"Ошибок формата или цен: {len(errors)}")
    print(f"Подозрительных котировок: {len(suspicious)}")
    print(f"Повторных временных отметок: {duplicates}")
    print(f"Нарушений порядка времени: {out_of_order}")

    if rows:
        prices = [row["last"] for row in rows]

        print(f"\nИнструмент: {rows[-1]['symbol']}")
        print(f"Первая запись: {rows[0]['time']}")
        print(f"Последняя запись: {rows[-1]['time']}")
        print(f"Минимальная LAST: {min(prices):.2f}")
        print(f"Максимальная LAST: {max(prices):.2f}")
        print(f"Последняя LAST: {prices[-1]:.2f}")

    if intervals:
        average = sum(intervals) / len(intervals)
        gaps = [
            value for value in intervals
            if value > EXPECTED_INTERVAL + 1
        ]

        print(f"\nСредний интервал: {average:.2f} сек.")
        print(f"Интервалов больше 6 секунд: {len(gaps)}")

        if gaps:
            print("Примеры больших интервалов:")
            for gap in gaps[:5]:
                print(f"  {gap:.0f} секунд")

    if errors:
        print("\nПервые ошибки:")
        for item in errors[:5]:
            print(" ", item)

    if suspicious:
        print("\nПримеры подозрительных котировок:")
        for item in suspicious[:10]:
            print(" ", item)

    print("\n" + "=" * 50)
    print("ПРОВЕРКА ЗАВЕРШЕНА")
    print("Исходный CSV не изменялся.")
    print("Торговые операции не выполнялись.")
    print("=" * 50)


if __name__ == "__main__":
    main()