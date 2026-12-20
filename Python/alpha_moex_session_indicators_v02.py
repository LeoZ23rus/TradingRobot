from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# ============================================================
# PROJECT ALPHA
# MODULE: SESSION-AWARE INDICATORS ENGINE
# VERSION: 0.1
# MODE: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS
# ============================================================

VERSION = "0.2"
DEFAULT_SYMBOLS = ["GAZP", "LKOH", "SBER", "OZON", "T"]
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DELIMITER = ";"

EMA_FAST = 20
EMA_SLOW = 50
RSI_PERIOD = 14
ATR_PERIOD = 14
MOMENTUM_PERIOD = 10

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = PROJECT_ROOT / "TradingRobotData"
HISTORY_ROOT = DATA_ROOT / "alpha_multistock_history_v01"
SESSION_DIRNAME = "session_aware_v02"
OUTPUT_DIRNAME = "session_indicators_v02"
OVERLAY_FILENAME = "alpha_multistock_session_m5_overlay_v02.csv"
COMBINED_OUTPUT = "alpha_multistock_session_indicators_v02.csv"
SUMMARY_OUTPUT = "alpha_multistock_session_indicator_summary_v02.csv"

M5_REQUIRED = {
    "datetime", "symbol", "interval", "open", "high", "low", "close",
    "volume", "value", "m1_count", "first_m1", "last_m1", "bar_quality",
}
OVERLAY_REQUIRED = {
    "symbol", "datetime", "session_date", "session_type", "session_phase",
    "bar_quality", "m1_count", "capture_state", "partial_class",
    "morning_session_flag", "evening_session_flag", "weekend_session_flag",
    "phase_permission", "quality_flag", "decision_eligible",
}

OUTPUT_FIELDS = [
    "datetime", "symbol", "interval", "open", "high", "low", "close",
    "volume", "value", "m1_count", "first_m1", "last_m1", "bar_quality",
    "session_date", "session_type", "session_phase", "capture_state",
    "phase_permission", "quality_flag", "decision_eligible",
    "eligible_sequence", "previous_eligible_datetime",
    "minutes_since_previous_eligible", "skipped_source_m5_bars",
    "indicator_context_flag", "ema20", "ema50", "rsi14", "atr14",
    "atr_pct", "momentum10", "indicator_ready", "indicator_status",
    "scanner_input_eligible",
]

SUMMARY_FIELDS = [
    "symbol", "source_m5_rows", "decision_eligible_m5",
    "indicator_ready_m5", "scanner_input_eligible_m5", "warmup_eligible_m5",
    "non_decision_eligible_m5", "eligible_time_gaps_over_5m",
    "max_minutes_since_previous_eligible", "first_eligible_datetime",
    "last_eligible_datetime", "last_indicator_ready_datetime", "status",
]


def parse_datetime(value: str, field: str) -> datetime:
    try:
        return datetime.strptime((value or "").strip(), TIME_FORMAT)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc


def parse_finite(value: str, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc
    if not math.isfinite(number):
        raise ValueError(f"Non-finite {field}: {value!r}")
    return number


def parse_int(value: str, field: str) -> int:
    try:
        result = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc
    return result


PHASE_PERMISSION_PREFIXES = {
    "MORNING_CONTINUOUS_TRADING": "CURRENT_MORNING_FLAG_",
    "EVENING_CONTINUOUS_TRADING": "CURRENT_EVENING_FLAG_",
    "DSWD_CONTINUOUS_TRADING": "CURRENT_WEEKEND_DSWD_FLAG_",
}
VALID_CURRENT_FLAG_STATES = {"YES", "NO", "UNKNOWN"}

def validate_eligible_phase_permission(phase: str, permission: str) -> bool:
    """Validate Session-Aware v0.2 permission semantics.

    Historical M1 observations establish historical activity. Instrument Master
    flags are a current snapshot and are retained as metadata, not used as a
    historical permission timeline.
    """
    token = (permission or "").strip()
    if phase == "MAIN_CONTINUOUS_TRADING":
        return token == "MAIN_SESSION_AVAILABLE"
    prefix = PHASE_PERMISSION_PREFIXES.get(phase)
    if prefix is None:
        return False
    expected_start = "HISTORICAL_M1_ACTIVITY_CONFIRMED;" + prefix
    if not token.startswith(expected_start):
        return False
    state = token[len(expected_start):]
    return state in VALID_CURRENT_FLAG_STATES


def read_csv(path: Path, required: set[str]) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(path)
    rows: list[dict[str, str]] = []
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle, delimiter=DELIMITER)
        fields = set(reader.fieldnames or [])
        missing = sorted(required - fields)
        if missing:
            raise ValueError(f"{path.name}: missing columns: {missing}")
        for line_no, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(f"{path.name}:{line_no}: malformed row width")
            rows.append({k: (v or "").strip() for k, v in row.items() if k is not None})
    return rows


