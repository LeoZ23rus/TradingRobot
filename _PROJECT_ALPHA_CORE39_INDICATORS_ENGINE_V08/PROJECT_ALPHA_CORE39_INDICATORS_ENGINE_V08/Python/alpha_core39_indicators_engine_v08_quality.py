from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

VERSION = "0.8"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DEFAULT_ROOT = Path(r"C:\New\TradingRobot")
DATASET_KEY = "20260825_20261122"
INPUT_DIRNAME = "core39_m5_activity_aware_review_v07"
INPUT_FILENAME = "core39_m5_observed_continuous_all_v07.csv"
OUTPUT_DIRNAME = "core39_indicators_engine_v08"
OUTPUT_FILENAME = "core39_m5_indicators_observed_and_strict_v08.csv"
SUMMARY_FILENAME = "core39_indicator_summary_by_symbol_session_v08.csv"
META_FILENAME = "core39_indicators_meta_v08.json"
SESSIONS = {
    "WEEKDAY_UDS_CONTINUOUS", "WEEKDAY_MAIN_CONTINUOUS",
    "WEEKDAY_VDS_CONTINUOUS", "DSVS_CONTINUOUS",
}
TOL = 1e-8
INDICATORS = ["ema20", "ema50", "rsi14", "atr14", "atr_pct", "momentum10"]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def parse_dt(s: str) -> datetime:
    return datetime.strptime(s, TIME_FORMAT)


def parse_float(s: str, field: str) -> float:
    x = float(s)
    if not math.isfinite(x):
        raise ValueError(f"non-finite {field}")
    return x


