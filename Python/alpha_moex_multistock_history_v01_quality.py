from __future__ import annotations

import csv
import math
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

# ============================================================
# PROJECT ALPHA
# MODULE: MULTI-STOCK HISTORICAL ENGINE QUALITY AUDIT
# VERSION: 0.1
# MODE: READ ONLY / INDEPENDENT RE-CALCULATION
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BASE_OUTPUT = PROJECT_ROOT / "TradingRobotData" / "alpha_multistock_history_v01"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
M1_COLUMNS = ["open", "close", "high", "low", "value", "volume", "begin", "end"]
M5_COLUMNS = [
    "datetime", "symbol", "interval", "open", "high", "low", "close",
    "volume", "value", "m1_count", "first_m1", "last_m1", "bar_quality"
]
INDICATOR_COLUMNS = M5_COLUMNS + ["ema20", "ema50", "rsi14", "atr14", "momentum10"]
DEFAULT_SYMBOLS = ["GAZP", "LKOH", "SBER", "OZON", "T"]


def num(value: str, field: str) -> Decimal:
    try:
        d = Decimal(value)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError(f"invalid {field}: {value!r}") from exc
    if not d.is_finite():
        raise ValueError(f"non-finite {field}")
    return d


def dt(value: str) -> datetime:
    return datetime.strptime(value, TIME_FORMAT)


def read_csv(path: Path, required: list[str]) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(path)
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, delimiter=";")
        if reader.fieldnames != required:
            raise ValueError(f"Unexpected columns in {path.name}: {reader.fieldnames}")
        rows = list(reader)
    return rows


