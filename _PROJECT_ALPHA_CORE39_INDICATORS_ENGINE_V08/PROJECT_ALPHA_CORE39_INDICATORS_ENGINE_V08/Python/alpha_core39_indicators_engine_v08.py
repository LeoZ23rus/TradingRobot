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
PERIODS = {"ema20": 20, "ema50": 50, "rsi14": 14, "atr14": 14, "momentum10": 10}
EXPECTED_SESSIONS = {
    "WEEKDAY_UDS_CONTINUOUS",
    "WEEKDAY_MAIN_CONTINUOUS",
    "WEEKDAY_VDS_CONTINUOUS",
    "DSVS_CONTINUOUS",
}
DEFAULT_ROOT = Path(r"C:\New\TradingRobot")
DATASET_KEY = "20260825_20261122"
INPUT_DIRNAME = "core39_m5_activity_aware_review_v07"
INPUT_FILENAME = "core39_m5_observed_continuous_all_v07.csv"
INPUT_META = "core39_m5_activity_review_meta_v07.json"
OUTPUT_DIRNAME = "core39_indicators_engine_v08"
OUTPUT_FILENAME = "core39_m5_indicators_observed_and_strict_v08.csv"
SUMMARY_FILENAME = "core39_indicator_summary_by_symbol_session_v08.csv"
META_FILENAME = "core39_indicators_meta_v08.json"

REQUIRED_INPUT = {
    "datetime", "symbol", "interval", "open", "high", "low", "close", "volume", "value",
    "m1_count", "calendar_date", "exchange_trading_date", "calendar_type", "moex_isin",
    "allow_morning_session", "allow_evening_session", "allow_weekend_session",
    "session_class_v06", "m1_subbar_status_v07", "observed_m5_candidate_v07",
    "strict_5of5_reference_v07", "minutes_since_previous_observed_m5_v07",
    "scheduled_5m_slots_skipped_before_current_v07",
}

INDICATOR_OUTPUT_FIELDS = [
    "observed_sequence_v08", "observed_previous_datetime_v08", "observed_elapsed_minutes_v08",
    "observed_calendar_date_transition_v08", "observed_same_date_skipped_5m_slots_v08", "observed_ema20_v08", "observed_ema50_v08",
    "observed_rsi14_v08", "observed_atr14_v08", "observed_atr_pct_v08",
    "observed_momentum10_v08", "observed_indicator_ready_v08", "observed_indicator_status_v08",
    "strict_sequence_v08", "strict_previous_datetime_v08", "strict_elapsed_minutes_v08",
    "strict_calendar_date_transition_v08", "strict_skipped_observed_rows_v08", "strict_ema20_v08", "strict_ema50_v08",
    "strict_rsi14_v08", "strict_atr14_v08", "strict_atr_pct_v08", "strict_momentum10_v08",
    "strict_indicator_ready_v08", "strict_indicator_status_v08",
    "indicator_stream_context_v08",
]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_dt(value: str, field: str) -> datetime:
    try:
        return datetime.strptime(value, TIME_FORMAT)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc


