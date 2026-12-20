from __future__ import annotations

import argparse
import bisect
import csv
import json
import math
import os
import sys
from collections import Counter, deque
from datetime import datetime
from pathlib import Path
from typing import Any

# ============================================================
# PROJECT ALPHA
# MODULE: MULTI-STOCK SCANNER
# VERSION: 0.2
# MODE: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS
# ============================================================

VERSION = "0.2"
DEFAULT_SYMBOLS: list[str] = []  # v0.2 intentionally has no fixed ticker universe
DELIMITER = ";"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
ROLLING_ATR_WINDOW = 252
MIN_SCANNER_HISTORY = 252
LONG_WATCH_THRESHOLD = 70
DOWNSIDE_WATCH_THRESHOLD = 70
MIN_SCORE_SEPARATION = 15

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = PROJECT_ROOT / "TradingRobotData"
HISTORY_ROOT = DATA_ROOT / "alpha_multistock_history_v01"
INDICATOR_DIRNAME = "session_indicators_v01"
INPUT_FILENAME = "alpha_multistock_session_indicators_v01.csv"
OUTPUT_DIRNAME = "multistock_scanner_v01"

SCANNER_FIELDS = [
    "scanner_version", "scanner_ready", "scanner_status", "candidate_status",
    "trend_state", "price_vs_ema20", "ema20_slope_3_pct", "ema50_slope_3_pct",
    "momentum_atr_ratio", "rsi_regime", "atr_pct_percentile_252",
    "volatility_regime", "data_continuity_state",
    "long_trend_points", "long_price_points", "long_slope_points",
    "long_momentum_points", "long_rsi_points", "long_volatility_points",
    "long_setup_score", "downside_trend_points", "downside_price_points",
    "downside_slope_points", "downside_momentum_points", "downside_rsi_points",
    "downside_volatility_points", "downside_pressure_score",
]

LATEST_FIELDS = [
    "symbol", "scanner_datetime", "latest_source_datetime", "minutes_behind_latest_source",
    "session_type", "session_phase", "close", "ema20", "ema50", "rsi14", "atr14",
    "atr_pct", "momentum10", "momentum_atr_ratio", "ema20_slope_3_pct",
    "ema50_slope_3_pct", "atr_pct_percentile_252", "volatility_regime",
    "data_continuity_state", "long_setup_score", "downside_pressure_score",
    "candidate_status", "long_rank", "downside_rank", "decision_eligible",
    "indicator_ready", "scanner_input_eligible",
]

SUMMARY_FIELDS = [
    "symbol", "source_rows", "indicator_ready_rows", "scanner_ready_rows",
    "long_watch_rows", "downside_watch_rows", "mixed_rows", "no_clear_setup_rows",
    "data_gap_review_rows", "intraday_gap_rows", "first_scanner_datetime", "last_source_datetime",
    "last_scanner_datetime", "latest_long_score", "latest_downside_score",
    "latest_candidate_status", "latest_long_rank", "status",
]

INPUT_REQUIRED = {
    "datetime", "symbol", "interval", "open", "high", "low", "close", "volume", "value",
    "m1_count", "bar_quality", "session_date", "session_type", "session_phase",
    "phase_permission", "quality_flag", "decision_eligible", "eligible_sequence",
    "previous_eligible_datetime", "minutes_since_previous_eligible", "skipped_source_m5_bars",
    "indicator_context_flag", "ema20", "ema50", "rsi14", "atr14", "atr_pct", "momentum10",
    "indicator_ready", "indicator_status", "scanner_input_eligible",
}


def parse_dt(value: str, field: str) -> datetime:
    try:
        return datetime.strptime((value or "").strip(), TIME_FORMAT)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc


def parse_num(value: str, field: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc
    if not math.isfinite(result):
        raise ValueError(f"Non-finite {field}: {value!r}")
    return result


def read_csv(path: Path, required: set[str] | None = None) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(path)
    rows: list[dict[str, str]] = []
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle, delimiter=DELIMITER)
        columns = set(reader.fieldnames or [])
        missing = sorted((required or set()) - columns)
        if missing:
            raise ValueError(f"{path.name}: missing columns: {missing}")
        for line_no, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(f"{path.name}:{line_no}: malformed CSV row width")
            rows.append({key: (value or "").strip() for key, value in row.items() if key is not None})
    return rows


