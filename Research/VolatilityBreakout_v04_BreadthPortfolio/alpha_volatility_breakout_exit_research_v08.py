from __future__ import annotations

import csv
import importlib.util
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# -----------------------------------------------------------------------------
# PROJECT ALPHA / VolatilityBreakout v08
# Exit-policy research using the already validated v04 portfolio engine.
# This script does not connect to QUIK and does not submit orders.
# -----------------------------------------------------------------------------
ROOT = Path(r"C:\New\TradingRobot\Research")
V04_DIR = ROOT / "VolatilityBreakout_v04_BreadthPortfolio"
V04_SCRIPT = ROOT / "VolatilityBreakout_v03_BaselineReplay" / "alpha_volatility_breakout_breadth_portfolio_v04.py"
V08_DIR = ROOT / "VolatilityBreakout_v08_MainSessionQuality"

CORE39_CANDIDATES = [
    Path(r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_indicators_engine_v08\core39_m5_indicators_observed_and_strict_v08.csv"),
    Path(r"C:\New\TradingRobot\TradingRobotData\core39_indicators_engine_v08\core39_m5_indicators_observed_and_strict_v08.csv"),
]

CAPS = [3, 5, 8]
VARIANTS = ["BASELINE", "MID_ZONE_EXCLUSION"]
# 12/15/18 bps: sensitivity range for the lower-cost tariff + exchange fees.
# 60/66 bps: Investment tariff broker-only / broker + two MOEX taker legs.
# 76 bps: 66 bps plus 10 bps aggregate execution stress.
COST_LEVELS_BPS = [5.0, 12.0, 15.0, 18.0, 60.0, 66.0, 76.0]
COST_SCENARIO_LABELS = {
    5.0: "REPRODUCTION_GATE_ONLY",
    12.0: "LOWER_COST_TARIFF_BROKER_ONLY_APPROX",
    15.0: "LOWER_COST_TARIFF_BASE_CASE_APPROX",
    18.0: "LOWER_COST_TARIFF_TAKER_BOTH_LEGS_APPROX",
    60.0: "INVESTMENT_BROKER_ONLY",
    66.0: "INVESTMENT_PLUS_MOEX_TAKER_BOTH_LEGS",
    76.0: "INVESTMENT_66BP_PLUS_10BP_EXECUTION_STRESS",
}

# Exit policies. ATR multiples are exploratory settings, not optimized values.
TIME_POLICIES = [12, 24, 36, 48]
ATR_STOP_MULTIPLIERS = [1.5, 2.0, 2.5]
ATR_TRAIL_MULTIPLIERS = [2.0, 3.0]
MAX_HOLD_BARS = 48
BAR_MINUTES = 5
ATOL = 1e-6
RTOL = 1e-9


def norm_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value).strip().lower().replace("\ufeff", ""))


def find_col(df: pd.DataFrame, aliases: list[str], required: bool = True) -> str | None:
    by_norm = {norm_name(c): c for c in df.columns}
    for alias in aliases:
        key = norm_name(alias)
        if key in by_norm:
            return by_norm[key]
    if required:
        raise KeyError(
            f"Required column not found. Tried {aliases}. Available columns: {list(df.columns)}"
        )
    return None


