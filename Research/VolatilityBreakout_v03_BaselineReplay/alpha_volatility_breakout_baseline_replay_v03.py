import json
import pandas as pd
import numpy as np
from pathlib import Path

PKG = Path(r"C:\New\TradingRobot\Research\VolatilityBreakout_v02")
OUT = Path(r"C:\New\TradingRobot\Research\VolatilityBreakout_v03_BaselineReplay")
OUT.mkdir(parents=True, exist_ok=True)

CAPITAL = 1_000_000.0
COST_BPS = 5.0
COST_PCT = COST_BPS / 100.0
CAPS = [3, 5, 8]
TOL = 1e-6

print("1. Loading v02 reference files...")

candidates = pd.read_csv(
    PKG / "core39_volatility_breakout_candidate_signals_v02.csv"
)
ref_decisions = pd.read_csv(
    PKG / "core39_volatility_breakout_execution_decision_log_v02.csv"
)
ref_fills = pd.read_csv(
    PKG / "core39_volatility_breakout_fills_v02.csv"
)
ref_daily = pd.read_csv(
    PKG / "core39_volatility_breakout_daily_equity_v02.csv"
)

for col in ["signal_datetime", "entry_datetime", "exit_datetime"]:
    candidates[col] = pd.to_datetime(candidates[col])

for col in [
    "entry_price", "exit_price", "breakout_strength",
    "volume_ratio", "atr_pct_at_signal"
]:
    candidates[col] = pd.to_numeric(candidates[col], errors="raise")

print("Candidates:", len(candidates))
print("Reference decisions:", len(ref_decisions))
print("Reference fills:", len(ref_fills))
print("Reference daily rows:", len(ref_daily))

print("\n2. Reference decision types:")
print(ref_decisions.groupby(
    ["position_limit", "decision"]
).size().to_string())

def dtstr(x):
    return pd.Timestamp(x).strftime("%Y-%m-%d %H:%M:%S")

def simulate(cap):
    slot = CAPITAL / cap
    cash = CAPITAL
    active = []
    decisions = []
    fills = []
    daily = []
    max_positions = 0

    dates = sorted(ref_daily["date"].astype(str).unique())

    for day in dates:
        day_events = candidates[
            candidates["exchange_trading_date"].astype(str) == day
        ].copy()

        if len(day_events):
            times = sorted(
                set(day_events["entry_datetime"])
                | set(day_events["exit_datetime"])
            )
        else:
            times = []

        for timestamp in times:

            # ENTRIES FIRST: positions exiting at this timestamp
            # still occupy a position slot.
            batch = day_events[
                day_events["entry_datetime"] == timestamp
            ].sort_values(
                ["breakout_strength", "symbol"],
                ascending=[False, True],
                kind="mergesort"
            )

            for rank, row in enumerate(batch.to_dict("records"), 1):
                symbol = str(row["symbol"])
                before = len(active)
                available_before = cash
                assigned = 0.0

                # Position limit is checked before duplicate symbol.
                if before >= cap:
                    decision = "REJECTED_POSITION_LIMIT"

                elif any(p["symbol"] == symbol for p in active):
                    decision = "REJECTED_SYMBOL_ALREADY_OPEN"

                elif cash <= 1e-9:
                    decision = "REJECTED_INSUFFICIENT_CASH"

                else:
                    assigned = min(slot, cash)

                    if np.isclose(assigned, slot, atol=1e-8, rtol=0):
                        decision = "SELECTED_FULL_SLOT"
                    else:
                        # Do not guess the original partial-slot label.
                        decision = "SELECTED_PARTIAL_AVAILABLE_CASH"

                    if assigned > 0:
                        gross_return = (
                            row["exit_price"] / row["entry_price"] - 1
                        ) * 100
                        net_return = gross_return - COST_PCT
                        gross_pnl = assigned * gross_return / 100
                        net_pnl = assigned * net_return / 100

                        position = {
                            "symbol": symbol,
                            "entry_datetime": row["entry_datetime"],
                            "exit_datetime": row["exit_datetime"],
                            "exchange_trading_date": day,
                            "notional": assigned,
                            "gross_pnl": gross_pnl,
                            "net_pnl": net_pnl
                        }
                        active.append(position)
                        cash -= assigned
                        max_positions = max(max_positions, len(active))

                        fills.append({
                            "signal_id": row["signal_id"],
                            "symbol": symbol,
                            "signal_datetime": dtstr(row["signal_datetime"]),
                            "entry_datetime": dtstr(row["entry_datetime"]),
                            "exit_datetime": dtstr(row["exit_datetime"]),
                            "exchange_trading_date": day,
                            "entry_price": row["entry_price"],
                            "exit_price": row["exit_price"],
                            "breakout_strength": row["breakout_strength"],
                            "volume_ratio": row["volume_ratio"],
                            "atr_pct_at_signal": row["atr_pct_at_signal"],
                            "notional": assigned,
                            "gross_return_pct": gross_return,
                            "cost_bps_round_trip": COST_BPS,
                            "net_return_pct": net_return,
                            "gross_pnl": gross_pnl,
                            "net_pnl": net_pnl,
                            "lookback_bars": row["lookback_bars"],
                            "volume_threshold": row["volume_threshold"],
                            "horizon_bars": row["horizon_bars"],
                            "position_limit": cap,
                            "slot_notional": slot,
                            "run_label": f"BASE_CAP{cap}"
                        })

                decisions.append({
                    "position_limit": cap,
                    "signal_id": row["signal_id"],
                    "symbol": symbol,
                    "signal_datetime": dtstr(row["signal_datetime"]),
                    "entry_datetime": dtstr(row["entry_datetime"]),
                    "exchange_trading_date": day,
                    "entry_rank_at_timestamp": rank,
                    "decision": decision,
                    "open_positions_before_decision": before,
                    "available_cash_before_decision_rub": available_before,
                    "slot_target_rub": slot,
                    "assigned_notional_rub": assigned
                })

            # CLOSES AFTER ALL ENTRIES AT THIS TIMESTAMP.
            closing = [
                p for p in active
                if p["exit_datetime"] == timestamp
            ]

            for p in closing:
                cash += p["notional"] + p["net_pnl"]

            active = [
                p for p in active
                if p["exit_datetime"] != timestamp
            ]

        if active:
            raise RuntimeError(
                f"Overnight/open positions remain after {day}: {active}"
            )

        previous_equity = daily[-1]["equity"] if daily else CAPITAL
        equity = cash

        daily.append({
            "date": day,
            "equity": equity,
            "net_pnl": equity - previous_equity,
            "position_limit": cap,
            "run_label": f"BASE_CAP{cap}"
        })

    return (
        pd.DataFrame(decisions),
        pd.DataFrame(fills),
        pd.DataFrame(daily),
        max_positions
    )