def write_csv_atomic(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    try:
        with temp.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, delimiter=DELIMITER, extrasaction="raise")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temp, path)
    except Exception:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def fmt(value: float | None, places: int = 10) -> str:
    return "" if value is None else f"{value:.{places}f}"


def rsi_regime(value: float) -> str:
    if value < 30:
        return "OVERSOLD"
    if value < 45:
        return "WEAK"
    if value < 50:
        return "RECOVERING_WEAK"
    if value <= 65:
        return "CONSTRUCTIVE"
    if value <= 70:
        return "STRONG_EXTENDED"
    return "OVERBOUGHT"


def trend_state(ema_fast: float, ema_slow: float) -> str:
    if ema_fast > ema_slow:
        return "BULLISH"
    if ema_fast < ema_slow:
        return "BEARISH"
    return "FLAT"


def momentum_points(normalized: float, bullish: bool) -> int:
    signed = normalized if bullish else -normalized
    if signed >= 0.5:
        return 20
    if signed > 0:
        return 10
    return 0


def rsi_points(value: float, bullish: bool) -> int:
    if bullish:
        if 50 <= value <= 65:
            return 15
        if 65 < value <= 70:
            return 10
        if 45 <= value < 50:
            return 5
        return 0
    if 35 <= value <= 50:
        return 15
    if 30 <= value < 35:
        return 10
    if 50 < value <= 55:
        return 5
    return 0


def volatility_points(percentile: float) -> tuple[int, str]:
    if percentile < 10:
        return 5, "VERY_LOW"
    if percentile <= 80:
        return 10, "NORMAL"
    if percentile <= 95:
        return 5, "ELEVATED"
    return 0, "EXTREME"


def classify_candidate(long_score: int, downside_score: int) -> str:
    if long_score >= LONG_WATCH_THRESHOLD and long_score - downside_score >= MIN_SCORE_SEPARATION:
        return "LONG_SETUP_WATCH"
    if downside_score >= DOWNSIDE_WATCH_THRESHOLD and downside_score - long_score >= MIN_SCORE_SEPARATION:
        return "DOWNSIDE_PRESSURE_WATCH"
    if long_score >= 60 and downside_score >= 60:
        return "CONFLICTED"
    if max(long_score, downside_score) >= 60 and abs(long_score - downside_score) < MIN_SCORE_SEPARATION:
        return "MIXED"
    return "NO_CLEAR_SETUP"


def rolling_percentile(window_sorted: list[float], value: float) -> float:
    # Percent of observations in the trailing window <= current observation.
    return 100.0 * bisect.bisect_right(window_sorted, value) / len(window_sorted)


