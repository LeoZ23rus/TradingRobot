#!/usr/bin/env python3
"""PROJECT ALPHA — EOD Research Engine v0.1.

Read-only research transformation of MOEX ISS daily OHLCV candles.
No broker connection, orders, source mutation, forward-fill or cross-source blending.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

REQUIRED = ["symbol", "market_date", "open", "high", "low", "close", "volume"]
NUMERIC = ["open", "high", "low", "close", "volume", "value"]
PERIODS = [20, 50, 100, 200]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def sma_seeded_ema(s: pd.Series, period: int) -> pd.Series:
    """EMA with an SMA seed at period-1; then recursive alpha=2/(period+1)."""
    x = s.astype(float).to_numpy()
    out = np.full(len(x), np.nan, dtype=float)
    if len(x) < period:
        return pd.Series(out, index=s.index)
    seed_window = x[:period]
    if not np.isfinite(seed_window).all():
        # Start at the first fully finite period-length window.
        for end in range(period - 1, len(x)):
            w = x[end - period + 1 : end + 1]
            if np.isfinite(w).all():
                out[end] = float(w.mean())
                start = end + 1
                break
        else:
            return pd.Series(out, index=s.index)
    else:
        out[period - 1] = float(seed_window.mean())
        start = period
    alpha = 2.0 / (period + 1.0)
    for i in range(start, len(x)):
        if np.isfinite(x[i]) and np.isfinite(out[i - 1]):
            out[i] = alpha * x[i] + (1.0 - alpha) * out[i - 1]
    return pd.Series(out, index=s.index)


def wilder_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    x = close.astype(float).to_numpy()
    out = np.full(len(x), np.nan, dtype=float)
    if len(x) <= period:
        return pd.Series(out, index=close.index)
    delta = np.diff(x)
    gains = np.where(delta > 0, delta, 0.0)
    losses = np.where(delta < 0, -delta, 0.0)
    avg_gain = float(np.mean(gains[:period]))
    avg_loss = float(np.mean(losses[:period]))

    def calc(g: float, l: float) -> float:
        if l == 0 and g == 0:
            return 50.0
        if l == 0:
            return 100.0
        if g == 0:
            return 0.0
        rs = g / l
        return 100.0 - (100.0 / (1.0 + rs))

    out[period] = calc(avg_gain, avg_loss)
    for i in range(period + 1, len(x)):
        j = i - 1
        avg_gain = ((period - 1) * avg_gain + gains[j]) / period
        avg_loss = ((period - 1) * avg_loss + losses[j]) / period
        out[i] = calc(avg_gain, avg_loss)
    return pd.Series(out, index=close.index)


def wilder_atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> tuple[pd.Series, pd.Series]:
    h = high.astype(float).to_numpy()
    l = low.astype(float).to_numpy()
    c = close.astype(float).to_numpy()
    tr = np.full(len(c), np.nan, dtype=float)
    if len(c):
        tr[0] = h[0] - l[0]
    for i in range(1, len(c)):
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    atr = np.full(len(c), np.nan, dtype=float)
    if len(c) >= period:
        # Seed with the first period TR values, including first-bar high-low.
        atr[period - 1] = float(np.nanmean(tr[:period]))
        for i in range(period, len(c)):
            atr[i] = ((period - 1) * atr[i - 1] + tr[i]) / period
    return pd.Series(tr, index=close.index), pd.Series(atr, index=close.index)


def load_source(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Input CSV not found: {path}")
    # Detect common separators from the header, then use pandas' C engine.
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        header = f.readline()
    candidates = [",", ";", "\t", "|"]
    sep = max(candidates, key=header.count)
    df = pd.read_csv(path, sep=sep, low_memory=False, encoding="utf-8-sig")
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}; available={list(df.columns)}")
    for col in NUMERIC:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    df["market_date"] = pd.to_datetime(df["market_date"], errors="coerce").dt.normalize()
    if df["market_date"].isna().any():
        raise ValueError(f"market_date has {int(df['market_date'].isna().sum())} invalid/null rows")
    df = df.sort_values(["symbol", "market_date"], kind="mergesort").reset_index(drop=True)
    return df


def validate_source(df: pd.DataFrame) -> dict:
    dupes = int(df.duplicated(["symbol", "market_date"]).sum())
    nulls = {c: int(df[c].isna().sum()) for c in NUMERIC if c in df.columns}
    required_nulls = {c: int(df[c].isna().sum()) for c in ["open", "high", "low", "close", "volume"]}
    bad_ohlc_mask = (
        (df["high"] < df[["open", "close", "low"]].max(axis=1))
        | (df["low"] > df[["open", "close", "high"]].min(axis=1))
        | (df["high"] < df["low"])
        | (df[["open", "high", "low", "close"]] <= 0).any(axis=1)
        | (df["volume"] < 0)
    )
    bad_ohlc = int(bad_ohlc_mask.sum())
    if dupes:
        raise ValueError(f"Duplicate symbol × market_date keys: {dupes}; refusing ambiguous input")
    if any(required_nulls.values()):
        raise ValueError(f"Null required OHLCV values: {required_nulls}")
    if bad_ohlc:
        raise ValueError(f"Invalid OHLCV rows: {bad_ohlc}; see source QA before proceeding")
    return {
        "rows": int(len(df)),
        "symbols": int(df["symbol"].nunique()),
        "first_market_date": str(df["market_date"].min().date()),
        "last_market_date": str(df["market_date"].max().date()),
        "duplicate_symbol_market_date": dupes,
        "nulls": nulls,
        "bad_ohlc_or_negative_volume": bad_ohlc,
        "zero_volume_positive_value": int(((df["volume"] == 0) & (df.get("value", 0) > 0)).sum()) if "value" in df.columns else 0,
    }


def add_symbol_indicators(g: pd.DataFrame) -> pd.DataFrame:
    g = g.sort_values("market_date", kind="mergesort").copy()
    c = g["close"].astype(float)
    prev_c = c.shift(1)
    g["return_1d_pct"] = (c / prev_c - 1.0) * 100.0
    g["gap_open_prev_close_pct"] = (g["open"] / prev_c - 1.0) * 100.0
    g["intraday_range_pct"] = ((g["high"] - g["low"]) / prev_c) * 100.0
    day_range = (g["high"] - g["low"]).replace(0, np.nan)
    g["close_location_in_range"] = (g["close"] - g["low"]) / day_range

    for p in PERIODS:
        g[f"ema{p}"] = sma_seeded_ema(c, p)

    g["rsi14"] = wilder_rsi(c, 14)
    tr, atr = wilder_atr(g["high"], g["low"], c, 14)
    g["true_range"] = tr
    g["atr14"] = atr
    g["atr14_pct"] = (atr / c) * 100.0

    for p in [10, 20, 60, 120, 252]:
        g[f"momentum{p}_pct"] = (c / c.shift(p) - 1.0) * 100.0
    for p in [20, 55, 60, 120, 252]:
        g[f"prior_high{p}"] = g["high"].rolling(p, min_periods=p).max().shift(1)
        g[f"prior_low{p}"] = g["low"].rolling(p, min_periods=p).min().shift(1)

    daily_ret = c.pct_change()
    for p in [20, 60]:
        g[f"realized_vol{p}_pct"] = daily_ret.rolling(p, min_periods=p).std(ddof=1) * 100.0

    for p in [20, 60]:
        g[f"volume_median{p}_prior"] = g["volume"].rolling(p, min_periods=p).median().shift(1)
        g[f"value_median{p}_prior"] = g["value"].rolling(p, min_periods=p).median().shift(1) if "value" in g.columns else np.nan
    g["volume_ratio20"] = g["volume"] / g["volume_median20_prior"].replace(0, np.nan)
    g["turnover_ratio20"] = g["value"] / g["value_median20_prior"].replace(0, np.nan) if "value" in g.columns else np.nan

    high_252 = g["high"].rolling(252, min_periods=20).max()
    low_252 = g["low"].rolling(252, min_periods=20).min()
    g["drawdown_from_252d_high_pct"] = (c / high_252 - 1.0) * 100.0
    g["distance_from_252d_low_pct"] = (c / low_252 - 1.0) * 100.0

    # Close-time research tags only. These are not orders and not backtest fills.
    trend_ready = g["ema50"].notna() & g["ema200"].notna()
    g["trend_regime_50_200"] = np.where(trend_ready, (g["ema50"] > g["ema200"]).astype(int), np.nan)
    g["setup_trend_momentum"] = (
        trend_ready & (c > g["ema50"]) & (g["momentum60_pct"] > 0) & (g["rsi14"].between(45, 75))
    ).astype("int8")
    g["setup_donchian55_breakout"] = (
        g["prior_high55"].notna() & (c > g["prior_high55"]) & (g["volume_ratio20"] >= 1.0)
    ).astype("int8")
    g["setup_rsi_oversold"] = (g["rsi14"].notna() & (g["rsi14"] < 25)).astype("int8")
    g["setup_trend_pullback"] = (
        trend_ready & (g["ema50"] > g["ema200"]) & (c >= g["ema200"]) & g["rsi14"].between(35, 55)
    ).astype("int8")

    g["is_weekend_market_date"] = (g["market_date"].dt.dayofweek >= 5).astype("int8")
    g["flag_zero_volume_positive_value"] = (
        (g["volume"] == 0) & (g["value"] > 0)
    ).astype("int8") if "value" in g.columns else 0
    g["flag_large_gap_20pct"] = (g["gap_open_prev_close_pct"].abs() >= 20.0).fillna(False).astype("int8")
    g["flag_large_close_return_20pct"] = (g["return_1d_pct"].abs() >= 20.0).fillna(False).astype("int8")
    g["flag_large_intraday_range_25pct"] = (g["intraday_range_pct"].abs() >= 25.0).fillna(False).astype("int8")
    return g


def build_cross_sectional(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["cross_section_n_mom60"] = df.groupby("market_date")["momentum60_pct"].transform(lambda s: int(s.notna().sum()))
    df["momentum60_rank_pct"] = df.groupby("market_date")["momentum60_pct"].rank(pct=True, method="average")
    df["momentum20_rank_pct"] = df.groupby("market_date")["momentum20_pct"].rank(pct=True, method="average")
    # Rank can be calculated with only a few listings; suppress it below 15 names and retain N.
    low_n = df["cross_section_n_mom60"] < 15
    df.loc[low_n, "momentum60_rank_pct"] = np.nan
    df["setup_cross_sectional_momentum_top20"] = (
        (df["cross_section_n_mom60"] >= 15)
        & (df["momentum60_rank_pct"] >= 0.80)
        & (df["close"] > df["ema200"])
    ).fillna(False).astype("int8")
    return df


def build_summaries(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    sym = df.groupby("symbol", sort=True).agg(
        rows=("market_date", "size"),
        first_market_date=("market_date", "min"),
        last_market_date=("market_date", "max"),
        weekend_market_dates=("is_weekend_market_date", "sum"),
        zero_volume_positive_value=("flag_zero_volume_positive_value", "sum"),
        large_gap_rows=("flag_large_gap_20pct", "sum"),
        large_close_return_rows=("flag_large_close_return_20pct", "sum"),
        ema200_ready_rows=("ema200", "count"),
        rsi14_ready_rows=("rsi14", "count"),
        atr14_ready_rows=("atr14", "count"),
        latest_close=("close", "last"),
        latest_ema50=("ema50", "last"),
        latest_ema200=("ema200", "last"),
        latest_rsi14=("rsi14", "last"),
        latest_atr14_pct=("atr14_pct", "last"),
        latest_momentum60_pct=("momentum60_pct", "last"),
    ).reset_index()
    sym["history_days"] = (sym["last_market_date"] - sym["first_market_date"]).dt.days

    breadth = df.groupby("market_date", sort=True).agg(
        symbols_with_rows=("symbol", "nunique"),
        symbols_ema50_ready=("ema50", "count"),
        symbols_ema200_ready=("ema200", "count"),
        symbols_mom60_ready=("momentum60_pct", "count"),
        above_ema50=("close", lambda s: 0),
    ).reset_index()
    b = df.copy()
    b["above_ema50_flag"] = (b["ema50"].notna() & (b["close"] > b["ema50"])).astype(int)
    b["above_ema200_flag"] = (b["ema200"].notna() & (b["close"] > b["ema200"])).astype(int)
    b["positive_mom60_flag"] = (b["momentum60_pct"] > 0).astype(int)
    b["trend_positive_flag"] = ((b["ema50"] > b["ema200"]) & b["ema200"].notna()).astype(int)
    b2 = b.groupby("market_date", sort=True).agg(
        above_ema50=("above_ema50_flag", "sum"),
        above_ema200=("above_ema200_flag", "sum"),
        positive_mom60=("positive_mom60_flag", "sum"),
        trend_positive=("trend_positive_flag", "sum"),
        median_momentum20_pct=("momentum20_pct", "median"),
        median_momentum60_pct=("momentum60_pct", "median"),
        median_atr14_pct=("atr14_pct", "median"),
    ).reset_index()
    breadth = breadth.drop(columns=["above_ema50"]).merge(b2, on="market_date", how="left")
    for numerator, denominator, name in [
        ("above_ema50", "symbols_ema50_ready", "breadth_above_ema50_pct"),
        ("above_ema200", "symbols_ema200_ready", "breadth_above_ema200_pct"),
        ("positive_mom60", "symbols_mom60_ready", "breadth_positive_mom60_pct"),
        ("trend_positive", "symbols_ema200_ready", "breadth_trend_positive_pct"),
    ]:
        breadth[name] = np.where(breadth[denominator] > 0, breadth[numerator] / breadth[denominator] * 100.0, np.nan)

    flags = [
        "flag_zero_volume_positive_value", "flag_large_gap_20pct",
        "flag_large_close_return_20pct", "flag_large_intraday_range_25pct"
    ]
    anomaly = df.loc[df[flags].any(axis=1), [
        "symbol", "market_date", "open", "high", "low", "close", "volume", "value",
        "return_1d_pct", "gap_open_prev_close_pct", "intraday_range_pct", *flags
    ]].copy()
    return sym, breadth, anomaly


def run(args: argparse.Namespace) -> int:
    input_path = Path(args.input).expanduser().resolve()
    outdir = Path(args.output).expanduser().resolve()
    outdir.mkdir(parents=True, exist_ok=True)

    source_hash = sha256_file(input_path)
    raw = load_source(input_path)
    source_qa = validate_source(raw)
    if "source" in raw.columns:
        source_counts = raw["source"].value_counts(dropna=False).to_dict()
        if set(raw["source"].dropna().astype(str).unique()) - {"MOEX_ISS"}:
            raise ValueError("Input must be MOEX_ISS-only. Cross-source mixed input is not allowed.")
    else:
        source_counts = {"source_column_missing": len(raw)}

    pieces = [add_symbol_indicators(g) for _, g in raw.groupby("symbol", sort=True)]
    ind = pd.concat(pieces, ignore_index=True)
    ind = build_cross_sectional(ind)
    sym, breadth, anomaly = build_summaries(ind)

    # Preserve date as ISO date string; no timezone rewriting and no fill-forward.
    ind["market_date"] = ind["market_date"].dt.strftime("%Y-%m-%d")
    sym["first_market_date"] = sym["first_market_date"].dt.strftime("%Y-%m-%d")
    sym["last_market_date"] = sym["last_market_date"].dt.strftime("%Y-%m-%d")
    breadth["market_date"] = breadth["market_date"].dt.strftime("%Y-%m-%d")
    anomaly["market_date"] = anomaly["market_date"].dt.strftime("%Y-%m-%d")

    indicators_path = outdir / "moex_d1_indicators_v01.csv"
    symbol_path = outdir / "moex_d1_symbol_summary_v01.csv"
    breadth_path = outdir / "moex_d1_market_breadth_v01.csv"
    anomaly_path = outdir / "moex_d1_anomaly_events_v01.csv"
    ind.to_csv(indicators_path, index=False, encoding="utf-8-sig")
    sym.to_csv(symbol_path, index=False, encoding="utf-8-sig")
    breadth.to_csv(breadth_path, index=False, encoding="utf-8-sig")
    anomaly.to_csv(anomaly_path, index=False, encoding="utf-8-sig")

    ready = int(ind["ema200"].notna().sum())
    finite_errors = int(np.isinf(ind.select_dtypes(include=[np.number]).to_numpy()).sum())
    qa = {
        "engine": "PROJECT_ALPHA_EOD_RESEARCH_ENGINE_V01",
        "status": "COMPLETED" if finite_errors == 0 else "COMPLETED_WITH_NUMERIC_ISSUES",
        "generated_utc": pd.Timestamp.now(tz="UTC").isoformat(),
        "input_path": str(input_path),
        "input_sha256": source_hash,
        "input_source_counts": source_counts,
        "source_qa": source_qa,
        "output_rows": int(len(ind)),
        "symbols_output": int(ind["symbol"].nunique()),
        "ema200_ready_rows": ready,
        "rsi14_ready_rows": int(ind["rsi14"].notna().sum()),
        "atr14_ready_rows": int(ind["atr14"].notna().sum()),
        "anomaly_event_rows": int(len(anomaly)),
        "weekend_market_date_rows": int(ind["is_weekend_market_date"].sum()),
        "infinite_numeric_values": finite_errors,
        "source_mutated": False,
        "quik_connected": False,
        "orders_sent": False,
        "cross_source_blending": False,
        "price_adjustment_status": "UNKNOWN_RAW_EXCHANGE_CANDLES; no dividend/split adjustment applied",
        "market_calendar_status": "UNRESOLVED; market_date retained as supplied; weekends flagged, not removed",
        "outputs": {
            "indicators": indicators_path.name,
            "symbol_summary": symbol_path.name,
            "market_breadth": breadth_path.name,
            "anomaly_events": anomaly_path.name,
        },
    }
    qa_path = outdir / "eod_engine_qa_v01.json"
    qa_path.write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(qa, ensure_ascii=False, indent=2))
    return 0 if finite_errors == 0 else 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=r"C:\New\TradingRobot\TradingRobotData\market_data_sources_v01\moex_iss_d1.csv")
    parser.add_argument("--output", default=r"C:\New\TradingRobot\TradingRobotData\eod_research_v01")
    args = parser.parse_args()
    try:
        return run(args)
    except Exception as exc:
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
