from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

# ============================================================
# PROJECT ALPHA
# MODULE: SESSION-AWARE INDICATORS QUALITY AUDIT
# VERSION: 0.1
# MODE: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS
# ============================================================

VERSION = "0.2.1"
DEFAULT_SYMBOLS = ["GAZP", "LKOH", "SBER", "OZON", "T"]
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DELIMITER = ";"
EMA_FAST = 20
EMA_SLOW = 50
RSI_PERIOD = 14
ATR_PERIOD = 14
MOMENTUM_PERIOD = 10
TOLERANCE = 1e-8

PROJECT_ROOT = Path(__file__).resolve().parents[1]
HISTORY_ROOT = PROJECT_ROOT / "TradingRobotData" / "alpha_multistock_history_v01"
SESSION_DIRNAME = "session_aware_v021"
SESSION_META_FILENAME = "alpha_session_aware_meta_v021.json"
SESSION_META_VERSION = "0.2.1"
OUTPUT_DIRNAME = "session_indicators_v021"
OVERLAY_FILENAME = "alpha_multistock_session_m5_overlay_v02.csv"
COMBINED_OUTPUT = "alpha_multistock_session_indicators_v021.csv"
SUMMARY_OUTPUT = "alpha_multistock_session_indicator_summary_v021.csv"

M5_FIELDS = [
    "datetime", "symbol", "interval", "open", "high", "low", "close",
    "volume", "value", "m1_count", "first_m1", "last_m1", "bar_quality",
]
OVERLAY_REQUIRED = {
    "symbol", "datetime", "session_date", "session_type", "session_phase",
    "bar_quality", "m1_count", "capture_state", "partial_class",
    "morning_session_flag", "evening_session_flag", "weekend_session_flag",
    "phase_permission", "quality_flag", "decision_eligible",
}
INDICATOR_FIELDS = ["ema20", "ema50", "rsi14", "atr14", "atr_pct", "momentum10"]
OUTPUT_REQUIRED = set(M5_FIELDS + [
    "session_date", "session_type", "session_phase", "capture_state",
    "phase_permission", "quality_flag", "decision_eligible",
    "eligible_sequence", "previous_eligible_datetime",
    "minutes_since_previous_eligible", "skipped_source_m5_bars",
    "indicator_context_flag", "ema20", "ema50", "rsi14", "atr14",
    "atr_pct", "momentum10", "indicator_ready", "indicator_status",
    "scanner_input_eligible",
])
SUMMARY_FIELDS = [
    "symbol", "source_m5_rows", "decision_eligible_m5", "indicator_ready_m5",
    "scanner_input_eligible_m5", "warmup_eligible_m5", "non_decision_eligible_m5",
    "eligible_time_gaps_over_5m", "max_minutes_since_previous_eligible",
    "first_eligible_datetime", "last_eligible_datetime",
    "last_indicator_ready_datetime", "status",
]


def read_csv(path: Path, required: set[str] | None = None) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(path)
    rows = []
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle, delimiter=DELIMITER)
        if required:
            missing = sorted(required - set(reader.fieldnames or []))
            if missing:
                raise ValueError(f"{path.name}: missing columns {missing}")
        for line_no, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(f"{path.name}:{line_no}: malformed row width")
            rows.append({k: (v or "").strip() for k, v in row.items() if k is not None})
    return rows