def prepare_symbol(rows: list[dict[str, str]], symbol: str) -> tuple[list[dict[str, str]], dict[str, Any], dict[str, Any]]:
    out_rows: list[dict[str, str]] = []
    chronological: list[dict[str, Any]] = []
    previous_dt: datetime | None = None

    for row in rows:
        if row["symbol"] != symbol:
            raise ValueError(f"{symbol}: unexpected symbol in input: {row['symbol']!r}")
        stamp = parse_dt(row["datetime"], f"{symbol} datetime")
        if previous_dt is not None and stamp <= previous_dt:
            raise ValueError(f"{symbol}: duplicate/unordered timestamp {row['datetime']}")
        previous_dt = stamp
        if row["interval"] != "5":
            raise ValueError(f"{symbol}: non-M5 input row at {row['datetime']}")
        if row["decision_eligible"] not in {"Y", "N"}:
            raise ValueError(f"{symbol}: invalid decision_eligible at {row['datetime']}")
        if row["indicator_ready"] not in {"Y", "N"} or row["scanner_input_eligible"] not in {"Y", "N"}:
            raise ValueError(f"{symbol}: invalid readiness flag at {row['datetime']}")
        if row["scanner_input_eligible"] == "Y" and not (
            row["decision_eligible"] == "Y" and row["indicator_ready"] == "Y"
        ):
            raise ValueError(f"{symbol}: scanner input eligibility violates upstream gates at {row['datetime']}")
        if row["scanner_input_eligible"] == "Y":
            for field in ("close", "ema20", "ema50", "rsi14", "atr14", "atr_pct", "momentum10"):
                parse_num(row[field], field)

        base = dict(row)
        for field in SCANNER_FIELDS:
            base[field] = ""
        base.update({
            "scanner_version": VERSION,
            "scanner_ready": "N",
            "scanner_status": "NOT_DECISION_ELIGIBLE" if row["decision_eligible"] != "Y" else (
                "INDICATOR_WARMUP" if row["indicator_ready"] != "Y" else "PENDING_SCANNER_CONTEXT"
            ),
            "candidate_status": "DATA_BLOCKED" if row["decision_eligible"] != "Y" else "PENDING",
        })
        out_rows.append(base)
        chronological.append({"row": row, "out": base, "stamp": stamp})

    scanner_stream = [item for item in chronological if item["row"]["scanner_input_eligible"] == "Y"]
    atr_values: deque[float] = deque()
    atr_sorted: list[float] = []
    latest_ready: dict[str, Any] | None = None
    score_counts = Counter()
    intraday_gap_count = 0
    first_scanner_dt = ""

    for index, item in enumerate(scanner_stream):
        row = item["row"]
        out = item["out"]
        stamp: datetime = item["stamp"]
        close = parse_num(row["close"], "close")
        ema20 = parse_num(row["ema20"], "ema20")
        ema50 = parse_num(row["ema50"], "ema50")
        rsi = parse_num(row["rsi14"], "rsi14")
        atr = parse_num(row["atr14"], "atr14")
        atr_pct = parse_num(row["atr_pct"], "atr_pct")
        momentum = parse_num(row["momentum10"], "momentum10")
        if atr <= 0:
            raise ValueError(f"{symbol}: ATR must be positive at {row['datetime']}")

        if index + 1 < MIN_SCANNER_HISTORY:
            # Keep a causal rolling context; score fields remain empty during warm-up.
            bisect.insort(atr_sorted, atr_pct)
            atr_values.append(atr_pct)
            if len(atr_values) > ROLLING_ATR_WINDOW:
                expired = atr_values.popleft()
                remove_at = bisect.bisect_left(atr_sorted, expired)
                if remove_at >= len(atr_sorted):
                    raise RuntimeError("Rolling ATR context removal failed")
                atr_sorted.pop(remove_at)
            out["scanner_status"] = "SCANNER_CONTEXT_WARMUP"
            out["candidate_status"] = "WARMUP"
            continue

        # Add current ATR% only after rolling context was primed; first scored row
        # uses a full trailing window that includes the current observation.
        bisect.insort(atr_sorted, atr_pct)
        atr_values.append(atr_pct)
        if len(atr_values) > ROLLING_ATR_WINDOW:
            expired = atr_values.popleft()
            remove_at = bisect.bisect_left(atr_sorted, expired)
            if remove_at >= len(atr_sorted):
                raise RuntimeError("Rolling ATR context removal failed")
            atr_sorted.pop(remove_at)
        if len(atr_sorted) < ROLLING_ATR_WINDOW:
            out["scanner_status"] = "SCANNER_CONTEXT_WARMUP"
            out["candidate_status"] = "WARMUP"
            continue

        # EMA slopes compare current row to three prior scanner-input rows.
        if index < 3:
            out["scanner_status"] = "SCANNER_CONTEXT_WARMUP"
            out["candidate_status"] = "WARMUP"
            continue
        prev3 = scanner_stream[index - 3]["row"]
        prev_ema20 = parse_num(prev3["ema20"], "prev ema20")
        prev_ema50 = parse_num(prev3["ema50"], "prev ema50")
        slope20 = (ema20 / prev_ema20 - 1.0) * 100.0 if prev_ema20 else 0.0
        slope50 = (ema50 / prev_ema50 - 1.0) * 100.0 if prev_ema50 else 0.0
        mom_atr = momentum / atr
        atr_rank = rolling_percentile(atr_sorted, atr_pct)
        vol_points, vol_state = volatility_points(atr_rank)

        long_trend = 25 if ema20 > ema50 else 0
        long_price = 15 if close > ema20 else 0
        long_slope = (10 if slope20 > 0 else 0) + (5 if slope50 > 0 else 0)
        long_momentum = momentum_points(mom_atr, True)
        long_rsi = rsi_points(rsi, True)
        long_vol = vol_points
        long_score = long_trend + long_price + long_slope + long_momentum + long_rsi + long_vol

        down_trend = 25 if ema20 < ema50 else 0
        down_price = 15 if close < ema20 else 0
        down_slope = (10 if slope20 < 0 else 0) + (5 if slope50 < 0 else 0)
        down_momentum = momentum_points(mom_atr, False)
        down_rsi = rsi_points(rsi, False)
        down_vol = vol_points
        down_score = down_trend + down_price + down_slope + down_momentum + down_rsi + down_vol

        previous_eligible = row.get("previous_eligible_datetime", "")
        continuity = "FIRST_ELIGIBLE_BAR"
        if previous_eligible:
            previous_stamp = parse_dt(previous_eligible, "previous eligible datetime")
            if previous_stamp.date() != stamp.date():
                continuity = "SESSION_DATE_TRANSITION"
            elif (stamp - previous_stamp).total_seconds() > 300:
                continuity = "INTRADAY_ELIGIBLE_GAP"
                intraday_gap_count += 1
            else:
                continuity = "CONTIGUOUS_5M"

        candidate = "DATA_GAP_REVIEW" if continuity == "INTRADAY_ELIGIBLE_GAP" else classify_candidate(long_score, down_score)
        out.update({
            "scanner_ready": "Y",
            "scanner_status": "READY",
            "candidate_status": candidate,
            "trend_state": trend_state(ema20, ema50),
            "price_vs_ema20": "ABOVE" if close > ema20 else ("BELOW" if close < ema20 else "AT"),
            "ema20_slope_3_pct": fmt(slope20),
            "ema50_slope_3_pct": fmt(slope50),
            "momentum_atr_ratio": fmt(mom_atr),
            "rsi_regime": rsi_regime(rsi),
            "atr_pct_percentile_252": fmt(atr_rank, 6),
            "volatility_regime": vol_state,
            "data_continuity_state": continuity,
            "long_trend_points": str(long_trend),
            "long_price_points": str(long_price),
            "long_slope_points": str(long_slope),
            "long_momentum_points": str(long_momentum),
            "long_rsi_points": str(long_rsi),
            "long_volatility_points": str(long_vol),
            "long_setup_score": str(long_score),
            "downside_trend_points": str(down_trend),
            "downside_price_points": str(down_price),
            "downside_slope_points": str(down_slope),
            "downside_momentum_points": str(down_momentum),
            "downside_rsi_points": str(down_rsi),
            "downside_volatility_points": str(down_vol),
            "downside_pressure_score": str(down_score),
        })
        score_counts[candidate] += 1
        first_scanner_dt = first_scanner_dt or row["datetime"]
        latest_ready = {"row": row, "out": out}

    latest_source_dt = chronological[-1]["row"]["datetime"] if chronological else ""
    latest_ready_dt = latest_ready["row"]["datetime"] if latest_ready else ""
    summary = {
        "symbol": symbol,
        "source_rows": len(rows),
        "indicator_ready_rows": len(scanner_stream),
        "scanner_ready_rows": sum(1 for item in chronological if item["out"]["scanner_ready"] == "Y"),
        "long_watch_rows": score_counts["LONG_SETUP_WATCH"],
        "downside_watch_rows": score_counts["DOWNSIDE_PRESSURE_WATCH"],
        "mixed_rows": score_counts["MIXED"] + score_counts["CONFLICTED"],
        "no_clear_setup_rows": score_counts["NO_CLEAR_SETUP"],
        "data_gap_review_rows": score_counts["DATA_GAP_REVIEW"],
        "intraday_gap_rows": intraday_gap_count,
        "first_scanner_datetime": first_scanner_dt,
        "last_source_datetime": latest_source_dt,
        "last_scanner_datetime": latest_ready_dt,
        "latest_long_score": latest_ready["out"]["long_setup_score"] if latest_ready else "",
        "latest_downside_score": latest_ready["out"]["downside_pressure_score"] if latest_ready else "",
        "latest_candidate_status": latest_ready["out"]["candidate_status"] if latest_ready else "NO_SCANNER_READY_ROW",
        "latest_long_rank": "",
        "status": "PASS" if len(rows) > 0 and latest_ready is not None else "REVIEW",
    }
    return out_rows, summary, latest_ready or {}


