import pandas as pd
import numpy as np
from pathlib import Path

PKG = Path(r"C:\New\TradingRobot\Research\VolatilityBreakout_v02")
SRC = Path(r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_indicators_engine_v08\core39_m5_indicators_observed_and_strict_v08.csv")
OUT = PKG / "MarketBreadth_Research_v01"
OUT.mkdir(parents=True, exist_ok=True)

events_path = PKG / "core39_volatility_breakout_signal_events_all_v02.csv"

print("1. Loading eligible events...")
events = pd.read_csv(events_path)
events = events[
    events["event_horizon_status"] == "ELIGIBLE_COMPLETE_12_BAR_HORIZON"
].copy()

events["signal_datetime"] = pd.to_datetime(events["signal_datetime"])
events["gross_return_pct"] = (
    events["exit_price"] / events["entry_price"] - 1
) * 100
events["net_return_pct"] = events["gross_return_pct"] - 0.05
events["win"] = events["net_return_pct"] > 0

print("Eligible events:", len(events))

print("2. Loading strict CORE39 stream...")
columns = [
    "datetime", "symbol", "close",
    "strict_ema20_v08", "strict_ema50_v08",
    "strict_momentum10_v08", "strict_atr_pct_v08",
    "strict_indicator_ready_v08"
]

market = pd.read_csv(
    SRC,
    sep=";",
    usecols=columns,
    low_memory=False
)

market = market[
    market["strict_indicator_ready_v08"].astype(str).str.upper() == "Y"
].copy()

market["datetime"] = pd.to_datetime(market["datetime"])

numeric = [
    "close", "strict_ema20_v08", "strict_ema50_v08",
    "strict_momentum10_v08", "strict_atr_pct_v08"
]
for col in numeric:
    market[col] = pd.to_numeric(market[col], errors="coerce")

market = market.dropna(subset=numeric)

key = ["datetime", "symbol"]
duplicates = market.duplicated(key).sum()
if duplicates:
    raise RuntimeError(f"Duplicate CORE39 datetime/symbol rows: {duplicates}")

print("Strict ready rows:", len(market))
print("Strict instruments:", market["symbol"].nunique())

print("3. Calculating market breadth by timestamp...")

market["above_ema20"] = market["close"] > market["strict_ema20_v08"]
market["ema_bullish"] = market["strict_ema20_v08"] > market["strict_ema50_v08"]
market["momentum_positive"] = market["strict_momentum10_v08"] > 0

market["trend_confirmed"] = (
    market["above_ema20"]
    & market["ema_bullish"]
    & market["momentum_positive"]
)

breadth = market.groupby("datetime").agg(
    market_ready_count=("symbol", "nunique"),
    breadth_above_ema20=("above_ema20", "mean"),
    breadth_ema_bullish=("ema_bullish", "mean"),
    breadth_momentum_positive=("momentum_positive", "mean"),
    breadth_trend_confirmed=("trend_confirmed", "mean"),
    median_market_atr_pct=("strict_atr_pct_v08", "median")
).reset_index()

print("4. Joining events with market breadth...")

events = events.merge(
    breadth,
    left_on="signal_datetime",
    right_on="datetime",
    how="left",
    validate="many_to_one"
)

events = events.drop(columns=["datetime"])

events["breadth_bucket"] = pd.cut(
    events["breadth_trend_confirmed"],
    bins=[-0.001, 0.25, 0.50, 0.75, 1.001],
    labels=["0-25%", "25-50%", "50-75%", "75-100%"]
)

events["breadth_coverage"] = events["market_ready_count"].fillna(0)

print("Matched events:", events["breadth_trend_confirmed"].notna().sum())
print("Unmatched events:", events["breadth_trend_confirmed"].isna().sum())

print("5. Building summary...")

summary = events.groupby(
    "breadth_bucket", observed=False
).agg(
    events=("signal_id", "count"),
    mean_net_return_pct=("net_return_pct", "mean"),
    median_net_return_pct=("net_return_pct", "median"),
    win_rate_pct=("win", lambda x: x.mean() * 100),
    total_net_return_pct=("net_return_pct", "sum"),
    avg_market_ready_count=("market_ready_count", "mean"),
    avg_breakout_strength=("breakout_strength", "mean"),
    avg_volume_ratio=("volume_ratio", "mean")
).reset_index()

daily = events.groupby("exchange_trading_date").agg(
    events=("signal_id", "count"),
    mean_net_return_pct=("net_return_pct", "mean"),
    total_event_net_return_pct=("net_return_pct", "sum"),
    mean_breadth=("breadth_trend_confirmed", "mean"),
    median_breadth=("breadth_trend_confirmed", "median"),
    avg_ready_instruments=("market_ready_count", "mean")
).reset_index()

events.to_csv(
    OUT / "market_breadth_event_results_v01.csv",
    index=False,
    encoding="utf-8-sig"
)
summary.to_csv(
    OUT / "market_breadth_summary_v01.csv",
    index=False,
    encoding="utf-8-sig"
)
daily.to_csv(
    OUT / "market_breadth_daily_v01.csv",
    index=False,
    encoding="utf-8-sig"
)

print("\n=== MARKET BREADTH SUMMARY ===")
print(summary.to_string(index=False))
print("\n=== MATCHING ===")
print("Events:", len(events))
print("Matched:", events["breadth_trend_confirmed"].notna().sum())
print("Unmatched:", events["breadth_trend_confirmed"].isna().sum())
print("\nOutput:", OUT)
print("STATUS: COMPLETE")