def phase_permission_is_valid(phase: str, permission: str) -> bool:
    """Validate permission emitted by Session-Aware v0.2/v0.2.1.

    Historical source M1 activity is explicit evidence for a historically traded
    morning/evening/DSWD phase. The current instrument-master flag remains in the
    permission string for audit, but it is not a historical permission timeline.
    """
    direct = {
        "MORNING_CONTINUOUS_TRADING": "MORNING_FLAG_YES",
        "MAIN_CONTINUOUS_TRADING": "MAIN_SESSION_AVAILABLE",
        "EVENING_CONTINUOUS_TRADING": "EVENING_FLAG_YES",
        "DSWD_CONTINUOUS_TRADING": "WEEKEND_DSWD_FLAG_YES",
    }
    if permission == direct.get(phase):
        return True
    labels = {
        "MORNING_CONTINUOUS_TRADING": "MORNING",
        "EVENING_CONTINUOUS_TRADING": "EVENING",
        "DSWD_CONTINUOUS_TRADING": "WEEKEND_DSWD",
    }
    label = labels.get(phase)
    if not label:
        return False
    allowed = {
        f"HISTORICAL_M1_ACTIVITY_CONFIRMED;CURRENT_{label}_FLAG_{state}"
        for state in ("YES", "NO", "UNKNOWN")
    }
    return permission in allowed


def dt(value: str, field: str) -> datetime:
    try:
        return datetime.strptime(value, TIME_FORMAT)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc


def number(value: str, field: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc
    if not math.isfinite(result):
        raise ValueError(f"Non-finite {field}: {value!r}")
    return result


def integer(value: str, field: str) -> int:
    try:
        result = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc
    return result


def ema(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    alpha = 2.0 / (period + 1.0)
    current = sum(values[:period]) / period
    out[period - 1] = current
    for i in range(period, len(values)):
        current = alpha * values[i] + (1.0 - alpha) * current
        out[i] = current
    return out


def rsi(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) <= period:
        return out
    ups = []
    downs = []
    for i in range(1, period + 1):
        d = values[i] - values[i - 1]
        ups.append(max(d, 0.0))
        downs.append(max(-d, 0.0))
    ag = sum(ups) / period
    al = sum(downs) / period

    def calc(g: float, l: float) -> float:
        if g == 0 and l == 0:
            return 50.0
        if l == 0:
            return 100.0
        if g == 0:
            return 0.0
        relative = g / l
        return 100.0 - 100.0 / (1.0 + relative)

    out[period] = calc(ag, al)
    for i in range(period + 1, len(values)):
        d = values[i] - values[i - 1]
        ag = (ag * (period - 1) + max(d, 0.0)) / period
        al = (al * (period - 1) + max(-d, 0.0)) / period
        out[i] = calc(ag, al)
    return out


def atr(highs: list[float], lows: list[float], closes: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out
    tr = []
    for i in range(len(closes)):
        if i == 0:
            tr.append(highs[i] - lows[i])
        else:
            tr.append(max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1])))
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


def close_enough(actual: str, expected: float | None, field: str, key: str) -> bool:
    if expected is None:
        return actual == ""
    try:
        value = float(actual)
    except (TypeError, ValueError):
        print(f"ERROR {key} {field}: expected numeric {expected}, got {actual!r}")
        return False
    if not math.isfinite(value) or not math.isclose(value, expected, rel_tol=0.0, abs_tol=TOLERANCE):
        print(f"ERROR {key} {field}: actual={value:.12g}, expected={expected:.12g}")
        return False
    return True