def expected_m5_from_m1(m1_rows: list[dict[str, str]], symbol: str) -> list[dict[str, str]]:
    buckets: dict[datetime, list[dict[str, str]]] = defaultdict(list)
    seen: set[datetime] = set()
    previous = None
    for line, row in enumerate(m1_rows, start=2):
        begin = dt(row["begin"])
        end = dt(row["end"])
        vals = {k: num(row[k], k) for k in ("open", "close", "high", "low", "value", "volume")}
        if min(vals[k] for k in ("open", "close", "high", "low")) <= 0:
            raise ValueError(f"{symbol} M1 line {line}: non-positive price")
        if vals["high"] < max(vals["open"], vals["close"], vals["low"]):
            raise ValueError(f"{symbol} M1 line {line}: invalid HIGH")
        if vals["low"] > min(vals["open"], vals["close"], vals["high"]):
            raise ValueError(f"{symbol} M1 line {line}: invalid LOW")
        if vals["value"] < 0 or vals["volume"] < 0 or end < begin:
            raise ValueError(f"{symbol} M1 line {line}: invalid value/volume/time")
        if begin in seen or (previous is not None and begin <= previous):
            raise ValueError(f"{symbol} M1 line {line}: duplicate or unordered timestamp")
        seen.add(begin)
        previous = begin
        bucket = begin.replace(minute=(begin.minute // 5) * 5, second=0, microsecond=0)
        buckets[bucket].append({**row, "_time": begin.strftime(TIME_FORMAT)})

    expected = []
    for bucket in sorted(buckets):
        rows = sorted(buckets[bucket], key=lambda x: x["_time"])
        times = [dt(row["_time"]) for row in rows]
        slots = [bucket + timedelta(minutes=i) for i in range(5)]
        complete = times == slots
        m5 = {
            "datetime": bucket.strftime(TIME_FORMAT),
            "symbol": symbol,
            "interval": "5",
            "open": rows[0]["open"],
            "high": str(max(num(r["high"], "high") for r in rows)),
            "low": str(min(num(r["low"], "low") for r in rows)),
            "close": rows[-1]["close"],
            "volume": str(sum((num(r["volume"], "volume") for r in rows), Decimal("0"))),
            "value": str(sum((num(r["value"], "value") for r in rows), Decimal("0"))),
            "m1_count": str(len(rows)),
            "first_m1": rows[0]["_time"],
            "last_m1": rows[-1]["_time"],
            "bar_quality": "COMPLETE_M1_5_OF_5" if complete else f"INCOMPLETE_M1_{len(rows)}_OF_5",
        }
        expected.append(m5)
    return expected


def ema(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    alpha = 2.0 / (period + 1)
    current = sum(values[:period]) / period
    out[period - 1] = current
    for i in range(period, len(values)):
        current = values[i] * alpha + current * (1 - alpha)
        out[i] = current
    return out


def rsi(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) <= period:
        return out
    gains, losses = [], []
    for i in range(1, period + 1):
        change = values[i] - values[i - 1]
        gains.append(max(change, 0.0))
        losses.append(max(-change, 0.0))
    avg_gain, avg_loss = sum(gains) / period, sum(losses) / period
    def calc(g: float, l: float) -> float:
        if g == 0 and l == 0: return 50.0
        if l == 0: return 100.0
        if g == 0: return 0.0
        return 100 - 100 / (1 + g / l)
    out[period] = calc(avg_gain, avg_loss)
    for i in range(period + 1, len(values)):
        change = values[i] - values[i - 1]
        avg_gain = (avg_gain * (period - 1) + max(change, 0.0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-change, 0.0)) / period
        out[i] = calc(avg_gain, avg_loss)
    return out


def atr(highs: list[float], lows: list[float], closes: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out
    tr = []
    for i in range(len(closes)):
        tr.append(highs[i] - lows[i] if i == 0 else max(
            highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1])))
    current = sum(tr[1:period + 1]) / period
    out[period] = current
    for i in range(period + 1, len(closes)):
        current = (current * (period - 1) + tr[i]) / period
        out[i] = current
    return out


def momentum(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    for i in range(period, len(values)):
        out[i] = values[i] - values[i - period]
    return out


def check_symbol(root: Path, symbol: str) -> dict[str, int | str]:
    m1_path = root / "raw_m1" / f"{symbol}_m1.csv"
    m5_path = root / "m5" / f"{symbol}_m5.csv"
    ind_path = root / "indicators" / f"{symbol}_m5_indicators.csv"
    m1_rows = read_csv(m1_path, M1_COLUMNS)
    m5_rows = read_csv(m5_path, M5_COLUMNS)
    ind_rows = read_csv(ind_path, INDICATOR_COLUMNS)
    if not m1_rows or not m5_rows:
        raise ValueError(f"{symbol}: empty M1 or M5 archive")

    expected = expected_m5_from_m1(m1_rows, symbol)
    if len(expected) != len(m5_rows):
        raise ValueError(f"{symbol}: M5 count mismatch: expected {len(expected)}, got {len(m5_rows)}")
    for index, (exp, got) in enumerate(zip(expected, m5_rows), start=2):
        for field in M5_COLUMNS:
            if field in ("open", "high", "low", "close", "volume", "value"):
                if num(exp[field], field) != num(got[field], field):
                    raise ValueError(f"{symbol} M5 line {index}: {field} mismatch")
            elif exp[field] != got[field]:
                raise ValueError(f"{symbol} M5 line {index}: {field} mismatch ({exp[field]} != {got[field]})")

    if len(ind_rows) != len(m5_rows):
        raise ValueError(f"{symbol}: indicator row count mismatch")
    closes = [float(row["close"]) for row in m5_rows]
    highs = [float(row["high"]) for row in m5_rows]
    lows = [float(row["low"]) for row in m5_rows]
    series = {
        "ema20": ema(closes, 20),
        "ema50": ema(closes, 50),
        "rsi14": rsi(closes, 14),
        "atr14": atr(highs, lows, closes, 14),
        "momentum10": momentum(closes, 10),
    }
    valid_counts = {name: 0 for name in series}
    for i, row in enumerate(ind_rows):
        for field in M5_COLUMNS:
            if row[field] != m5_rows[i][field]:
                raise ValueError(f"{symbol} indicators line {i + 2}: base field {field} mismatch")
        for field, values in series.items():
            expected_value = values[i]
            actual_text = row[field]
            if expected_value is None:
                if actual_text != "":
                    raise ValueError(f"{symbol} {field}: expected warm-up blank at row {i + 2}")
            else:
                valid_counts[field] += 1
                actual = float(actual_text)
                if not math.isfinite(actual) or not math.isclose(actual, expected_value, rel_tol=1e-7, abs_tol=1e-7):
                    raise ValueError(f"{symbol} {field}: recalculation mismatch at row {i + 2}")
                if field == "rsi14" and not (0 <= actual <= 100):
                    raise ValueError(f"{symbol} RSI out of range at row {i + 2}")

    complete = sum(row["bar_quality"] == "COMPLETE_M1_5_OF_5" for row in m5_rows)
    incomplete = len(m5_rows) - complete
    if complete + incomplete != len(m5_rows):
        raise ValueError(f"{symbol}: partial-bar count mismatch")
    return {
        "symbol": symbol,
        "m1": len(m1_rows),
        "m5": len(m5_rows),
        "complete": complete,
        "incomplete": incomplete,
        "first_m1": m1_rows[0]["begin"],
        "last_m1": m1_rows[-1]["begin"],
        "ema20_valid": valid_counts["ema20"],
        "ema50_valid": valid_counts["ema50"],
        "rsi14_valid": valid_counts["rsi14"],
        "atr14_valid": valid_counts["atr14"],
        "momentum10_valid": valid_counts["momentum10"],
    }


def main() -> int:
    print("=" * 72)
    print("PROJECT ALPHA — MULTI-STOCK HISTORY QUALITY AUDIT v0.1")
    if len(sys.argv) > 1:
        key = sys.argv[1]
        root = BASE_OUTPUT / key
        symbols = sys.argv[2:] or DEFAULT_SYMBOLS
    else:
        dirs = sorted([p for p in BASE_OUTPUT.iterdir() if p.is_dir()]) if BASE_OUTPUT.exists() else []
        if not dirs:
            print("ERROR: No MultiStockHistoryV01 output directories found:", BASE_OUTPUT)
            return 1
        root = dirs[-1]
        symbols = DEFAULT_SYMBOLS
    print("Project root:", PROJECT_ROOT)
    print("Dataset:", root)
    print("Symbols:", ", ".join(symbols))
    if not root.exists():
        print("ERROR: Dataset directory not found")
        return 1

    results = []
    errors = []
    for symbol in symbols:
        try:
            result = check_symbol(root, symbol)
            results.append(result)
            print(f"{symbol}: PASS | M1={result['m1']:,} | M5={result['m5']:,} | complete={result['complete']:,} | incomplete={result['incomplete']:,}")
        except Exception as exc:
            errors.append((symbol, str(exc)))
            print(f"{symbol}: FAIL | {exc}")

    print("-" * 72)
    print("Symbols passed:", len(results), "/", len(symbols))
    print("Errors:", len(errors))
    if results:
        print("Total M1:", sum(int(r["m1"]) for r in results))
        print("Total M5:", sum(int(r["m5"]) for r in results))
        print("Total complete M5:", sum(int(r["complete"]) for r in results))
        print("Total incomplete M5:", sum(int(r["incomplete"]) for r in results))
    if errors:
        print("STATUS: QUALITY CHECK FAILED — DO NOT USE FOR SCANNER/BACKTEST")
        print("Existing SBER legacy archive was not modified.")
        return 1
    print("STATUS: INDEPENDENT M1->M5 + INDICATOR VALIDATION PASSED")
    print("This confirms data and calculations only; it does not validate strategy profitability or approve trades.")
    print("No orders were sent. Source archives were not modified.")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
