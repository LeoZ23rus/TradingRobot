#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PROJECT ALPHA — MOEX Liquidity Data Collector v0.1.

Collects daily OHLCV/value candles for common and preferred shares resolved by
alpha_moex_instrument_master_v01.py. Uses the public /iss candles endpoint,
not /iss/history. Data are used for preliminary liquidity research only.

Safety:
- READ ONLY. No QUIK connection, no orders, no strategy approval.
- No hard liquidity thresholds and no automatic trading eligibility.
- TLS certificate and hostname verification are mandatory.
- One sequential request stream with retries and a small delay.
- Versioned create-only outputs; existing files are never overwritten.

Python 3.10+, standard library plus alpha_moex_market_universe_v02 TLS helpers.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    import alpha_moex_market_universe_v02 as moex_base
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import alpha_moex_market_universe_v02 as moex_base

VERSION = "0.1"
API_BASE = "https://iss.moex.com"
ENGINE = "stock"
MARKET = "shares"
INTERVAL_DAILY = 24
PAGE_LIMIT = 100
MAX_PAGES_PER_SECURITY = 10
REQUEST_TIMEOUT = 30
REQUEST_DELAY_SECONDS = 0.20
MAX_RETRIES = 3
MIN_CANDLES_FOR_METRICS = 20
DEFAULT_LOOKBACK_DAYS = 90
USER_AGENT = "PROJECT-ALPHA-MOEX-LIQUIDITY/0.1 (read-only research)"

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "TradingRobotData"
MASTER_IN = DATA / "alpha_moex_instrument_master_v01.csv"
SUMMARY_OUT = DATA / "alpha_moex_liquidity_v01.csv"
CANDLES_OUT = DATA / "alpha_moex_liquidity_candles_v01.csv"
META_OUT = DATA / "alpha_moex_liquidity_v01_meta.json"

SUMMARY_FIELDS = [
    "secid", "shortname", "security_name", "isin", "instrument_class",
    "boardid", "lot_size", "listing_level", "high_risk_flag",
    "qualified_investor_flag", "first_candle_date", "latest_candle_date",
    "candle_count", "active_turnover_candles", "zero_turnover_candles",
    "zero_turnover_candles_pct", "avg_daily_turnover_rub",
    "median_daily_turnover_rub", "p25_daily_turnover_rub",
    "p75_daily_turnover_rub", "max_daily_turnover_rub",
    "avg_daily_volume_shares", "median_daily_volume_shares",
    "median_intraday_range_pct", "latest_close", "latest_turnover_rub",
    "latest_volume_shares", "data_status", "api_error", "api_http_status",
    "strategy_eligibility",
]

CANDLE_FIELDS = [
    "secid", "boardid", "candle_date", "begin", "end", "open", "high",
    "low", "close", "value_rub", "volume_shares", "intraday_range_pct",
    "source_url",
]

REQUIRED_MASTER_FIELDS = {
    "secid", "shortname", "security_name", "isin", "instrument_class_resolved",
    "listing_boardid", "lot_size_official", "listing_level", "high_risk_flag",
    "qualified_investor_flag", "strategy_eligibility", "join_status",
}
CANDIDATE_CLASSES = {"COMMON_SHARE", "PREFERRED_SHARE"}


def clean(value: Any, limit: int = 500) -> str:
    return " ".join(str(value or "").replace("\r", " ").replace("\n", " ").split())[:limit]


def parse_number(value: Any) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        number = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * pct
    lower = int(math.floor(pos))
    upper = int(math.ceil(pos))
    if lower == upper:
        return ordered[lower]
    weight = pos - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def select_candidates(all_rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], Counter]:
    if not all_rows:
        raise ValueError("Instrument Master is empty")
    secids = [clean(row.get("secid")).upper() for row in all_rows]
    if any(not secid for secid in secids):
        raise ValueError("Instrument Master contains empty SECID")
    if len(secids) != len(set(secids)):
        raise ValueError("Instrument Master contains duplicate SECID")
    excluded = Counter()
    candidates = []
    for row in all_rows:
        secid = clean(row.get("secid")).upper()
        cls = clean(row.get("instrument_class_resolved")).upper()
        board = clean(row.get("listing_boardid")).upper()
        lot = parse_number(row.get("lot_size_official"))
        if cls not in CANDIDATE_CLASSES:
            excluded[cls or "UNKNOWN_CLASS"] += 1
            continue
        if clean(row.get("join_status")).upper() != "MATCHED_PRIMARY_BOARD":
            excluded["PRIMARY_BOARD_NOT_MATCHED"] += 1
            continue
        if not board:
            excluded["MISSING_PRIMARY_BOARD"] += 1
            continue
        if lot is None or lot <= 0:
            excluded["INVALID_LOT_SIZE"] += 1
            continue
        if clean(row.get("strategy_eligibility")).upper() != "NOT_APPROVED":
            raise ValueError(f"Unexpected approval flag for {secid}; all inputs must remain NOT_APPROVED")
        candidates.append(row)
    candidate_ids = [clean(row.get("secid")).upper() for row in candidates]
    if len(candidate_ids) != len(set(candidate_ids)):
        raise ValueError("Candidate selection produced duplicate SECID")
    if not candidates:
        raise ValueError("No common/preferred share candidates found in Instrument Master")
    return candidates, excluded