def compare_frames(name, ref, calc, keys, numeric_cols, exact_cols):
    result = {
        "name": name,
        "reference_rows": len(ref),
        "replayed_rows": len(calc),
        "missing_or_extra_rows": 0,
        "column_mismatches": {},
        "max_abs_diff": {}
    }

    merged = ref.merge(
        calc, on=keys, how="outer",
        suffixes=("_ref", "_calc"),
        indicator=True
    )

    result["missing_or_extra_rows"] = int(
        (merged["_merge"] != "both").sum()
    )

    both = merged[merged["_merge"] == "both"]

    for col in exact_cols:
        a = both[f"{col}_ref"].fillna("").astype(str)
        b = both[f"{col}_calc"].fillna("").astype(str)
        result["column_mismatches"][col] = int((a != b).sum())

    for col in numeric_cols:
        a = pd.to_numeric(both[f"{col}_ref"], errors="coerce")
        b = pd.to_numeric(both[f"{col}_calc"], errors="coerce")
        diff = (a - b).abs()
        result["max_abs_diff"][col] = (
            float(diff.max()) if len(diff) else 0.0
        )
        result["column_mismatches"][col] = int(
            (~np.isclose(a, b, atol=TOL, rtol=1e-9, equal_nan=True)).sum()
        )

    result["pass"] = (
        result["missing_or_extra_rows"] == 0
        and all(v == 0 for v in result["column_mismatches"].values())
    )
    return result

all_decisions = []
all_fills = []
all_daily = []
qa_checks = []
max_positions_by_cap = {}

print("\n3. Replaying portfolio scenarios...")

for cap in CAPS:
    print(f"  Replaying Cap{cap}...")
    d, f, day, max_pos = simulate(cap)

    all_decisions.append(d)
    all_fills.append(f)
    all_daily.append(day)
    max_positions_by_cap[str(cap)] = max_pos

decisions = pd.concat(all_decisions, ignore_index=True)
fills = pd.concat(all_fills, ignore_index=True)
daily = pd.concat(all_daily, ignore_index=True)

print("\n4. Comparing decisions...")