def expected_by_symbol(symbol: str, m5_rows: list[dict[str, str]], overlay_rows: list[dict[str, str]]) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[str, int | float | str]]:
    ov_map = {}
    for row in overlay_rows:
        key = (row["symbol"], row["datetime"])
        if key in ov_map:
            raise ValueError(f"{symbol}: duplicate overlay key {key}")
        ov_map[key] = row
    eligible = []
    source_map = {}
    previous_source_dt = None
    for source_index, row in enumerate(m5_rows):
        if row["symbol"] != symbol:
            raise ValueError(f"{symbol}: wrong source symbol {row['symbol']}")
        stamp = dt(row["datetime"], "source M5 datetime")
        if previous_source_dt is not None and stamp <= previous_source_dt:
            raise ValueError(f"{symbol}: source M5 chronology/duplicate error at {row['datetime']}")
        previous_source_dt = stamp
        if integer(row["interval"], "interval") != 5:
            raise ValueError(f"{symbol}: invalid interval at {row['datetime']}")
        key = (symbol, row["datetime"])
        if key in source_map:
            raise ValueError(f"{symbol}: duplicate source key {key}")
        ov = ov_map.get(key)
        if ov is None:
            raise ValueError(f"{symbol}: source row missing overlay {key}")
        if ov["bar_quality"] != row["bar_quality"] or integer(ov["m1_count"], "overlay m1_count") != integer(row["m1_count"], "m1_count"):
            raise ValueError(f"{symbol}: overlay/source quality mismatch {key}")
        if ov["decision_eligible"] not in {"Y", "N"}:
            raise ValueError(f"{symbol}: invalid decision flag {key}")
        if ov["decision_eligible"] == "Y":
            if row["bar_quality"] != "COMPLETE_M1_5_OF_5" or integer(row["m1_count"], "m1_count") != 5:
                raise ValueError(f"{symbol}: incomplete bar marked eligible {key}")
            if ov["session_phase"] not in {
                "MORNING_CONTINUOUS_TRADING", "MAIN_CONTINUOUS_TRADING",
                "EVENING_CONTINUOUS_TRADING", "DSWD_CONTINUOUS_TRADING",
            }:
                raise ValueError(f"{symbol}: non-continuous bar marked eligible {key}")
            if not phase_permission_is_valid(ov["session_phase"], ov["phase_permission"]) or ov["quality_flag"] != "COMPLETE_CONTINUOUS_BAR":
                raise ValueError(f"{symbol}: session permission/quality mismatch on eligible bar {key}")
            eligible.append({
                "key": key,
                "source_index": source_index,
                "stamp": stamp,
                "close": number(row["close"], "close"),
                "high": number(row["high"], "high"),
                "low": number(row["low"], "low"),
            })
        source_map[key] = (row, ov)
    if len(ov_map) != len(source_map):
        raise ValueError(f"{symbol}: source/overlay counts differ: {len(source_map)} vs {len(ov_map)}")
    extra = set(ov_map) - set(source_map)
    if extra:
        raise ValueError(f"{symbol}: overlay has extra keys: {sorted(extra)[:3]}")

    closes = [x["close"] for x in eligible]
    highs = [x["high"] for x in eligible]
    lows = [x["low"] for x in eligible]
    e20 = ema(closes, EMA_FAST)
    e50 = ema(closes, EMA_SLOW)
    r14 = rsi(closes, RSI_PERIOD)
    a14 = atr(highs, lows, closes, ATR_PERIOD)
    mom10 = momentum(closes, MOMENTUM_PERIOD)

    expected = {}
    previous_eligible = None
    previous_source_index = None
    ready_count = 0
    gap_count = 0
    max_gap = 0.0
    for i, item in enumerate(eligible):
        key = item["key"]
        elapsed = (item["stamp"] - previous_eligible).total_seconds() / 60 if previous_eligible else None
        skipped = item["source_index"] - previous_source_index - 1 if previous_source_index is not None else None
        if previous_eligible is None:
            context = "FIRST_ELIGIBLE_BAR"
        elif elapsed is not None and elapsed > 5:
            context = "ELIGIBLE_TIME_GAP"
            gap_count += 1
            max_gap = max(max_gap, elapsed)
        else:
            context = "CONTIGUOUS_5M"
        vals = {
            "ema20": e20[i], "ema50": e50[i], "rsi14": r14[i], "atr14": a14[i],
            "atr_pct": a14[i] / item["close"] * 100.0 if a14[i] is not None else None,
            "momentum10": mom10[i],
        }
        ready = all(v is not None for v in vals.values())
        if ready:
            ready_count += 1
        expected[key] = {
            "values": vals,
            "sequence": i + 1,
            "previous_datetime": previous_eligible.strftime(TIME_FORMAT) if previous_eligible else "",
            "elapsed": elapsed,
            "skipped": skipped,
            "context": context,
            "ready": ready,
        }
        previous_eligible = item["stamp"]
        previous_source_index = item["source_index"]

    summary = {
        "source_m5_rows": len(m5_rows),
        "decision_eligible_m5": len(eligible),
        "indicator_ready_m5": ready_count,
        "scanner_input_eligible_m5": ready_count,
        "warmup_eligible_m5": len(eligible) - ready_count,
        "non_decision_eligible_m5": len(m5_rows) - len(eligible),
        "eligible_time_gaps_over_5m": gap_count,
        "max_minutes_since_previous_eligible": round(max_gap, 6),
        "first_eligible_datetime": eligible[0]["stamp"].strftime(TIME_FORMAT) if eligible else "",
        "last_eligible_datetime": eligible[-1]["stamp"].strftime(TIME_FORMAT) if eligible else "",
    }
    return expected, summary