def build_report(date_key: str, summaries: list[dict[str, Any]], latest_rows: list[dict[str, Any]], total_rows: int) -> str:
    lines = [
        "# PROJECT ALPHA — Dynamic Multi-Stock Scanner v0.2",
        "",
        f"Dataset: `{date_key}`",
        "Mode: local read only; no network, no QUIK, no orders.",
        "",
        "## Purpose and limitations",
        "",
        "- Produces transparent technical watch scores; it does not issue BUY/SELL instructions.",
        "- Uses only session-aware indicator rows marked `scanner_input_eligible=Y`.",
        "- Does not use future rows; every feature is calculated from current and past observations only.",
        "- The 252-observation ATR% percentile is calculated on a trailing window including the current row.",
        "- Scores are heuristic research metrics, not calibrated probabilities or evidence of profitability.",
        "- No spread/depth input is mixed into this historical scanner because the available order-book snapshots are not aligned to every historical M5 timestamp.",
        "",
        "## Score model (0–100)",
        "",
        "| Component | Maximum | Long-side rule | Downside-pressure rule |",
        "|---|---:|---|---|",
        "| EMA trend | 25 | EMA20 > EMA50 | EMA20 < EMA50 |",
        "| Price position | 15 | Close > EMA20 | Close < EMA20 |",
        "| EMA slopes | 15 | EMA20 and EMA50 rising over 3 eligible observations | Both falling over 3 eligible observations |",
        "| Momentum / ATR | 20 | MOM10 / ATR14 >= 0.5: 20; >0: 10 | Symmetric negative thresholds |",
        "| RSI regime | 15 | Most constructive from RSI 50–65 | Most constructive from RSI 35–50 |",
        "| ATR% percentile | 10 | Trailing percentile 10–80: 10; <=95: 5; >95: 0 | Same volatility penalty |",
        "",
        "If the current bar follows an intraday eligible-data gap, the candidate label is `DATA_GAP_REVIEW` even though diagnostic scores remain visible. Watch labels are not orders or trade approvals.",
        "",
        "## Per-symbol summary",
        "",
        "| Symbol | Source M5 | Indicator-ready | Scanner-ready | Long watch | Downside watch | Gap review | Latest status | Latest scores L/D |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|",
    ]
    for row in summaries:
        lines.append(
            f"| {row['symbol']} | {int(row['source_rows']):,} | {int(row['indicator_ready_rows']):,} | "
            f"{int(row['scanner_ready_rows']):,} | {int(row['long_watch_rows']):,} | "
            f"{int(row['downside_watch_rows']):,} | {int(row['data_gap_review_rows']):,} | {row['latest_candidate_status']} | "
            f"{row['latest_long_score'] or '—'} / {row['latest_downside_score'] or '—'} |"
        )
    lines += ["", f"- Total source rows retained: **{total_rows:,}**", "", "## Latest cross-sectional watchlist", ""]
    lines.append("| Rank | Symbol | Timestamp | Long score | Downside score | Candidate | Data lag vs latest |")
    lines.append("|---:|---|---|---:|---:|---|---:|")
    for row in sorted(latest_rows, key=lambda x: int(x["long_rank"])):
        lines.append(
            f"| {row['long_rank']} | {row['symbol']} | {row['scanner_datetime']} | {row['long_setup_score']} | "
            f"{row['downside_pressure_score']} | {row['candidate_status']} | {row['minutes_behind_latest_source']} min |"
        )
    lines += [
        "", "## Next validation steps", "",
        "1. Review scores and rank stability across multiple completed sessions.",
        "2. Add independently validated order-book execution-cost features only after time alignment is available.",
        "3. Test event-based outcomes and costs before developing a strategy or backtest.",
        "4. Join the independent News-to-Price Event Study only after event scope and publication-time validation; do not treat correlation as causation.",
        "",
        "No trading operations were performed.",
    ]
    return "\n".join(lines) + "\n"


