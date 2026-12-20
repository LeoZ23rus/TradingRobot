from __future__ import annotations

import argparse
import csv
import http.client
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

# ============================================================
# PROJECT ALPHA
# MODULE: MULTI-STOCK HISTORICAL ENGINE
# VERSION: 0.1
# SOURCE: MOEX ISS / M1 CANDLES
# PILOT: GAZP, LKOH, SBER, OZON, T
# MODE: READ ONLY / NO ORDERS
# ============================================================

VERSION = "0.1"
DEFAULT_SYMBOLS = ["GAZP", "LKOH", "SBER", "OZON", "T"]
DEFAULT_BOARD = "TQBR"
PAGE_SIZE = 500
INTERVAL_MINUTES = 1
M5_MINUTES = 5
REQUEST_TIMEOUT = 40
MAX_RETRIES = 7
DEFAULT_REQUEST_DELAY = 1.0
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

EXPECTED_M1_COLUMNS = [
    "open", "close", "high", "low",
    "value", "volume", "begin", "end"
]

M1_REQUIRED_NUMERIC = ("open", "close", "high", "low", "value", "volume")
M5_COLUMNS = [
    "datetime", "symbol", "interval", "open", "high", "low", "close",
    "volume", "value", "m1_count", "first_m1", "last_m1", "bar_quality"
]
INDICATOR_COLUMNS = M5_COLUMNS + ["ema20", "ema50", "rsi14", "atr14", "momentum10"]

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = PROJECT_ROOT / "TradingRobotData"


def log(message: str = "") -> None:
    print(message, flush=True)


def parse_date(value: str, name: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{name}: ожидается YYYY-MM-DD") from exc


def resolve_date_range(days: int, date_from: str | None, date_till: str | None) -> tuple[str, str]:
    if days < 1 or days > 365:
        raise ValueError("--days должен быть от 1 до 365")
    till = parse_date(date_till, "--date-till") if date_till else date.today()
    start = parse_date(date_from, "--date-from") if date_from else till - timedelta(days=days - 1)
    if start > till:
        raise ValueError("Дата начала позже даты окончания")
    return start.isoformat(), till.isoformat()


def output_root(date_from: str, date_till: str) -> Path:
    key = date_from.replace("-", "") + "_" + date_till.replace("-", "")
    return DATA_ROOT / "alpha_multistock_history_v01" / key


def symbol_paths(root: Path, symbol: str) -> dict[str, Path]:
    return {
        "pages": root / "raw_m1_pages" / symbol,
        "m1": root / "raw_m1" / f"{symbol}_m1.csv",
        "m5": root / "m5" / f"{symbol}_m5.csv",
        "indicators": root / "indicators" / f"{symbol}_m5_indicators.csv",
    }


def request_page(symbol: str, board: str, date_from: str, date_till: str, start: int) -> tuple[list[str], list[list[Any]]]:
    base_url = (
        "https://iss.moex.com/iss/engines/stock/markets/shares/boards/"
        f"{urllib.parse.quote(board, safe='')}/securities/"
        f"{urllib.parse.quote(symbol, safe='')}/candles.json"
    )
    params = {
        "from": date_from,
        "till": date_till,
        "interval": str(INTERVAL_MINUTES),
        "start": str(start),
    }
    url = base_url + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"PROJECT-ALPHA/{VERSION}",
            "Accept": "application/json",
        },
        method="GET",
    )

    last_error: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if "candles" not in payload:
                raise ValueError("MOEX response has no 'candles' table")
            table = payload["candles"]
            columns = table.get("columns")
            rows = table.get("data")
            if not isinstance(columns, list) or not isinstance(rows, list):
                raise ValueError("Invalid MOEX candles table structure")
            if columns != EXPECTED_M1_COLUMNS:
                raise ValueError(f"Unexpected MOEX columns/order: {columns}")
            for row_no, row in enumerate(rows, start=1):
                if not isinstance(row, list) or len(row) != len(columns):
                    raise ValueError(f"Malformed row {row_no} in MOEX response")
            return columns, rows
        except (
            urllib.error.HTTPError,
            urllib.error.URLError,
            TimeoutError,
            http.client.HTTPException,
            OSError,
            json.JSONDecodeError,
            ValueError,
        ) as exc:
            # RemoteDisconnected / ConnectionResetError are OSError/HTTPException
            # subclasses on supported Python builds. Treat them as transient transport
            # failures so a single dropped MOEX connection does not abort the universe.
            last_error = exc
            retryable = not isinstance(exc, urllib.error.HTTPError) or exc.code in (408, 425, 429, 500, 502, 503, 504)
            if attempt >= MAX_RETRIES or not retryable:
                break
            wait_seconds = min(2 ** attempt, 60)
            log(f"  request retry {attempt}/{MAX_RETRIES - 1}: {type(exc).__name__}: {exc}; пауза {wait_seconds} сек.")
            time.sleep(wait_seconds)

    raise RuntimeError(f"MOEX request failed for {symbol}, start={start}: {last_error}")