def run_self_test() -> int:
    # Independent indicator formula checks and warm-up boundaries.
    vals = [100.0 + i for i in range(60)]
    assert ema(vals, 20)[18] is None and ema(vals, 20)[19] is not None
    assert ema(vals, 50)[48] is None and ema(vals, 50)[49] is not None
    assert rsi(vals, 14)[13] is None and rsi(vals, 14)[14] == 100.0
    assert atr([x + 1 for x in vals], [x - 1 for x in vals], vals, 14)[14] is not None
    assert momentum(vals, 10)[10] == 10.0

    cases = [
        ("MAIN_CONTINUOUS_TRADING", "MAIN_SESSION_AVAILABLE", True),
        ("MORNING_CONTINUOUS_TRADING", "MORNING_FLAG_YES", True),
        ("MORNING_CONTINUOUS_TRADING", "HISTORICAL_M1_ACTIVITY_CONFIRMED;CURRENT_MORNING_FLAG_YES", True),
        ("EVENING_CONTINUOUS_TRADING", "HISTORICAL_M1_ACTIVITY_CONFIRMED;CURRENT_EVENING_FLAG_UNKNOWN", True),
        ("DSWD_CONTINUOUS_TRADING", "HISTORICAL_M1_ACTIVITY_CONFIRMED;CURRENT_WEEKEND_DSWD_FLAG_NO", True),
        ("DSWD_CONTINUOUS_TRADING", "NO_HISTORICAL_M1_ACTIVITY;CURRENT_WEEKEND_DSWD_FLAG_YES", False),
        ("DSWD_CONTINUOUS_TRADING", "HISTORICAL_M1_ACTIVITY_CONFIRMED;CURRENT_MORNING_FLAG_YES", False),
        ("OPENING_AUCTION", "AUCTION_NOT_SIGNAL_ELIGIBLE", False),
    ]
    for phase, permission, expected in cases:
        actual = phase_permission_is_valid(phase, permission)
        if actual != expected:
            raise AssertionError(f"permission check mismatch: {phase} / {permission}: {actual} != {expected}")

    # Regression: Session-Aware producer v0.2.1 writes the v021 filename and version.
    valid_meta = {"version": "0.2.1", "dataset": "fixture_dataset"}
    # Exercise the same stdlib JSON parser used by the file-based QA path.
    valid_meta = json.loads(json.dumps(valid_meta))
    if str(valid_meta.get("version")) != SESSION_META_VERSION:
        raise AssertionError("Session-Aware v0.2.1 metadata version was rejected")
    if SESSION_META_FILENAME != "alpha_session_aware_meta_v021.json":
        raise AssertionError("Session-Aware v0.2.1 metadata filename mismatch")
    invalid_legacy_meta = {"version": "0.2", "dataset": "fixture_dataset"}
    if str(invalid_legacy_meta.get("version")) == SESSION_META_VERSION:
        raise AssertionError("Legacy v0.2 metadata must not satisfy the v0.2.1 contract")

    print("SELF-TEST PASSED: EMA/RSI/ATR/Momentum formulas, warm-up boundaries, session permissions, historical M1 evidence, DSWD, JSON metadata parsing, and v0.2.1 filename/version contract.")
    print("Synthetic permission/metadata cases only. No project data was read or modified.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PROJECT ALPHA Session-Aware Indicators QA v0.2.1")
    parser.add_argument("--date-key", help="Dataset key YYYYMMDD_YYYYMMDD")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS)
    args = parser.parse_args()
    if args.self_test:
        return run_self_test()
    if not args.date_key or not re.fullmatch(r"\d{8}_\d{8}", args.date_key):
        print("ERROR: --date-key is required in YYYYMMDD_YYYYMMDD form")
        return 2

    root = HISTORY_ROOT / args.date_key
    session_dir = root / "coverage_audit_v01" / SESSION_DIRNAME
    output_dir = session_dir.parent / OUTPUT_DIRNAME
    output_path = output_dir / COMBINED_OUTPUT
    summary_path = output_dir / SUMMARY_OUTPUT
    symbols = [s.upper() for s in args.symbols]

    print("=" * 76)
    print("PROJECT ALPHA — SESSION-AWARE INDICATORS QUALITY AUDIT v0.2.1")
    print("Dataset:", root)
    print("Mode: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS")
    print("=" * 76)
    try:
        if not output_path.exists() or not summary_path.exists():
            raise FileNotFoundError("Session-aware indicator outputs are missing")
        output_rows = read_csv(output_path, OUTPUT_REQUIRED)
        stored_summary = read_csv(summary_path, set(SUMMARY_FIELDS))
        output_by_symbol: dict[str, list[dict[str, str]]] = defaultdict(list)
        for row in output_rows:
            output_by_symbol[row["symbol"]].append(row)

        session_meta_path = session_dir / SESSION_META_FILENAME
        if not session_meta_path.exists():
            raise FileNotFoundError(f"Session-Aware v{SESSION_META_VERSION} metadata is missing: {session_meta_path}")
        session_meta = json.loads(session_meta_path.read_text(encoding="utf-8"))
        if str(session_meta.get("version")) != SESSION_META_VERSION or session_meta.get("dataset") != root.name:
            raise ValueError("Session-Aware v0.2.1 metadata version/dataset mismatch")
        indicator_meta_path = output_dir / "alpha_session_indicators_meta_v021.json"
        if not indicator_meta_path.exists():
            raise FileNotFoundError(f"Session indicator v0.2 metadata is missing: {indicator_meta_path}")
        indicator_meta = json.loads(indicator_meta_path.read_text(encoding="utf-8"))
        if str(indicator_meta.get("version")) != "0.2.1" or indicator_meta.get("date_key") != root.name:
            raise ValueError("Session indicator metadata version/dataset mismatch")

        overlay_all = read_csv(session_dir / OVERLAY_FILENAME, OVERLAY_REQUIRED)
        overlay_by_symbol: dict[str, list[dict[str, str]]] = {s: [] for s in symbols}
        for overlay_row in overlay_all:
            if overlay_row["symbol"] not in overlay_by_symbol:
                raise ValueError(f"Unexpected overlay symbol: {overlay_row['symbol']}")
            overlay_by_symbol[overlay_row["symbol"]].append(overlay_row)

        total_errors = 0
        total_expected = 0
        total_ready = 0
        total_eligible = 0
        for symbol in symbols:
            source_rows = read_csv(root / "m5" / f"{symbol}_m5.csv", set(M5_FIELDS))
            overlay_rows = overlay_by_symbol[symbol]
            expected, summary = expected_by_symbol(symbol, source_rows, overlay_rows)
            overlay_map = {(row["symbol"], row["datetime"]): row for row in overlay_rows}
            actual_rows = output_by_symbol.get(symbol, [])
            errors = 0
            if len(actual_rows) != len(source_rows):
                print(f"ERROR {symbol}: output rows {len(actual_rows)} != source M5 {len(source_rows)}")
                errors += 1
            actual_map = {}
            prev_dt = None
            for row in actual_rows:
                key = (row["symbol"], row["datetime"])
                if key in actual_map:
                    print(f"ERROR {symbol}: duplicate output key {key}")
                    errors += 1
                actual_map[key] = row
                stamp = dt(row["datetime"], "output datetime")
                if prev_dt is not None and stamp <= prev_dt:
                    print(f"ERROR {symbol}: output chronology error at {row['datetime']}")
                    errors += 1
                prev_dt = stamp

            source_map = {(symbol, row["datetime"]): row for row in source_rows}
            for key, source in source_map.items():
                actual = actual_map.get(key)
                if actual is None:
                    print(f"ERROR {symbol}: missing output key {key}")
                    errors += 1
                    continue
                for field in M5_FIELDS:
                    if actual.get(field, "") != source.get(field, ""):
                        print(f"ERROR {symbol} {key} {field}: output differs from source")
                        errors += 1
                ov = overlay_map.get(key)
                if ov is None:
                    errors += 1
                    continue
                for field in ("session_date", "session_type", "session_phase", "capture_state", "phase_permission", "quality_flag", "decision_eligible"):
                    if actual.get(field, "") != ov.get(field, ""):
                        print(f"ERROR {symbol} {key} {field}: output differs from session overlay")
                        errors += 1
                exp = expected.get(key)
                if exp is None:
                    if actual["decision_eligible"] != "N":
                        print(f"ERROR {symbol} {key}: expected non-eligible")
                        errors += 1
                    for field in INDICATOR_FIELDS:
                        if actual.get(field, "") != "":
                            print(f"ERROR {symbol} {key} {field}: non-eligible row must be blank")
                            errors += 1
                    if actual["indicator_ready"] != "N" or actual["scanner_input_eligible"] != "N" or actual["indicator_status"] != "NOT_DECISION_ELIGIBLE":
                        print(f"ERROR {symbol} {key}: incorrect non-eligible status")
                        errors += 1
                    if actual["eligible_sequence"] or actual["previous_eligible_datetime"] or actual["minutes_since_previous_eligible"] or actual["skipped_source_m5_bars"]:
                        print(f"ERROR {symbol} {key}: non-eligible row has eligible-sequence metadata")
                        errors += 1
                else:
                    if actual["decision_eligible"] != "Y":
                        print(f"ERROR {symbol} {key}: eligible source row lost eligibility")
                        errors += 1
                    if actual["eligible_sequence"] != str(exp["sequence"]):
                        print(f"ERROR {symbol} {key}: eligible sequence mismatch")
                        errors += 1
                    if actual["previous_eligible_datetime"] != exp["previous_datetime"]:
                        print(f"ERROR {symbol} {key}: previous eligible datetime mismatch")
                        errors += 1
                    expected_elapsed = "" if exp["elapsed"] is None else f"{exp['elapsed']:.10f}"
                    if actual["minutes_since_previous_eligible"] != expected_elapsed:
                        print(f"ERROR {symbol} {key}: elapsed minutes mismatch")
                        errors += 1
                    expected_skipped = "" if exp["skipped"] is None else str(exp["skipped"])
                    if actual["skipped_source_m5_bars"] != expected_skipped:
                        print(f"ERROR {symbol} {key}: skipped source M5 bars mismatch")
                        errors += 1
                    if actual["indicator_context_flag"] != exp["context"]:
                        print(f"ERROR {symbol} {key}: indicator context mismatch")
                        errors += 1
                    for field, value in exp["values"].items():
                        if not close_enough(actual.get(field, ""), value, field, f"{symbol} {key[1]}"):
                            errors += 1
                    expected_ready = "Y" if exp["ready"] else "N"
                    expected_status = "READY" if exp["ready"] else "WARMUP"
                    if actual["indicator_ready"] != expected_ready or actual["scanner_input_eligible"] != expected_ready or actual["indicator_status"] != expected_status:
                        print(f"ERROR {symbol} {key}: ready/status flag mismatch")
                        errors += 1

            stored_symbol_summary = [r for r in stored_summary if r["symbol"] == symbol]
            if len(stored_symbol_summary) != 1:
                print(f"ERROR {symbol}: summary rows={len(stored_symbol_summary)}, expected 1")
                errors += 1
            else:
                actual_summary = stored_symbol_summary[0]
                for field in ("source_m5_rows", "decision_eligible_m5", "indicator_ready_m5", "scanner_input_eligible_m5", "warmup_eligible_m5", "non_decision_eligible_m5", "eligible_time_gaps_over_5m"):
                    if integer(actual_summary[field], field) != int(summary[field]):
                        print(f"ERROR {symbol} summary {field}: actual={actual_summary[field]}, expected={summary[field]}")
                        errors += 1
                if not math.isclose(number(actual_summary["max_minutes_since_previous_eligible"], "max gap"), float(summary["max_minutes_since_previous_eligible"]), rel_tol=0, abs_tol=TOLERANCE):
                    print(f"ERROR {symbol}: max eligible gap mismatch")
                    errors += 1
                for field in ("first_eligible_datetime", "last_eligible_datetime"):
                    if actual_summary[field] != summary[field]:
                        print(f"ERROR {symbol} summary {field} mismatch")
                        errors += 1
                last_ready = next((r["datetime"] for r in reversed(actual_rows) if r["indicator_ready"] == "Y"), "")
                if actual_summary["last_indicator_ready_datetime"] != last_ready:
                    print(f"ERROR {symbol}: last_indicator_ready_datetime mismatch")
                    errors += 1
                if actual_summary["status"] != "PASS":
                    print(f"ERROR {symbol}: summary status is not PASS")
                    errors += 1

            print(
                f"{symbol}: {'PASS' if errors == 0 else 'FAIL'} | "
                f"M5={len(source_rows):,} | eligible={summary['decision_eligible_m5']:,} | "
                f"ready={summary['indicator_ready_m5']:,} | warm-up={summary['warmup_eligible_m5']:,} | "
                f"non-eligible={summary['non_decision_eligible_m5']:,} | errors={errors}"
            )
            total_errors += errors
            total_expected += len(source_rows)
            total_ready += int(summary["indicator_ready_m5"])
            total_eligible += int(summary["decision_eligible_m5"])

        unexpected_symbols = set(output_by_symbol) - set(symbols)
        if unexpected_symbols:
            print("ERROR: unexpected output symbols:", sorted(unexpected_symbols))
            total_errors += 1
        if len(output_rows) != total_expected:
            print(f"ERROR: total output rows {len(output_rows)} != expected {total_expected}")
            total_errors += 1

        print("\n--- TOTALS ---")
        print("Symbols passed:", len(symbols) if total_errors == 0 else "see failures")
        print("M5 rows checked:", total_expected)
        print("Decision-eligible rows:", total_eligible)
        print("Indicator-ready rows:", total_ready)
        print("Errors:", total_errors)
        print("\nFINAL RESULT")
        if total_errors == 0 and total_expected > 0:
            print("STATUS: SESSION-AWARE INDICATORS VALIDATION PASSED")
            print("Indicators independently recomputed from decision-eligible continuous-session bars.")
            print("Non-eligible source rows retained with blank indicators.")
            print("No future bars used. No QUIK. No orders.")
            return 0
        print("STATUS: SESSION-AWARE INDICATORS VALIDATION FAILED")
        print("Do not use these outputs in a scanner until discrepancies are resolved.")
        return 1
    except Exception as exc:
        print("\nQUALITY AUDIT ERROR:", type(exc).__name__, str(exc))
        print("All source data was read only. No network, QUIK, or trading operations were performed.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
