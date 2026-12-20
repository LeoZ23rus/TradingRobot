from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import json
import math
import os
import statistics
from collections import Counter, defaultdict, deque
from datetime import datetime, date
from pathlib import Path
from typing import Any

VERSION = "0.1"
DELIMITER = ";"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
EXPECTED_SESSION = "WEEKDAY_MAIN_CONTINUOUS"
EXPECTED_DATASET = "20260825_20261122"
DEFAULT_ROOT = Path(r"C:\New\TradingRobot")
DEFAULT_INPUT = DEFAULT_ROOT / "TradingRobotData" / "alpha_multistock_history_v01" / EXPECTED_DATASET / "core39_indicators_engine_v08" / "core39_m5_indicators_observed_and_strict_v08.csv"
DEFAULT_OUTPUT = DEFAULT_ROOT / "TradingRobotData" / "alpha_multistock_history_v01" / EXPECTED_DATASET / "core39_signal_research_v01"
HORIZONS = (1, 3, 6, 12, 24)
COST_BPS = (5, 10, 15, 20, 30)
ATR_WINDOW = 252
ATR_PERCENTILE_MIN = 10.0
ATR_PERCENTILE_MAX = 95.0

REQUIRED = {
    "datetime", "symbol", "interval", "open", "high", "low", "close", "volume", "value", "m1_count",
    "exchange_trading_date", "session_class_v06", "strict_weekday_main_candidate_v06",
    "observed_ema20_v08", "observed_ema50_v08", "observed_rsi14_v08", "observed_atr14_v08",
    "observed_atr_pct_v08", "observed_momentum10_v08", "observed_indicator_ready_v08",
    "strict_ema20_v08", "strict_ema50_v08", "strict_rsi14_v08", "strict_atr14_v08",
    "strict_atr_pct_v08", "strict_momentum10_v08", "strict_indicator_ready_v08",
}

STRATEGIES = (
    "TREND_ONLY",
    "TREND_RSI_50_70",
    "TREND_RSI_MOMENTUM",
    "TREND_RSI_MOMENTUM_ATR_P10_P95",
)
STREAMS = ("OBSERVED", "STRICT")

