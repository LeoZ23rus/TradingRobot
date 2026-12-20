import pandas as pd
import numpy as np
from pathlib import Path

PKG = Path(r"C:\New\TradingRobot\Research\VolatilityBreakout_v02")
SRC = Path(r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_indicators_engine_v08\core39_m5_indicators_observed_and_strict_v08.csv")
OUT = PKG / "MarketBreadth_Research_v02"
OUT.mkdir(parents=True, exist_ok=True)

print("1. Loading eligible events...")
events = pd.read_csv(
    PKG / "core39_volatility_breakout_signal_events_all_v02.csv"
)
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

print("2. Loading strict session-aware CORE39...")
cols = [
    "datetime", "symbol", "session_class_v06",
    "close", "strict_ema20_v08", "strict_ema50_v08",
    "strict_momentum10_v08", "strict_atr_pct_v08",
    "strict_indicator_ready_v08"
]

market = pd.read_csv(
    SRC, sep=";", usecols=cols, low_memory=False
)

market = market[
    market["strict_indicator_ready_v08"].astype(str).str.upper() == "Y"
].copy()

market["datetime"] = pd.to_datetime(market["datetime"])

numeric = [
    "close", "strict_ema20_v08", "strict_ema50_v08",
    "strict_momentum10_v08", "strict_atr_pct_v08"
]
for c in numeric:
    market[c] = pd.to_numeric(market[c], errors="coerce")

market = market.dropna(
    subset=numeric + ["session_class_v06"]
)

if market.duplicated(["datetime", "symbol"]).any():
    raise RuntimeError("Duplicate datetime/symbol rows in strict CORE39")

print("Strict ready rows:", len(market))
print("Session classes:")
print(market["session_class_v06"].value_counts().to_string())

print("3. Calculating breadth separately by session...")

market["above_ema20"] = (
    market["close"] > market["strict_ema20_v08"]
)
market["ema_bullish"] = (
    market["strict_ema20_v08"] > market["strict_ema50_v08"]
)
market["momentum_positive"] = (
    market["strict_momentum10_v08"] > 0
)
market["trend_confirmed"] = (
    market["above_ema20"]
    & market["ema_bullish"]
    & market["momentum_positive"]
)

breadth = market.groupby(
    ["datetime", "session_class_v06"]
).agg(
    market_ready_count=("symbol", "nunique"),
    breadth_above_ema20=("above_ema20", "mean"),
    breadth_ema_bullish=("ema_bullish", "mean"),
    breadth_momentum_positive=("momentum_positive", "mean"),
    breadth_trend_confirmed=("trend_confirmed", "mean"),
    median_market_atr_pct=("strict_atr_pct_v08", "median")
).reset_index()

print("4. Mapping each event to its own session...")

session_map = market[
    ["datetime", "symbol", "session_class_v06"]
].copy()

events = events.merge(
    session_map,
    left_on=["signal_datetime", "symbol"],
    right_on=["datetime", "symbol"],
    how="left",
    validate="many_to_one"
)

events = events.drop(columns=["datetime"])

print("Events without session:", events["session_class_v06"].isna().sum())

events = events.merge(
    breadth,
    left_on=["signal_datetime", "session_class_v06"],
    right_on=["datetime", "session_class_v06"],
    how="left",
    validate="many_to_one"
)

events = events.drop(columns=["datetime"])

print("Events without breadth:", events["breadth_trend_confirmed"].isna().sum())

events["breadth_bucket_session"] = pd.cut(
    events["breadth_trend_confirmed"],
    bins=[-0.001, 0.25, 0.50, 0.75, 1.001],
    labels=["0-25%", "25-50%", "50-75%", "75-100%"]
)

print("5. Building session x breadth summary...")

summary = events.groupby(
    ["session_class_v06", "breadth_bucket_session"],
    observed=False
).agg(
    events=("signal_id", "count"),
    mean_net_return_pct=("net_return_pct", "mean"),
    median_net_return_pct=("net_return_pct", "median"),
    win_rate_pct=("win", lambda x: x.mean() * 100),
    symbols=("symbol", "nunique"),
    trading_days=("exchange_trading_date", "nunique"),
    avg_ready_instruments=("market_ready_count", "mean")
).reset_index()

daily = events.groupby(
    ["exchange_trading_date", "session_class_v06"]
).agg(
    events=("signal_id", "count"),
    mean_net_return_pct=("net_return_pct", "mean"),
    win_rate_pct=("win", lambda x: x.mean() * 100),
    mean_breadth=("breadth_trend_confirmed", "mean")
).reset_index()

events.to_csv(
    OUT / "market_breadth_session_events_v02.csv",
    index=False, encoding="utf-8-sig"
)
summary.to_csv(
    OUT / "market_breadth_session_summary_v02.csv",
    index=False, encoding="utf-8-sig"
)
daily.to_csv(
    OUT / "market_breadth_session_daily_v02.csv",
    index=False, encoding="utf-8-sig"
)

print("\n=== SESSION x BREADTH SUMMARY ===")
print(summary.to_string(index=False))
print("\n=== MATCHING QA ===")
print("Events:", len(events))
print("Session mapped:", events["session_class_v06"].notna().sum())
print("Breadth matched:", events["breadth_trend_confirmed"].notna().sum())
print("\nOutput:", OUT)
print("STATUS: COMPLETE")