decision_check = compare_frames(
    "decisions",
    ref_decisions,
    decisions,
    ["position_limit", "signal_id"],
    [
        "entry_rank_at_timestamp",
        "open_positions_before_decision",
        "available_cash_before_decision_rub",
        "slot_target_rub",
        "assigned_notional_rub"
    ],
    ["symbol", "decision"]
)
qa_checks.append(decision_check)

print("\n5. Comparing fills...")

fill_numeric = [
    "entry_price", "exit_price", "breakout_strength",
    "volume_ratio", "atr_pct_at_signal", "notional",
    "gross_return_pct", "cost_bps_round_trip",
    "net_return_pct", "gross_pnl", "net_pnl",
    "lookback_bars", "volume_threshold", "horizon_bars",
    "slot_notional"
]

fill_exact = [
    "symbol", "signal_datetime", "entry_datetime",
    "exit_datetime", "exchange_trading_date", "run_label"
]

fill_check = compare_frames(
    "fills",
    ref_fills,
    fills,
    ["position_limit", "signal_id"],
    fill_numeric,
    fill_exact
)
qa_checks.append(fill_check)

print("\n6. Comparing daily equity...")

daily_check = compare_frames(
    "daily_equity",
    ref_daily,
    daily,
    ["position_limit", "date"],
    ["equity", "net_pnl"],
    ["run_label"]
)
qa_checks.append(daily_check)

# Explicit expected trade counts and ending equity.
expected_trades = {3: 470, 5: 586, 8: 668}
expected_ending = {
    3: 1031425.28346136,
    5: 1008332.61819273,
    8: 1002042.49770469
}

scenario_checks = []

for cap in CAPS:
    f = fills[fills["position_limit"] == cap]
    day = daily[daily["position_limit"] == cap]
    ending = float(day.iloc[-1]["equity"])

    scenario_checks.append({
        "cap": cap,
        "trades": len(f),
        "expected_trades": expected_trades[cap],
        "ending_equity": ending,
        "expected_ending_equity": expected_ending[cap],
        "max_concurrent_positions": max_positions_by_cap[str(cap)],
        "pass": (
            len(f) == expected_trades[cap]
            and np.isclose(
                ending, expected_ending[cap],
                atol=TOL, rtol=1e-9
            )
            and max_positions_by_cap[str(cap)] <= cap
        )
    })

print("\n=== SCENARIO CHECKS ===")
print(pd.DataFrame(scenario_checks).to_string(index=False))

decisions.to_csv(
    OUT / "baseline_replay_decisions_v03.csv",
    index=False, encoding="utf-8-sig"
)
fills.to_csv(
    OUT / "baseline_replay_fills_v03.csv",
    index=False, encoding="utf-8-sig"
)
daily.to_csv(
    OUT / "baseline_replay_daily_equity_v03.csv",
    index=False, encoding="utf-8-sig"
)

partial = decisions[
    decisions["decision"] == "UNRESOLVED_PARTIAL_SLOT_LABEL"
]

passed = (
    all(x["pass"] for x in qa_checks)
    and all(x["pass"] for x in scenario_checks)
    and len(partial) == 0
)

qa = {
    "module": "VOLATILITY_BREAKOUT_BASELINE_REPLAY",
    "version": "0.3.0",
    "status": "PASS" if passed else "FAIL",
    "candidate_count": len(candidates),
    "reference_decision_count": len(ref_decisions),
    "replay_decision_count": len(decisions),
    "reference_fill_count": len(ref_fills),
    "replay_fill_count": len(fills),
    "partial_slot_cases": len(partial),
    "max_positions_by_cap": max_positions_by_cap,
    "decision_check": decision_check,
    "fill_check": fill_check,
    "daily_equity_check": daily_check,
    "scenario_checks": scenario_checks,
    "orders_sent": False,
    "quik_connected": False
}

with open(
    OUT / "baseline_replay_qa_v03.json",
    "w", encoding="utf-8"
) as f:
    json.dump(qa, f, ensure_ascii=False, indent=2)

print("\n=== DECISION CHECK ===")
print(json.dumps(decision_check, ensure_ascii=False, indent=2))
print("\n=== FILL CHECK ===")
print(json.dumps(fill_check, ensure_ascii=False, indent=2))
print("\n=== DAILY EQUITY CHECK ===")
print(json.dumps(daily_check, ensure_ascii=False, indent=2))
print("\nQA STATUS:", qa["status"])
print("Output:", OUT)

