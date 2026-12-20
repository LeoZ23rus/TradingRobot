import pandas as pd
import numpy as np
from pathlib import Path

PKG = Path(r"C:\New\TradingRobot\Research\VolatilityBreakout_v02")
SRC = Path(r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122\core39_indicators_engine_v08\core39_m5_indicators_observed_and_strict_v08.csv")
OUT = PKG / "MarketBreadth_Research_v03"
OUT.mkdir(parents=True, exist_ok=True)

EVENTS = PKG / "core39_volatility_breakout_signal_events_all_v02.csv"

print("1. Loading eligible events...")
events = pd.read_csv(EVENTS)
events = events[
    events["event_horizon_status"] ==
    "ELIGIBLE_COMPLETE_12_BAR_HORIZON"
].copy()

events["signal_datetime"] = pd.to_datetime(events["signal_datetime"])
events["entry_datetime"] = pd.to_datetime(events["entry_datetime"])
events["exit_datetime"] = pd.to_datetime(events["exit_datetime"])

for c in ["entry_price", "exit_price", "breakout_strength",
          "volume_ratio", "atr_pct_at_signal"]:
    events[c] = pd.to_numeric(events[c], errors="coerce")

events["net_return_pct"] = (
    events["exit_price"] / events["entry_price"] - 1
) * 100 - 0.05
events["win"] = events["net_return_pct"] > 0

print("Eligible events:", len(events))

print("2. Loading strict CORE39...")
cols = [
    "datetime", "symbol", "session_class_v06", "close",
    "strict_ema20_v08", "strict_ema50_v08",
    "strict_momentum10_v08", "strict_indicator_ready_v08"
]

market = pd.read_csv(
    SRC, sep=";", usecols=cols, low_memory=False
)

market = market[
    market["strict_indicator_ready_v08"].astype(str).str.upper() == "Y"
].copy()

market["datetime"] = pd.to_datetime(market["datetime"])

numeric = [
    "close", "strict_ema20_v08",
    "strict_ema50_v08", "strict_momentum10_v08"
]
for c in numeric:
    market[c] = pd.to_numeric(market[c], errors="coerce")

market = market.dropna(
    subset=numeric + ["session_class_v06"]
)

if market.duplicated(["datetime", "symbol"]).any():
    raise RuntimeError("Duplicate strict CORE39 datetime/symbol rows")

market["trend_confirmed"] = (
    (market["close"] > market["strict_ema20_v08"])
    & (market["strict_ema20_v08"] > market["strict_ema50_v08"])
    & (market["strict_momentum10_v08"] > 0)
)

print("Strict rows:", len(market))
print("Strict instruments:", market["symbol"].nunique())
print("Session classes:")
print(market["session_class_v06"].value_counts().to_string())

print("3. Calculating market-wide breadth...")
breadth = market.groupby(
    ["datetime", "session_class_v06"]
).agg(
    ready_count=("symbol", "nunique"),
    trend_count=("trend_confirmed", "sum")
).reset_index()

breadth["breadth_all"] = (
    breadth["trend_count"] / breadth["ready_count"]
)

own = market[
    ["datetime", "symbol", "session_class_v06", "trend_confirmed"]
].rename(columns={
    "datetime": "signal_datetime",
    "trend_confirmed": "own_trend_confirmed"
})

events = events.merge(
    own,
    on=["signal_datetime", "symbol"],
    how="left",
    validate="many_to_one"
)

events = events.merge(
    breadth,
    left_on=["signal_datetime", "session_class_v06"],
    right_on=["datetime", "session_class_v06"],
    how="left",
    validate="many_to_one"
)

events = events.drop(columns=["datetime"])

if events["own_trend_confirmed"].isna().any():
    raise RuntimeError("Some events have no own-symbol strict indicator row")

if events["breadth_all"].isna().any():
    raise RuntimeError("Some events have no market breadth")

events["breadth_loo"] = (
    (events["trend_count"] -
     events["own_trend_confirmed"].astype(int))
    / (events["ready_count"] - 1)
)

if events["breadth_loo"].isna().any():
    raise RuntimeError("LOO breadth calculation produced missing values")

print("All events matched:", len(events))
print("LOO breadth calculated:", events["breadth_loo"].notna().sum())

print("4. Creating chronological train/test split...")
dates = sorted(events["exchange_trading_date"].unique())
cut = int(len(dates) * 0.70)
cut = max(1, min(cut, len(dates) - 1))

train_dates = set(dates[:cut])

events["time_split"] = np.where(
    events["exchange_trading_date"].isin(train_dates),
    "EARLY_70_TRAIN",
    "LATE_30_TEST"
)

print("Trading dates:", len(dates))
print("Train dates:", cut)
print("Test dates:", len(dates) - cut)
print("Train end:", dates[cut - 1])
print("Test start:", dates[cut])

print("5. Detecting overlapping event horizons...")
events["overlaps_prior_same_symbol"] = False
events["first_nonoverlap_selected"] = False

events = events.sort_values(
    ["symbol", "exchange_trading_date", "signal_datetime"]
).reset_index(drop=True)

for _, idx in events.groupby(
    ["symbol", "exchange_trading_date"]
).groups.items():
    last_any_exit = None
    last_selected_exit = None

    for i in idx:
        signal_time = events.at[i, "signal_datetime"]
        exit_time = events.at[i, "exit_datetime"]

        if last_any_exit is not None and signal_time < last_any_exit:
            events.at[i, "overlaps_prior_same_symbol"] = True

        if (last_selected_exit is None
                or signal_time >= last_selected_exit):
            events.at[i, "first_nonoverlap_selected"] = True
            last_selected_exit = exit_time

        if last_any_exit is None or exit_time > last_any_exit:
            last_any_exit = exit_time

overlap_count = int(events["overlaps_prior_same_symbol"].sum())
nonoverlap_count = int(events["first_nonoverlap_selected"].sum())

print("Overlapping events:", overlap_count)
print("Overlap percent:", round(100 * overlap_count / len(events), 2))
print("First non-overlapping events:", nonoverlap_count)

print("6. Building robustness summaries...")

bins = [-0.001, 0.25, 0.50, 0.75, 1.001]
labels = ["0-25%", "25-50%", "50-75%", "75-100%"]

samples = [
    ("ALL_EVENTS", events.copy()),
    ("FIRST_NONOVERLAP_PER_SYMBOL",
     events[events["first_nonoverlap_selected"]].copy())
]

rows = []
rng = np.random.default_rng(20261201)

for sample_name, frame in samples:
    for breadth_name, breadth_col in [
        ("ALL_MARKET", "breadth_all"),
        ("LEAVE_SIGNAL_STOCK_OUT", "breadth_loo")
    ]:
        tmp = frame.copy()
        tmp["breadth_bucket"] = pd.cut(
            tmp[breadth_col],
            bins=bins,
            labels=labels
        )

        for (split_name, bucket), group in tmp.groupby(
            ["time_split", "breadth_bucket"],
            observed=False
        ):
            if len(group) == 0:
                continue

            daily = group.groupby(
                "exchange_trading_date"
            )["net_return_pct"].mean()

            day_values = daily.to_numpy()
            boots = np.empty(10000)

            if len(day_values):
                for j in range(10000):
                    sample = rng.choice(
                        day_values,
                        size=len(day_values),
                        replace=True
                    )
                    boots[j] = sample.mean()

                ci_low, ci_high = np.quantile(
                    boots, [0.025, 0.975]
                )
            else:
                ci_low, ci_high = np.nan, np.nan

            rows.append({
                "sample": sample_name,
                "time_split": split_name,
                "breadth_method": breadth_name,
                "breadth_bucket": str(bucket),
                "events": len(group),
                "symbols": group["symbol"].nunique(),
                "trading_days": len(daily),
                "mean_event_return_pct":
                    group["net_return_pct"].mean(),
                "median_event_return_pct":
                    group["net_return_pct"].median(),
                "win_rate_pct":
                    group["win"].mean() * 100,
                "mean_daily_return_pct":
                    daily.mean(),
                "positive_days":
                    int((daily > 0).sum()),
                "positive_days_pct":
                    (daily > 0).mean() * 100,
                "daily_bootstrap_95_low": ci_low,
                "daily_bootstrap_95_high": ci_high,
                "avg_ready_instruments":
                    group["ready_count"].mean()
            })

summary = pd.DataFrame(rows)

summary.to_csv(
    OUT / "market_breadth_robustness_summary_v03.csv",
    index=False,
    encoding="utf-8-sig"
)

events.to_csv(
    OUT / "market_breadth_robustness_events_v03.csv",
    index=False,
    encoding="utf-8-sig"
)

qa = pd.DataFrame([{
    "eligible_events": len(events),
    "overlapping_events": overlap_count,
    "overlap_pct": 100 * overlap_count / len(events),
    "first_nonoverlap_events": nonoverlap_count,
    "trading_dates": len(dates),
    "train_dates": cut,
    "test_dates": len(dates) - cut,
    "session_classes": ";".join(
        sorted(events["session_class_v06"].dropna().unique())
    ),
    "own_indicator_matched": int(
        events["own_trend_confirmed"].notna().sum()
    ),
    "breadth_matched": int(
        events["breadth_all"].notna().sum()
    ),
    "orders_sent": False,
    "quik_connected": False
}])

qa.to_csv(
    OUT / "market_breadth_robustness_qa_v03.csv",
    index=False,
    encoding="utf-8-sig"
)

print("\n=== ROBUSTNESS SUMMARY ===")
print(summary.to_string(index=False))

print("\n=== QA ===")
print(qa.to_string(index=False))

print("\nOutput:", OUT)
print("STATUS: COMPLETE")