def reference_ema(x: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(x)
    if len(x) < period:
        return out
    seed = sum(x[:period]) / period
    out[period - 1] = seed
    weight = 2.0 / (period + 1.0)
    for i in range(period, len(x)):
        seed = weight * x[i] + (1.0 - weight) * seed
        out[i] = seed
    return out


def reference_rsi(closes: list[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out
    differences = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    up = [max(v, 0.0) for v in differences]
    down = [max(-v, 0.0) for v in differences]
    avg_up = sum(up[:period]) / period
    avg_down = sum(down[:period]) / period

    def value(g: float, l: float) -> float:
        if g == 0.0 and l == 0.0:
            return 50.0
        if l == 0.0:
            return 100.0
        if g == 0.0:
            return 0.0
        ratio = g / l
        return 100.0 - (100.0 / (1.0 + ratio))

    out[period] = value(avg_up, avg_down)
    for i in range(period + 1, len(closes)):
        delta = differences[i - 1]
        avg_up = (avg_up * (period - 1) + max(delta, 0.0)) / period
        avg_down = (avg_down * (period - 1) + max(-delta, 0.0)) / period
        out[i] = value(avg_up, avg_down)
    return out


def reference_atr(highs: list[float], lows: list[float], closes: list[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out
    tr = [highs[0] - lows[0]]
    for i in range(1, len(closes)):
        tr.append(max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1])))
    current = sum(tr[1:period + 1]) / period
    out[period] = current
    for i in range(period + 1, len(closes)):
        current = (current * (period - 1) + tr[i]) / period
        out[i] = current
    return out


def reference_momentum(closes: list[float], period: int = 10) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    for i in range(period, len(closes)):
        out[i] = closes[i] - closes[i - period]
    return out


def independent_series(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    closes = [r["close"] for r in rows]
    highs = [r["high"] for r in rows]
    lows = [r["low"] for r in rows]
    ema20 = reference_ema(closes, 20)
    ema50 = reference_ema(closes, 50)
    rsi14 = reference_rsi(closes, 14)
    atr14 = reference_atr(highs, lows, closes, 14)
    mom10 = reference_momentum(closes, 10)
    expected = []
    last_stamp = None
    last_date = None
    for i, row in enumerate(rows):
        stamp = row["stamp"]
        elapsed = (stamp - last_stamp).total_seconds() / 60.0 if last_stamp is not None else None
        transition = last_date is not None and last_date != row["calendar_date"]
        same_date_skipped = None
        if elapsed is not None and not transition:
            slots = elapsed / 5.0
            if not math.isclose(slots, round(slots), abs_tol=1e-9):
                raise ValueError(f"independent QA: not 5-minute aligned interval {elapsed}")
            same_date_skipped = int(round(slots)) - 1
        values = {
            "ema20": ema20[i], "ema50": ema50[i], "rsi14": rsi14[i],
            "atr14": atr14[i],
            "atr_pct": (atr14[i] / row["close"] * 100.0) if atr14[i] is not None and row["close"] != 0 else None,
            "momentum10": mom10[i],
        }
        expected.append({
            "sequence": i + 1,
            "previous_datetime": last_stamp.strftime(TIME_FORMAT) if last_stamp else "",
            "elapsed_minutes": elapsed,
            "calendar_date_transition": transition,
            "same_date_skipped_5m_slots": same_date_skipped,
            "values": values,
            "ready": all(v is not None for v in values.values()),
        })
        last_stamp = stamp
        last_date = row["calendar_date"]
    return expected


def check_num(actual: str, expected: float | None, context: str, errors: list[str]) -> None:
    if expected is None:
        if actual != "":
            errors.append(f"{context}: expected blank, got {actual!r}")
        return
    try:
        got = float(actual)
    except (TypeError, ValueError):
        errors.append(f"{context}: expected numeric {expected}, got {actual!r}")
        return
    if not math.isfinite(got) or not math.isclose(got, expected, rel_tol=0.0, abs_tol=TOL):
        errors.append(f"{context}: got {got:.12g}, expected {expected:.12g}")


def compare_stream_row(actual: dict[str, str], prefix: str, expected: dict[str, Any], errors: list[str], key: str) -> None:
    exp_sequence = str(expected["sequence"])
    if actual.get(f"{prefix}_sequence_v08") != exp_sequence:
        errors.append(f"{key} {prefix}: sequence mismatch")
    if actual.get(f"{prefix}_previous_datetime_v08") != expected["previous_datetime"]:
        errors.append(f"{key} {prefix}: previous datetime mismatch")
    exp_elapsed = "" if expected["elapsed_minutes"] is None else f"{expected['elapsed_minutes']:.10f}"
    if actual.get(f"{prefix}_elapsed_minutes_v08") != exp_elapsed:
        errors.append(f"{key} {prefix}: elapsed minutes mismatch")
    transition_field = f"{prefix}_calendar_date_transition_v08"
    exp_transition = "Y" if expected["calendar_date_transition"] else "N"
    if actual.get(transition_field) != exp_transition:
        errors.append(f"{key} {prefix}: calendar date transition mismatch")
    if prefix == "observed":
        exp_skipped = "" if expected["same_date_skipped_5m_slots"] is None else str(expected["same_date_skipped_5m_slots"])
        if actual.get("observed_same_date_skipped_5m_slots_v08") != exp_skipped:
            errors.append(f"{key} observed: same-date skipped-slot mismatch")
    else:
        if actual.get("strict_skipped_observed_rows_v08") != str(expected["strict_skipped_observed_rows"]):
            errors.append(f"{key} strict: skipped observed-row count mismatch")
    for name, value in expected["values"].items():
        check_num(actual.get(f"{prefix}_{name}_v08", ""), value, f"{key} {prefix} {name}", errors)
    ready = "Y" if expected["ready"] else "N"
    status = "READY" if expected["ready"] else "WARMUP"
    if actual.get(f"{prefix}_indicator_ready_v08") != ready:
        errors.append(f"{key} {prefix}: readiness mismatch")
    if actual.get(f"{prefix}_indicator_status_v08") != status:
        errors.append(f"{key} {prefix}: status mismatch")


def run_self_test() -> int:
    values = [50.0 + i * 0.75 for i in range(60)]
    rows = [{"stamp": datetime(2026, 1, 1, 10, 0) + __import__("datetime").timedelta(minutes=i * 5),
             "calendar_date": "2026-01-01", "high": v + 1, "low": v - 1, "close": v}
            for i, v in enumerate(values)]
    result = independent_series(rows)
    assert result[18]["values"]["ema20"] is None
    assert result[19]["values"]["ema20"] is not None
    assert result[48]["values"]["ema50"] is None
    assert result[49]["values"]["ema50"] is not None
    assert result[13]["values"]["rsi14"] is None
    assert result[14]["values"]["rsi14"] == 100.0
    assert result[14]["values"]["atr14"] is not None
    assert result[10]["values"]["momentum10"] == 7.5
    assert result[49]["ready"]
    # Calendar-date transitions are not miscounted as skipped scheduled intraday slots.
    cross = [{"stamp": datetime(2026, 1, 1, 18, 55), "calendar_date": "2026-01-01", "high": 11.0, "low": 9.0, "close": 10.0},
             {"stamp": datetime(2026, 1, 2, 10, 0), "calendar_date": "2026-01-02", "high": 12.0, "low": 10.0, "close": 11.0}]
    trans = independent_series(cross)
    assert trans[1]["calendar_date_transition"] is True
    assert trans[1]["same_date_skipped_5m_slots"] is None
    print("SELF-TEST: PASSED")
    print("Independent EMA/RSI/ATR/Momentum formulas, warm-up boundaries and date-transition semantics validated.")
    print("No project files read or written.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Independent QA for CORE39 Indicators Engine v0.8")
    parser.add_argument("--root", default=str(DEFAULT_ROOT))
    parser.add_argument("--date-key", default=DATASET_KEY)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return run_self_test()

    root = Path(args.root)
    history = root / "TradingRobotData" / "alpha_multistock_history_v01" / args.date_key
    input_dir = history / INPUT_DIRNAME
    input_path = input_dir / INPUT_FILENAME
    output_dir = history / OUTPUT_DIRNAME
    output_path = output_dir / OUTPUT_FILENAME
    summary_path = output_dir / SUMMARY_FILENAME
    meta_path = output_dir / META_FILENAME

    print("=" * 78)
    print("PROJECT ALPHA — CORE39 INDICATORS ENGINE INDEPENDENT QA v0.8")
    print("Mode: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS")
    print("=" * 78)
    errors: list[str] = []
    try:
        for file_path in (input_path, output_path, summary_path, meta_path):
            if not file_path.exists():
                raise FileNotFoundError(file_path)
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if str(meta.get("version")) != VERSION or meta.get("status") != "CORE39_INDICATORS_CALCULATED":
            raise ValueError("Metadata version/status mismatch")
        input_hash_before = sha256_file(input_path)
        if input_hash_before != meta.get("input_sha256_before") or meta.get("input_hash_unchanged") is not True:
            raise ValueError("Input hash does not match engine metadata")

        stored_summary: dict[tuple[str, str], dict[str, str]] = {}
        with summary_path.open("r", newline="", encoding="utf-8-sig") as handle:
            summary_reader = csv.DictReader(handle, delimiter=";")
            for row in summary_reader:
                key = (row["symbol"], row["session_class_v06"])
                if key in stored_summary:
                    errors.append(f"duplicate summary key {key}")
                stored_summary[key] = row

        total_input = total_output = total_strict = total_sparse = 0
        total_obs_ready = total_strict_ready = 0
        symbols: set[str] = set()
        seen_group_keys: set[tuple[str, str]] = set()
        seen_symbol_datetime: set[tuple[str, str]] = set()
        expected_summary: dict[tuple[str, str], dict[str, Any]] = {}

        def flush_group(group_key: tuple[str, str] | None,
                        source_group: list[dict[str, Any]],
                        output_group: list[dict[str, str]]) -> None:
            nonlocal total_strict, total_sparse, total_obs_ready, total_strict_ready
            if group_key is None:
                return
            if len(source_group) != len(output_group):
                errors.append(f"{group_key}: in-memory stream row count mismatch")
                return
            observed_expected = independent_series(source_group)
            strict_source_indices = [i for i, row in enumerate(source_group) if row["m1_count"] == 5]
            strict_group = [source_group[i] for i in strict_source_indices]
            strict_expected = independent_series(strict_group)
            previous_strict_source_index = None
            strict_expected_by_index: dict[int, dict[str, Any]] = {}
            for strict_index, source_index in enumerate(strict_source_indices):
                result = strict_expected[strict_index]
                result["strict_skipped_observed_rows"] = (0 if previous_strict_source_index is None
                                                           else source_index - previous_strict_source_index - 1)
                strict_expected_by_index[source_index] = result
                previous_strict_source_index = source_index

            # Every observed row is independently recalculated; strict values exist only on 5/5 rows.
            for i, (source, actual) in enumerate(zip(source_group, output_group)):
                key_text = f"{group_key[0]} {source['datetime']} {group_key[1]}"
                compare_stream_row(actual, "observed", observed_expected[i], errors, key_text)
                strict_expected_row = strict_expected_by_index.get(i)
                if strict_expected_row is None:
                    strict_blank_fields = [
                        "strict_sequence_v08", "strict_previous_datetime_v08", "strict_elapsed_minutes_v08",
                        "strict_skipped_observed_rows_v08", "strict_ema20_v08", "strict_ema50_v08",
                        "strict_rsi14_v08", "strict_atr14_v08", "strict_atr_pct_v08", "strict_momentum10_v08",
                    ]
                    for field in strict_blank_fields:
                        if actual.get(field, "") != "":
                            errors.append(f"{key_text}: sparse row must have blank {field}")
                    if (actual.get("strict_indicator_ready_v08") != "N"
                            or actual.get("strict_indicator_status_v08") != "NOT_STRICT_5OF5"
                            or actual.get("strict_calendar_date_transition_v08") != ""):
                        errors.append(f"{key_text}: sparse strict status mismatch")
                else:
                    compare_stream_row(actual, "strict", strict_expected_row, errors, key_text)
                if actual.get("indicator_stream_context_v08") != "SYMBOL_X_SESSION_CLASS_STREAM_CARRY":
                    errors.append(f"{key_text}: stream context mismatch")
                if len(errors) > 25:
                    raise ValueError("Too many row-level QA errors; first 25: " + " | ".join(errors[:25]))

            obs_n = len(source_group)
            strict_n = len(strict_group)
            sparse_n = obs_n - strict_n
            obs_ready = sum(1 for r in observed_expected if r["ready"])
            strict_ready = sum(1 for r in strict_expected if r["ready"])
            total_strict += strict_n
            total_sparse += sparse_n
            total_obs_ready += obs_ready
            total_strict_ready += strict_ready
            obs_same_date_gaps = sum(1 for r in observed_expected if not r["calendar_date_transition"] and r["elapsed_minutes"] is not None and r["elapsed_minutes"] > 5)
            strict_same_date_gaps = sum(1 for r in strict_expected if not r["calendar_date_transition"] and r["elapsed_minutes"] is not None and r["elapsed_minutes"] > 5)
            obs_date_transitions = sum(1 for r in observed_expected if r["calendar_date_transition"])
            strict_date_transitions = sum(1 for r in strict_expected if r["calendar_date_transition"])
            obs_same_date_elapsed = [r["elapsed_minutes"] for r in observed_expected if not r["calendar_date_transition"] and r["elapsed_minutes"] is not None]
            strict_same_date_elapsed = [r["elapsed_minutes"] for r in strict_expected if not r["calendar_date_transition"] and r["elapsed_minutes"] is not None]
            expected_summary[group_key] = {
                "observed_m5_rows": obs_n,
                "observed_indicator_ready_rows": obs_ready,
                "observed_warmup_rows": obs_n - obs_ready,
                "observed_same_date_gaps_over_5m": obs_same_date_gaps,
                "observed_cross_calendar_date_transitions": obs_date_transitions,
                "observed_max_same_date_elapsed_minutes": max(obs_same_date_elapsed, default=0.0),
                "strict_5of5_rows": strict_n,
                "strict_indicator_ready_rows": strict_ready,
                "strict_warmup_rows": strict_n - strict_ready,
                "strict_same_date_gaps_over_5m": strict_same_date_gaps,
                "strict_cross_calendar_date_transitions": strict_date_transitions,
                "strict_max_same_date_elapsed_minutes": max(strict_same_date_elapsed, default=0.0),
                "sparse_1to4_rows": sparse_n,
                "sparse_share_pct": sparse_n / obs_n * 100.0 if obs_n else 0.0,
            }

        current_group_key: tuple[str, str] | None = None
        source_group: list[dict[str, Any]] = []
        output_group: list[dict[str, str]] = []
        last_stamp_in_group: datetime | None = None

        with input_path.open("r", newline="", encoding="utf-8-sig") as source_handle, output_path.open("r", newline="", encoding="utf-8-sig") as output_handle:
            source_reader = csv.DictReader(source_handle, delimiter=";")
            output_reader = csv.DictReader(output_handle, delimiter=";")
            source_fields = list(source_reader.fieldnames or [])
            output_fields = set(output_reader.fieldnames or [])
            required_output = set(source_fields) | {
                "observed_sequence_v08", "observed_previous_datetime_v08", "observed_elapsed_minutes_v08",
                "observed_calendar_date_transition_v08", "observed_same_date_skipped_5m_slots_v08",
                "observed_ema20_v08", "observed_ema50_v08", "observed_rsi14_v08", "observed_atr14_v08",
                "observed_atr_pct_v08", "observed_momentum10_v08", "observed_indicator_ready_v08", "observed_indicator_status_v08",
                "strict_sequence_v08", "strict_previous_datetime_v08", "strict_elapsed_minutes_v08",
                "strict_calendar_date_transition_v08", "strict_skipped_observed_rows_v08",
                "strict_ema20_v08", "strict_ema50_v08", "strict_rsi14_v08", "strict_atr14_v08",
                "strict_atr_pct_v08", "strict_momentum10_v08", "strict_indicator_ready_v08", "strict_indicator_status_v08",
                "indicator_stream_context_v08",
            }
            missing_fields = required_output - output_fields
            if missing_fields:
                raise ValueError(f"Output missing fields: {sorted(missing_fields)}")

            sentinel = object()
            for line_no, pair in enumerate(__import__("itertools").zip_longest(source_reader, output_reader, fillvalue=sentinel), start=2):
                src, actual = pair
                if src is sentinel or actual is sentinel:
                    errors.append("Input/output row counts differ")
                    break
                total_input += 1
                total_output += 1
                for field in source_fields:
                    if src.get(field, "") != actual.get(field, ""):
                        errors.append(f"line {line_no}: source field changed: {field}")
                        break

                symbol = src["symbol"]
                session = src["session_class_v06"]
                group_key = (symbol, session)
                symbols.add(symbol)
                if session not in SESSIONS:
                    errors.append(f"line {line_no}: unknown session {session}")
                    continue
                if group_key != current_group_key:
                    flush_group(current_group_key, source_group, output_group)
                    source_group = []
                    output_group = []
                    last_stamp_in_group = None
                    if group_key in seen_group_keys:
                        errors.append(f"non-contiguous repeated group in source: {group_key}")
                    seen_group_keys.add(group_key)
                    current_group_key = group_key
                stamp = parse_dt(src["datetime"])
                if last_stamp_in_group is not None and stamp <= last_stamp_in_group:
                    errors.append(f"line {line_no}: unordered/duplicate timestamp in {group_key}")
                last_stamp_in_group = stamp
                symbol_dt_key = (symbol, src["datetime"])
                if symbol_dt_key in seen_symbol_datetime:
                    errors.append(f"line {line_no}: duplicate symbol/datetime {symbol_dt_key}")
                seen_symbol_datetime.add(symbol_dt_key)
                m1_count = int(src["m1_count"])
                if not 1 <= m1_count <= 5:
                    errors.append(f"line {line_no}: M1 count outside 1..5")
                source_group.append({
                    "datetime": src["datetime"],
                    "stamp": stamp,
                    "calendar_date": src["calendar_date"],
                    "high": parse_float(src["high"], "high"),
                    "low": parse_float(src["low"], "low"),
                    "close": parse_float(src["close"], "close"),
                    "m1_count": m1_count,
                })
                output_group.append(actual)
                if total_input % 100000 == 0:
                    print(f"QA rows checked: {total_input:,}")
            flush_group(current_group_key, source_group, output_group)

        if total_input != 590081 or total_output != 590081:
            errors.append(f"row totals mismatch: input={total_input}, output={total_output}")
        if len(symbols) != 39 or len(expected_summary) != 156:
            errors.append(f"universe/grid mismatch: symbols={len(symbols)}, streams={len(expected_summary)}")
        if set(stored_summary) != set(expected_summary):
            errors.append(f"summary grid mismatch: actual={len(stored_summary)}, expected={len(expected_summary)}")

        integer_fields = ["observed_m5_rows", "observed_indicator_ready_rows", "observed_warmup_rows",
                          "observed_same_date_gaps_over_5m", "observed_cross_calendar_date_transitions",
                          "strict_5of5_rows", "strict_indicator_ready_rows", "strict_warmup_rows",
                          "strict_same_date_gaps_over_5m", "strict_cross_calendar_date_transitions", "sparse_1to4_rows"]
        float_fields = ["observed_max_same_date_elapsed_minutes", "strict_max_same_date_elapsed_minutes", "sparse_share_pct"]
        for key, expected in expected_summary.items():
            row = stored_summary.get(key)
            if row is None:
                continue
            for field in integer_fields:
                if int(row[field]) != int(expected[field]):
                    errors.append(f"summary {key} {field} mismatch")
            for field in float_fields:
                if not math.isclose(float(row[field]), float(expected[field]), rel_tol=0, abs_tol=TOL):
                    errors.append(f"summary {key} {field} mismatch")
            if row.get("status") != "PASS":
                errors.append(f"summary {key} not PASS")

        input_hash_after = sha256_file(input_path)
        if input_hash_before != input_hash_after or meta.get("input_sha256_after") != input_hash_after:
            errors.append("input SHA256 changed or metadata hash mismatch")
        if meta.get("source_observed_rows") != total_input:
            errors.append("metadata source row count mismatch")
        if meta.get("observed_rows_with_m1_count_5") != total_strict or meta.get("observed_rows_with_m1_count_1_to_4") != total_sparse:
            errors.append("metadata strict/sparse counts mismatch")
        if meta.get("observed_indicator_ready_rows") != total_obs_ready or meta.get("strict_indicator_ready_rows") != total_strict_ready:
            errors.append("metadata ready counts mismatch")
        if any(meta.get(flag) is not False for flag in ("future_data_used", "candles_created", "forward_fill", "network_or_quik", "orders_sent")):
            errors.append("metadata safety flags mismatch")

        print("Input rows:", total_input)
        print("Output rows:", total_output)
        print("Symbols / streams:", len(symbols), "/", len(expected_summary))
        print("Observed 5/5 / sparse:", total_strict, "/", total_sparse)
        print("Observed ready:", total_obs_ready)
        print("Strict ready:", total_strict_ready)
        print("Independent QA errors:", len(errors))
        if errors:
            for item in errors[:50]:
                print("FAIL |", item)
            print("STATUS: CORE39 INDICATORS INDEPENDENT QA FAILED")
            return 1
        print("PASS | one-to-one source/output row reconciliation")
        print("PASS | independent mathematical recalculation")
        print("PASS | observed and strict streams remain separate")
        print("PASS | session classes remain separate")
        print("PASS | calendar-date transitions are not treated as intraday missing slots")
        print("PASS | summary reconciliation and input SHA256")
        print("STATUS: CORE39 INDICATORS INDEPENDENT QA PASSED (0 failures)")
        print("This validates calculation and data integrity, not trading profitability or approval.")
        return 0
    except Exception as exc:
        print("\nINDEPENDENT QA ERROR:", type(exc).__name__, str(exc))
        print("No source files were modified. No network/QUIK/orders.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