def fmt(value: float | None) -> str:
    return "" if value is None else f"{value:.10f}"


def ema_series(values: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    if len(values) < period:
        return result
    alpha = 2.0 / (period + 1.0)
    current = sum(values[:period]) / period
    result[period - 1] = current
    for index in range(period, len(values)):
        current = values[index] * alpha + current * (1.0 - alpha)
        result[index] = current
    return result


def rsi_series(closes: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return result
    gains: list[float] = []
    losses: list[float] = []
    for index in range(1, period + 1):
        change = closes[index] - closes[index - 1]
        gains.append(max(change, 0.0))
        losses.append(max(-change, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    def value(gain: float, loss: float) -> float:
        if gain == 0.0 and loss == 0.0:
            return 50.0
        if loss == 0.0:
            return 100.0
        if gain == 0.0:
            return 0.0
        rs = gain / loss
        return 100.0 - (100.0 / (1.0 + rs))

    result[period] = value(avg_gain, avg_loss)
    for index in range(period + 1, len(closes)):
        change = closes[index] - closes[index - 1]
        gain = max(change, 0.0)
        loss = max(-change, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        result[index] = value(avg_gain, avg_loss)
    return result


def atr_series(highs: list[float], lows: list[float], closes: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return result
    true_ranges: list[float] = []
    for index in range(len(closes)):
        if index == 0:
            tr = highs[index] - lows[index]
        else:
            tr = max(
                highs[index] - lows[index],
                abs(highs[index] - closes[index - 1]),
                abs(lows[index] - closes[index - 1]),
            )
        true_ranges.append(tr)
    current = sum(true_ranges[1:period + 1]) / period
    result[period] = current
    for index in range(period + 1, len(closes)):
        current = (current * (period - 1) + true_ranges[index]) / period
        result[index] = current
    return result


def momentum_series(closes: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(closes)
    for index in range(period, len(closes)):
        result[index] = closes[index] - closes[index - period]
    return result


def calculate_indicators(eligible: list[dict[str, Any]]) -> list[dict[str, float | None]]:
    closes = [float(row["close_num"]) for row in eligible]
    highs = [float(row["high_num"]) for row in eligible]
    lows = [float(row["low_num"]) for row in eligible]
    ema20 = ema_series(closes, EMA_FAST)
    ema50 = ema_series(closes, EMA_SLOW)
    rsi14 = rsi_series(closes, RSI_PERIOD)
    atr14 = atr_series(highs, lows, closes, ATR_PERIOD)
    momentum10 = momentum_series(closes, MOMENTUM_PERIOD)
    result = []
    for index, row in enumerate(eligible):
        atr_pct = None
        if atr14[index] is not None and closes[index] > 0:
            atr_pct = atr14[index] / closes[index] * 100.0
        result.append({
            "ema20": ema20[index],
            "ema50": ema50[index],
            "rsi14": rsi14[index],
            "atr14": atr14[index],
            "atr_pct": atr_pct,
            "momentum10": momentum10[index],
        })
    return result


def validate_m5_row(row: dict[str, str], symbol: str, previous: datetime | None) -> datetime:
    if row["symbol"] != symbol:
        raise ValueError(f"{symbol}: unexpected symbol {row['symbol']!r}")
    stamp = parse_datetime(row["datetime"], f"{symbol} M5 datetime")
    if stamp.minute % 5 != 0 or stamp.second != 0:
        raise ValueError(f"{symbol}: M5 timestamp is not five-minute aligned: {row['datetime']}")
    if previous is not None and stamp <= previous:
        raise ValueError(f"{symbol}: duplicate or unordered M5 timestamp {row['datetime']}")
    if parse_int(row["interval"], "interval") != 5:
        raise ValueError(f"{symbol}: interval is not 5 at {row['datetime']}")
    o = parse_finite(row["open"], "open")
    h = parse_finite(row["high"], "high")
    lo = parse_finite(row["low"], "low")
    c = parse_finite(row["close"], "close")
    value = parse_finite(row["value"], "value")
    volume = parse_int(row["volume"], "volume")
    m1_count = parse_int(row["m1_count"], "m1_count")
    if min(o, h, lo, c) <= 0:
        raise ValueError(f"{symbol}: non-positive OHLC at {row['datetime']}")
    if h < max(o, c, lo) or lo > min(o, c, h):
        raise ValueError(f"{symbol}: invalid OHLC geometry at {row['datetime']}")
    if value < 0 or volume < 0:
        raise ValueError(f"{symbol}: negative volume/value at {row['datetime']}")
    if not 1 <= m1_count <= 5:
        raise ValueError(f"{symbol}: M1 count outside 1..5 at {row['datetime']}")
    expected_quality = "COMPLETE_M1_5_OF_5" if m1_count == 5 else f"INCOMPLETE_M1_{m1_count}_OF_5"
    if row["bar_quality"] != expected_quality:
        raise ValueError(f"{symbol}: bar_quality/m1_count mismatch at {row['datetime']}")
    return stamp


def prepare_symbol(symbol: str, m5_rows: list[dict[str, str]], overlay_rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], dict[str, Any]]:
    overlay_map: dict[tuple[str, str], dict[str, str]] = {}
    for row in overlay_rows:
        key = (row["symbol"], row["datetime"])
        if key in overlay_map:
            raise ValueError(f"{symbol}: duplicate overlay key {key}")
        overlay_map[key] = row

    m5_by_key: dict[tuple[str, str], dict[str, str]] = {}
    previous_stamp: datetime | None = None
    parsed_m5: list[tuple[dict[str, str], datetime]] = []
    for row in m5_rows:
        stamp = validate_m5_row(row, symbol, previous_stamp)
        previous_stamp = stamp
        key = (symbol, row["datetime"])
        if key in m5_by_key:
            raise ValueError(f"{symbol}: duplicate source M5 key {key}")
        m5_by_key[key] = row
        parsed_m5.append((row, stamp))

    if len(m5_by_key) != len(overlay_map):
        source_keys = set(m5_by_key)
        overlay_keys = set(overlay_map)
        missing = sorted(source_keys - overlay_keys)[:3]
        extra = sorted(overlay_keys - source_keys)[:3]
        raise ValueError(
            f"{symbol}: M5/overlay row count mismatch {len(m5_by_key)} vs {len(overlay_map)}; "
            f"missing_overlay={missing}; extra_overlay={extra}"
        )

    eligible: list[dict[str, Any]] = []
    previous_eligible_stamp: datetime | None = None
    previous_eligible_source_index: int | None = None
    overlay_by_key = overlay_map

    output_by_key: dict[tuple[str, str], dict[str, str]] = {}
    for source_index, (m5, stamp) in enumerate(parsed_m5):
        key = (symbol, m5["datetime"])
        ov = overlay_by_key.get(key)
        if ov is None:
            raise ValueError(f"{symbol}: missing overlay row for {key}")
        if ov["symbol"] != symbol or ov["datetime"] != m5["datetime"]:
            raise ValueError(f"{symbol}: overlay join mismatch for {key}")
        if ov["bar_quality"] != m5["bar_quality"] or parse_int(ov["m1_count"], "overlay m1_count") != parse_int(m5["m1_count"], "m5 m1_count"):
            raise ValueError(f"{symbol}: overlay/source bar quality mismatch at {m5['datetime']}")
        if ov["session_date"] != stamp.date().isoformat():
            raise ValueError(f"{symbol}: overlay session_date mismatch at {m5['datetime']}")
        if ov["decision_eligible"] not in {"Y", "N"}:
            raise ValueError(f"{symbol}: invalid decision_eligible flag at {m5['datetime']}")
        if ov["decision_eligible"] == "Y":
            if m5["bar_quality"] != "COMPLETE_M1_5_OF_5" or parse_int(m5["m1_count"], "m1_count") != 5:
                raise ValueError(f"{symbol}: incomplete bar marked decision eligible at {m5['datetime']}")
            if ov["session_phase"] not in {
                "MORNING_CONTINUOUS_TRADING", "MAIN_CONTINUOUS_TRADING",
                "EVENING_CONTINUOUS_TRADING", "DSWD_CONTINUOUS_TRADING",
            }:
                raise ValueError(f"{symbol}: non-continuous phase marked decision eligible at {m5['datetime']}")
            if not validate_eligible_phase_permission(ov["session_phase"], ov["phase_permission"]):
                raise ValueError(
                    f"{symbol}: invalid Session-Aware v0.2 permission for "
                    f"{ov['session_phase']} at {m5['datetime']}: {ov['phase_permission']!r}"
                )
            if ov["quality_flag"] != "COMPLETE_CONTINUOUS_BAR":
                raise ValueError(f"{symbol}: inconsistent quality flag on eligible bar at {m5['datetime']}")

            item = {
                "datetime": m5["datetime"],
                "stamp": stamp,
                "source_index": source_index,
                "close_num": parse_finite(m5["close"], "close"),
                "high_num": parse_finite(m5["high"], "high"),
                "low_num": parse_finite(m5["low"], "low"),
                "sequence": len(eligible) + 1,
                "previous_stamp": previous_eligible_stamp,
                "minutes_since_previous": (stamp - previous_eligible_stamp).total_seconds() / 60.0 if previous_eligible_stamp else None,
                "skipped_source_bars": source_index - previous_eligible_source_index - 1 if previous_eligible_source_index is not None else None,
            }
            eligible.append(item)
            previous_eligible_stamp = stamp
            previous_eligible_source_index = source_index

        base = {field: m5[field] for field in [
            "datetime", "symbol", "interval", "open", "high", "low", "close",
            "volume", "value", "m1_count", "first_m1", "last_m1", "bar_quality",
        ]}
        base.update({
            "session_date": ov["session_date"],
            "session_type": ov["session_type"],
            "session_phase": ov["session_phase"],
            "capture_state": ov["capture_state"],
            "phase_permission": ov["phase_permission"],
            "quality_flag": ov["quality_flag"],
            "decision_eligible": ov["decision_eligible"],
            "eligible_sequence": "",
            "previous_eligible_datetime": "",
            "minutes_since_previous_eligible": "",
            "skipped_source_m5_bars": "",
            "indicator_context_flag": "NOT_IN_INDICATOR_STREAM",
            "ema20": "", "ema50": "", "rsi14": "", "atr14": "",
            "atr_pct": "", "momentum10": "",
            "indicator_ready": "N",
            "indicator_status": "NOT_DECISION_ELIGIBLE" if ov["decision_eligible"] == "N" else "PENDING",
            "scanner_input_eligible": "N",
        })
        output_by_key[key] = base

    computed = calculate_indicators(eligible)
    eligible_lookup: dict[tuple[str, str], tuple[dict[str, Any], dict[str, float | None]]] = {}
    for item, values in zip(eligible, computed):
        eligible_lookup[(symbol, item["datetime"])] = (item, values)

    ready_count = 0
    gap_count = 0
    max_gap = 0.0
    for key, (item, values) in eligible_lookup.items():
        out = output_by_key[key]
        seq = int(item["sequence"])
        previous = item["previous_stamp"]
        minutes = item["minutes_since_previous"]
        skipped = item["skipped_source_bars"]
        if previous is None:
            context = "FIRST_ELIGIBLE_BAR"
        elif minutes is not None and minutes > 5.0:
            context = "ELIGIBLE_TIME_GAP"
            gap_count += 1
            max_gap = max(max_gap, float(minutes))
        else:
            context = "CONTIGUOUS_5M"
        out["eligible_sequence"] = str(seq)
        out["previous_eligible_datetime"] = previous.strftime(TIME_FORMAT) if previous else ""
        out["minutes_since_previous_eligible"] = fmt(minutes)
        out["skipped_source_m5_bars"] = str(skipped) if skipped is not None else ""
        out["indicator_context_flag"] = context
        for name in ("ema20", "ema50", "rsi14", "atr14", "atr_pct", "momentum10"):
            out[name] = fmt(values[name])
        ready = all(values[name] is not None for name in ("ema20", "ema50", "rsi14", "atr14", "atr_pct", "momentum10"))
        out["indicator_ready"] = "Y" if ready else "N"
        out["indicator_status"] = "READY" if ready else "WARMUP"
        out["scanner_input_eligible"] = "Y" if ready else "N"
        if ready:
            ready_count += 1

    # Output follows original source chronology, including retained non-eligible rows.
    output_rows = [output_by_key[(symbol, row["datetime"])] for row, _ in parsed_m5]
    eligible_count = len(eligible)
    summary = {
        "symbol": symbol,
        "source_m5_rows": len(parsed_m5),
        "decision_eligible_m5": eligible_count,
        "indicator_ready_m5": ready_count,
        "scanner_input_eligible_m5": ready_count,
        "warmup_eligible_m5": eligible_count - ready_count,
        "non_decision_eligible_m5": len(parsed_m5) - eligible_count,
        "eligible_time_gaps_over_5m": gap_count,
        "max_minutes_since_previous_eligible": round(max_gap, 6),
        "first_eligible_datetime": eligible[0]["datetime"] if eligible else "",
        "last_eligible_datetime": eligible[-1]["datetime"] if eligible else "",
        "last_indicator_ready_datetime": next((r["datetime"] for r in reversed(output_rows) if r["indicator_ready"] == "Y"), ""),
        "status": "PASS" if len(output_rows) == len(parsed_m5) and ready_count > 0 else "REVIEW",
    }
    return output_rows, summary


def write_csv_atomic(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    if path.exists():
        raise FileExistsError(f"Output already exists; refusing to overwrite: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    try:
        with temp.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, delimiter=DELIMITER, extrasaction="raise")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temp, path)
    except Exception:
        if temp.exists():
            temp.unlink()
        raise


def build_markdown_report(date_key: str, symbols: list[str], summary: list[dict[str, Any]], total_rows: int) -> str:
    lines = [
        "# PROJECT ALPHA — Session-Aware Indicators v0.2",
        "",
        f"Dataset: `{date_key}`",
        "Mode: LOCAL READ ONLY. No network, no QUIK, no orders.",
        "",
        "## Method",
        "",
        "- Indicators are calculated independently per instrument.",
        "- Only rows with `decision_eligible=Y` enter the indicator stream.",
        "- Non-eligible rows are retained in the output with blank indicators.",
        "- Indicators use only current and prior eligible bars; no future bars are used.",
        "- The eligible-bar sequence carries across verified sessions; gaps are explicitly tagged.",
        "- EMA uses an SMA seed; RSI and ATR use Wilder smoothing; Momentum is close[t] minus close[t-10].",
        "- `scanner_input_eligible=Y` means all configured indicators are warmed up; it is not a BUY/SELL signal or trade approval.",
        "",
        "## Summary",
        "",
        f"- Source M5 / output rows: **{total_rows:,}**",
        f"- Symbols: **{len(symbols)}**",
        f"- Indicator-ready rows: **{sum(int(r['indicator_ready_m5']) for r in summary):,}**",
        f"- Decision-eligible rows still in warm-up: **{sum(int(r['warmup_eligible_m5']) for r in summary):,}**",
        "",
        "| Symbol | M5 | Decision eligible | Indicator ready | Warm-up | Non-eligible | Eligible gaps >5m | Max elapsed min |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summary:
        lines.append(
            f"| {row['symbol']} | {int(row['source_m5_rows']):,} | {int(row['decision_eligible_m5']):,} | "
            f"{int(row['indicator_ready_m5']):,} | {int(row['warmup_eligible_m5']):,} | "
            f"{int(row['non_decision_eligible_m5']):,} | {int(row['eligible_time_gaps_over_5m']):,} | "
            f"{float(row['max_minutes_since_previous_eligible']):.2f} |"
        )
    lines += [
        "",
        "## Safety and limitations",
        "",
        "- This is an indicator-preparation layer, not a strategy, backtest, profitability result, or trade approval.",
        "- No indicator value is emitted for auction, partial, permission-blocked, unverified, or capture-in-progress bars.",
        "- A gap between eligible bars is recorded; it is not automatically classified as a feed defect.",
        "- Original M1, M5, coverage and Session-Aware outputs are not modified.",
        "- No synthetic candles are created.",
        "- No QUIK connection or order placement occurs.",
        "",
    ]
    return "\n".join(lines)


def run_self_test() -> int:
    # Verify indicator warm-up boundaries and no-look-ahead behaviour.
    values = [float(i + 100) for i in range(60)]
    ema20 = ema_series(values, 20)
    ema50 = ema_series(values, 50)
    rsi = rsi_series(values, 14)
    atr = atr_series([v + 1 for v in values], [v - 1 for v in values], values, 14)
    mom = momentum_series(values, 10)
    assert ema20[18] is None and ema20[19] is not None
    assert ema50[48] is None and ema50[49] is not None
    assert rsi[13] is None and rsi[14] is not None and rsi[14] == 100.0
    assert atr[13] is None and atr[14] is not None
    assert mom[9] is None and mom[10] == 10.0
    assert ema20[-1] is not None and ema50[-1] is not None
    assert all(x is not None for x in [rsi[-1], atr[-1], mom[-1]])

    # A deterministic join fixture: non-eligible auction/partial rows must not
    # enter calculations, but must remain in the output.
    m5_rows = []
    overlay_rows = []
    for index in range(60):
        stamp = datetime(2026, 11, 2, 10, 0) + __import__("datetime").timedelta(minutes=5 * index)
        stamp_s = stamp.strftime(TIME_FORMAT)
        eligible = index not in {3, 8}
        count = 5 if eligible else 4
        quality = "COMPLETE_M1_5_OF_5" if eligible else "INCOMPLETE_M1_4_OF_5"
        px = 100.0 + index
        m5_rows.append({
            "datetime": stamp_s, "symbol": "TEST", "interval": "5",
            "open": str(px), "high": str(px + 1), "low": str(px - 1), "close": str(px + 0.5),
            "volume": "100", "value": "10000", "m1_count": str(count),
            "first_m1": stamp_s, "last_m1": stamp_s, "bar_quality": quality,
        })
        overlay_rows.append({
            "symbol": "TEST", "datetime": stamp_s, "session_date": "2026-11-02",
            "session_type": "STANDARD_EXTENDED", "session_phase": "MAIN_CONTINUOUS_TRADING" if eligible else "CLOSING_AUCTION",
            "bar_quality": quality, "m1_count": str(count), "capture_state": "HISTORICAL_DATE_CLOSED_BY_DATASET_END",
            "partial_class": "" if eligible else "CONTINUOUS_BAR_MISSING_ONE_M1_CANDLE",
            "morning_session_flag": "Y", "evening_session_flag": "Y", "weekend_session_flag": "Y",
            "phase_permission": "MAIN_SESSION_AVAILABLE" if eligible else "AUCTION_NOT_SIGNAL_ELIGIBLE",
            "quality_flag": "COMPLETE_CONTINUOUS_BAR" if eligible else "AUCTION_BAR_NOT_FOR_CONTINUOUS_SIGNAL",
            "decision_eligible": "Y" if eligible else "N",
        })
    built, summary = prepare_symbol("TEST", m5_rows, overlay_rows)
    assert len(built) == 60
    assert summary["decision_eligible_m5"] == 58
    assert summary["non_decision_eligible_m5"] == 2
    assert built[3]["ema20"] == "" and built[3]["scanner_input_eligible"] == "N"
    assert built[49]["eligible_sequence"] == "48"  # two excluded bars do not enter the stream
    assert built[51]["indicator_ready"] == "Y"
    assert built[51]["scanner_input_eligible"] == "Y"
    assert built[51]["skipped_source_m5_bars"] == "0"

    # Session-Aware v0.2 permissions: current Master flags are metadata, not
    # historical permission gates once M1 activity has been observed.
    assert validate_eligible_phase_permission(
        "MORNING_CONTINUOUS_TRADING",
        "HISTORICAL_M1_ACTIVITY_CONFIRMED;CURRENT_MORNING_FLAG_YES",
    )
    assert validate_eligible_phase_permission(
        "MORNING_CONTINUOUS_TRADING",
        "HISTORICAL_M1_ACTIVITY_CONFIRMED;CURRENT_MORNING_FLAG_NO",
    )
    assert validate_eligible_phase_permission(
        "EVENING_CONTINUOUS_TRADING",
        "HISTORICAL_M1_ACTIVITY_CONFIRMED;CURRENT_EVENING_FLAG_UNKNOWN",
    )
    assert validate_eligible_phase_permission(
        "DSWD_CONTINUOUS_TRADING",
        "HISTORICAL_M1_ACTIVITY_CONFIRMED;CURRENT_WEEKEND_DSWD_FLAG_NO",
    )
    assert validate_eligible_phase_permission("MAIN_CONTINUOUS_TRADING", "MAIN_SESSION_AVAILABLE")
    assert not validate_eligible_phase_permission("MORNING_CONTINUOUS_TRADING", "MORNING_FLAG_YES")
    assert not validate_eligible_phase_permission(
        "MORNING_CONTINUOUS_TRADING",
        "NO_HISTORICAL_M1_ACTIVITY;CURRENT_MORNING_FLAG_YES",
    )
    assert not validate_eligible_phase_permission("OPENING_AUCTION", "MAIN_SESSION_AVAILABLE")
    print("SELF-TEST PASSED: indicator formulas, warm-up, overlay join, permission semantics, non-eligible exclusion, no-look-ahead alignment")
    print("No project data was read or modified.")
    return 0


def process_dataset(root: Path, symbols: list[str]) -> dict[str, Any]:
    session_dir = root / "coverage_audit_v01" / SESSION_DIRNAME
    overlay_path = session_dir / OVERLAY_FILENAME
    session_meta_path = session_dir / "alpha_session_aware_meta_v02.json"
    if not session_meta_path.exists():
        raise FileNotFoundError(f"Session-Aware v0.2 metadata is missing: {session_meta_path}")
    session_meta = json.loads(session_meta_path.read_text(encoding="utf-8"))
    if str(session_meta.get("version")) != "0.2" or session_meta.get("dataset") != root.name:
        raise ValueError("Session-Aware metadata version/dataset does not match requested v0.2 dataset")
    if set(session_meta.get("symbols", [])) != set(symbols):
        raise ValueError("Session-Aware metadata symbols do not match requested symbols")
    overlay_rows_all = read_csv(overlay_path, OVERLAY_REQUIRED)

    overlay_by_symbol: dict[str, list[dict[str, str]]] = {s: [] for s in symbols}
    for row in overlay_rows_all:
        symbol = row["symbol"]
        if symbol not in overlay_by_symbol:
            raise ValueError(f"Overlay contains unexpected symbol: {symbol}")
        overlay_by_symbol[symbol].append(row)

    all_output: list[dict[str, str]] = []
    summaries: list[dict[str, Any]] = []
    for symbol in symbols:
        m5_path = root / "m5" / f"{symbol}_m5.csv"
        m5_rows = read_csv(m5_path, M5_REQUIRED)
        overlay_rows = overlay_by_symbol[symbol]
        output_rows, summary = prepare_symbol(symbol, m5_rows, overlay_rows)
        all_output.extend(output_rows)
        summaries.append(summary)
        print(
            f"{symbol}: M5={summary['source_m5_rows']:,}; "
            f"eligible={summary['decision_eligible_m5']:,}; "
            f"ready={summary['indicator_ready_m5']:,}; "
            f"warm-up={summary['warmup_eligible_m5']:,}; "
            f"non-eligible={summary['non_decision_eligible_m5']:,}; "
            f"eligible gaps>5m={summary['eligible_time_gaps_over_5m']:,}"
        )

    output_dir = session_dir.parent / OUTPUT_DIRNAME
    output_dir.mkdir(parents=True, exist_ok=True)
    combined_path = output_dir / COMBINED_OUTPUT
    summary_path = output_dir / SUMMARY_OUTPUT
    report_path = output_dir / "PROJECT_ALPHA_SESSION_INDICATORS_V02.md"
    meta_path = output_dir / "alpha_session_indicators_meta_v02.json"
    for path in (combined_path, summary_path, report_path, meta_path):
        if path.exists():
            raise FileExistsError(f"Output already exists; refusing to overwrite: {path}")

    write_csv_atomic(combined_path, OUTPUT_FIELDS, all_output)
    write_csv_atomic(summary_path, SUMMARY_FIELDS, summaries)
    report_text = build_markdown_report(root.name, symbols, summaries, len(all_output))
    report_path.write_text(report_text, encoding="utf-8")
    meta = {
        "module": "PROJECT_ALPHA_SESSION_AWARE_INDICATORS",
        "version": VERSION,
        "date_key": root.name,
        "symbols": symbols,
        "mode": "LOCAL_READ_ONLY_NO_NETWORK_NO_QUIK_NO_ORDERS",
        "inputs": {
            "session_overlay": str(overlay_path),
            "m5_dir": str(root / "m5"),
        },
        "outputs": {
            "combined_indicators": str(combined_path),
            "summary": str(summary_path),
            "report": str(report_path),
        },
        "indicator_parameters": {
            "ema_fast": EMA_FAST, "ema_slow": EMA_SLOW,
            "rsi_period": RSI_PERIOD, "atr_period": ATR_PERIOD,
            "momentum_period": MOMENTUM_PERIOD,
            "ema_seed": "SMA",
            "rsi_smoothing": "Wilder",
            "atr_smoothing": "Wilder",
            "atr_pct": "ATR14 / close * 100",
            "momentum": "close[t] - close[t-10]",
        },
        "eligibility_policy": "Only decision_eligible=Y rows enter each symbol indicator stream; all source rows are retained in output.",
        "source_rows": len(all_output),
        "decision_eligible_rows": sum(int(r["decision_eligible_m5"]) for r in summaries),
        "indicator_ready_rows": sum(int(r["indicator_ready_m5"]) for r in summaries),
        "no_orders": True,
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "output_dir": output_dir,
        "rows": len(all_output),
        "eligible": meta["decision_eligible_rows"],
        "ready": meta["indicator_ready_rows"],
        "summary": summaries,
        "combined_path": combined_path,
        "summary_path": summary_path,
        "report_path": report_path,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="PROJECT ALPHA Session-Aware Indicators v0.2")
    parser.add_argument("--date-key", help="Dataset key YYYYMMDD_YYYYMMDD")
    parser.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return run_self_test()
    if not args.date_key or not re.fullmatch(r"\d{8}_\d{8}", args.date_key):
        print("ERROR: --date-key is required in YYYYMMDD_YYYYMMDD form")
        return 2
    root = HISTORY_ROOT / args.date_key
    if not root.exists():
        print("ERROR: dataset folder not found:", root)
        return 2
    symbols = [s.upper() for s in args.symbols]
    print("=" * 76)
    print("PROJECT ALPHA — SESSION-AWARE INDICATORS ENGINE v0.2")
    print("Dataset:", root)
    print("Symbols:", ", ".join(symbols))
    print("Mode: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS")
    print("Indicator input: complete decision-eligible continuous-session bars only")
    print("=" * 76)
    try:
        result = process_dataset(root, symbols)
        print("\n--- SUMMARY ---")
        print("Source M5 rows:", f"{result['rows']:,}")
        print("Decision-eligible rows:", f"{result['eligible']:,}")
        print("Indicator-ready rows:", f"{result['ready']:,}")
        print("Warm-up rows:", f"{result['eligible'] - result['ready']:,}")
        print("\nOUTPUT DIRECTORY:", result["output_dir"])
        print("Combined indicators:", result["combined_path"])
        print("Summary:", result["summary_path"])
        print("Report:", result["report_path"])
        print("STATUS: SESSION-AWARE INDICATORS COMPLETED")
        print("Source M1/M5/overlay files were not modified.")
        print("Non-eligible rows retained with blank indicators.")
        print("No synthetic candles. No QUIK. No orders.")
        print("=" * 76)
        return 0
    except Exception as exc:
        print("\nSESSION-AWARE INDICATORS ERROR:", type(exc).__name__, str(exc))
        print("Source data was not modified. No network, QUIK, or trading operations were performed.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
