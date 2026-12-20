
import urllib.request
import json

URL = (
    "https://iss.moex.com/iss/engines/stock/markets/shares/"
    "boards/TQBR/securities/SBER/candleborders.json"
)

print("=" * 60)
print("PROJECT ALPHA — MOEX ISS CONNECTION TEST")
print("=" * 60)

try:
    request = urllib.request.Request(
        URL,
        headers={"User-Agent": "PROJECT-ALPHA/1.0"}
    )

    with urllib.request.urlopen(request, timeout=20) as response:
        print("HTTP STATUS:", response.status)
        data = json.loads(response.read().decode("utf-8"))

    print("\nДОСТУПНЫЕ ГРАНИЦЫ СВЕЧЕЙ:")

    for key, value in data.items():
        print(f"\n{key}:")
        if isinstance(value, dict):
            print("Колонки:", value.get("columns"))
            for row in value.get("data", []):
                print(row)
        else:
            print(value)

    print("\nПРОВЕРКА ЗАВЕРШЕНА")

except Exception as error:
    print("\nОШИБКА ПОДКЛЮЧЕНИЯ:")
    print(type(error).__name__, error)

print("\nТорговые операции не выполнялись.")