def load_master(path: Path = MASTER_IN) -> tuple[list[dict[str, str]], Counter]:
    if not path.exists():
        raise FileNotFoundError(f"Instrument Master not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=";")
        missing = REQUIRED_MASTER_FIELDS - set(reader.fieldnames or [])
        if missing:
            raise ValueError("Instrument Master missing fields: " + ", ".join(sorted(missing)))
        all_rows = list(reader)
    return select_candidates(all_rows)


def records_from_candles_payload(payload: Any) -> tuple[list[dict[str, Any]], list[str]]:
    block = moex_base.walk_find_block(payload, "candles")
    if block is None:
        raise ValueError("MOEX JSON has no 'candles' block")
    if isinstance(block, dict):
        columns = block.get("columns") or block.get("COLUMNS") or []
        data = block.get("data") or block.get("DATA") or []
    elif isinstance(block, list):
        return ([{str(k).lower(): v for k, v in row.items()} for row in block if isinstance(row, dict)], [])
    else:
        raise ValueError("MOEX 'candles' block has an unsupported structure")
    if not isinstance(columns, list) or not isinstance(data, list):
        raise ValueError("MOEX 'candles' block has invalid columns/data")
    names = [str(item).lower() for item in columns]
    rows: list[dict[str, Any]] = []
    for raw in data:
        if isinstance(raw, dict):
            rows.append({str(key).lower(): value for key, value in raw.items()})
        elif isinstance(raw, (list, tuple)):
            rows.append({names[index]: raw[index] for index in range(min(len(names), len(raw)))})
        else:
            raise ValueError("MOEX returned a candle row with invalid type")
    return rows, names


def normalize_candle(secid: str, boardid: str, raw: dict[str, Any], source_url: str) -> dict[str, Any] | None:
    begin = clean(raw.get("begin"), 64)
    end = clean(raw.get("end"), 64)
    if len(begin) < 10:
        return None
    try:
        datetime.strptime(begin[:10], "%Y-%m-%d")
    except ValueError:
        return None
    values = {key: parse_number(raw.get(key)) for key in ("open", "high", "low", "close", "value", "volume")}
    if any(values[key] is None for key in ("open", "high", "low", "close")):
        return None
    if values["high"] < values["low"] or values["close"] <= 0 or values["open"] <= 0:
        return None
    if not (values["low"] <= values["open"] <= values["high"] and values["low"] <= values["close"] <= values["high"]):
        return None
    if any(values[key] is not None and values[key] < 0 for key in ("value", "volume")):
        return None
    close = values["close"]
    range_pct = ((values["high"] - values["low"]) / close * 100.0) if close and close > 0 else None
    return {
        "secid": secid,
        "boardid": boardid,
        "candle_date": begin[:10],
        "begin": begin,
        "end": end,
        "open": values["open"],
        "high": values["high"],
        "low": values["low"],
        "close": values["close"],
        "value_rub": values["value"],
        "volume_shares": values["volume"],
        "intraday_range_pct": range_pct,
        "source_url": source_url,
    }


def build_url(boardid: str, secid: str, from_date: str, till_date: str, start: int) -> str:
    board = urllib.parse.quote(boardid, safe="")
    security = urllib.parse.quote(secid, safe="")
    params = {
        "from": from_date,
        "till": till_date,
        "interval": str(INTERVAL_DAILY),
        "start": str(start),
        "iss.meta": "off",
        "iss.json": "compact",
        "lang": "ru",
    }
    return f"{API_BASE}/iss/engines/{ENGINE}/markets/{MARKET}/boards/{board}/securities/{security}/candles.json?{urllib.parse.urlencode(params)}"


def fetch_json(url: str) -> tuple[dict[str, Any], int, str]:
    contexts = moex_base.build_ssl_context_candidates()
    if not contexts:
        raise RuntimeError("No verified TLS context; insecure TLS is not permitted")
    last_error = ""
    certificate_errors: list[str] = []
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/plain;q=0.9, */*;q=0.5"})
    for attempt in range(MAX_RETRIES):
        retryable = False
        for tls_name, context in contexts:
            try:
                with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT, context=context) as response:
                    status = int(getattr(response, "status", 200))
                    body = response.read(10 * 1024 * 1024 + 1)
                    if len(body) > 10 * 1024 * 1024:
                        raise RuntimeError("MOEX candle response exceeds 10 MB safety limit")
                    if status != 200:
                        raise RuntimeError(f"HTTP_{status}")
                    if not body.strip():
                        raise RuntimeError("MOEX returned an empty response body")
                    try:
                        payload = json.loads(body.decode("utf-8-sig"))
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        preview = clean(body[:180].decode("utf-8", errors="replace"), 180)
                        raise RuntimeError(f"MOEX response is not valid UTF-8 JSON: {type(exc).__name__}; preview={preview!r}") from exc
                    if not isinstance(payload, dict):
                        raise RuntimeError("MOEX JSON root is not an object")
                    return payload, status, tls_name
            except urllib.error.HTTPError as exc:
                last_error = f"HTTP_{exc.code}: {clean(exc.reason, 180)}"
                if exc.code == 429 or 500 <= exc.code <= 504:
                    retryable = True
                    break
                raise RuntimeError(last_error) from exc
            except urllib.error.URLError as exc:
                if moex_base.is_certificate_verification_error(exc):
                    certificate_errors.append(f"{tls_name}: {clean(exc, 180)}")
                    continue
                last_error = f"URLError ({tls_name}): {clean(exc, 220)}"
                retryable = True
                break
            except (TimeoutError, OSError) as exc:
                last_error = f"{type(exc).__name__} ({tls_name}): {clean(exc, 220)}"
                retryable = True
                break
        if retryable and attempt < MAX_RETRIES - 1:
            time.sleep((attempt + 1) * 1.0)
            continue
        if retryable:
            break
    if certificate_errors:
        raise RuntimeError("TLS_CERTIFICATE_VERIFICATION_FAILED: " + " || ".join(certificate_errors))
    raise RuntimeError(last_error or "MOEX request failed without diagnostic")


def fetch_security_candles(candidate: dict[str, str], from_date: str, till_date: str, delay: float = REQUEST_DELAY_SECONDS) -> tuple[list[dict[str, Any]], str, str, str]:
    secid = clean(candidate.get("secid")).upper()
    boardid = clean(candidate.get("listing_boardid")).upper()
    collected: list[dict[str, Any]] = []
    seen_dates: dict[str, str] = {}
    status_code = ""
    tls_name = ""
    try:
        for page in range(MAX_PAGES_PER_SECURITY):
            start = page * PAGE_LIMIT
            url = build_url(boardid, secid, from_date, till_date, start)
            if delay:
                time.sleep(delay)
            payload, status, tls_name = fetch_json(url)
            status_code = str(status)
            raw_rows, _ = records_from_candles_payload(payload)
            if not raw_rows:
                break
            for raw in raw_rows:
                candle = normalize_candle(secid, boardid, raw, url)
                if candle is None:
                    continue
                key = candle["candle_date"]
                fingerprint = json.dumps(candle, ensure_ascii=False, sort_keys=True)
                if key in seen_dates:
                    if seen_dates[key] != fingerprint:
                        raise ValueError(f"Conflicting duplicate candle date: {key}")
                    continue
                seen_dates[key] = fingerprint
                collected.append(candle)
            if len(raw_rows) < PAGE_LIMIT:
                break
        else:
            raise RuntimeError(f"Pagination safety limit reached ({MAX_PAGES_PER_SECURITY} pages)")
        collected.sort(key=lambda row: row["candle_date"])
        return collected, "OK", status_code, ""
    except Exception as exc:
        return collected, "API_ERROR", status_code, f"{type(exc).__name__}: {clean(exc, 300)}"


def summarize_candidate(candidate: dict[str, str], candles: list[dict[str, Any]], api_status: str, http_status: str, error: str) -> dict[str, Any]:
    values = [float(row["value_rub"]) for row in candles if row.get("value_rub") is not None]
    positive_values = [value for value in values if value > 0]
    volumes = [float(row["volume_shares"]) for row in candles if row.get("volume_shares") is not None and float(row["volume_shares"]) > 0]
    ranges = [float(row["intraday_range_pct"]) for row in candles if row.get("intraday_range_pct") is not None]
    active_count = sum(1 for row in candles if row.get("value_rub") is not None and float(row["value_rub"]) > 0)
    zero_count = sum(1 for row in candles if row.get("value_rub") is not None and float(row["value_rub"]) == 0)
    candle_count = len(candles)
    if api_status == "API_ERROR":
        data_status = "API_ERROR"
    elif not candles:
        data_status = "NO_CANDLES"
    elif candle_count < MIN_CANDLES_FOR_METRICS:
        data_status = "INSUFFICIENT_HISTORY"
    else:
        data_status = "DATA_READY"
    latest = candles[-1] if candles else {}
    mean_all = statistics.fmean(values) if values else None
    mean_active = statistics.fmean(positive_values) if positive_values else None
    med_active = statistics.median(positive_values) if positive_values else None
    return {
        "secid": clean(candidate.get("secid")).upper(),
        "shortname": clean(candidate.get("shortname")),
        "security_name": clean(candidate.get("security_name")),
        "isin": clean(candidate.get("listing_isin") or candidate.get("isin")),
        "instrument_class": clean(candidate.get("instrument_class_resolved")).upper(),
        "boardid": clean(candidate.get("listing_boardid")).upper(),
        "lot_size": clean(candidate.get("lot_size_official")),
        "listing_level": clean(candidate.get("listing_level")),
        "high_risk_flag": clean(candidate.get("high_risk_flag")),
        "qualified_investor_flag": clean(candidate.get("qualified_investor_flag")),
        "first_candle_date": candles[0]["candle_date"] if candles else "",
        "latest_candle_date": candles[-1]["candle_date"] if candles else "",
        "candle_count": candle_count,
        "active_turnover_candles": active_count,
        "zero_turnover_candles": zero_count,
        "zero_turnover_candles_pct": (zero_count / candle_count * 100.0) if candle_count else None,
        "avg_daily_turnover_rub": mean_all,
        "median_daily_turnover_rub": med_active,
        "p25_daily_turnover_rub": percentile(positive_values, 0.25),
        "p75_daily_turnover_rub": percentile(positive_values, 0.75),
        "max_daily_turnover_rub": max(positive_values) if positive_values else None,
        "avg_daily_volume_shares": statistics.fmean(volumes) if volumes else None,
        "median_daily_volume_shares": statistics.median(volumes) if volumes else None,
        "median_intraday_range_pct": statistics.median(ranges) if ranges else None,
        "latest_close": latest.get("close"),
        "latest_turnover_rub": latest.get("value_rub"),
        "latest_volume_shares": latest.get("volume_shares"),
        "data_status": data_status,
        "api_error": error,
        "api_http_status": http_status,
        "strategy_eligibility": "NOT_APPROVED",
    }


def probe(candidates: list[dict[str, str]], from_date: str, till_date: str) -> int:
    by_id = {clean(row.get("secid")).upper(): row for row in candidates}
    candidate = by_id.get("SBER") or candidates[0]
    secid = clean(candidate.get("secid")).upper()
    board = clean(candidate.get("listing_boardid")).upper()
    url = build_url(board, secid, from_date, till_date, 0)
    print("=" * 72)
    print("PROJECT ALPHA — MOEX LIQUIDITY CONNECTIVITY PROBE")
    print("Version:", VERSION)
    print("Instrument Master candidates:", len(candidates))
    print("Probe instrument:", secid, "Board:", board)
    print("Period:", from_date, "to", till_date, "(calendar days)")
    print("Interval:", INTERVAL_DAILY, "(daily)")
    print("TLS certificate verification REQUIRED; no insecure fallback")
    try:
        payload, status, tls = fetch_json(url)
        candles, columns = records_from_candles_payload(payload)
        print("HTTP status:", status)
        print("TLS context:", tls)
        print("Candle columns:", ", ".join(columns) if columns else "<empty metadata>")
        required_columns = {"begin", "open", "high", "low", "close", "value", "volume"}
        if not required_columns.issubset(set(columns)):
            raise RuntimeError("MOEX candle response lacks required fields: " + ", ".join(sorted(required_columns - set(columns))))
        print("Rows in first response:", len(candles))
        if candles:
            first = normalize_candle(secid, board, candles[0], url)
            last = normalize_candle(secid, board, candles[-1], url)
            print("First candle:", first.get("candle_date") if first else "INVALID")
            print("Last candle:", last.get("candle_date") if last else "INVALID")
            print("Sample turnover (RUB):", first.get("value_rub") if first else "n/a")
            print("Sample volume (shares):", first.get("volume_shares") if first else "n/a")
        else:
            print("No daily candles returned for this instrument/period.")
        print("No output files were created.")
        print("STATUS: MOEX LIQUIDITY PROBE PASSED")
        return 0
    except Exception as exc:
        print("PROBE ERROR:", type(exc).__name__ + ":", clean(exc, 400))
        print("No output files were created.")
        print("STATUS: MOEX LIQUIDITY PROBE FAILED")
        return 1


def write_outputs(summary_rows: list[dict[str, Any]], candle_rows: list[dict[str, Any]], meta: dict[str, Any]) -> None:
    outputs = [SUMMARY_OUT, CANDLES_OUT, META_OUT]
    existing = [str(path) for path in outputs if path.exists()]
    if existing:
        raise FileExistsError("Existing output(s) preserved; refusing overwrite: " + ", ".join(existing))
    DATA.mkdir(parents=True, exist_ok=True)
    temp_paths = [path.with_suffix(path.suffix + ".tmp") for path in outputs]
    if any(path.exists() for path in temp_paths):
        raise FileExistsError("Stale temporary output exists; inspect before rerun")
    try:
        with temp_paths[0].open("x", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=SUMMARY_FIELDS, delimiter=";", extrasaction="ignore")
            writer.writeheader(); writer.writerows(summary_rows)
        with temp_paths[1].open("x", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CANDLE_FIELDS, delimiter=";", extrasaction="ignore")
            writer.writeheader(); writer.writerows(candle_rows)
        with temp_paths[2].open("x", encoding="utf-8-sig", newline="") as handle:
            json.dump(meta, handle, ensure_ascii=False, indent=2); handle.write("\n")
        # Confirm destinations still do not exist immediately before commit.
        if any(path.exists() for path in outputs):
            raise FileExistsError("An output appeared during generation; refusing overwrite")
        committed: list[Path] = []
        try:
            for temp, output in zip(temp_paths, outputs):
                temp.replace(output); committed.append(output)
        except Exception:
            for path in committed:
                path.unlink(missing_ok=True)
            raise
    finally:
        for temp in temp_paths:
            temp.unlink(missing_ok=True)


def self_test() -> int:
    raw = {
        "begin": "2026-11-18 00:00:00", "end": "2026-11-18 23:59:59",
        "open": 100, "high": 110, "low": 95, "close": 105,
        "value": 1_000_000, "volume": 10_000,
    }
    url = build_url("TQBR", "SBER", "2026-08-22", "2026-11-20", 0)
    candle = normalize_candle("SBER", "TQBR", raw, url)
    candidates = [
        {"secid": "SBER", "shortname": "Сбер", "security_name": "Сбербанк", "listing_isin": "RU0009029540",
         "isin": "RU0009029540", "instrument_class_resolved": "COMMON_SHARE", "listing_boardid": "TQBR",
         "lot_size_official": "10", "listing_level": "1", "high_risk_flag": "0", "qualified_investor_flag": "0"}
    ]
    sample_candles = []
    for day, value in (("2026-11-17", 1_000_000), ("2026-11-18", 0), ("2026-11-19", 3_000_000)):
        row = dict(raw, begin=day + " 00:00:00", end=day + " 23:59:59", value=value)
        normalized = normalize_candle("SBER", "TQBR", row, url)
        sample_candles.append(normalized)
    metrics = summarize_candidate(candidates[0], sample_candles, "OK", "200", "")
    payload_sample = {"candles": {"columns": ["begin", "open", "high", "low", "close", "value", "volume", "end"],
                                  "data": [["2026-11-18 00:00:00", 100, 110, 95, 105, 1_000_000, 10_000, "2026-11-18 23:59:59"]]}}
    parsed_sample, parsed_columns = records_from_candles_payload(payload_sample)
    selection_rows = [
        {"secid": "AAA", "instrument_class_resolved": "COMMON_SHARE", "listing_boardid": "TQBR", "lot_size_official": "10", "join_status": "MATCHED_PRIMARY_BOARD", "strategy_eligibility": "NOT_APPROVED"},
        {"secid": "BBB", "instrument_class_resolved": "PREFERRED_SHARE", "listing_boardid": "TQBR", "lot_size_official": "1", "join_status": "MATCHED_PRIMARY_BOARD", "strategy_eligibility": "NOT_APPROVED"},
        {"secid": "ETF1", "instrument_class_resolved": "EXCHANGE_TRADED_FUND_UNIT", "listing_boardid": "TQTF", "lot_size_official": "1", "join_status": "MATCHED_PRIMARY_BOARD", "strategy_eligibility": "NOT_APPROVED"},
        {"secid": "DR1", "instrument_class_resolved": "DEPOSITARY_RECEIPT", "listing_boardid": "TQBR", "lot_size_official": "1", "join_status": "MATCHED_PRIMARY_BOARD", "strategy_eligibility": "NOT_APPROVED"},
    ]
    selected, excluded = select_candidates(selection_rows)
    tests = [
        ("COMMON_AND_PREFERRED_ONLY_SELECTED", {row["secid"] for row in selected} == {"AAA", "BBB"}),
        ("FUNDS_AND_RECEIPTS_EXCLUDED", excluded.get("EXCHANGE_TRADED_FUND_UNIT") == 1 and excluded.get("DEPOSITARY_RECEIPT") == 1),
        ("COMPACT_CANDLE_BLOCK_PARSED", len(parsed_sample) == 1 and parsed_sample[0].get("close") == 105),
        ("CANDLE_COLUMNS_RETAINED", set(parsed_columns) >= {"begin", "open", "high", "low", "close", "value", "volume"}),
        ("BOARD_AND_SECID_URL", "/boards/TQBR/securities/SBER/candles.json" in url),
        ("DAILY_INTERVAL_24", "interval=24" in url),
        ("COMPACT_JSON_FORMAT", "iss.json=compact" in url),
        ("CANDLE_ROW_NORMALIZED", candle is not None and candle["candle_date"] == "2026-11-18"),
        ("TURNOVER_AND_VOLUME_PARSED", candle is not None and candle["value_rub"] == 1_000_000 and candle["volume_shares"] == 10_000),
        ("INTRADAY_RANGE_CALCULATED", candle is not None and abs(candle["intraday_range_pct"] - (15 / 105 * 100)) < 1e-9),
        ("ZERO_TURNOVER_RETAINED", metrics["zero_turnover_candles"] == 1),
        ("ACTIVE_DAY_MEDIAN", metrics["median_daily_turnover_rub"] == 2_000_000),
        ("NO_TRADE_DAYS_NOT_CONFUSED_WITH_SPREAD", "spread" not in metrics),
        ("NO_STRATEGY_APPROVAL", metrics["strategy_eligibility"] == "NOT_APPROVED"),
        ("SHORT_HISTORY_FLAGGED", metrics["data_status"] == "INSUFFICIENT_HISTORY"),
        ("EMPTY_VALUE_HANDLED", parse_number(None) is None),
        ("INVALID_OHLC_REJECTED", normalize_candle("SBER", "TQBR", dict(raw, high=90), url) is None),
        ("CLOSE_OUTSIDE_RANGE_REJECTED", normalize_candle("SBER", "TQBR", dict(raw, close=120), url) is None),
        ("NEGATIVE_VOLUME_REJECTED", normalize_candle("SBER", "TQBR", dict(raw, volume=-1), url) is None),
    ]
    errors = sum(not ok for _, ok in tests)
    print("=" * 72); print("PROJECT ALPHA — MOEX LIQUIDITY SELF-TEST"); print("=" * 72)
    for name, ok in tests: print(f"{name}: {'PASS' if ok else 'FAIL'}")
    print("Total tests:", len(tests)); print("Total test errors:", errors)
    print("STATUS:", "SELF-TEST PASSED" if errors == 0 else "SELF-TEST FAILED")
    return 0 if errors == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--lookback-days", type=int, default=DEFAULT_LOOKBACK_DAYS)
    parser.add_argument("--no-delay", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    if args.lookback_days < 30 or args.lookback_days > 365:
        print("ERROR: --lookback-days must be between 30 and 365")
        return 2
    try:
        candidates, excluded = load_master()
        till = date.today()
        start = till - timedelta(days=args.lookback_days)
        from_date, till_date = start.isoformat(), till.isoformat()
        if args.probe:
            return probe(candidates, from_date, till_date)
        print("=" * 72)
        print("PROJECT ALPHA — MOEX LIQUIDITY DATA COLLECTION")
        print("Version:", VERSION)
        print("Source Instrument Master:", MASTER_IN)
        print("Candidate shares:", len(candidates))
        print("Excluded by instrument class/join/lot:", dict(excluded))
        print("Period:", from_date, "to", till_date, f"({args.lookback_days} calendar days)")
        print("Candle interval: 24 (daily)")
        print("MOEX fields: value=turnover RUB; volume=shares")
        print("TLS certificate verification REQUIRED; no insecure fallback")
        print("Mode: READ ONLY — no QUIK connection — no orders")
        summary_rows: list[dict[str, Any]] = []
        all_candles: list[dict[str, Any]] = []
        status_counts = Counter()
        for index, candidate in enumerate(candidates, 1):
            candles, status, http_status, error = fetch_security_candles(candidate, from_date, till_date, 0 if args.no_delay else REQUEST_DELAY_SECONDS)
            metrics = summarize_candidate(candidate, candles, status, http_status, error)
            summary_rows.append(metrics); all_candles.extend(candles); status_counts[metrics["data_status"]] += 1
            if status == "API_ERROR":
                print(f"[{index:03d}/{len(candidates)}] {metrics['secid']:<10} API_ERROR {clean(error, 180)}")
            elif metrics["data_status"] == "NO_CANDLES":
                print(f"[{index:03d}/{len(candidates)}] {metrics['secid']:<10} NO_CANDLES")
            else:
                print(f"[{index:03d}/{len(candidates)}] {metrics['secid']:<10} {metrics['data_status']:<20} candles={len(candles):>3} avg_turnover={metrics['avg_daily_turnover_rub'] if metrics['avg_daily_turnover_rub'] is not None else 'n/a'}")
        meta = {
            "schema_version": VERSION,
            "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "source": "MOEX ISS daily candles /iss (public market-data namespace)",
            "source_instrument_master": MASTER_IN.name,
            "source_endpoint_template": f"{API_BASE}/iss/engines/{ENGINE}/markets/{MARKET}/boards/{{board}}/securities/{{secid}}/candles.json",
            "interval": INTERVAL_DAILY,
            "from": from_date,
            "till": till_date,
            "lookback_calendar_days": args.lookback_days,
            "candidate_classes": sorted(CANDIDATE_CLASSES),
            "candidate_count": len(candidates),
            "candle_row_count": len(all_candles),
            "status_counts": dict(sorted(status_counts.items())),
            "excluded_counts": dict(sorted(excluded.items())),
            "field_units": {"value_rub": "RUB turnover as returned by MOEX ISS candle value", "volume_shares": "share volume as returned by MOEX ISS candle volume"},
            "metrics_note": "Average turnover is the mean of all returned candle values; median/percentiles use positive-turnover candles only. No session calendar, spread or order-book depth is inferred.",
            "limitations": [
                "Daily candles do not provide current bid/offer spread or order-book depth.",
                "Only common and preferred shares with a matched primary listing board and positive official lot size are included.",
                "No automatic liquidity cutoff or strategy eligibility is assigned.",
                "Missing candle dates are not automatically treated as zero-turnover sessions.",
                "MOEX ISS access latency and historical availability may depend on service access and endpoint behavior.",
            ],
            "strategy_eligibility": "NOT_APPROVED for every instrument",
        }
        write_outputs(summary_rows, all_candles, meta)
        print("\n--- COLLECTION SUMMARY ---")
        print("Instruments:", len(summary_rows)); print("Raw daily candles:", len(all_candles))
        for status, count in sorted(status_counts.items()): print(f"{status}: {count}")
        print("Summary CSV:", SUMMARY_OUT); print("Candles CSV:", CANDLES_OUT); print("Metadata:", META_OUT)
        print("No previous files were modified. No QUIK connection. No orders sent.")
        print("STATUS: LIQUIDITY DATA COLLECTION COMPLETED — RUN QUALITY AUDIT")
        return 0
    except Exception as exc:
        print("ERROR:", type(exc).__name__ + ":", clean(exc, 500))
        print("No pre-existing output files were modified. No QUIK. No orders.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