def load_engine():
    if not V04_SCRIPT.exists():
        raise FileNotFoundError(f"v04 simulation engine not found: {V04_SCRIPT}")
    spec = importlib.util.spec_from_file_location("alpha_v04_engine_v08", V04_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load v04 simulation engine")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def resolve_core39_path() -> Path:
    for path in CORE39_CANDIDATES:
        if path.exists():
            return path
    # Fallback search is limited to the user's TradingRobotData tree.
    data_root = Path(r"C:\New\TradingRobot\TradingRobotData")
    if data_root.exists():
        matches = list(data_root.rglob("core39_m5_indicators_observed_and_strict_v08.csv"))
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise RuntimeError(
                "More than one CORE39 v0.8 source was found. Set CORE39_CANDIDATES to the intended strict source: "
                + "; ".join(str(p) for p in matches)
            )
    raise FileNotFoundError(
        "CORE39 v0.8 source not found. Expected core39_m5_indicators_observed_and_strict_v08.csv under TradingRobotData."
    )


def detect_separator(path: Path) -> str:
    with path.open("r", encoding="utf-8-sig", errors="replace") as f:
        header = f.readline()
    counts = {sep: header.count(sep) for sep in [",", ";", "\t", "|"]}
    return max(counts, key=counts.get) if max(counts.values()) > 0 else ","


def parse_numeric(series: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce")
    return pd.to_numeric(
        series.astype(str).str.strip().str.replace(" ", "", regex=False).str.replace(",", ".", regex=False),
        errors="coerce",
    )


def parse_dt(series: pd.Series) -> pd.Series:
    out = pd.to_datetime(series, errors="coerce")
    # Convert timezone-aware timestamps to naive local timestamps for joining.
    try:
        if getattr(out.dt, "tz", None) is not None:
            out = out.dt.tz_localize(None)
    except Exception:
        pass
    return out


def load_bars(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    sep = detect_separator(path)
    source = pd.read_csv(path, sep=sep, encoding="utf-8-sig", low_memory=False)
    if len(source.columns) <= 2:
        raise RuntimeError(f"Could not parse CORE39 CSV; detected separator={sep!r}; columns={list(source.columns)}")

    raw_rows = int(len(source))

    # If the source stores separate streams, retain the strict-labelled rows.
    stream_col = find_col(source, ["stream", "data_stream", "indicator_stream", "source_stream"], required=False)
    stream_filter = None
    if stream_col:
        stream_values = source[stream_col].astype(str).str.upper().str.strip()
        strict_mask = stream_values.str.contains("STRICT", na=False)
        if strict_mask.any():
            source = source.loc[strict_mask].copy()
            stream_filter = f"{stream_col}=STRICT"

    # Candidate signals in this strategy are WEEKDAY_MAIN_CONTINUOUS.
    # Do not allow UDS/VDS/DSVS bars into the same exit path.
    session_col = find_col(
        source,
        ["session_class_v06", "session_class", "session", "session_type"],
        required=True,
    )
    session_values = source[session_col].astype(str).str.upper().str.strip()
    main_mask = session_values.eq("WEEKDAY_MAIN_CONTINUOUS")
    if not main_mask.any():
        raise RuntimeError(
            f"No WEEKDAY_MAIN_CONTINUOUS rows found in {session_col}; refusing unscoped exit paths. "
            f"Observed values: {session_values.value_counts(dropna=False).head(12).to_dict()}"
        )
    source = source.loc[main_mask].copy()
    session_filter = f"{session_col}=WEEKDAY_MAIN_CONTINUOUS"
    main_rows_before_ohlc = int(len(source))

    # m1_count differentiates complete 5/5 sub-bars from observed sparse 1-4/5 sub-bars.
    m1_count_col = find_col(source, ["m1_count", "m1_source_count", "source_m1_count"], required=True)

    dt_col = find_col(source, ["datetime", "bar_datetime", "timestamp", "datetime_msk", "candle_datetime"])
    symbol_col = find_col(source, ["symbol", "ticker", "secid"])
    open_col = find_col(source, ["open", "open_price", "strict_open", "o"])
    high_col = find_col(source, ["high", "high_price", "strict_high", "h"])
    low_col = find_col(source, ["low", "low_price", "strict_low", "l"])
    close_col = find_col(source, ["close", "close_price", "strict_close", "c"])
    atr_col = find_col(
        source,
        ["strict_atr14", "atr14_strict", "strict_atr_14", "atr14", "atr_14", "atr_14_strict"],
        required=False,
    )
    atr_pct_col = find_col(
        source,
        ["strict_atr_pct", "atr_pct_strict", "strict_atr_percent", "atr_pct", "atr_percent"],
        required=False,
    )
    exchange_date_col = find_col(source, ["exchange_trading_date", "trading_date", "trade_date"], required=False)

    out = pd.DataFrame({
        "symbol": source[symbol_col].astype(str).str.strip().str.upper(),
        "bar_datetime": parse_dt(source[dt_col]),
        "open": parse_numeric(source[open_col]),
        "high": parse_numeric(source[high_col]),
        "low": parse_numeric(source[low_col]),
        "close": parse_numeric(source[close_col]),
        "m1_count": parse_numeric(source[m1_count_col]),
        "session_class": source[session_col].astype(str).str.strip().str.upper(),
    })
    if atr_col:
        out["atr14"] = parse_numeric(source[atr_col])
    elif atr_pct_col:
        out["atr_pct"] = parse_numeric(source[atr_pct_col])
    else:
        out["atr14"] = np.nan

    if exchange_date_col:
        out["exchange_trading_date"] = source[exchange_date_col].astype(str).str.slice(0, 10).to_numpy()
    else:
        out["exchange_trading_date"] = out["bar_datetime"].dt.strftime("%Y-%m-%d")

    out = out.dropna(subset=["bar_datetime", "open", "high", "low", "close", "m1_count"])
    if not out["m1_count"].between(1, 5).all():
        bad = out.loc[~out["m1_count"].between(1, 5), "m1_count"].value_counts(dropna=False).to_dict()
        raise RuntimeError(f"m1_count must be 1..5 after parsing; bad values: {bad}")

    out = out.sort_values(["symbol", "bar_datetime"]).reset_index(drop=True)
    dupes = int(out.duplicated(["symbol", "bar_datetime"]).sum())
    if dupes:
        raise RuntimeError(
            f"CORE39 main-session source has {dupes} duplicate symbol/datetime rows; refusing ambiguous path."
        )
    if (out["high"] < out["low"]).any():
        raise RuntimeError("CORE39 source contains high < low rows")

    m1_dist = {str(int(k)): int(v) for k, v in out["m1_count"].value_counts().sort_index().items()}
    complete = int((out["m1_count"] == 5).sum())
    sparse = int(out["m1_count"].between(1, 4).sum())
    meta = {
        "source_path": str(path),
        "separator": repr(sep),
        "source_rows_before_filters": raw_rows,
        "source_rows_after_main_session_and_ohlc_filters": int(len(out)),
        "main_session_rows_before_ohlc_drop": main_rows_before_ohlc,
        "symbols": int(out["symbol"].nunique()),
        "datetime_min": str(out["bar_datetime"].min()),
        "datetime_max": str(out["bar_datetime"].max()),
        "datetime_column": dt_col,
        "symbol_column": symbol_col,
        "ohlc_columns": {"open": open_col, "high": high_col, "low": low_col, "close": close_col},
        "m1_count_column": m1_count_col,
        "m1_count_distribution": m1_dist,
        "complete_5_of_5_bars": complete,
        "sparse_1_to_4_of_5_bars": sparse,
        "sparse_bar_pct": float(100.0 * sparse / len(out)) if len(out) else None,
        "atr_column": atr_col,
        "atr_pct_column": atr_pct_col,
        "session_filter": session_filter,
        "stream_filter": stream_filter,
        "exchange_date_column": exchange_date_col,
    }
    return out, meta


def prepare_events(events: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    ev = events.copy()
    aliases = {
        "signal_id": find_col(ev, ["signal_id", "event_id", "candidate_id"]),
        "symbol": find_col(ev, ["symbol", "ticker", "secid"]),
        "signal_datetime": find_col(ev, ["signal_datetime", "signal_dt", "datetime_signal"]),
        "entry_datetime": find_col(ev, ["entry_datetime", "entry_dt", "datetime_entry"]),
        "entry_price": find_col(ev, ["entry_price", "entry_px", "price_entry"]),
        "exit_datetime": find_col(ev, ["exit_datetime", "exit_dt", "datetime_exit"]),
        "exit_price": find_col(ev, ["exit_price", "exit_px", "price_exit"]),
    }
    # Keep engine input fields byte-for-byte unchanged; parsed helper fields are separate.
    ev["_signal_id"] = ev[aliases["signal_id"]]
    ev["_symbol"] = ev[aliases["symbol"]].astype(str).str.strip().str.upper()
    ev["_signal_datetime"] = parse_dt(ev[aliases["signal_datetime"]])
    ev["_entry_datetime"] = parse_dt(ev[aliases["entry_datetime"]])
    ev["_exit_datetime"] = parse_dt(ev[aliases["exit_datetime"]])
    ev["_entry_price_num"] = parse_numeric(ev[aliases["entry_price"]])
    ev["_exit_price_num"] = parse_numeric(ev[aliases["exit_price"]])
    if ev["_signal_datetime"].isna().any() or ev["_entry_datetime"].isna().any():
        raise RuntimeError("Candidate events contain unparseable signal_datetime or entry_datetime")
    if (ev["_entry_price_num"] <= 0).any():
        raise RuntimeError("Candidate events contain non-positive entry_price")
    if ev["_signal_id"].duplicated().any():
        raise RuntimeError("Candidate events contain duplicate signal_id values")

    date_col = find_col(ev, ["exchange_trading_date", "trading_date", "trade_date"], required=False)
    if date_col:
        ev["_trade_date"] = ev[date_col].astype(str).str.slice(0, 10)
    else:
        ev["_trade_date"] = ev["_signal_datetime"].dt.strftime("%Y-%m-%d")

    atr_abs_col = find_col(ev, ["atr14_at_signal", "atr_at_signal", "atr14", "atr_14"], required=False)
    atr_pct_col = find_col(ev, ["atr_pct_at_signal", "atr_percent_at_signal", "atr_pct"], required=False)
    if atr_abs_col:
        ev["_initial_atr"] = parse_numeric(ev[atr_abs_col])
        atr_source = atr_abs_col
    elif atr_pct_col:
        ev["_initial_atr"] = ev["_entry_price_num"] * parse_numeric(ev[atr_pct_col]) / 100.0
        atr_source = f"{atr_pct_col} x entry_price / 100"
    else:
        ev["_initial_atr"] = np.nan
        atr_source = "BAR_AT_SIGNAL_FALLBACK"

    aliases["atr_abs_source"] = atr_abs_col or ""
    aliases["atr_pct_source"] = atr_pct_col or ""
    aliases["trade_date_source"] = date_col or "signal_datetime_date"
    aliases["atr_initial_source"] = atr_source
    return ev, aliases

def build_bar_lookup(bars: pd.DataFrame) -> dict[tuple[str, str], pd.DataFrame]:
    return {
        (symbol, date): grp.sort_values("bar_datetime").reset_index(drop=True)
        for (symbol, date), grp in bars.groupby(["symbol", "exchange_trading_date"], sort=False)
    }


def get_initial_atr(evrow: pd.Series, day_bars: pd.DataFrame) -> float:
    value = float(evrow.get("_initial_atr", np.nan))
    if math.isfinite(value) and value > 0:
        return value
    # Use the latest available ATR at or before the signal timestamp.
    if day_bars is None or day_bars.empty or "bar_datetime" not in day_bars.columns:
        return float("nan")
    prior = day_bars[day_bars["bar_datetime"] <= evrow["_signal_datetime"]]
    if prior.empty:
        return float("nan")
    last = prior.iloc[-1]
    atr = float(last.get("atr14", np.nan))
    if math.isfinite(atr) and atr > 0:
        return atr
    if "atr_pct" in last.index:
        atr_pct = float(last.get("atr_pct", np.nan))
        close = float(last.get("close", np.nan))
        if math.isfinite(atr_pct) and math.isfinite(close) and atr_pct > 0 and close > 0:
            return close * atr_pct / 100.0
    return float("nan")


def get_dynamic_atr(bar: pd.Series, initial_atr: float) -> float:
    atr = float(bar.get("atr14", np.nan))
    if math.isfinite(atr) and atr > 0:
        return atr
    atr_pct = float(bar.get("atr_pct", np.nan))
    close = float(bar.get("close", np.nan))
    if math.isfinite(atr_pct) and atr_pct > 0 and math.isfinite(close) and close > 0:
        return close * atr_pct / 100.0
    return initial_atr


def contiguous_prefix(day_bars: pd.DataFrame, start_idx: int) -> tuple[pd.DataFrame, str]:
    """Return a same-session path, stopping at the first missing 5-minute bar."""
    path = day_bars.iloc[start_idx:].copy().reset_index(drop=True)
    if path.empty:
        return path, "NO_POST_ENTRY_BARS"
    keep = 1
    previous = path.iloc[0]["bar_datetime"]
    for i in range(1, len(path)):
        current = path.iloc[i]["bar_datetime"]
        delta_minutes = (current - previous).total_seconds() / 60.0
        if delta_minutes > BAR_MINUTES + 0.1:
            return path.iloc[:keep].copy(), "DATA_GAP_FLATTEN"
        if delta_minutes <= 0:
            raise RuntimeError("Non-increasing timestamps inside a symbol/date path")
        keep += 1
        previous = current
    return path, "SESSION_END"


def choose_path_for_event(
    evrow: pd.Series,
    bar_lookup: dict[tuple[str, str], pd.DataFrame],
) -> tuple[pd.DataFrame, str]:
    key = (str(evrow["_symbol"]), str(evrow["_trade_date"]))
    day_bars = bar_lookup.get(key)
    if day_bars is None or day_bars.empty:
        return pd.DataFrame(), "NO_SYMBOL_DATE_BARS"
    timestamps = day_bars["bar_datetime"].to_numpy(dtype="datetime64[ns]")
    target = np.datetime64(evrow["_entry_datetime"])
    start_idx = int(np.searchsorted(timestamps, target, side="left"))
    if start_idx >= len(day_bars):
        return pd.DataFrame(), "NO_ENTRY_OR_LATER_BAR"
    bar_dt = day_bars.iloc[start_idx]["bar_datetime"]
    delta_minutes = (bar_dt - evrow["_entry_datetime"]).total_seconds() / 60.0
    if delta_minutes > BAR_MINUTES + 0.1:
        return pd.DataFrame(), "ENTRY_BAR_GAP"
    return contiguous_prefix(day_bars, start_idx)


def make_exit_record(
    evrow: pd.Series,
    path: pd.DataFrame,
    policy_name: str,
    policy_type: str,
    parameter: float | int | None,
    initial_atr: float,
    path_end_reason: str,
) -> dict[str, Any]:
    entry = float(evrow["_entry_price_num"])
    if path.empty:
        return {"signal_id": evrow["_signal_id"], "exit_policy": policy_name, "exit_status": path_end_reason}

    max_bars = min(MAX_HOLD_BARS, len(path))
    exit_idx = max_bars - 1
    exit_price = float(path.iloc[exit_idx]["close"])
    exit_reason = "TIME_OR_SESSION_END"
    stop_price = float("nan")
    initial_atr_ok = math.isfinite(initial_atr) and initial_atr > 0

    if policy_type == "TIME":
        requested = int(parameter)
        exit_idx = min(requested, len(path)) - 1
        exit_price = float(path.iloc[exit_idx]["close"])
        if len(path) >= requested:
            exit_reason = f"TIME_{requested}"
        else:
            exit_reason = "DATA_GAP_FLATTEN" if path_end_reason == "DATA_GAP_FLATTEN" else "SESSION_END_BEFORE_HORIZON"

    elif policy_type == "ATR_STOP":
        if not initial_atr_ok:
            return {"signal_id": evrow["_signal_id"], "exit_policy": policy_name, "exit_status": "MISSING_INITIAL_ATR"}
        stop_price = entry - float(parameter) * initial_atr
        for i in range(max_bars):
            bar = path.iloc[i]
            low = float(bar["low"])
            open_px = float(bar["open"])
            if low <= stop_price:
                exit_idx = i
                exit_price = min(open_px, stop_price) if open_px > 0 else stop_price
                exit_reason = "ATR_STOP_HIT"
                break
        else:
            exit_reason = "DATA_GAP_FLATTEN" if path_end_reason == "DATA_GAP_FLATTEN" else "MAX_HOLD_OR_SESSION_END"

    elif policy_type == "ATR_TRAIL":
        if not initial_atr_ok:
            return {"signal_id": evrow["_signal_id"], "exit_policy": policy_name, "exit_status": "MISSING_INITIAL_ATR"}
        multiple = float(parameter)
        peak = entry
        active_stop = entry - multiple * initial_atr
        for i in range(max_bars):
            bar = path.iloc[i]
            low = float(bar["low"])
            open_px = float(bar["open"])
            # The stop used inside this bar was fixed after the previous completed bar.
            if low <= active_stop:
                exit_idx = i
                exit_price = min(open_px, active_stop) if open_px > 0 else active_stop
                exit_reason = "ATR_TRAILING_STOP_HIT"
                break
            # Update only after this bar closes, so the new stop applies from the next bar.
            peak = max(peak, float(bar["high"]))
            current_atr = get_dynamic_atr(bar, initial_atr)
            active_stop = max(active_stop, peak - multiple * current_atr)
        else:
            exit_reason = "DATA_GAP_FLATTEN" if path_end_reason == "DATA_GAP_FLATTEN" else "MAX_HOLD_OR_SESSION_END"
        stop_price = active_stop
    else:
        raise ValueError(f"Unknown policy_type={policy_type}")

    chosen = path.iloc[exit_idx]
    result = {
        "signal_id": evrow["_signal_id"],
        "exit_policy": policy_name,
        "exit_status": "OK",
        "exit_datetime": chosen["bar_datetime"],
        "exit_price": float(exit_price),
        "horizon_bars": int(exit_idx + 1),
        "bars_held": int(exit_idx + 1),
        "exit_reason": exit_reason,
        "initial_atr": float(initial_atr) if initial_atr_ok else np.nan,
        "exit_stop_level": float(stop_price) if math.isfinite(stop_price) else np.nan,
        "gross_return_pct_rebuilt": (float(exit_price) / entry - 1.0) * 100.0,
        "path_end_reason": path_end_reason,
        "available_path_bars": int(len(path)),
    }
    return result


def build_policy_events(
    events: pd.DataFrame,
    bars: pd.DataFrame,
    policy: dict[str, Any],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    ev, _ = prepare_events(events)
    lookup = build_bar_lookup(bars)
    records = []
    diagnostics = []

    for _, evrow in ev.iterrows():
        path, path_end_reason = choose_path_for_event(evrow, lookup)
        initial_atr = get_initial_atr(
            evrow, lookup.get((str(evrow["_symbol"]), str(evrow["_trade_date"])), pd.DataFrame())
        )

        # The H12 control returns the original event table untouched for exact reproduction.
        if policy["type"] == "ORIGINAL":
            original_h = evrow.get("horizon_bars", 12)
            try:
                original_h = int(original_h) if pd.notna(original_h) else 12
            except Exception:
                original_h = 12
            rec = {
                "signal_id": evrow["_signal_id"],
                "exit_policy": policy["name"],
                "exit_status": "OK",
                "exit_datetime": evrow["_exit_datetime"],
                "exit_price": float(evrow["_exit_price_num"]),
                "horizon_bars": original_h,
                "bars_held": original_h,
                "exit_reason": "ORIGINAL_V02_H12",
                "initial_atr": float(initial_atr) if math.isfinite(initial_atr) else np.nan,
                "exit_stop_level": np.nan,
                "gross_return_pct_rebuilt": (float(evrow["_exit_price_num"]) / float(evrow["_entry_price_num"]) - 1.0) * 100.0,
                "path_end_reason": path_end_reason,
                "available_path_bars": int(len(path)),
            }
        else:
            rec = make_exit_record(
                evrow, path, policy["name"], policy["type"], policy.get("parameter"),
                initial_atr, path_end_reason,
            )
        records.append(rec)

        bars_held = int(rec.get("bars_held", 0) or 0) if rec.get("exit_status") == "OK" else 0
        held_path = path.iloc[:min(bars_held, len(path))].copy() if bars_held > 0 else path.iloc[:0].copy()
        held_counts = pd.to_numeric(held_path.get("m1_count", pd.Series(dtype=float)), errors="coerce")
        held_n = int(held_counts.notna().sum())
        held_sparse = int((held_counts < 5).sum()) if held_n else 0
        held_complete = int((held_counts == 5).sum()) if held_n else 0
        held_coverage = float(100.0 * held_counts.sum() / (5.0 * held_n)) if held_n else np.nan
        entry_m1_count = float(path.iloc[0]["m1_count"]) if len(path) and pd.notna(path.iloc[0]["m1_count"]) else np.nan
        exit_bar_m1_count = float(held_path.iloc[-1]["m1_count"]) if len(held_path) and pd.notna(held_path.iloc[-1]["m1_count"]) else np.nan
        diagnostics.append({
            "signal_id": evrow["_signal_id"],
            "symbol": str(evrow["_symbol"]),
            "trade_date": str(evrow["_trade_date"]),
            "exit_policy": policy["name"],
            "exit_status": rec.get("exit_status", "UNKNOWN"),
            "exit_reason": rec.get("exit_reason", rec.get("exit_status", "UNKNOWN")),
            "bars_held": rec.get("bars_held", np.nan),
            "available_path_bars": rec.get("available_path_bars", len(path)),
            "path_end_reason": rec.get("path_end_reason", path_end_reason),
            "entry_bar_m1_count": entry_m1_count,
            "held_bars_with_m1_count": held_n,
            "held_complete_5of5_bars": held_complete,
            "held_sparse_1to4_bars": held_sparse,
            "held_m1_coverage_pct": held_coverage,
            "held_all_bars_5of5": bool(held_n > 0 and held_complete == held_n),
            "exit_bar_m1_count": exit_bar_m1_count,
        })

    exits = pd.DataFrame(records)
    diag = pd.DataFrame(diagnostics)
    good = exits[exits["exit_status"] == "OK"].copy()
    if good["signal_id"].duplicated().any():
        raise RuntimeError(f"Duplicate exit records for {policy['name']}")

    if policy["type"] == "ORIGINAL":
        # Do not parse/rewrite original exit fields in the control arm; preserve exact engine input.
        result = events.copy()
        result["exit_policy"] = policy["name"]
        meta_cols = [c for c in ["signal_id", "exit_reason", "bars_held", "initial_atr", "exit_stop_level", "available_path_bars", "path_end_reason"] if c in exits.columns]
        if "signal_id" in result.columns and meta_cols:
            result = result.merge(exits[meta_cols], on="signal_id", how="left", validate="one_to_one")
        return result, diag

    # Start from the engine's original, unmodified candidate table and replace only exit fields.
    base = events.copy()
    signal_id_col = find_col(base, ["signal_id", "event_id", "candidate_id"])
    if signal_id_col != "signal_id":
        base["signal_id"] = base[signal_id_col]
    merge_cols = ["signal_id", "exit_datetime", "exit_price", "horizon_bars"]
    merged = base.merge(good[merge_cols], on="signal_id", how="inner", suffixes=("_old", "_new"), validate="one_to_one")
    for col in ["exit_datetime", "exit_price", "horizon_bars"]:
        old_name, new_name = f"{col}_old", f"{col}_new"
        if new_name in merged.columns:
            merged[col] = merged[new_name]
            merged = merged.drop(columns=[new_name])
        elif col not in merged.columns:
            raise RuntimeError(f"Policy output is missing required field {col}")
        if old_name in merged.columns:
            merged = merged.drop(columns=[old_name])

    entry_col = find_col(merged, ["entry_price", "entry_px", "price_entry"])
    if "gross_return_pct" in merged.columns:
        merged["gross_return_pct"] = (parse_numeric(merged["exit_price"]) / parse_numeric(merged[entry_col]) - 1.0) * 100.0
    merged["exit_policy"] = policy["name"]

    meta_cols = [c for c in ["signal_id", "exit_reason", "bars_held", "initial_atr", "exit_stop_level", "available_path_bars", "path_end_reason"] if c in exits.columns]
    merged = merged.merge(exits[meta_cols], on="signal_id", how="left", validate="one_to_one")
    return merged, diag

def compare_frames(name, ref, calc, keys, numeric_cols, exact_cols):
    result = {
        "name": name,
        "reference_rows": int(len(ref)),
        "replayed_rows": int(len(calc)),
        "missing_or_extra_rows": 0,
        "column_mismatches": {},
        "max_abs_diff": {},
    }
    merged = ref.merge(calc, on=keys, how="outer", suffixes=("_ref", "_calc"), indicator=True)
    result["missing_or_extra_rows"] = int((merged["_merge"] != "both").sum())
    both = merged[merged["_merge"] == "both"]
    for col in exact_cols:
        a = both[f"{col}_ref"].fillna("").astype(str)
        b = both[f"{col}_calc"].fillna("").astype(str)
        result["column_mismatches"][col] = int((a != b).sum())
    for col in numeric_cols:
        a = pd.to_numeric(both[f"{col}_ref"], errors="coerce")
        b = pd.to_numeric(both[f"{col}_calc"], errors="coerce")
        diff = (a - b).abs()
        result["max_abs_diff"][col] = float(diff.max()) if len(diff) else 0.0
        result["column_mismatches"][col] = int((~np.isclose(a, b, atol=ATOL, rtol=RTOL, equal_nan=True)).sum())
    result["pass"] = result["missing_or_extra_rows"] == 0 and all(v == 0 for v in result["column_mismatches"].values())
    return result


def build_attribution(base_fills, filter_fills, cap, cost, policy):
    bmap = {str(r.signal_id): r for r in base_fills.itertuples(index=False)}
    fmap = {str(r.signal_id): r for r in filter_fills.itertuples(index=False)}
    shared = set(bmap) & set(fmap)
    base_only = set(bmap) - set(fmap)
    filter_only = set(fmap) - set(bmap)
    shared_delta = sum(float(fmap[i].net_pnl) - float(bmap[i].net_pnl) for i in shared)
    base_only_pnl = sum(float(bmap[i].net_pnl) for i in base_only)
    filter_only_pnl = sum(float(fmap[i].net_pnl) for i in filter_only)
    changed_notional = sum(abs(float(fmap[i].notional) - float(bmap[i].notional)) > 0.01 for i in shared)
    return {
        "exit_policy": policy,
        "cost_bps": cost,
        "position_limit": cap,
        "baseline_trades": len(base_fills),
        "filter_trades": len(filter_fills),
        "shared_trades": len(shared),
        "baseline_only_trades": len(base_only),
        "filter_only_trades": len(filter_only),
        "shared_trades_with_changed_notional": int(changed_notional),
        "baseline_only_net_pnl_rub": base_only_pnl,
        "filter_only_net_pnl_rub": filter_only_pnl,
        "shared_trades_net_pnl_delta_rub": shared_delta,
        "attributed_total_delta_rub": -base_only_pnl + filter_only_pnl + shared_delta,
    }


def build_daily_delta(base_daily, filter_daily, cap, cost, policy):
    merged = base_daily[["date", "net_pnl"]].merge(
        filter_daily[["date", "net_pnl"]], on="date", how="outer", suffixes=("_baseline", "_filter"), validate="one_to_one"
    )
    if merged.isna().any().any():
        raise RuntimeError(f"Daily date mismatch for {policy}, cost={cost}, cap={cap}")
    merged["delta"] = merged["net_pnl_filter"] - merged["net_pnl_baseline"]
    positive = merged[merged["delta"] > 1e-6].sort_values("delta", ascending=False)
    negative = merged[merged["delta"] < -1e-6]
    total = float(merged["delta"].sum())
    row = {
        "exit_policy": policy,
        "cost_bps": cost,
        "position_limit": cap,
        "trading_days": int(len(merged)),
        "improved_days": int((merged["delta"] > 1e-6).sum()),
        "worse_days": int((merged["delta"] < -1e-6).sum()),
        "unchanged_days": int((merged["delta"].abs() <= 1e-6).sum()),
        "total_pnl_delta_rub": total,
        "top_1_positive_day_delta_rub": float(positive.head(1)["delta"].sum()),
        "delta_ex_top_1_positive_day_rub": total - float(positive.head(1)["delta"].sum()),
        "top_3_positive_days_delta_rub": float(positive.head(3)["delta"].sum()),
        "delta_ex_top_3_positive_days_rub": total - float(positive.head(3)["delta"].sum()),
    }
    merged["exit_policy"] = policy
    merged["cost_bps"] = cost
    merged["position_limit"] = cap
    return row, merged


def build_policy_grid() -> list[dict[str, Any]]:
    policies = [{"name": "TIME_12", "type": "ORIGINAL", "parameter": 12}]
    policies += [{"name": f"TIME_{h}", "type": "TIME", "parameter": h} for h in TIME_POLICIES if h != 12]
    policies += [{"name": f"ATR_STOP_{m:.1f}x", "type": "ATR_STOP", "parameter": m} for m in ATR_STOP_MULTIPLIERS]
    policies += [{"name": f"ATR_TRAIL_{m:.1f}x", "type": "ATR_TRAIL", "parameter": m} for m in ATR_TRAIL_MULTIPLIERS]
    return policies


def main():
    V08_DIR.mkdir(parents=True, exist_ok=True)
    engine = load_engine()
    events_raw, refs, train_dates, test_dates = engine.load_inputs()
    events, event_columns = prepare_events(events_raw)
    all_dates = sorted(refs["daily"]["date"].astype(str).unique())
    train_end = max(train_dates)

    core39_path = resolve_core39_path()
    bars, bars_meta = load_bars(core39_path)
    bar_lookup = build_bar_lookup(bars)

    # Verify the prior v04 artefacts exist for the filter reproduction gate.
    prior_v04_fills_path = V04_DIR / "portfolio_fills_v04.csv"
    prior_v04_daily_path = V04_DIR / "portfolio_daily_equity_v04.csv"
    if not prior_v04_fills_path.exists() or not prior_v04_daily_path.exists():
        raise FileNotFoundError("Prior v04 fills/daily CSVs are required for exact TIME_12 reproduction QA")
    prior_v04_fills = pd.read_csv(prior_v04_fills_path, encoding="utf-8-sig")
    prior_v04_daily = pd.read_csv(prior_v04_daily_path, encoding="utf-8-sig")

    policies = build_policy_grid()
    all_exit_events = []
    all_exit_diag = []
    all_decisions = []
    all_fills = []
    all_daily = []
    summary_rows = []
    attribution_rows = []
    daily_delta_rows = []
    daily_delta_details = []
    reproduction_checks = []
    policy_exit_summary = []

    print("Loaded candidate signals:", len(events))
    print("Loaded CORE39 bars:", len(bars), "symbols:", bars["symbol"].nunique())
    print("Exit policies:", [p["name"] for p in policies])
    print("Round-trip costs (bps):", COST_LEVELS_BPS)
    print("Train dates:", len(train_dates), "test dates:", len(test_dates))
    print("CORE39 source:", core39_path)

    policy_events_map: dict[str, pd.DataFrame] = {}
    for policy in policies:
        policy_events, diag = build_policy_events(events_raw, bars, policy)
        policy_events_map[policy["name"]] = policy_events
        all_exit_events.append(policy_events)
        diag["policy_type"] = policy["type"]
        all_exit_diag.append(diag)
        policy_exit_summary.append({
            "exit_policy": policy["name"],
            "candidate_events": int(len(events_raw)),
            "events_with_exit": int(len(policy_events)),
            "events_excluded": int(len(events_raw) - len(policy_events)),
            "exit_reasons": diag["exit_reason"].value_counts(dropna=False).to_dict() if "exit_reason" in diag else {},
            "median_bars_held": float(pd.to_numeric(diag.get("bars_held", pd.Series(dtype=float)), errors="coerce").median()),
        })

    for policy in policies:
        policy_name = policy["name"]
        policy_events = policy_events_map[policy_name]
        print(f"\n=== EXIT POLICY {policy_name}: {len(policy_events)} events ===")
        current_by_cost: dict[tuple[float, str, int], tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, int, int]] = {}

        # Reproduction gate only applies to the original H12 control.
        costs_for_policy = COST_LEVELS_BPS if policy_name == "TIME_12" else [c for c in COST_LEVELS_BPS if c != 5.0]
        for cost in costs_for_policy:
            engine.COST_BPS = float(cost)
            engine.COST_PCT = float(cost) / 100.0
            print(f"  Cost {cost:.0f} bps")
            for variant in VARIANTS:
                for cap in CAPS:
                    d, f, day, max_pos, filtered = engine.simulate(policy_events, cap, variant, all_dates)
                    d["exit_policy"] = policy_name
                    f["exit_policy"] = policy_name
                    day["exit_policy"] = policy_name
                    d["cost_bps"] = cost
                    f["cost_bps"] = cost
                    day["cost_bps"] = cost
                    d["cost_scenario"] = COST_SCENARIO_LABELS[float(cost)]
                    f["cost_scenario"] = COST_SCENARIO_LABELS[float(cost)]
                    day["cost_scenario"] = COST_SCENARIO_LABELS[float(cost)]
                    current_by_cost[(cost, variant, cap)] = (d, f, day, max_pos, filtered)
                    all_decisions.append(d)
                    all_fills.append(f)
                    all_daily.append(day)

                    if policy_name == "TIME_12" and cost == 5.0:
                        if variant == "BASELINE":
                            ref_d = refs["dec"][refs["dec"]["position_limit"] == cap].copy()
                            ref_f = refs["fills"][refs["fills"]["position_limit"] == cap].copy()
                            ref_day = refs["daily"][refs["daily"]["position_limit"] == cap].copy()
                            reproduction_checks.append({
                                "variant": variant,
                                "cap": cap,
                                "decisions": compare_frames(
                                    f"time12_baseline_decisions_cap{cap}", ref_d, d,
                                    ["position_limit", "signal_id"],
                                    ["entry_rank_at_timestamp", "open_positions_before_decision", "available_cash_before_decision_rub", "slot_target_rub", "assigned_notional_rub"],
                                    ["symbol", "decision"],
                                ),
                                "fills": compare_frames(
                                    f"time12_baseline_fills_cap{cap}", ref_f, f,
                                    ["position_limit", "signal_id"],
                                    ["entry_price", "exit_price", "breakout_strength", "volume_ratio", "atr_pct_at_signal", "notional", "gross_return_pct", "cost_bps_round_trip", "net_return_pct", "gross_pnl", "net_pnl", "lookback_bars", "volume_threshold", "horizon_bars", "slot_notional"],
                                    ["symbol", "signal_datetime", "entry_datetime", "exit_datetime", "exchange_trading_date", "run_label"],
                                ),
                                "daily": compare_frames(
                                    f"time12_baseline_daily_cap{cap}", ref_day, day,
                                    ["position_limit", "date"], ["equity", "net_pnl"], ["run_label"],
                                ),
                            })
                        else:
                            ref_f = prior_v04_fills[(prior_v04_fills["variant"] == variant) & (prior_v04_fills["position_limit"] == cap)].copy()
                            ref_day = prior_v04_daily[(prior_v04_daily["variant"] == variant) & (prior_v04_daily["position_limit"] == cap)].copy()
                            reproduction_checks.append({
                                "variant": variant,
                                "cap": cap,
                                "fills": compare_frames(
                                    f"time12_filter_fills_cap{cap}", ref_f, f,
                                    ["position_limit", "signal_id"],
                                    ["entry_price", "exit_price", "breakout_strength", "volume_ratio", "atr_pct_at_signal", "notional", "gross_return_pct", "cost_bps_round_trip", "net_return_pct", "gross_pnl", "net_pnl", "lookback_bars", "volume_threshold", "horizon_bars", "slot_notional"],
                                    ["symbol", "signal_datetime", "entry_datetime", "exit_datetime", "exchange_trading_date", "run_label"],
                                ),
                                "daily": compare_frames(
                                    f"time12_filter_daily_cap{cap}", ref_day, day,
                                    ["position_limit", "date"], ["equity", "net_pnl"], ["run_label"],
                                ),
                            })

            if policy_name == "TIME_12" and cost == 5.0:
                checks_pass = all(
                    check.get(key, {}).get("pass", True)
                    for check in reproduction_checks
                    for key in ["decisions", "fills", "daily"]
                )
                if not checks_pass:
                    qa_fail = {
                        "module": "VOLATILITY_BREAKOUT_EXIT_RESEARCH_MAIN_SESSION",
                        "version": "0.8.0",
                        "status": "TIME12_REPRODUCTION_FAILED",
                        "reproduction_checks": reproduction_checks,
                        "orders_sent": False,
                        "quik_connected": False,
                    }
                    (V08_DIR / "exit_research_qa_v08.json").write_text(json.dumps(qa_fail, ensure_ascii=False, indent=2), encoding="utf-8")
                    raise RuntimeError("TIME_12 reproduction gate failed; higher-cost runs aborted.")
                print("  TIME_12 5 bps reproduction gates: PASS")

            for variant in VARIANTS:
                for cap in CAPS:
                    d, f, day, max_pos, filtered = current_by_cost[(cost, variant, cap)]
                    for period in ["ALL_PERIOD", "EARLY_70_TRAIN", "LATE_30_TEST"]:
                        row = engine.stats(variant, cap, period, day, f, train_end, filtered, max_pos)
                        row["exit_policy"] = policy_name
                        row["cost_bps"] = cost
                        row["cost_scenario"] = COST_SCENARIO_LABELS[float(cost)]
                        summary_rows.append(row)

            for cap in CAPS:
                bd = current_by_cost[(cost, "BASELINE", cap)][2]
                bf = current_by_cost[(cost, "BASELINE", cap)][1]
                fd = current_by_cost[(cost, "MID_ZONE_EXCLUSION", cap)][2]
                ff = current_by_cost[(cost, "MID_ZONE_EXCLUSION", cap)][1]
                delta_row, delta_detail = build_daily_delta(bd, fd, cap, cost, policy_name)
                delta_row["cost_scenario"] = COST_SCENARIO_LABELS[float(cost)]
                delta_detail["cost_scenario"] = COST_SCENARIO_LABELS[float(cost)]
                daily_delta_rows.append(delta_row)
                daily_delta_details.append(delta_detail)
                attribution_rows.append(build_attribution(bf, ff, cap, cost, policy_name))

    # Save event exits and run artefacts.
    exit_events_df = pd.concat(all_exit_events, ignore_index=True) if all_exit_events else pd.DataFrame()
    exit_diag_df = pd.concat(all_exit_diag, ignore_index=True) if all_exit_diag else pd.DataFrame()
    decisions_df = pd.concat(all_decisions, ignore_index=True) if all_decisions else pd.DataFrame()
    fills_df = pd.concat(all_fills, ignore_index=True) if all_fills else pd.DataFrame()
    daily_df = pd.concat(all_daily, ignore_index=True) if all_daily else pd.DataFrame()
    summary_df = pd.DataFrame(summary_rows)
    daily_delta_summary_df = pd.DataFrame(daily_delta_rows)
    daily_delta_detail_df = pd.concat(daily_delta_details, ignore_index=True) if daily_delta_details else pd.DataFrame()
    attribution_df = pd.DataFrame(attribution_rows)

    exit_events_df.to_csv(V08_DIR / "exit_events_v08.csv", index=False, encoding="utf-8-sig")
    exit_diag_df.to_csv(V08_DIR / "exit_diagnostics_v08.csv", index=False, encoding="utf-8-sig")
    decisions_df.to_csv(V08_DIR / "exit_research_decisions_v08.csv", index=False, encoding="utf-8-sig")
    fills_df.to_csv(V08_DIR / "exit_research_fills_v08.csv", index=False, encoding="utf-8-sig")
    daily_df.to_csv(V08_DIR / "exit_research_daily_equity_v08.csv", index=False, encoding="utf-8-sig")
    summary_df.to_csv(V08_DIR / "exit_research_summary_v08.csv", index=False, encoding="utf-8-sig")
    daily_delta_summary_df.to_csv(V08_DIR / "exit_research_daily_delta_summary_v08.csv", index=False, encoding="utf-8-sig")
    daily_delta_detail_df.to_csv(V08_DIR / "exit_research_daily_delta_detail_v08.csv", index=False, encoding="utf-8-sig")
    attribution_df.to_csv(V08_DIR / "exit_research_trade_attribution_v08.csv", index=False, encoding="utf-8-sig")

    all_repro_pass = bool(reproduction_checks) and all(
        item.get(key, {}).get("pass", True)
        for item in reproduction_checks
        for key in ["decisions", "fills", "daily"]
    )
    qa = {
        "module": "VOLATILITY_BREAKOUT_EXIT_RESEARCH_MAIN_SESSION",
        "version": "0.8.0",
        "status": "PASS" if all_repro_pass else "FAIL",
        "candidate_events": int(len(events_raw)),
        "policies": [p["name"] for p in policies],
        "cost_levels_bps": COST_LEVELS_BPS,
        "cost_scenario_labels": {str(k): v for k, v in COST_SCENARIO_LABELS.items()},
        "caps": CAPS,
        "variants": VARIANTS,
        "train_dates": int(len(train_dates)),
        "train_end_date": str(train_end),
        "test_dates": int(len(test_dates)),
        "test_start_date": str(min(test_dates)) if test_dates else None,
        "event_columns": event_columns,
        "core39_source": bars_meta,
        "policy_exit_diagnostics": policy_exit_summary,
        "policy_path_quality_summary": [
            {
                "exit_policy": str(name),
                "events": int(len(group)),
                "events_with_sparse_held_bars": int((pd.to_numeric(group["held_sparse_1to4_bars"], errors="coerce").fillna(0) > 0).sum()),
                "pct_events_with_sparse_held_bars": float(100.0 * (pd.to_numeric(group["held_sparse_1to4_bars"], errors="coerce").fillna(0) > 0).mean()),
                "median_held_m1_coverage_pct": float(pd.to_numeric(group["held_m1_coverage_pct"], errors="coerce").median()),
                "all_held_bars_5of5_events": int(group["held_all_bars_5of5"].fillna(False).astype(bool).sum()),
            }
            for name, group in exit_diag_df.groupby("exit_policy", sort=False)
        ],
        "data_scope": "WEEKDAY_MAIN_CONTINUOUS only; observed M5 OHLC retained, m1_count=1..4 bars explicitly measured and reported.",
        "time12_reproduction_checks": reproduction_checks,
        "method": "Same original entry signals and v04 portfolio selection/cash engine; policy-specific exits rebuilt from WEEKDAY_MAIN_CONTINUOUS CORE39 M5 OHLC only. Full portfolio is re-simulated for each exit policy, cost, variant and cap.",
        "execution_assumptions": [
            "Long-only positions; no overnight carry. Exit path is constrained to the same exchange trading date.",
            "TIME_12 is the original v02 H12 exit and is used as the exact reproduction control.",
            "TIME_24/36/48 exit at the corresponding M5 close, or at the last available contiguous WEEKDAY_MAIN_CONTINUOUS bar if the session/data ends first.",
            "ATR_STOP uses a fixed initial stop: entry price minus 1.5/2.0/2.5 times ATR at signal.",
            "ATR_TRAIL uses a stop below the running high-water mark by 2.0/3.0 times ATR; the updated stop becomes active on the next bar to avoid same-bar look-ahead. If no bar-level ATR series is found, the distance uses the initial signal ATR throughout.",
            "If a missing 5-minute bar is encountered inside WEEKDAY_MAIN_CONTINUOUS, the simulated position is flattened at the prior available close; scheduled transitions into UDS/VDS/DSVS cannot enter the path. Observed bars with m1_count=1..4 remain visible and are separately flagged in path diagnostics.",
            "When both open and low are below a stop, the exit is modeled at the open; otherwise at the stop level. No extra gap/impact slippage is modeled outside cost scenarios.",
            "Costs are aggregate round-trip assumptions; exact maker/taker status, bid-ask spread, latency, queue priority and partial fills are not reconstructed.",
            "12/15/18 bps are lower-cost sensitivity scenarios, not confirmed account tariff totals; 60/66/76 bps are Investment tariff scenarios from the preceding v06 study.",
            "Train/test split is diagnostic only, not an untouched holdout; exit parameters have not been optimized and require further validation. Sparse M5 bars remain in the observed path; their exposure is measured, not treated as complete 5/5 bars.",
        ],
        "orders_sent": False,
        "quik_connected": False,
    }
    (V08_DIR / "exit_research_qa_v08.json").write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== EXIT RESEARCH SUMMARY V08 (MAIN SESSION QUALITY) ===")
    if not summary_df.empty:
        show_cols = [c for c in ["exit_policy", "cost_bps", "variant", "position_limit", "period", "executed_trades", "net_pnl_rub", "return_pct", "max_drawdown_pct", "profit_factor_net", "daily_sharpe_annualized"] if c in summary_df.columns]
        print(summary_df[summary_df["period"].isin(["ALL_PERIOD", "LATE_30_TEST"])][show_cols].to_string(index=False))
    print("\nQA STATUS:", qa["status"])
    print("Output:", V08_DIR)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("\nV08 FAILED:", repr(exc), file=sys.stderr)
        raise