def decimal_value(value: Any, field: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc
    if not number.is_finite():
        raise ValueError(f"Non-finite {field}: {value!r}")
    return number


def parse_timestamp(value: Any, field: str) -> datetime:
    try:
        return datetime.strptime(str(value), TIME_FORMAT)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc


def normalize_m1_row(row: list[Any], columns: list[str]) -> dict[str, str]:
    record = {name: str(row[index]) if row[index] is not None else "" for index, name in enumerate(columns)}
    nums = {name: decimal_value(record[name], name) for name in M1_REQUIRED_NUMERIC}
    begin = parse_timestamp(record["begin"], "begin")
    end = parse_timestamp(record["end"], "end")

    if min(nums["open"], nums["close"], nums["high"], nums["low"]) <= 0:
        raise ValueError("Non-positive OHLC price")
    if nums["high"] < max(nums["open"], nums["close"], nums["low"]):
        raise ValueError("Invalid HIGH")
    if nums["low"] > min(nums["open"], nums["close"], nums["high"]):
        raise ValueError("Invalid LOW")
    if nums["volume"] < 0 or nums["value"] < 0:
        raise ValueError("Negative volume or value")
    if begin.second != 0 or begin.microsecond != 0:
        raise ValueError("M1 begin is not aligned to a minute")
    if end < begin:
        raise ValueError("M1 end is earlier than begin")
    return record


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
        file.flush()
        os.fsync(file.fileno())
    os.replace(temp, path)


def validate_page_payload(payload: dict[str, Any], symbol: str, board: str,
                          date_from: str, date_till: str, start: int) -> tuple[list[str], list[list[Any]]]:
    if payload.get("symbol") != symbol or payload.get("board") != board:
        raise ValueError(f"Cached page instrument mismatch: {symbol}")
    if payload.get("date_from") != date_from or payload.get("date_till") != date_till:
        raise ValueError(f"Cached page date range mismatch: {symbol}")
    if payload.get("start") != start:
        raise ValueError(f"Cached page offset mismatch: expected {start}")
    columns = payload.get("columns")
    rows = payload.get("rows")
    if columns != EXPECTED_M1_COLUMNS or not isinstance(rows, list):
        raise ValueError(f"Cached page schema mismatch: {symbol}, start={start}")
    return columns, rows


def load_cached_pages(paths: dict[str, Path], symbol: str, board: str,
                      date_from: str, date_till: str) -> list[dict[str, Any]]:
    page_dir = paths["pages"]
    if not page_dir.exists():
        return []
    files = sorted(page_dir.glob("page_*.json"))
    pages: list[dict[str, Any]] = []
    expected_start = 0
    previous_short = False
    for page_file in files:
        with page_file.open("r", encoding="utf-8") as file:
            payload = json.load(file)
        start = int(payload.get("start", -1))
        if start != expected_start:
            raise ValueError(f"Non-contiguous cached pages for {symbol}: expected {expected_start}, found {start}")
        if previous_short:
            raise ValueError(f"Cached page exists after a short page for {symbol}; inspect {page_file}")
        columns, rows = validate_page_payload(payload, symbol, board, date_from, date_till, start)
        if len(rows) > PAGE_SIZE:
            raise ValueError(f"Cached page exceeds PAGE_SIZE: {page_file}")
        pages.append({"start": start, "columns": columns, "rows": rows, "file": page_file})
        previous_short = len(rows) < PAGE_SIZE
        expected_start += PAGE_SIZE
    return pages


def download_symbol(symbol: str, board: str, date_from: str, date_till: str,
                    root: Path, request_delay: float) -> list[dict[str, Any]]:
    paths = symbol_paths(root, symbol)
    paths["pages"].mkdir(parents=True, exist_ok=True)
    pages = load_cached_pages(paths, symbol, board, date_from, date_till)

    if pages and len(pages[-1]["rows"]) < PAGE_SIZE:
        log(f"{symbol}: checkpoint already complete ({sum(len(p['rows']) for p in pages)} rows)")
        return pages

    start = pages[-1]["start"] + PAGE_SIZE if pages else 0
    total_before = sum(len(page["rows"]) for page in pages)
    log(f"{symbol}: resume start={start}; already downloaded={total_before}")

    while True:
        if request_delay > 0:
            time.sleep(request_delay)
        columns, rows = request_page(symbol, board, date_from, date_till, start)
        # Normalize and validate the full page before saving a checkpoint.
        for row_no, row in enumerate(rows, start=1):
            try:
                normalize_m1_row(row, columns)
            except Exception as exc:
                raise ValueError(f"{symbol} page start={start}, row={row_no}: {exc}") from exc

        page_path = paths["pages"] / f"page_{start:09d}.json"
        if page_path.exists():
            raise FileExistsError(f"Refusing to overwrite cached page: {page_path}")
        payload = {
            "version": VERSION,
            "symbol": symbol,
            "board": board,
            "date_from": date_from,
            "date_till": date_till,
            "start": start,
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "downloaded_at": datetime.now().isoformat(timespec="seconds"),
        }
        atomic_write_json(page_path, payload)
        pages.append({"start": start, "columns": columns, "rows": rows, "file": page_path})
        total_now = sum(len(page["rows"]) for page in pages)
        log(f"  {symbol}: page start={start}, rows={len(rows)}, cumulative={total_now}")

        if len(rows) < PAGE_SIZE:
            break
        start += PAGE_SIZE

    return pages


def pages_to_m1_csv(pages: list[dict[str, Any]], symbol: str, output_path: Path) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    previous_time: datetime | None = None
    seen: set[datetime] = set()
    for page in pages:
        columns = page["columns"]
        if columns != EXPECTED_M1_COLUMNS:
            raise ValueError(f"Unexpected columns in page for {symbol}")
        for row_no, raw_row in enumerate(page["rows"], start=1):
            record = normalize_m1_row(raw_row, columns)
            begin = parse_timestamp(record["begin"], "begin")
            if begin in seen:
                raise ValueError(f"{symbol}: duplicate M1 timestamp {begin}")
            if previous_time is not None and begin <= previous_time:
                raise ValueError(f"{symbol}: chronological order violation at {begin}")
            seen.add(begin)
            previous_time = begin
            records.append(record)

    if not records:
        raise ValueError(f"MOEX returned no M1 candles for {symbol} in the requested period")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temp = output_path.with_suffix(output_path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=EXPECTED_M1_COLUMNS, delimiter=";")
        writer.writeheader()
        writer.writerows(records)
        file.flush()
        os.fsync(file.fileno())
    os.replace(temp, output_path)
    return records


def get_bucket_time(timestamp: datetime) -> datetime:
    minute = (timestamp.minute // M5_MINUTES) * M5_MINUTES
    return timestamp.replace(minute=minute, second=0, microsecond=0)


def build_m5_records(records: list[dict[str, str]], symbol: str) -> list[dict[str, str]]:
    buckets: dict[datetime, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        begin = parse_timestamp(record["begin"], "begin")
        item = {
            "time": begin,
            "open": decimal_value(record["open"], "open"),
            "high": decimal_value(record["high"], "high"),
            "low": decimal_value(record["low"], "low"),
            "close": decimal_value(record["close"], "close"),
            "volume": decimal_value(record["volume"], "volume"),
            "value": decimal_value(record["value"], "value"),
        }
        buckets[get_bucket_time(begin)].append(item)

    result: list[dict[str, str]] = []
    for bucket_time in sorted(buckets):
        candles = sorted(buckets[bucket_time], key=lambda item: item["time"])
        first = candles[0]
        last = candles[-1]
        m1_times = [item["time"] for item in candles]
        expected_times = [bucket_time + timedelta(minutes=i) for i in range(M5_MINUTES)]
        is_complete = m1_times == expected_times
        m5 = {
            "datetime": bucket_time.strftime(TIME_FORMAT),
            "symbol": symbol,
            "interval": "5",
            "open": format(first["open"], "f"),
            "high": format(max(item["high"] for item in candles), "f"),
            "low": format(min(item["low"] for item in candles), "f"),
            "close": format(last["close"], "f"),
            "volume": format(sum((item["volume"] for item in candles), Decimal("0")), "f"),
            "value": format(sum((item["value"] for item in candles), Decimal("0")), "f"),
            "m1_count": str(len(candles)),
            "first_m1": first["time"].strftime(TIME_FORMAT),
            "last_m1": last["time"].strftime(TIME_FORMAT),
            "bar_quality": "COMPLETE_M1_5_OF_5" if is_complete else f"INCOMPLETE_M1_{len(candles)}_OF_5",
        }
        # Independent sanity check for the aggregated OHLCV row.
        o, h, l, c = (decimal_value(m5[k], k) for k in ("open", "high", "low", "close"))
        if min(o, h, l, c) <= 0 or h < max(o, c, l) or l > min(o, c, h):
            raise ValueError(f"{symbol}: invalid aggregated OHLC at {m5['datetime']}")
        result.append(m5)
    return result


def write_dict_csv(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        file.flush()
        os.fsync(file.fileno())
    os.replace(temp, path)


def ema_series(values: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    if len(values) < period:
        return result
    alpha = 2.0 / (period + 1)
    current = sum(values[:period]) / period
    result[period - 1] = current
    for i in range(period, len(values)):
        current = values[i] * alpha + current * (1.0 - alpha)
        result[i] = current
    return result


def rsi_series(closes: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return result
    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, period + 1):
        change = closes[i] - closes[i - 1]
        gains.append(max(change, 0.0))
        losses.append(max(-change, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    def calc(gain: float, loss: float) -> float:
        if gain == 0 and loss == 0:
            return 50.0
        if loss == 0:
            return 100.0
        if gain == 0:
            return 0.0
        rs = gain / loss
        return 100.0 - 100.0 / (1.0 + rs)

    result[period] = calc(avg_gain, avg_loss)
    for i in range(period + 1, len(closes)):
        change = closes[i] - closes[i - 1]
        gain = max(change, 0.0)
        loss = max(-change, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        result[i] = calc(avg_gain, avg_loss)
    return result


def atr_series(highs: list[float], lows: list[float], closes: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return result
    true_ranges: list[float] = []
    for i in range(len(closes)):
        if i == 0:
            tr = highs[i] - lows[i]
        else:
            tr = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        true_ranges.append(tr)
    current = sum(true_ranges[1:period + 1]) / period
    result[period] = current
    for i in range(period + 1, len(closes)):
        current = (current * (period - 1) + true_ranges[i]) / period
        result[i] = current
    return result


def momentum_series(closes: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(closes)
    for i in range(period, len(closes)):
        result[i] = closes[i] - closes[i - period]
    return result


def fmt_indicator(value: float | None) -> str:
    return "" if value is None else f"{value:.8f}"


def calculate_indicators(m5_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    closes = [float(row["close"]) for row in m5_rows]
    highs = [float(row["high"]) for row in m5_rows]
    lows = [float(row["low"]) for row in m5_rows]
    ema20 = ema_series(closes, 20)
    ema50 = ema_series(closes, 50)
    rsi14 = rsi_series(closes, 14)
    atr14 = atr_series(highs, lows, closes, 14)
    momentum10 = momentum_series(closes, 10)

    result: list[dict[str, str]] = []
    for i, row in enumerate(m5_rows):
        enriched = dict(row)
        enriched.update({
            "ema20": fmt_indicator(ema20[i]),
            "ema50": fmt_indicator(ema50[i]),
            "rsi14": fmt_indicator(rsi14[i]),
            "atr14": fmt_indicator(atr14[i]),
            "momentum10": fmt_indicator(momentum10[i]),
        })
        result.append(enriched)
    return result


def run_probe(symbols: list[str], board: str, date_from: str, date_till: str, request_delay: float) -> int:
    log("=" * 72)
    log("PROJECT ALPHA — MULTI-STOCK HISTORY v0.1 / PROBE")
    log(f"Board: {board}; interval: M1; period: {date_from} — {date_till}")
    log(f"Symbols: {', '.join(symbols)}")
    log("Mode: one read-only request per symbol; no files or orders")
    errors = 0
    for index, symbol in enumerate(symbols, start=1):
        try:
            if index > 1 and request_delay > 0:
                time.sleep(request_delay)
            columns, rows = request_page(symbol, board, date_from, date_till, 0)
            previous_time = None
            seen_times: set[datetime] = set()
            for row_no, row in enumerate(rows, start=1):
                record = normalize_m1_row(row, columns)
                timestamp = parse_timestamp(record["begin"], "begin")
                if timestamp in seen_times or (previous_time is not None and timestamp <= previous_time):
                    raise ValueError(f"duplicate or unordered timestamp at first-page row {row_no}")
                seen_times.add(timestamp)
                previous_time = timestamp
            first = rows[0][columns.index("begin")] if rows else "N/A"
            last = rows[-1][columns.index("begin")] if rows else "N/A"
            log(f"{symbol}: HTTP OK; columns OK; first page={len(rows)} rows; first={first}; last={last}")
            if not rows:
                errors += 1
                log(f"  ERROR: no M1 candles returned for {symbol} in this date range")
        except Exception as exc:
            errors += 1
            log(f"{symbol}: PROBE ERROR: {exc}")
    log("-" * 72)
    log(f"Probe completed. Successful symbols: {len(symbols) - errors}/{len(symbols)}")
    log("No historical files were changed. No trading operations were performed.")
    return 0 if errors == 0 else 2


def run_full(symbols: list[str], board: str, date_from: str, date_till: str,
             request_delay: float, build_only: bool = False) -> int:
    root = output_root(date_from, date_till)
    root.mkdir(parents=True, exist_ok=True)
    log("=" * 72)
    log("PROJECT ALPHA — MULTI-STOCK HISTORICAL ENGINE v0.1")
    log(f"Board: {board}; interval: M1 -> M5; period: {date_from} — {date_till}")
    log(f"Symbols: {', '.join(symbols)}")
    log(f"Output: {root}")
    log("Mode: READ ONLY / NO ORDERS")

    summaries: list[dict[str, Any]] = []
    all_m5: list[dict[str, str]] = []
    all_indicators: list[dict[str, str]] = []

    for symbol in symbols:
        log("\n" + "-" * 72)
        log(f"PROCESSING {symbol}")
        paths = symbol_paths(root, symbol)
        if not build_only:
            pages = download_symbol(symbol, board, date_from, date_till, root, request_delay)
        else:
            pages = load_cached_pages(paths, symbol, board, date_from, date_till)
            if not pages or len(pages[-1]["rows"]) >= PAGE_SIZE:
                raise RuntimeError(f"{symbol}: cached M1 pages are incomplete; run without --build-only")

        records = pages_to_m1_csv(pages, symbol, paths["m1"])
        m5_rows = build_m5_records(records, symbol)
        write_dict_csv(paths["m5"], m5_rows, M5_COLUMNS)
        indicator_rows = calculate_indicators(m5_rows)
        write_dict_csv(paths["indicators"], indicator_rows, INDICATOR_COLUMNS)

        complete = sum(row["bar_quality"] == "COMPLETE_M1_5_OF_5" for row in m5_rows)
        incomplete = len(m5_rows) - complete
        last = indicator_rows[-1]
        summary = {
            "symbol": symbol,
            "board": board,
            "date_from": date_from,
            "date_till": date_till,
            "m1_rows": len(records),
            "m5_rows": len(m5_rows),
            "m5_complete": complete,
            "m5_incomplete": incomplete,
            "first_m1": records[0]["begin"],
            "last_m1": records[-1]["begin"],
            "first_m5": m5_rows[0]["datetime"],
            "last_m5": m5_rows[-1]["datetime"],
            "ema20_valid": sum(bool(row["ema20"]) for row in indicator_rows),
            "ema50_valid": sum(bool(row["ema50"]) for row in indicator_rows),
            "rsi14_valid": sum(bool(row["rsi14"]) for row in indicator_rows),
            "atr14_valid": sum(bool(row["atr14"]) for row in indicator_rows),
            "momentum10_valid": sum(bool(row["momentum10"]) for row in indicator_rows),
            "m1_file": str(paths["m1"]),
            "m5_file": str(paths["m5"]),
            "indicators_file": str(paths["indicators"]),
        }
        summaries.append(summary)
        all_m5.extend(m5_rows)
        all_indicators.extend(indicator_rows)

        log(f"{symbol}: M1={len(records):,}; M5={len(m5_rows):,}; complete={complete:,}; incomplete={incomplete:,}")
        log(f"  M1: {records[0]['begin']} -> {records[-1]['begin']}")
        log(f"  M5: {m5_rows[0]['datetime']} -> {m5_rows[-1]['datetime']}")
        log(f"  EMA20/EMA50/RSI14/ATR14/MOM10 valid: {summary['ema20_valid']}/{summary['ema50_valid']}/{summary['rsi14_valid']}/{summary['atr14_valid']}/{summary['momentum10_valid']}")

    all_m5.sort(key=lambda row: (row["datetime"], row["symbol"]))
    all_indicators.sort(key=lambda row: (row["datetime"], row["symbol"]))
    write_dict_csv(root / "combined" / "alpha_multistock_m5_v01.csv", all_m5, M5_COLUMNS)
    write_dict_csv(root / "combined" / "alpha_multistock_m5_indicators_v01.csv", all_indicators, INDICATOR_COLUMNS)
    write_dict_csv(root / "alpha_multistock_history_v01_summary.csv", summaries, list(summaries[0].keys()))

    metadata = {
        "project": "PROJECT ALPHA",
        "module": "MULTI-STOCK HISTORICAL ENGINE",
        "version": VERSION,
        "source": "MOEX ISS",
        "board": board,
        "symbols": symbols,
        "date_from": date_from,
        "date_till": date_till,
        "m1_interval_minutes": INTERVAL_MINUTES,
        "m5_interval_minutes": M5_MINUTES,
        "page_size": PAGE_SIZE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "total_m1_rows": sum(item["m1_rows"] for item in summaries),
        "total_m5_rows": sum(item["m5_rows"] for item in summaries),
        "total_m5_complete": sum(item["m5_complete"] for item in summaries),
        "total_m5_incomplete": sum(item["m5_incomplete"] for item in summaries),
        "mode": "READ_ONLY_NO_ORDERS",
        "notes": [
            "Existing SBER-only archives were not modified.",
            "No synthetic M1 or M5 candles were created.",
            "Incomplete M5 bars are explicitly tagged and retained.",
            "Indicators use the same EMA20/EMA50/RSI14/ATR14/Momentum10 definitions as the existing SBER module.",
            "This output is historical analytics only; it does not approve instruments or generate orders."
        ],
        "instruments": summaries,
    }
    atomic_write_json(root / "alpha_multistock_history_v01_meta.json", metadata)

    log("\n" + "=" * 72)
    log("MULTI-STOCK HISTORY PIPELINE COMPLETED")
    log(f"Total M1: {metadata['total_m1_rows']:,}")
    log(f"Total M5: {metadata['total_m5_rows']:,}")
    log(f"Complete M5: {metadata['total_m5_complete']:,}")
    log(f"Incomplete M5: {metadata['total_m5_incomplete']:,}")
    log(f"Combined M5: {root / 'combined' / 'alpha_multistock_m5_v01.csv'}")
    log(f"Combined indicators: {root / 'combined' / 'alpha_multistock_m5_indicators_v01.csv'}")
    log(f"Summary: {root / 'alpha_multistock_history_v01_summary.csv'}")
    log("Original SBER archives were not modified.")
    log("No synthetic candles were created. No orders were sent.")
    log("NEXT: run alpha_moex_multistock_history_v01_quality.py")
    log("=" * 72)
    return 0


def run_self_test() -> int:
    base = datetime(2026, 1, 5, 10, 0, 0)
    synthetic: list[dict[str, str]] = []
    for i in range(10):
        price = Decimal("100") + Decimal(i) / Decimal("10")
        synthetic.append({
            "open": format(price, "f"),
            "close": format(price + Decimal("0.02"), "f"),
            "high": format(price + Decimal("0.03"), "f"),
            "low": format(price - Decimal("0.01"), "f"),
            "value": "1000",
            "volume": "10",
            "begin": (base + timedelta(minutes=i)).strftime(TIME_FORMAT),
            "end": (base + timedelta(minutes=i, seconds=59)).strftime(TIME_FORMAT),
        })
    m5 = build_m5_records(synthetic, "TEST")
    if len(m5) != 2 or any(row["bar_quality"] != "COMPLETE_M1_5_OF_5" for row in m5):
        raise AssertionError("M1->M5 aggregation self-test failed")
    ind = calculate_indicators(m5)
    if len(ind) != 2 or ind[0]["ema20"] != "":
        raise AssertionError("Indicator warm-up self-test failed")
    partial = build_m5_records(synthetic[:3], "TEST")
    if len(partial) != 1 or partial[0]["bar_quality"] != "INCOMPLETE_M1_3_OF_5":
        raise AssertionError("Partial candle tagging self-test failed")
    log("SELF-TEST PASSED: M1->M5 aggregation, partial-bar tagging, indicator warm-up")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="PROJECT ALPHA multi-stock MOEX M1->M5 history engine (read-only)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--probe", action="store_true", help="One MOEX request per symbol; does not save data")
    mode.add_argument("--run", action="store_true", help="Download/resume M1 pages and build M5 + indicators")
    mode.add_argument("--build-only", action="store_true", help="Build outputs from already completed page cache")
    mode.add_argument("--dry-run", action="store_true", help="Show plan and paths; no network or file changes")
    mode.add_argument("--self-test", action="store_true", help="Run local synthetic-data self-tests")
    parser.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS, help="MOEX security IDs")
    parser.add_argument("--board", default=DEFAULT_BOARD)
    parser.add_argument("--days", type=int, default=90, help="Calendar-day window, inclusive")
    parser.add_argument("--date-from", default=None, help="Explicit start date YYYY-MM-DD")
    parser.add_argument("--date-till", default=None, help="Explicit end date YYYY-MM-DD")
    parser.add_argument("--request-delay", type=float, default=DEFAULT_REQUEST_DELAY)
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

    symbols = [symbol.strip().upper() for symbol in args.symbols]
    if not symbols or len(set(symbols)) != len(symbols):
        parser.error("--symbols must contain unique non-empty tickers")
    if any(not symbol or not symbol.replace("_", "").isalnum() for symbol in symbols):
        parser.error("Invalid symbol in --symbols")
    if args.request_delay < 0 or args.request_delay > 10:
        parser.error("--request-delay must be between 0 and 10 seconds")

    try:
        date_from, date_till = resolve_date_range(args.days, args.date_from, args.date_till)
        root = output_root(date_from, date_till)
        if args.dry_run:
            log("PROJECT ALPHA — MULTI-STOCK HISTORY / DRY RUN")
            log(f"Symbols: {', '.join(symbols)}")
            log(f"Board: {args.board}; M1 interval; date range: {date_from} — {date_till}")
            log(f"Output directory: {root}")
            log("No web requests, downloads, file writes, or trading operations.")
            return 0
        if args.probe:
            return run_probe(symbols, args.board, date_from, date_till, args.request_delay)
        return run_full(symbols, args.board, date_from, date_till, args.request_delay, build_only=args.build_only)
    except KeyboardInterrupt:
        log("\nInterrupted by user. Completed page checkpoints were retained for safe resume.")
        return 130
    except Exception as exc:
        log(f"\nFATAL ERROR: {exc}")
        log("Previously completed page checkpoints were retained; existing SBER archives were not touched.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