def load_symbols_from_file(path: Path) -> list[str]:
    rows = read_csv(path)
    if not rows:
        raise ValueError(f"Symbol file is empty: {path}")
    headers = set(rows[0])
    field = next((x for x in ("secid", "symbol", "SECID", "SYMBOL") if x in headers), None)
    if not field:
        raise ValueError(f"Symbol file must contain secid or symbol column: {path}")
    eligible_field = next((x for x in ("signal_scan_eligible", "scanner_eligible") if x in headers), None)
    if eligible_field:
        accepted = {"TRUE", "Y", "YES", "1"}
        rows = [r for r in rows if str(r.get(eligible_field, "")).strip().upper() in accepted]
    symbols = [str(r.get(field, "")).strip().upper() for r in rows]
    symbols = [x for x in symbols if x]
    if not symbols or len(symbols) != len(set(symbols)):
        raise ValueError(f"Symbol file contains no symbols or duplicate SECIDs: {path}")
    return symbols


def run(input_path: Path, output_dir: Path, symbols: list[str], date_key: str = "CUSTOM") -> dict[str, Any]:
    if not symbols or len(symbols) != len(set(symbols)):
        raise ValueError("symbols must be a non-empty unique list")
    symbols = [s.strip().upper() for s in symbols]
    if any(not s or not s.replace("_", "").isalnum() for s in symbols):
        raise ValueError("Invalid SECID in symbols")

    rows_all = read_csv(input_path, INPUT_REQUIRED)
    if not rows_all:
        raise ValueError(f"Scanner input has no rows: {input_path}")
    selected = set(symbols)
    rows_by_symbol: dict[str, list[dict[str, str]]] = {symbol: [] for symbol in symbols}
    unexpected: set[str] = set()
    for row in rows_all:
        symbol = row["symbol"].strip().upper()
        if symbol not in rows_by_symbol:
            unexpected.add(symbol)
            continue
        rows_by_symbol[symbol].append(row)
    unselected_rows = sum(1 for r in rows_all if r["symbol"].strip().upper() in unexpected)
    missing = sorted(s for s in symbols if not rows_by_symbol[s])
    if missing:
        raise ValueError(f"Selected symbols have no indicator history; build their M1/M5 + session-aware indicators first: {missing}")

    all_history: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    latest_by_symbol: list[dict[str, Any]] = []
    for symbol in symbols:
        output_rows, summary, latest = prepare_symbol(rows_by_symbol[symbol], symbol)
        all_history.extend(output_rows)
        summaries.append(summary)
        if not latest:
            raise ValueError(f"No scanner-ready row for {symbol}; verify history length and upstream readiness")
        src = latest["row"]
        out = latest["out"]
        latest_by_symbol.append({
            "symbol": symbol,
            "scanner_datetime": src["datetime"],
            "latest_source_datetime": summary["last_source_datetime"],
            "session_type": src["session_type"],
            "session_phase": src["session_phase"],
            "close": src["close"], "ema20": src["ema20"], "ema50": src["ema50"],
            "rsi14": src["rsi14"], "atr14": src["atr14"], "atr_pct": src["atr_pct"],
            "momentum10": src["momentum10"], "momentum_atr_ratio": out["momentum_atr_ratio"],
            "ema20_slope_3_pct": out["ema20_slope_3_pct"],
            "ema50_slope_3_pct": out["ema50_slope_3_pct"],
            "atr_pct_percentile_252": out["atr_pct_percentile_252"],
            "volatility_regime": out["volatility_regime"],
            "data_continuity_state": out["data_continuity_state"],
            "long_setup_score": out["long_setup_score"],
            "downside_pressure_score": out["downside_pressure_score"],
            "candidate_status": out["candidate_status"],
            "long_rank": "", "downside_rank": "",
            "decision_eligible": src["decision_eligible"],
            "indicator_ready": src["indicator_ready"],
            "scanner_input_eligible": src["scanner_input_eligible"],
        })

    source_reference_dt = max(parse_dt(row["latest_source_datetime"], "latest source datetime") for row in latest_by_symbol)
    for row in latest_by_symbol:
        stamp = parse_dt(row["scanner_datetime"], "scanner datetime")
        row["minutes_behind_latest_source"] = f"{(source_reference_dt - stamp).total_seconds() / 60.0:.1f}"
    long_order = sorted(latest_by_symbol, key=lambda r: (-int(r["long_setup_score"]), r["symbol"]))
    down_order = sorted(latest_by_symbol, key=lambda r: (-int(r["downside_pressure_score"]), r["symbol"]))
    for rank, row in enumerate(long_order, start=1):
        row["long_rank"] = str(rank)
    for rank, row in enumerate(down_order, start=1):
        row["downside_rank"] = str(rank)
    rank_map = {row["symbol"]: row["long_rank"] for row in latest_by_symbol}
    for summary in summaries:
        summary["latest_long_rank"] = rank_map[summary["symbol"]]

    output_dir = output_dir.resolve()
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"Output directory is not empty; refusing to overwrite: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    history_path = output_dir / "alpha_multistock_scanner_history_v02.csv"
    latest_path = output_dir / "alpha_multistock_scanner_latest_v02.csv"
    summary_path = output_dir / "alpha_multistock_scanner_summary_v02.csv"
    report_path = output_dir / "PROJECT_ALPHA_DYNAMIC_MULTISTOCK_SCANNER_V02.md"
    meta_path = output_dir / "alpha_multistock_scanner_meta_v02.json"

    base_fields = list(rows_all[0].keys())
    history_fields = base_fields + SCANNER_FIELDS
    write_csv_atomic(history_path, history_fields, all_history)
    write_csv_atomic(latest_path, LATEST_FIELDS, latest_by_symbol)
    write_csv_atomic(summary_path, SUMMARY_FIELDS, summaries)
    report_path.write_text(build_report(date_key, summaries, latest_by_symbol, len(all_history)), encoding="utf-8")
    meta = {
        "module": "PROJECT_ALPHA_DYNAMIC_MULTISTOCK_SCANNER",
        "version": VERSION,
        "date_key": date_key,
        "mode": "LOCAL_READ_ONLY_NO_NETWORK_NO_QUIK_NO_ORDERS",
        "universe_mode": "DYNAMIC_SYMBOLS_FROM_RANKED_WATCHLIST_OR_EXPLICIT_LIST",
        "symbols": symbols,
        "symbol_count": len(symbols),
        "unselected_indicator_symbols": sorted(unexpected),
        "unselected_indicator_rows": unselected_rows,
        "input": str(input_path.resolve()),
        "outputs": {
            "history": str(history_path), "latest": str(latest_path),
            "summary": str(summary_path), "report": str(report_path),
        },
        "scoring": {
            "rolling_atr_window": ROLLING_ATR_WINDOW,
            "minimum_scanner_history": MIN_SCANNER_HISTORY,
            "long_watch_threshold": LONG_WATCH_THRESHOLD,
            "downside_watch_threshold": DOWNSIDE_WATCH_THRESHOLD,
            "minimum_score_separation": MIN_SCORE_SEPARATION,
            "score_maximum": 100,
        },
        "source_rows": len(all_history),
        "scanner_ready_rows": sum(int(r["scanner_ready_rows"]) for r in summaries),
        "latest_source_reference_datetime": source_reference_dt.strftime(TIME_FORMAT),
        "trade_approval": False,
        "orders_sent": False,
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "output_dir": output_dir, "history_path": history_path, "latest_path": latest_path,
        "report_path": report_path, "summaries": summaries, "latest": latest_by_symbol,
        "total_rows": len(all_history), "ready_rows": meta["scanner_ready_rows"], "meta": meta,
    }