EVENT_FIELDS = [
    "research_version", "dataset_key", "symbol", "indicator_stream", "strategy", "horizon_bars",
    "signal_datetime", "signal_exchange_trading_date", "signal_close", "signal_ema20", "signal_ema50",
    "signal_rsi14", "signal_atr14", "signal_atr_pct", "signal_atr_pct_percentile_252",
    "signal_momentum10", "entry_datetime", "entry_open", "exit_datetime", "exit_close",
    "gross_return_pct", "non_overlap_symbol", "non_overlap_sequence", "entry_delay_minutes",
    "holding_elapsed_minutes", "cost_5bp_net_pct", "cost_10bp_net_pct", "cost_15bp_net_pct",
    "cost_20bp_net_pct", "cost_30bp_net_pct",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def parse_float(value: str, field: str) -> float:
    try:
        x = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid numeric {field}: {value!r}") from exc
    if not math.isfinite(x):
        raise ValueError(f"Non-finite {field}: {value!r}")
    return x


def parse_datetime(value: str, field: str) -> datetime:
    try:
        return datetime.strptime(value, TIME_FORMAT)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid datetime {field}: {value!r}") from exc


def fmt(x: float | None, digits: int = 10) -> str:
    return "" if x is None else f"{x:.{digits}f}"


def percentile_rank(window_sorted: list[float], value: float) -> float:
    return 100.0 * bisect.bisect_right(window_sorted, value) / len(window_sorted)


def summarize(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"n": 0, "mean": None, "median": None, "win_rate_pct": None, "p10": None, "p90": None}
    s = sorted(values)
    def q(p: float) -> float:
        pos = (len(s) - 1) * p
        lo = int(math.floor(pos)); hi = int(math.ceil(pos))
        if lo == hi:
            return s[lo]
        return s[lo] * (hi - pos) + s[hi] * (pos - lo)
    return {
        "n": len(values), "mean": statistics.fmean(values), "median": statistics.median(values),
        "win_rate_pct": 100.0 * sum(v > 0 for v in values) / len(values), "p10": q(0.10), "p90": q(0.90),
    }


def prepare_symbol(symbol_rows: list[dict[str, str]], symbol: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    bars: list[dict[str, Any]] = []
    previous_dt: datetime | None = None
    seen_dates = set()
    for raw in symbol_rows:
        dt = parse_datetime(raw["datetime"], f"{symbol}.datetime")
        if previous_dt is not None and dt <= previous_dt:
            raise ValueError(f"{symbol}: non-increasing/duplicate timestamp {raw['datetime']}")
        previous_dt = dt
        if raw["interval"] != "5":
            raise ValueError(f"{symbol}: expected M5 interval=5, got {raw['interval']}")
        if raw["session_class_v06"] != EXPECTED_SESSION:
            raise ValueError(f"{symbol}: unexpected session class in strict candidate input")
        if raw["strict_weekday_main_candidate_v06"] != "Y" or raw["m1_count"] != "5":
            raise ValueError(f"{symbol}: row entered candidate stream without strict 5/5 eligibility")
        bar: dict[str, Any] = {
            "dt": dt, "dt_s": raw["datetime"], "date": raw["exchange_trading_date"],
            "open": parse_float(raw["open"], "open"), "high": parse_float(raw["high"], "high"),
            "low": parse_float(raw["low"], "low"), "close": parse_float(raw["close"], "close"),
            "volume": parse_float(raw["volume"], "volume"),
        }
        for stream in STREAMS:
            p = stream.lower()
            bar[p] = {
                "ready": raw[f"{p}_indicator_ready_v08"] == "Y",
                "ema20": None, "ema50": None, "rsi14": None, "atr14": None,
                "atr_pct": None, "momentum10": None, "atr_pct_pctile": None,
            }
            if bar[p]["ready"]:
                for key in ("ema20", "ema50", "rsi14", "atr14", "atr_pct", "momentum10"):
                    bar[p][key] = parse_float(raw[f"{p}_{key}_v08"], f"{p}_{key}_v08")
        bars.append(bar)
        seen_dates.add(bar["date"])

    # Rolling 252-candidate-bar ATR% percentile. Current observation is included.
    for stream in STREAMS:
        p = stream.lower()
        window: deque[float] = deque()
        ordered: list[float] = []
        for bar in bars:
            vals = bar[p]
            if not vals["ready"]:
                continue
            x = vals["atr_pct"]
            if x is None:
                continue
            bisect.insort(ordered, x)
            window.append(x)
            if len(window) > ATR_WINDOW:
                old = window.popleft()
                pos = bisect.bisect_left(ordered, old)
                if pos >= len(ordered) or ordered[pos] != old:
                    raise AssertionError("ATR rolling window removal failed")
                ordered.pop(pos)
            if len(window) == ATR_WINDOW:
                vals["atr_pct_pctile"] = percentile_rank(ordered, x)

    return bars, {"candidate_bars": len(bars), "exchange_trading_dates": len(seen_dates),
                  "first_datetime": bars[0]["dt_s"] if bars else "", "last_datetime": bars[-1]["dt_s"] if bars else ""}


def strategy_states(bar: dict[str, Any], stream: str) -> dict[str, bool]:
    v = bar[stream.lower()]
    if not v["ready"]:
        return {name: False for name in STRATEGIES}
    trend = v["ema20"] > v["ema50"] and bar["close"] > v["ema20"]
    rsi_ok = 50.0 <= v["rsi14"] <= 70.0
    momentum_ok = v["momentum10"] > 0.0
    atr_pctile = v["atr_pct_pctile"]
    atr_ok = atr_pctile is not None and ATR_PERCENTILE_MIN <= atr_pctile <= ATR_PERCENTILE_MAX
    return {
        "TREND_ONLY": trend,
        "TREND_RSI_50_70": trend and rsi_ok,
        "TREND_RSI_MOMENTUM": trend and rsi_ok and momentum_ok,
        "TREND_RSI_MOMENTUM_ATR_P10_P95": trend and rsi_ok and momentum_ok and atr_ok,
    }


def process_symbol(symbol: str, raw_rows: list[dict[str, str]], event_writer: csv.DictWriter,
                   summary: dict[tuple, dict[str, Any]], daily: dict[tuple, dict[str, Any]],
                   symbol_meta: dict[str, Any]) -> None:
    bars, meta = prepare_symbol(raw_rows, symbol)
    symbol_meta[symbol] = meta
    signals: dict[tuple[str, str], list[int]] = {}
    for stream in STREAMS:
        prev = {name: False for name in STRATEGIES}
        for i, bar in enumerate(bars):
            states = strategy_states(bar, stream)
            for strategy in STRATEGIES:
                if states[strategy] and not prev[strategy]:
                    signals.setdefault((stream, strategy), []).append(i)
                prev[strategy] = states[strategy]

    for (stream, strategy), signal_indices in signals.items():
        p = stream.lower()
        for horizon in HORIZONS:
            key = (stream, strategy, horizon)
            agg = summary.setdefault(key, {"signals": 0, "valid_events": 0, "blocked_entry_gap": 0,
                "blocked_entry_end": 0, "blocked_horizon_gap": 0, "blocked_horizon_end": 0,
                "raw_returns": [], "nonoverlap_returns": [], "cost_returns": {c: [] for c in COST_BPS},
                "nonoverlap_cost_returns": {c: [] for c in COST_BPS}, "symbols": set(), "dates": set()})
            last_nonoverlap_exit_index = -1
            nonoverlap_seq = 0
            agg["signals"] += len(signal_indices)
            for sig_i in signal_indices:
                if sig_i + 1 >= len(bars):
                    agg["blocked_entry_end"] += 1
                    continue
                signal_bar = bars[sig_i]
                entry_i = sig_i + 1
                entry_bar = bars[entry_i]
                if entry_bar["date"] != signal_bar["date"] or (entry_bar["dt"] - signal_bar["dt"]).total_seconds() != 300:
                    agg["blocked_entry_gap"] += 1
                    continue
                exit_i = entry_i + horizon - 1
                if exit_i >= len(bars):
                    agg["blocked_horizon_end"] += 1
                    continue
                valid = True
                for j in range(entry_i, exit_i + 1):
                    if bars[j]["date"] != signal_bar["date"]:
                        valid = False; break
                    if j > entry_i and (bars[j]["dt"] - bars[j-1]["dt"]).total_seconds() != 300:
                        valid = False; break
                if not valid:
                    agg["blocked_horizon_gap"] += 1
                    continue
                if entry_bar["open"] <= 0:
                    raise ValueError(f"{symbol}: non-positive entry open")
                exit_bar = bars[exit_i]
                gross = (exit_bar["close"] / entry_bar["open"] - 1.0) * 100.0
                nonoverlap = sig_i >= last_nonoverlap_exit_index
                if nonoverlap:
                    nonoverlap_seq += 1
                    last_nonoverlap_exit_index = exit_i
                vals = signal_bar[p]
                row = {
                    "research_version": VERSION, "dataset_key": EXPECTED_DATASET, "symbol": symbol,
                    "indicator_stream": stream, "strategy": strategy, "horizon_bars": horizon,
                    "signal_datetime": signal_bar["dt_s"], "signal_exchange_trading_date": signal_bar["date"],
                    "signal_close": fmt(signal_bar["close"]), "signal_ema20": fmt(vals["ema20"]),
                    "signal_ema50": fmt(vals["ema50"]), "signal_rsi14": fmt(vals["rsi14"]),
                    "signal_atr14": fmt(vals["atr14"]), "signal_atr_pct": fmt(vals["atr_pct"]),
                    "signal_atr_pct_percentile_252": fmt(vals["atr_pct_pctile"], 6),
                    "signal_momentum10": fmt(vals["momentum10"]), "entry_datetime": entry_bar["dt_s"],
                    "entry_open": fmt(entry_bar["open"]), "exit_datetime": exit_bar["dt_s"],
                    "exit_close": fmt(exit_bar["close"]), "gross_return_pct": fmt(gross, 8),
                    "non_overlap_symbol": "Y" if nonoverlap else "N",
                    "non_overlap_sequence": nonoverlap_seq if nonoverlap else "",
                    "entry_delay_minutes": 5,
                    "holding_elapsed_minutes": int((exit_bar["dt"] - entry_bar["dt"]).total_seconds() / 60) + 5,
                }
                for cost in COST_BPS:
                    row[f"cost_{cost}bp_net_pct"] = fmt(gross - cost / 100.0, 8)
                event_writer.writerow(row)
                agg["valid_events"] += 1
                agg["raw_returns"].append(gross)
                agg["symbols"].add(symbol); agg["dates"].add(signal_bar["date"])
                for cost in COST_BPS:
                    agg["cost_returns"][cost].append(gross - cost / 100.0)
                if nonoverlap:
                    agg["nonoverlap_returns"].append(gross)
                    for cost in COST_BPS:
                        agg["nonoverlap_cost_returns"][cost].append(gross - cost / 100.0)
                dkey = (stream, strategy, horizon, signal_bar["date"])
                d = daily.setdefault(dkey, {"events": 0, "nonoverlap_events": 0, "gross": [], "net_10bp": []})
                d["events"] += 1; d["gross"].append(gross); d["net_10bp"].append(gross - 0.10)
                if nonoverlap:
                    d["nonoverlap_events"] += 1


def write_outputs(output: Path, summary: dict, daily: dict, symbol_meta: dict, meta: dict) -> None:
    summary_fields = ["indicator_stream", "strategy", "horizon_bars", "signal_count", "valid_event_count",
        "blocked_entry_gap", "blocked_entry_end", "blocked_horizon_gap", "blocked_horizon_end",
        "symbol_count", "date_count", "raw_gross_mean_pct", "raw_gross_median_pct", "raw_win_rate_pct",
        "raw_gross_p10_pct", "raw_gross_p90_pct", "symbol_nonoverlap_count", "symbol_nonoverlap_gross_mean_pct",
        "symbol_nonoverlap_win_rate_pct"]
    for c in COST_BPS:
        summary_fields += [f"raw_net_mean_cost_{c}bp_pct", f"symbol_nonoverlap_net_mean_cost_{c}bp_pct"]
    with (output / "core39_signal_summary_v01.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=summary_fields, delimiter=DELIMITER); w.writeheader()
        for (stream, strategy, horizon), a in sorted(summary.items()):
            raw = summarize(a["raw_returns"]); no = summarize(a["nonoverlap_returns"])
            row = {"indicator_stream": stream, "strategy": strategy, "horizon_bars": horizon,
                "signal_count": a["signals"], "valid_event_count": a["valid_events"],
                "blocked_entry_gap": a["blocked_entry_gap"], "blocked_entry_end": a["blocked_entry_end"],
                "blocked_horizon_gap": a["blocked_horizon_gap"], "blocked_horizon_end": a["blocked_horizon_end"],
                "symbol_count": len(a["symbols"]), "date_count": len(a["dates"]),
                "raw_gross_mean_pct": fmt(raw["mean"]), "raw_gross_median_pct": fmt(raw["median"]),
                "raw_win_rate_pct": fmt(raw["win_rate_pct"]), "raw_gross_p10_pct": fmt(raw["p10"]),
                "raw_gross_p90_pct": fmt(raw["p90"]), "symbol_nonoverlap_count": no["n"],
                "symbol_nonoverlap_gross_mean_pct": fmt(no["mean"]), "symbol_nonoverlap_win_rate_pct": fmt(no["win_rate_pct"])}
            for c in COST_BPS:
                row[f"raw_net_mean_cost_{c}bp_pct"] = fmt(statistics.fmean(a["cost_returns"][c]) if a["cost_returns"][c] else None)
                row[f"symbol_nonoverlap_net_mean_cost_{c}bp_pct"] = fmt(statistics.fmean(a["nonoverlap_cost_returns"][c]) if a["nonoverlap_cost_returns"][c] else None)
            w.writerow(row)

    daily_fields = ["indicator_stream", "strategy", "horizon_bars", "exchange_trading_date", "event_count",
        "symbol_nonoverlap_event_count", "mean_gross_return_pct", "mean_net_return_cost_10bp_pct"]
    with (output / "core39_signal_daily_summary_v01.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=daily_fields, delimiter=DELIMITER); w.writeheader()
        for (stream, strategy, horizon, day), a in sorted(daily.items()):
            w.writerow({"indicator_stream": stream, "strategy": strategy, "horizon_bars": horizon,
                "exchange_trading_date": day, "event_count": a["events"],
                "symbol_nonoverlap_event_count": a["nonoverlap_events"],
                "mean_gross_return_pct": fmt(statistics.fmean(a["gross"])),
                "mean_net_return_cost_10bp_pct": fmt(statistics.fmean(a["net_10bp"]))})

    meta["symbols"] = len(symbol_meta)
    meta["symbol_data_ranges"] = symbol_meta
    (output / "core39_signal_research_meta_v01.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# CORE39 Signal Research v0.1 — findings", "",
        f"Dataset: `{EXPECTED_DATASET}`. Signal scope: weekday main continuous session, strict 5/5 M5 execution bars.", "",
        "## Method", "",
        "- Two independent indicator streams are compared: Observed and Strict.",
        "- Both streams are evaluated on the exact same strict 5/5 main-session bars.",
        "- A signal is generated at bar close; entry is the next exact 5-minute bar OPEN.",
        "- Exit is the CLOSE of the 1/3/6/12/24th holding bar; no overnight positions.",
        "- A missing 5-minute bar, exchange trading-date change, or incomplete forward horizon blocks the outcome.",
        "- ATR percentile uses a trailing 252 eligible strict-main candidate bars, including current bar.",
        "- Setups are edge-triggered (false→true), preventing a signal on every consecutive bar while setup remains true.",
        "- Cost scenarios are 5/10/15/20/30 bp round-trip sensitivities, not verified SberInvest tariff inputs.",
        "- Short signals are not tested in v0.1; this is a long-only research baseline.", "",
        "## Strategy definitions", "",
        "1. `TREND_ONLY`: EMA20 > EMA50 and Close > EMA20.",
        "2. `TREND_RSI_50_70`: TREND_ONLY plus RSI14 in [50, 70].",
        "3. `TREND_RSI_MOMENTUM`: previous conditions plus Momentum10 > 0.",
        "4. `TREND_RSI_MOMENTUM_ATR_P10_P95`: previous conditions plus trailing ATR% percentile in [10, 95].", "",
        "## Interpretation limits", "",
        "This is an exploratory event study, not a portfolio backtest and not evidence of profitability. Event rows overlap across symbols and horizons; symbol-level non-overlap is only a sensitivity filter and does not remove cross-symbol/market-wide dependence. No p-values or optimized thresholds are reported. Costs are scenarios; spread, slippage, fees, queue position, partial fills and market impact are not simulated. The sample covers one historical window and requires out-of-sample and regime robustness checks.", "",
        "See `core39_signal_summary_v01.csv` and `core39_signal_daily_summary_v01.csv` for results."]
    (output / "CORE39_SIGNAL_RESEARCH_FINDINGS_V01.md").write_text("\n".join(lines) + "\n", encoding="utf-8")



def write_by_symbol_summary(output: Path) -> None:
    fields = ["symbol", "indicator_stream", "strategy", "horizon_bars", "valid_event_count",
              "symbol_nonoverlap_count", "gross_mean_pct", "gross_median_pct", "gross_win_rate_pct",
              "symbol_nonoverlap_gross_mean_pct"]
    for c in COST_BPS:
        fields.append(f"net_mean_cost_{c}bp_pct")
        fields.append(f"symbol_nonoverlap_net_mean_cost_{c}bp_pct")
    groups: dict[tuple, dict[str, Any]] = {}
    with (output / "core39_signal_events_v01.csv").open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f, delimiter=DELIMITER)
        for row in reader:
            key = (row["symbol"], row["indicator_stream"], row["strategy"], int(row["horizon_bars"]))
            a = groups.setdefault(key, {"gross": [], "nonoverlap": 0, "nonoverlap_gross": [], "net": {c: [] for c in COST_BPS}, "nonoverlap_net": {c: [] for c in COST_BPS}})
            gross = float(row["gross_return_pct"])
            a["gross"].append(gross)
            if row["non_overlap_symbol"] == "Y":
                a["nonoverlap"] += 1
                a["nonoverlap_gross"].append(gross)
            for c in COST_BPS:
                net_value = float(row[f"cost_{c}bp_net_pct"])
                a["net"][c].append(net_value)
                if row["non_overlap_symbol"] == "Y":
                    a["nonoverlap_net"][c].append(net_value)
    with (output / "core39_signal_by_symbol_summary_v01.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, delimiter=DELIMITER)
        writer.writeheader()
        for key, a in sorted(groups.items()):
            gross = summarize(a["gross"])
            row = {"symbol": key[0], "indicator_stream": key[1], "strategy": key[2], "horizon_bars": key[3],
                   "valid_event_count": len(a["gross"]), "symbol_nonoverlap_count": a["nonoverlap"],
                   "gross_mean_pct": fmt(gross["mean"]), "gross_median_pct": fmt(gross["median"]),
                   "gross_win_rate_pct": fmt(gross["win_rate_pct"]),
                   "symbol_nonoverlap_gross_mean_pct": fmt(statistics.fmean(a["nonoverlap_gross"]) if a["nonoverlap_gross"] else None)}
            for c in COST_BPS:
                row[f"net_mean_cost_{c}bp_pct"] = fmt(statistics.fmean(a["net"][c]))
                row[f"symbol_nonoverlap_net_mean_cost_{c}bp_pct"] = fmt(statistics.fmean(a["nonoverlap_net"][c]) if a["nonoverlap_net"][c] else None)
            writer.writerow(row)

def run(input_path: Path, output: Path) -> dict[str, Any]:
    if not input_path.is_file():
        raise FileNotFoundError(input_path)
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing output directory: {output}")
    output.mkdir(parents=True)
    source_hash_before = sha256_file(input_path)
    summary: dict[tuple, dict[str, Any]] = {}
    for stream in STREAMS:
        for strategy in STRATEGIES:
            for horizon in HORIZONS:
                summary[(stream, strategy, horizon)] = {"signals": 0, "valid_events": 0, "blocked_entry_gap": 0,
                    "blocked_entry_end": 0, "blocked_horizon_gap": 0, "blocked_horizon_end": 0,
                    "raw_returns": [], "nonoverlap_returns": [], "cost_returns": {c: [] for c in COST_BPS},
                    "nonoverlap_cost_returns": {c: [] for c in COST_BPS}, "symbols": set(), "dates": set()}
    daily: dict[tuple, dict[str, Any]] = {}
    symbol_meta: dict[str, Any] = {}
    total_rows = 0
    candidate_rows = 0
    symbol_count = 0
    previous_symbol = ""
    buffer: list[dict[str, str]] = []
    with input_path.open("r", newline="", encoding="utf-8-sig") as src, (output / "core39_signal_events_v01.csv").open("w", newline="", encoding="utf-8") as out:
        reader = csv.DictReader(src, delimiter=DELIMITER)
        columns = set(reader.fieldnames or [])
        missing = sorted(REQUIRED - columns)
        if missing:
            raise ValueError(f"Input missing required columns: {missing}")
        writer = csv.DictWriter(out, fieldnames=EVENT_FIELDS, delimiter=DELIMITER, extrasaction="raise")
        writer.writeheader()
        for line_no, row in enumerate(reader, start=2):
            total_rows += 1
            symbol = (row.get("symbol") or "").strip()
            if not symbol:
                raise ValueError(f"Blank symbol at line {line_no}")
            if previous_symbol and symbol < previous_symbol:
                raise ValueError(f"Input is not sorted by symbol at line {line_no}: {symbol} after {previous_symbol}")
            if previous_symbol and symbol != previous_symbol:
                if buffer:
                    process_symbol(previous_symbol, buffer, writer, summary, daily, symbol_meta)
                    candidate_rows += len(buffer); symbol_count += 1
                buffer = []
            previous_symbol = symbol
            if row["session_class_v06"] == EXPECTED_SESSION and row["strict_weekday_main_candidate_v06"] == "Y":
                buffer.append(row)
        if buffer:
            process_symbol(previous_symbol, buffer, writer, summary, daily, symbol_meta)
            candidate_rows += len(buffer); symbol_count += 1
    source_hash_after = sha256_file(input_path)
    if source_hash_before != source_hash_after:
        raise RuntimeError("Input SHA256 changed during research")
    meta = {
        "version": VERSION, "status": "CORE39_SIGNAL_RESEARCH_COMPLETED", "dataset_key": EXPECTED_DATASET,
        "input_file": input_path.name, "input_sha256_before": source_hash_before,
        "input_sha256_after": source_hash_after, "input_hash_unchanged": True,
        "source_rows_read": total_rows, "strict_weekday_main_candidate_rows": candidate_rows,
        "symbols_processed": symbol_count, "indicator_streams": list(STREAMS),
        "strategies": list(STRATEGIES), "horizons_bars": list(HORIZONS), "round_trip_cost_scenarios_bps": list(COST_BPS),
        "atr_percentile_window_bars": ATR_WINDOW, "atr_percentile_gate": [ATR_PERCENTILE_MIN, ATR_PERCENTILE_MAX],
        "execution_model": "signal at close; next exact 5m strict candidate bar OPEN; exit at horizon bar CLOSE; same exchange trading date only",
        "signal_mode": "edge-triggered false-to-true", "position_direction": "LONG_ONLY",
        "future_data_used_for_signal": False, "synthetic_bars": False, "forward_fill": False,
        "network_or_quik": False, "orders_sent": False,
    }
    write_outputs(output, summary, daily, symbol_meta, meta)
    write_by_symbol_summary(output)
    return meta


def main() -> int:
    parser = argparse.ArgumentParser(description="PROJECT ALPHA CORE39 Signal Research v0.1")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = run(args.input, args.output)
    print(json.dumps({k: result[k] for k in ("status", "source_rows_read", "strict_weekday_main_candidate_rows", "symbols_processed", "input_hash_unchanged")}, ensure_ascii=False, indent=2))
    print(f"OUTPUT={args.output}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