def parse_num(value: str, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc
    if not math.isfinite(number):
        raise ValueError(f"Non-finite {field}: {value!r}")
    return number


def fmt(value: float | None) -> str:
    return "" if value is None else f"{value:.10f}"


def _rsi_value(avg_gain: float, avg_loss: float) -> float:
    if avg_gain == 0.0 and avg_loss == 0.0:
        return 50.0
    if avg_loss == 0.0:
        return 100.0
    if avg_gain == 0.0:
        return 0.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


class IndicatorState:
    """Incremental classic bar-count indicators; one instance per symbol/session stream."""

    def __init__(self) -> None:
        self.count = 0
        self.previous_close: float | None = None
        self.previous_dt: datetime | None = None
        self.previous_calendar_date: str | None = None
        self.ema20_seed: list[float] = []
        self.ema50_seed: list[float] = []
        self.ema20: float | None = None
        self.ema50: float | None = None
        self.rsi_gain_seed: list[float] = []
        self.rsi_loss_seed: list[float] = []
        self.rsi_avg_gain: float | None = None
        self.rsi_avg_loss: float | None = None
        self.rsi14: float | None = None
        self.atr_seed: list[float] = []
        self.atr14: float | None = None
        self.last_10_closes: list[float] = []
        self.momentum10: float | None = None

    def update(self, stamp: datetime, calendar_date: str, high: float, low: float, close: float) -> dict[str, Any]:
        self.count += 1
        n = self.count
        previous_dt = self.previous_dt
        previous_close = self.previous_close
        elapsed = (stamp - previous_dt).total_seconds() / 60.0 if previous_dt else None
        if elapsed is not None and elapsed <= 0:
            raise ValueError(f"Non-increasing timestamp in indicator stream: {stamp}")
        date_transition = previous_dt is not None and self.previous_calendar_date != calendar_date
        same_date_skipped_slots = None
        if elapsed is not None and not date_transition:
            slots = elapsed / 5.0
            if not math.isclose(slots, round(slots), abs_tol=1e-9):
                raise ValueError(f"Same-date elapsed time is not a 5-minute multiple: {elapsed}")
            same_date_skipped_slots = int(round(slots)) - 1

        # EMA20/EMA50: legacy PROJECT ALPHA method, SMA-seeded then recursive EMA.
        if self.ema20 is None:
            self.ema20_seed.append(close)
            if len(self.ema20_seed) == 20:
                self.ema20 = sum(self.ema20_seed) / 20.0
        else:
            alpha20 = 2.0 / 21.0
            self.ema20 = close * alpha20 + self.ema20 * (1.0 - alpha20)

        if self.ema50 is None:
            self.ema50_seed.append(close)
            if len(self.ema50_seed) == 50:
                self.ema50 = sum(self.ema50_seed) / 50.0
        else:
            alpha50 = 2.0 / 51.0
            self.ema50 = close * alpha50 + self.ema50 * (1.0 - alpha50)

        # RSI14: Wilder smoothing over 14 close-to-close changes.
        if previous_close is not None:
            change = close - previous_close
            gain = max(change, 0.0)
            loss = max(-change, 0.0)
            if self.rsi_avg_gain is None:
                self.rsi_gain_seed.append(gain)
                self.rsi_loss_seed.append(loss)
                if len(self.rsi_gain_seed) == 14:
                    self.rsi_avg_gain = sum(self.rsi_gain_seed) / 14.0
                    self.rsi_avg_loss = sum(self.rsi_loss_seed) / 14.0
                    self.rsi14 = _rsi_value(self.rsi_avg_gain, self.rsi_avg_loss)
            else:
                self.rsi_avg_gain = (self.rsi_avg_gain * 13.0 + gain) / 14.0
                self.rsi_avg_loss = (self.rsi_avg_loss * 13.0 + loss) / 14.0
                self.rsi14 = _rsi_value(self.rsi_avg_gain, self.rsi_avg_loss)

        # ATR14: Wilder smoothing; seed uses TR from observations 2..15, matching legacy engine.
        if previous_close is not None:
            true_range = max(high - low, abs(high - previous_close), abs(low - previous_close))
            if self.atr14 is None:
                self.atr_seed.append(true_range)
                if len(self.atr_seed) == 14:
                    self.atr14 = sum(self.atr_seed) / 14.0
            else:
                self.atr14 = (self.atr14 * 13.0 + true_range) / 14.0

        # Momentum10 = current close minus close 10 observed bars earlier.
        if len(self.last_10_closes) == 10:
            self.momentum10 = close - self.last_10_closes[0]
        self.last_10_closes.append(close)
        if len(self.last_10_closes) > 10:
            self.last_10_closes.pop(0)

        self.previous_close = close
        self.previous_dt = stamp
        self.previous_calendar_date = calendar_date
        values = {
            "ema20": self.ema20,
            "ema50": self.ema50,
            "rsi14": self.rsi14,
            "atr14": self.atr14,
            "atr_pct": (self.atr14 / close * 100.0) if self.atr14 is not None and close != 0 else None,
            "momentum10": self.momentum10,
        }
        ready = all(v is not None for v in values.values())
        return {
            "sequence": n,
            "previous_datetime": previous_dt.strftime(TIME_FORMAT) if previous_dt else "",
            "elapsed_minutes": elapsed,
            "calendar_date_transition": date_transition,
            "same_date_skipped_5m_slots": same_date_skipped_slots,
            "values": values,
            "ready": ready,
            "status": "READY" if ready else "WARMUP",
        }


def _append_indicator_fields(out: dict[str, str], prefix: str, result: dict[str, Any] | None,
                             not_applicable_status: str = "") -> None:
    value_names = {"ema20": "ema20", "ema50": "ema50", "rsi14": "rsi14", "atr14": "atr14",
                   "atr_pct": "atr_pct", "momentum10": "momentum10"}
    if result is None:
        out[f"{prefix}_sequence_v08"] = ""
        out[f"{prefix}_previous_datetime_v08"] = ""
        out[f"{prefix}_elapsed_minutes_v08"] = ""
        if prefix == "observed":
            out["observed_calendar_date_transition_v08"] = "N"
            out["observed_same_date_skipped_5m_slots_v08"] = ""
        else:
            out["strict_calendar_date_transition_v08"] = ""
            out["strict_skipped_observed_rows_v08"] = ""
        for output_key, value_key in value_names.items():
            out[f"{prefix}_{output_key}_v08"] = ""
        out[f"{prefix}_indicator_ready_v08"] = "N"
        out[f"{prefix}_indicator_status_v08"] = not_applicable_status
        return
    out[f"{prefix}_sequence_v08"] = str(result["sequence"])
    out[f"{prefix}_previous_datetime_v08"] = result["previous_datetime"]
    out[f"{prefix}_elapsed_minutes_v08"] = "" if result["elapsed_minutes"] is None else f"{result['elapsed_minutes']:.10f}"
    if prefix == "observed":
        out["observed_calendar_date_transition_v08"] = "Y" if result["calendar_date_transition"] else "N"
        out["observed_same_date_skipped_5m_slots_v08"] = "" if result["same_date_skipped_5m_slots"] is None else str(result["same_date_skipped_5m_slots"])
    else:
        out["strict_calendar_date_transition_v08"] = "Y" if result["calendar_date_transition"] else "N"
        out["strict_skipped_observed_rows_v08"] = str(result["strict_skipped_observed_rows"])
    for output_key, value_key in value_names.items():
        out[f"{prefix}_{output_key}_v08"] = fmt(result["values"][value_key])
    out[f"{prefix}_indicator_ready_v08"] = "Y" if result["ready"] else "N"
    out[f"{prefix}_indicator_status_v08"] = result["status"]


def run_self_test() -> int:
    state = IndicatorState()
    outputs = []
    for i in range(60):
        stamp = datetime(2026, 1, 1, 10, 0) + __import__("datetime").timedelta(minutes=5 * i)
        outputs.append(state.update(stamp, "2026-01-01", 101.0 + i, 99.0 + i, 100.0 + i))
    assert outputs[18]["values"]["ema20"] is None
    assert outputs[19]["values"]["ema20"] is not None
    assert outputs[48]["values"]["ema50"] is None
    assert outputs[49]["values"]["ema50"] is not None
    assert outputs[13]["values"]["rsi14"] is None
    assert outputs[14]["values"]["rsi14"] == 100.0
    assert outputs[14]["values"]["atr14"] is not None
    assert outputs[10]["values"]["momentum10"] == 10.0
    assert outputs[49]["ready"] is True
    # A 15-minute gap is retained as a 2-slot skipped interval, not filled.
    gap_state = IndicatorState()
    gap_state.update(datetime(2026, 1, 1, 10, 0), "2026-01-01", 101, 99, 100)
    gap_result = gap_state.update(datetime(2026, 1, 1, 10, 15), "2026-01-01", 103, 101, 102)
    assert gap_result["elapsed_minutes"] == 15.0
    assert gap_result["same_date_skipped_5m_slots"] == 2
    cross_result = gap_state.update(datetime(2026, 1, 2, 10, 0), "2026-01-02", 104, 102, 103)
    assert cross_result["calendar_date_transition"] is True
    assert cross_result["same_date_skipped_5m_slots"] is None
    print("SELF-TEST: PASSED")
    print("SMA-seeded EMA20/50, Wilder RSI14/ATR14, Momentum10, readiness and time-gap logic validated.")
    print("No project files read or written.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PROJECT ALPHA CORE39 Indicators Engine v0.8")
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
    input_meta_path = input_dir / INPUT_META
    output_dir = history / OUTPUT_DIRNAME
    output_path = output_dir / OUTPUT_FILENAME
    summary_path = output_dir / SUMMARY_FILENAME
    meta_path = output_dir / META_FILENAME

    print("=" * 78)
    print("PROJECT ALPHA — CORE39 INDICATORS ENGINE v0.8")
    print("Dataset:", args.date_key)
    print("Mode: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS")
    print("Indicator streams: symbol x session-class; observed + strict 5/5")
    print("=" * 78)
    try:
        if not input_path.exists():
            raise FileNotFoundError(input_path)
        if not input_meta_path.exists():
            raise FileNotFoundError(input_meta_path)
        if output_dir.exists():
            raise FileExistsError(f"Output directory already exists; preserving previous results: {output_dir}")

        input_meta = json.loads(input_meta_path.read_text(encoding="utf-8"))
        if str(input_meta.get("version")) != "0.7" or input_meta.get("status") != "ACTIVITY_AWARE_REVIEW_COMPLETED":
            raise ValueError("Input v0.7 metadata version/status mismatch")
        expected_input_rows = int(input_meta.get("continuous_observed_m5_rows", -1))
        if expected_input_rows != 590081:
            raise ValueError(f"Unexpected v0.7 observed row control total: {expected_input_rows}")
        input_hash_before = sha256_file(input_path)

        output_dir.mkdir(parents=True, exist_ok=False)
        summary_stats: dict[tuple[str, str], dict[str, Any]] = {}
        states_observed: dict[tuple[str, str], IndicatorState] = defaultdict(IndicatorState)
        states_strict: dict[tuple[str, str], IndicatorState] = defaultdict(IndicatorState)
        observed_counts: dict[tuple[str, str], int] = defaultdict(int)
        strict_counts: dict[tuple[str, str], int] = defaultdict(int)
        strict_last_obs_seq: dict[tuple[str, str], int] = {}
        observed_gap_counts: dict[tuple[str, str], int] = defaultdict(int)
        strict_gap_counts: dict[tuple[str, str], int] = defaultdict(int)
        observed_date_transitions: dict[tuple[str, str], int] = defaultdict(int)
        strict_date_transitions: dict[tuple[str, str], int] = defaultdict(int)
        observed_max_gap: dict[tuple[str, str], float] = defaultdict(float)
        strict_max_gap: dict[tuple[str, str], float] = defaultdict(float)
        symbols: set[str] = set()
        sessions: set[str] = set()
        previous_by_stream: dict[tuple[str, str], datetime] = {}
        seen_symbol_datetime: set[tuple[str, str]] = set()
        total_rows = 0
        total_strict_rows = 0
        total_sparse_rows = 0
        source_fields: list[str] | None = None

        with input_path.open("r", newline="", encoding="utf-8-sig") as src, output_path.open("x", newline="", encoding="utf-8") as dst:
            reader = csv.DictReader(src, delimiter=";")
            if not reader.fieldnames:
                raise ValueError("Input CSV has no header")
            missing = sorted(REQUIRED_INPUT - set(reader.fieldnames))
            if missing:
                raise ValueError(f"Input CSV missing columns: {missing}")
            source_fields = list(reader.fieldnames)
            out_fields = source_fields + INDICATOR_OUTPUT_FIELDS
            writer = csv.DictWriter(dst, fieldnames=out_fields, delimiter=";", extrasaction="raise")
            writer.writeheader()

            for line_no, row in enumerate(reader, start=2):
                if None in row:
                    raise ValueError(f"Malformed input row width at line {line_no}")
                total_rows += 1
                symbol = (row.get("symbol") or "").strip()
                session = (row.get("session_class_v06") or "").strip()
                if not symbol or session not in EXPECTED_SESSIONS:
                    raise ValueError(f"Invalid symbol/session at line {line_no}: {symbol}/{session}")
                if row.get("observed_m5_candidate_v07") != "Y":
                    raise ValueError(f"Non-observed row found in continuous input at line {line_no}")
                interval = int(row.get("interval", "0"))
                m1_count = int(row.get("m1_count", "0"))
                if interval != 5 or not 1 <= m1_count <= 5:
                    raise ValueError(f"Invalid interval or m1_count at line {line_no}")
                if row.get("allow_morning_session") != "Y" or row.get("allow_evening_session") != "Y" or row.get("allow_weekend_session") != "Y":
                    raise ValueError(f"MOEX eligibility flag is not Y at line {line_no}")
                stamp = parse_dt(row.get("datetime", ""), "datetime")
                key = (symbol, session)
                previous_stamp = previous_by_stream.get(key)
                if previous_stamp is not None and stamp <= previous_stamp:
                    raise ValueError(f"Duplicate/unordered datetime within {symbol}/{session} at line {line_no}")
                previous_by_stream[key] = stamp
                symbol_datetime_key = (symbol, row.get("datetime", ""))
                if symbol_datetime_key in seen_symbol_datetime:
                    raise ValueError(f"Duplicate symbol/datetime key at line {line_no}: {symbol_datetime_key}")
                seen_symbol_datetime.add(symbol_datetime_key)
                o = parse_num(row.get("open", ""), "open")
                h = parse_num(row.get("high", ""), "high")
                l = parse_num(row.get("low", ""), "low")
                c = parse_num(row.get("close", ""), "close")
                volume = int(row.get("volume", "0"))
                value = parse_num(row.get("value", ""), "value")
                if h < max(o, c, l) or l > min(o, c, h) or volume < 0 or value < 0 or c <= 0:
                    raise ValueError(f"Invalid OHLC/volume/value at line {line_no}")

                symbols.add(symbol)
                sessions.add(session)
                observed_counts[key] += 1
                observed_state = states_observed[key]
                calendar_date = row.get("calendar_date", "")
                observed_result = observed_state.update(stamp, calendar_date, h, l, c)
                if observed_result["calendar_date_transition"]:
                    observed_date_transitions[key] += 1
                elif observed_result["elapsed_minutes"] is not None:
                    observed_max_gap[key] = max(observed_max_gap[key], observed_result["elapsed_minutes"])
                    if observed_result["elapsed_minutes"] > 5:
                        observed_gap_counts[key] += 1
                out = dict(row)
                _append_indicator_fields(out, "observed", observed_result)

                if m1_count == 5:
                    total_strict_rows += 1
                    strict_counts[key] += 1
                    strict_state = states_strict[key]
                    strict_result = strict_state.update(stamp, calendar_date, h, l, c)
                    current_observed_seq = observed_counts[key]
                    prev_strict_obs_seq = strict_last_obs_seq.get(key)
                    skipped_observed = current_observed_seq - prev_strict_obs_seq - 1 if prev_strict_obs_seq is not None else 0
                    strict_last_obs_seq[key] = current_observed_seq
                    strict_result["strict_skipped_observed_rows"] = skipped_observed
                    if strict_result["calendar_date_transition"]:
                        strict_date_transitions[key] += 1
                    elif strict_result["elapsed_minutes"] is not None:
                        strict_max_gap[key] = max(strict_max_gap[key], strict_result["elapsed_minutes"])
                        if strict_result["elapsed_minutes"] > 5:
                            strict_gap_counts[key] += 1
                    _append_indicator_fields(out, "strict", strict_result)
                else:
                    total_sparse_rows += 1
                    _append_indicator_fields(out, "strict", None, "NOT_STRICT_5OF5")

                out["indicator_stream_context_v08"] = "SYMBOL_X_SESSION_CLASS_STREAM_CARRY"
                writer.writerow(out)
                if total_rows % 100000 == 0:
                    print(f"Processed rows: {total_rows:,}")

        if total_rows != expected_input_rows:
            raise ValueError(f"Input row count mismatch: {total_rows} vs metadata {expected_input_rows}")
        if len(symbols) != 39 or sessions != EXPECTED_SESSIONS:
            raise ValueError(f"Universe/session mismatch: symbols={len(symbols)}, sessions={sorted(sessions)}")
        if total_rows != 590081 or total_strict_rows != 510966 or total_sparse_rows != 79115:
            raise ValueError(f"Observed/strict/sparse totals mismatch: {total_rows}/{total_strict_rows}/{total_sparse_rows}")

        with summary_path.open("x", newline="", encoding="utf-8") as handle:
            fields = [
                "symbol", "session_class_v06", "observed_m5_rows", "observed_indicator_ready_rows",
                "observed_warmup_rows", "observed_same_date_gaps_over_5m", "observed_cross_calendar_date_transitions", "observed_max_same_date_elapsed_minutes",
                "strict_5of5_rows", "strict_indicator_ready_rows", "strict_warmup_rows",
                "strict_same_date_gaps_over_5m", "strict_cross_calendar_date_transitions", "strict_max_same_date_elapsed_minutes", "sparse_1to4_rows",
                "sparse_share_pct", "status",
            ]
            writer = csv.DictWriter(handle, fieldnames=fields, delimiter=";")
            writer.writeheader()
            for symbol in sorted(symbols):
                for session in sorted(EXPECTED_SESSIONS):
                    key = (symbol, session)
                    obs_n = observed_counts[key]
                    strict_n = strict_counts[key]
                    obs_ready = max(0, obs_n - 49)
                    strict_ready = max(0, strict_n - 49)
                    sparse_n = obs_n - strict_n
                    writer.writerow({
                        "symbol": symbol,
                        "session_class_v06": session,
                        "observed_m5_rows": obs_n,
                        "observed_indicator_ready_rows": obs_ready,
                        "observed_warmup_rows": obs_n - obs_ready,
                        "observed_same_date_gaps_over_5m": observed_gap_counts[key],
                        "observed_cross_calendar_date_transitions": observed_date_transitions[key],
                        "observed_max_same_date_elapsed_minutes": f"{observed_max_gap[key]:.10f}",
                        "strict_5of5_rows": strict_n,
                        "strict_indicator_ready_rows": strict_ready,
                        "strict_warmup_rows": strict_n - strict_ready,
                        "strict_same_date_gaps_over_5m": strict_gap_counts[key],
                        "strict_cross_calendar_date_transitions": strict_date_transitions[key],
                        "strict_max_same_date_elapsed_minutes": f"{strict_max_gap[key]:.10f}",
                        "sparse_1to4_rows": sparse_n,
                        "sparse_share_pct": f"{(sparse_n / obs_n * 100.0) if obs_n else 0.0:.8f}",
                        "status": "PASS" if obs_n > 0 and strict_n > 0 else "FAIL",
                    })

        input_hash_after = sha256_file(input_path)
        if input_hash_before != input_hash_after:
            raise RuntimeError("Input SHA256 changed during processing")
        meta = {
            "version": VERSION,
            "status": "CORE39_INDICATORS_CALCULATED",
            "dataset_key": args.date_key,
            "input_path": str(input_path),
            "input_sha256_before": input_hash_before,
            "input_sha256_after": input_hash_after,
            "input_hash_unchanged": input_hash_before == input_hash_after,
            "symbols": len(symbols),
            "session_classes": sorted(sessions),
            "symbol_session_groups": len(observed_counts),
            "source_observed_rows": total_rows,
            "observed_rows_with_m1_count_5": total_strict_rows,
            "observed_rows_with_m1_count_1_to_4": total_sparse_rows,
            "observed_indicator_ready_rows": sum(max(0, observed_counts[k] - 49) for k in observed_counts),
            "strict_indicator_ready_rows": sum(max(0, strict_counts[k] - 49) for k in strict_counts),
            "ema_seed": "SMA",
            "ema_periods": [20, 50],
            "rsi": "Wilder 14",
            "atr": "Wilder 14; previous close True Range; first bar of each stream excluded from seed as in legacy engine",
            "atr_pct": "ATR14 / close * 100",
            "momentum": "close[t] - close[t-10] in observed/strict stream bars",
            "stream_partition": "symbol x session_class_v06; each session class carries across dates independently",
            "observed_stream": "all observed continuous-session M5 rows with M1 count 1..5",
            "strict_stream": "only rows with m1_count=5, calculated independently; sparse rows have blank strict indicators",
            "time_gap_policy": "record elapsed wall-clock minutes across the same session-class stream; only same-calendar-date gaps are converted to skipped 5-minute slots; cross-date transitions are separately flagged; no time bars inserted",
            "future_data_used": False,
            "candles_created": False,
            "forward_fill": False,
            "network_or_quik": False,
            "orders_sent": False,
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        report_path = output_dir / "PROJECT_ALPHA_INDICATORS_METHOD_V08.md"
        report_path.write_text(
            "# PROJECT ALPHA — CORE39 Indicators Engine v0.8\n\n"
            f"Status: **{meta['status']}**\n\n"
            f"- Source observed continuous M5 rows: {total_rows:,}\n"
            f"- Observed 5/5 rows: {total_strict_rows:,}\n"
            f"- Observed 1–4/5 rows: {total_sparse_rows:,}\n"
            f"- Observed-stream indicator-ready rows: {meta['observed_indicator_ready_rows']:,}\n"
            f"- Strict-stream indicator-ready rows: {meta['strict_indicator_ready_rows']:,}\n"
            f"- Symbol × session streams: {meta['symbol_session_groups']}\n\n"
            "## Method\n\n"
            "Indicators use the validated legacy PROJECT ALPHA formulas: SMA-seeded EMA20/50, Wilder RSI14, "
            "Wilder ATR14 using previous close for True Range, ATR% and Momentum10 = close[t] - close[t-10].\n\n"
            "Two independent sequences are calculated per symbol and session class: (1) all source-observed continuous M5 bars; "
            "(2) the strict 5/5 M1 reference bars only. Session classes are never mixed. State carries across dates within "
            "the same symbol/session-class stream. Time gaps are recorded; no bars are inserted or forward-filled.\n\n"
            "## Limitations\n\n"
            "Indicator periods are observed-bar counts, not fixed elapsed-clock durations. A 10-period Momentum can span "
            "more than 50 elapsed minutes when observations are sparse. This version is a research feature layer, not a "
            "signal generator, trading approval, profitability test, or execution model.\n",
            encoding="utf-8",
        )
        print("\n--- INDICATOR TOTALS ---")
        print(f"Source observed rows: {total_rows:,}")
        print(f"Observed 5/5 rows: {total_strict_rows:,}")
        print(f"Observed 1-4/5 rows: {total_sparse_rows:,}")
        print(f"Observed indicator-ready rows: {meta['observed_indicator_ready_rows']:,}")
        print(f"Strict indicator-ready rows: {meta['strict_indicator_ready_rows']:,}")
        print(f"Symbol x session groups: {len(observed_counts)}")
        print("Input SHA256 unchanged:", input_hash_before == input_hash_after)
        print("Output:", output_dir)
        print("STATUS: CORE39 INDICATORS CALCULATED")
        print("No candles created. No forward-fill. No network/QUIK. No orders sent.")
        return 0
    except Exception as exc:
        print("\nENGINE ERROR:", type(exc).__name__, str(exc))
        print("Input data remains read-only. No network, QUIK or trading operations were performed.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