def self_test() -> None:
    assert trend_state(101, 100) == "BULLISH"
    assert trend_state(99, 100) == "BEARISH"
    assert momentum_points(0.6, True) == 20
    assert momentum_points(-0.6, False) == 20
    assert rsi_points(55, True) == 15
    assert rsi_points(40, False) == 15
    assert volatility_points(50) == (10, "NORMAL")
    assert volatility_points(98) == (0, "EXTREME")
    assert classify_candidate(80, 50) == "LONG_SETUP_WATCH"
    assert classify_candidate(45, 80) == "DOWNSIDE_PRESSURE_WATCH"
    assert classify_candidate(65, 65) == "CONFLICTED"
    vals = [1.0, 2.0, 2.0, 3.0]
    assert rolling_percentile(vals, 2.0) == 75.0
    print("SELF-TEST PASSED: transparent scoring, directional symmetry, volatility percentile, watch classification")
    print("No project data was read or modified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="PROJECT ALPHA Dynamic Multi-Stock Scanner v0.2")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--indicators", type=Path, help="Combined session-aware indicator CSV v0.2")
    parser.add_argument("--symbols-file", type=Path, help="Dynamic ranked watchlist CSV containing secid/symbol")
    parser.add_argument("--symbols", nargs="+", help="Optional explicit SECID list; overrides symbol file selection")
    parser.add_argument("--output-dir", type=Path, help="New/empty output directory")
    parser.add_argument("--date-key", default="CUSTOM")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if not args.indicators or not args.output_dir or (not args.symbols and not args.symbols_file):
        parser.error("--indicators, --output-dir and either --symbols-file or --symbols are required")
    if args.symbols and args.symbols_file:
        parser.error("Use only one of --symbols-file or --symbols")
    try:
        symbols = [s.strip().upper() for s in args.symbols] if args.symbols else load_symbols_from_file(args.symbols_file)
        print("=" * 76)
        print("PROJECT ALPHA — DYNAMIC MULTI-STOCK SCANNER v0.2")
        print("Date key:", args.date_key)
        print("Symbols:", len(symbols))
        print("Mode: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS")
        print("Scoring: cross-sectional heuristic watch scores; no BUY/SELL orders")
        print("=" * 76)
        result = run(args.indicators, args.output_dir, symbols, args.date_key)
        print("\n--- PER SYMBOL ---")
        for row in result["summaries"]:
            print(
                f"{row['symbol']}: scanner-ready={int(row['scanner_ready_rows']):,}; "
                f"long-watch={int(row['long_watch_rows']):,}; "
                f"downside-watch={int(row['downside_watch_rows']):,}; "
                f"latest={row['latest_candidate_status']} "
                f"({row['latest_long_score']}/{row['latest_downside_score']})"
            )
        print("\n--- TOP LONG WATCHLIST ---")
        for row in sorted(result["latest"], key=lambda r: int(r["long_rank"]))[:20]:
            print(
                f"{row['long_rank']}. {row['symbol']}: long={row['long_setup_score']}; "
                f"downside={row['downside_pressure_score']}; {row['candidate_status']}; "
                f"time={row['scanner_datetime']}; lag={row['minutes_behind_latest_source']}m"
            )
        print("\nSource rows retained:", f"{result['total_rows']:,}")
        print("Scanner-ready rows:", f"{result['ready_rows']:,}")
        print("Output:", result["output_dir"])
        print("STATUS: DYNAMIC MULTI-STOCK SCANNER COMPLETED")
        print("This is a research watchlist, not a validated strategy or trade approval.")
        print("No network, no QUIK, no orders.")
        return 0
    except Exception as exc:
        print("\nSCANNER ERROR:", type(exc).__name__, str(exc))
        print("No orders were sent.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
