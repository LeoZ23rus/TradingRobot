from __future__ import annotations

import importlib.util
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(r"C:\New\TradingRobot\Research")
V04_DIR = ROOT / "VolatilityBreakout_v04_BreadthPortfolio"
V04_SCRIPT = ROOT / "VolatilityBreakout_v03_BaselineReplay" / "alpha_volatility_breakout_breadth_portfolio_v04.py"
V06_DIR = ROOT / "VolatilityBreakout_v06_InvestmentTariff"

# Round-trip costs in basis points of position notional.
# 5 bps is retained solely as a reproduction gate against v02/v04.
# 60 bps = Sber Investment broker fee only (0.30% buy + 0.30% sell).
# 63 bps = broker + one MOEX taker leg (0.03%); the other leg is maker (0%).
# 66 bps = broker + MOEX taker fee on both entry and exit (0.03% + 0.03%).
# 71/76/86 bps = 66 bps plus an additional 5/10/20 bps execution-cost stress.
COST_LEVELS_BPS = [5.0, 60.0, 63.0, 66.0, 71.0, 76.0, 86.0]
COST_SCENARIO_LABELS = {
    5.0: "REPRODUCTION_GATE_ONLY_NOT_REALISTIC_FOR_INVESTMENT_TARIFF",
    60.0: "BROKER_ONLY_30BP_EACH_SIDE",
    63.0: "BROKER_PLUS_ONE_MOEX_TAKER_LEG",
    66.0: "BROKER_PLUS_MOEX_TAKER_BOTH_LEGS",
    71.0: "66BP_PLUS_5BP_EXTRA_EXECUTION_COST",
    76.0: "66BP_PLUS_10BP_EXTRA_EXECUTION_COST",
    86.0: "66BP_PLUS_20BP_EXTRA_EXECUTION_COST",
}
CAPS = [3, 5, 8]
VARIANTS = ["BASELINE", "MID_ZONE_EXCLUSION"]
ATOL = 1e-6
RTOL = 1e-9


def load_engine():
    if not V04_SCRIPT.exists():
        raise FileNotFoundError(f"v04 simulation engine not found: {V04_SCRIPT}")
    spec = importlib.util.spec_from_file_location("alpha_v04_engine", V04_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load v04 simulation engine")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def compare_frames(name, ref, calc, keys, numeric_cols, exact_cols):
    result = {
        "name": name,
        "reference_rows": int(len(ref)),
        "replayed_rows": int(len(calc)),
        "missing_or_extra_rows": 0,
        "column_mismatches": {},
        "max_abs_diff": {},
    }
    merged = ref.merge(
        calc, on=keys, how="outer", suffixes=("_ref", "_calc"), indicator=True
    )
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
        result["column_mismatches"][col] = int(
            (~np.isclose(a, b, atol=ATOL, rtol=RTOL, equal_nan=True)).sum()
        )

    result["pass"] = (
        result["missing_or_extra_rows"] == 0
        and all(value == 0 for value in result["column_mismatches"].values())
    )
    return result


def build_attribution(base_fills, filter_fills, cap, cost):
    bmap = {str(r.signal_id): r for r in base_fills.itertuples(index=False)}
    fmap = {str(r.signal_id): r for r in filter_fills.itertuples(index=False)}

    shared_ids = set(bmap) & set(fmap)
    base_only_ids = set(bmap) - set(fmap)
    filter_only_ids = set(fmap) - set(bmap)

    shared_delta = sum(float(fmap[i].net_pnl) - float(bmap[i].net_pnl) for i in shared_ids)
    base_only_pnl = sum(float(bmap[i].net_pnl) for i in base_only_ids)
    filter_only_pnl = sum(float(fmap[i].net_pnl) for i in filter_only_ids)

    changed_notional = sum(
        abs(float(fmap[i].notional) - float(bmap[i].notional)) > 0.01
        for i in shared_ids
    )

    return {
        "cost_bps": cost,
        "position_limit": cap,
        "baseline_trades": len(base_fills),
        "filter_trades": len(filter_fills),
        "shared_trades": len(shared_ids),
        "baseline_only_trades": len(base_only_ids),
        "filter_only_trades": len(filter_only_ids),
        "shared_trades_with_changed_notional": int(changed_notional),
        "baseline_only_net_pnl_rub": base_only_pnl,
        "filter_only_net_pnl_rub": filter_only_pnl,
        "shared_trades_net_pnl_delta_rub": shared_delta,
        "attributed_total_delta_rub": -base_only_pnl + filter_only_pnl + shared_delta,
    }


def daily_delta_row(base_daily, filter_daily, cap, cost):
    merged = base_daily[["date", "net_pnl"]].merge(
        filter_daily[["date", "net_pnl"]],
        on="date",
        how="outer",
        suffixes=("_baseline", "_filter"),
        validate="one_to_one",
    )
    if merged.isna().any().any():
        raise RuntimeError(f"Daily date mismatch for cost={cost}, cap={cap}")

    merged["delta"] = merged["net_pnl_filter"] - merged["net_pnl_baseline"]
    merged["cost_bps"] = cost
    merged["position_limit"] = cap

    values = merged["delta"].to_numpy(dtype=float)
    positive = merged[merged["delta"] > 1e-6].sort_values("delta", ascending=False)
    negative = merged[merged["delta"] < -1e-6]

    result = {
        "cost_bps": cost,
        "position_limit": cap,
        "trading_days": int(len(merged)),
        "improved_days": int((merged["delta"] > 1e-6).sum()),
        "worse_days": int((merged["delta"] < -1e-6).sum()),
        "unchanged_days": int((merged["delta"].abs() <= 1e-6).sum()),
        "total_pnl_delta_rub": float(values.sum()),
        "mean_daily_delta_rub": float(values.mean()),
        "median_daily_delta_rub": float(np.median(values)),
        "top_1_positive_day_delta_rub": float(positive.head(1)["delta"].sum()),
        "delta_ex_top_1_positive_day_rub": float(values.sum() - positive.head(1)["delta"].sum()),
        "top_3_positive_days_delta_rub": float(positive.head(3)["delta"].sum()),
        "delta_ex_top_3_positive_days_rub": float(values.sum() - positive.head(3)["delta"].sum()),
        "top_5_positive_days_delta_rub": float(positive.head(5)["delta"].sum()),
        "delta_ex_top_5_positive_days_rub": float(values.sum() - positive.head(5)["delta"].sum()),
        "top_incremental_day": str(positive.iloc[0]["date"]) if len(positive) else "",
        "top_incremental_day_delta_rub": float(positive.iloc[0]["delta"]) if len(positive) else 0.0,
        "worst_incremental_day": str(negative.sort_values("delta").iloc[0]["date"]) if len(negative) else "",
        "worst_incremental_day_delta_rub": float(negative["delta"].min()) if len(negative) else 0.0,
    }
    return result, merged


def main():
    V06_DIR.mkdir(parents=True, exist_ok=True)
    engine = load_engine()

    # Verify that v04 inputs and the independent v03 Baseline Replay gate are present.
    events, refs, train_dates, test_dates = engine.load_inputs()
    all_dates = sorted(refs["daily"]["date"].astype(str).unique())
    train_end = max(train_dates)

    # v04 artifacts are used to verify that the 5 bps MID_ZONE_EXCLUSION result is reproduced.
    prior_v04_fills_path = V04_DIR.parent / "VolatilityBreakout_v04_BreadthPortfolio" / "portfolio_fills_v04.csv"
    prior_v04_daily_path = V04_DIR.parent / "VolatilityBreakout_v04_BreadthPortfolio" / "portfolio_daily_equity_v04.csv"
    if not prior_v04_fills_path.exists() or not prior_v04_daily_path.exists():
        raise FileNotFoundError("Prior v04 fills/daily files are required for 5 bps reproduction QA")

    prior_v04_fills = pd.read_csv(prior_v04_fills_path, encoding="utf-8-sig")
    prior_v04_daily = pd.read_csv(prior_v04_daily_path, encoding="utf-8-sig")

    all_decisions = []
    all_fills = []
    all_daily = []
    summary_rows = []
    daily_delta_rows = []
    daily_delta_details = []
    attribution_rows = []
    baseline_qa = []

    print("Inputs loaded:", len(events), "eligible candidate signals")
    print("Costs:", COST_LEVELS_BPS, "bps round-trip")
    print("Scenario labels:", COST_SCENARIO_LABELS)
    print("Train:", len(train_dates), "dates; test:", len(test_dates), "dates")

    for cost in COST_LEVELS_BPS:
        engine.COST_BPS = float(cost)
        engine.COST_PCT = float(cost) / 100.0

        print(f"\n=== COST {cost:.0f} BPS ===")
        current = {}

        for variant in VARIANTS:
            for cap in CAPS:
                print(f"Running {variant} / Cap{cap}")
                d, f, day, max_pos, filtered = engine.simulate(
                    events, cap, variant, all_dates
                )

                d["cost_bps"] = cost
                f["cost_bps"] = cost
                day["cost_bps"] = cost
                d["cost_scenario"] = COST_SCENARIO_LABELS[float(cost)]
                f["cost_scenario"] = COST_SCENARIO_LABELS[float(cost)]
                day["cost_scenario"] = COST_SCENARIO_LABELS[float(cost)]

                current[(variant, cap)] = (d, f, day, max_pos, filtered)
                all_decisions.append(d)
                all_fills.append(f)
                all_daily.append(day)

                # For the 5 bps Baseline, exact reproduction against v02 is mandatory.
                if cost == 5.0 and variant == "BASELINE":
                    ref_d = refs["dec"][refs["dec"]["position_limit"] == cap].copy()
                    ref_f = refs["fills"][refs["fills"]["position_limit"] == cap].copy()
                    ref_day = refs["daily"][refs["daily"]["position_limit"] == cap].copy()

                    baseline_qa.append({
                        "cost_bps": cost,
                        "cap": cap,
                        "decisions": compare_frames(
                            f"baseline_decisions_cap{cap}", ref_d, d,
                            ["position_limit", "signal_id"],
                            [
                                "entry_rank_at_timestamp", "open_positions_before_decision",
                                "available_cash_before_decision_rub", "slot_target_rub",
                                "assigned_notional_rub",
                            ],
                            ["symbol", "decision"],
                        ),
                        "fills": compare_frames(
                            f"baseline_fills_cap{cap}", ref_f, f,
                            ["position_limit", "signal_id"],
                            [
                                "entry_price", "exit_price", "breakout_strength",
                                "volume_ratio", "atr_pct_at_signal", "notional",
                                "gross_return_pct", "cost_bps_round_trip",
                                "net_return_pct", "gross_pnl", "net_pnl",
                                "lookback_bars", "volume_threshold", "horizon_bars",
                                "slot_notional",
                            ],
                            [
                                "symbol", "signal_datetime", "entry_datetime",
                                "exit_datetime", "exchange_trading_date", "run_label",
                            ],
                        ),
                        "daily": compare_frames(
                            f"baseline_daily_cap{cap}", ref_day, day,
                            ["position_limit", "date"], ["equity", "net_pnl"],
                            ["run_label"],
                        ),
                    })

                # For the 5 bps Filter, exact reproduction against v04 is mandatory.
                if cost == 5.0 and variant == "MID_ZONE_EXCLUSION":
                    ref_f = prior_v04_fills[
                        (prior_v04_fills["variant"] == variant)
                        & (prior_v04_fills["position_limit"] == cap)
                    ].copy()
                    ref_day = prior_v04_daily[
                        (prior_v04_daily["variant"] == variant)
                        & (prior_v04_daily["position_limit"] == cap)
                    ].copy()

                    filter_fill_check = compare_frames(
                        f"filter_fills_v04_cap{cap}", ref_f, f,
                        ["position_limit", "signal_id"],
                        [
                            "entry_price", "exit_price", "breakout_strength",
                            "volume_ratio", "atr_pct_at_signal", "notional",
                            "gross_return_pct", "cost_bps_round_trip",
                            "net_return_pct", "gross_pnl", "net_pnl",
                            "lookback_bars", "volume_threshold", "horizon_bars",
                            "slot_notional",
                        ],
                        [
                            "symbol", "signal_datetime", "entry_datetime",
                            "exit_datetime", "exchange_trading_date", "run_label",
                        ],
                    )
                    filter_daily_check = compare_frames(
                        f"filter_daily_v04_cap{cap}", ref_day, day,
                        ["position_limit", "date"], ["equity", "net_pnl"],
                        ["run_label"],
                    )
                    baseline_qa.append({
                        "cost_bps": cost,
                        "cap": cap,
                        "filter_fills_v04": filter_fill_check,
                        "filter_daily_v04": filter_daily_check,
                    })

        # 5 bps checks must pass before any higher-cost results are accepted.
        if cost == 5.0:
            passed = True
            for item in baseline_qa:
                for key in ["decisions", "fills", "daily", "filter_fills_v04", "filter_daily_v04"]:
                    if key in item and not item[key]["pass"]:
                        passed = False
            if not passed:
                qa = {
                    "module": "VOLATILITY_BREAKOUT_INVESTMENT_TARIFF_STRESS",
                    "version": "0.6.0",
                    "status": "BASELINE_OR_V04_REPRODUCTION_FAILED",
                    "checks": baseline_qa,
                    "orders_sent": False,
                    "quik_connected": False,
                }
                (V06_DIR / "investment_tariff_qa_v06.json").write_text(
                    json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                raise RuntimeError("5 bps reproduction failed; higher-cost stress run aborted.")
            print("5 bps reproduction gates: PASS")

        for variant in VARIANTS:
            for cap in CAPS:
                d, f, day, max_pos, filtered = current[(variant, cap)]
                for period in ["ALL_PERIOD", "EARLY_70_TRAIN", "LATE_30_TEST"]:
                    row = engine.stats(
                        variant, cap, period, day, f, train_end, filtered, max_pos
                    )
                    row["cost_bps"] = cost
                    row["cost_scenario"] = COST_SCENARIO_LABELS[float(cost)]
                    summary_rows.append(row)

        # Paired daily differences and trade attribution for each cap.
        for cap in CAPS:
            bd = current[("BASELINE", cap)][2]
            bf = current[("BASELINE", cap)][1]
            fd = current[("MID_ZONE_EXCLUSION", cap)][2]
            ff = current[("MID_ZONE_EXCLUSION", cap)][1]

            delta_summary, delta_detail = daily_delta_row(bd, fd, cap, cost)
            delta_summary["cost_scenario"] = COST_SCENARIO_LABELS[float(cost)]
            delta_detail["cost_scenario"] = COST_SCENARIO_LABELS[float(cost)]
            daily_delta_rows.append(delta_summary)
            daily_delta_details.append(delta_detail)
            attr = build_attribution(bf, ff, cap, cost)
            attr["cost_scenario"] = COST_SCENARIO_LABELS[float(cost)]
            attribution_rows.append(attr)

    decisions_df = pd.concat(all_decisions, ignore_index=True)
    fills_df = pd.concat(all_fills, ignore_index=True)
    daily_df = pd.concat(all_daily, ignore_index=True)
    summary_df = pd.DataFrame(summary_rows)
    delta_summary_df = pd.DataFrame(daily_delta_rows)
    delta_detail_df = pd.concat(daily_delta_details, ignore_index=True)
    attribution_df = pd.DataFrame(attribution_rows)

    decisions_df.to_csv(V06_DIR / "investment_tariff_decisions_v06.csv", index=False, encoding="utf-8-sig")
    fills_df.to_csv(V06_DIR / "investment_tariff_fills_v06.csv", index=False, encoding="utf-8-sig")
    daily_df.to_csv(V06_DIR / "investment_tariff_daily_equity_v06.csv", index=False, encoding="utf-8-sig")
    summary_df.to_csv(V06_DIR / "investment_tariff_summary_v06.csv", index=False, encoding="utf-8-sig")
    delta_summary_df.to_csv(V06_DIR / "investment_tariff_daily_delta_summary_v06.csv", index=False, encoding="utf-8-sig")
    delta_detail_df.to_csv(V06_DIR / "investment_tariff_daily_delta_detail_v06.csv", index=False, encoding="utf-8-sig")
    attribution_df.to_csv(V06_DIR / "investment_tariff_trade_attribution_v06.csv", index=False, encoding="utf-8-sig")

    qa = {
        "module": "VOLATILITY_BREAKOUT_INVESTMENT_TARIFF_STRESS",
        "version": "0.6.0",
        "status": "PASS" if baseline_qa and all(
            c.get("pass", True)
            for item in baseline_qa
            for c in item.values()
            if isinstance(c, dict) and "pass" in c
        ) else "FAIL",
        "cost_levels_bps": COST_LEVELS_BPS,
        "cost_scenario_labels": {str(k): v for k, v in COST_SCENARIO_LABELS.items()},
        "variants": VARIANTS,
        "caps": CAPS,
        "candidate_events": int(len(events)),
        "train_dates": int(len(train_dates)),
        "train_end_date": train_end,
        "test_dates": int(len(test_dates)),
        "test_start_date": min(test_dates),
        "five_bps_reproduction_checks": baseline_qa,
        "method": "Full portfolio replay at each aggregate round-trip cost level; available cash, partial slots, trade selection and equity all recalculated.",
        "limitations": [
            "The 5 bps run is only a reproduction gate and is not representative of the Investment tariff.",
            "Sber Investment broker commission is modeled as 30 bps on entry turnover and 30 bps on exit turnover = 60 bps round-trip.",
            "MOEX main T+ continuous trading is modeled at 0 bps for maker and 3 bps for taker per executed side; 63/66 bps represent mixed/taker execution scenarios.",
            "71/76/86 bps add 5/10/20 bps round-trip execution-cost stress above the 66 bps taker-both-legs case.",
            "Actual maker/taker classification depends on the order and execution; no historical order-book replay is available in this study.",
            "No explicit bid-ask spread, market impact, latency, queue priority or partial execution model.",
            "All eligible events in this sample are WEEKDAY_MAIN_CONTINUOUS.",
            "The chronological split is diagnostic, not an untouched holdout.",
            "BREADTH_RANKING omitted from the stress run because the prior comparison showed no change in executed trade sets or decisions; only two rank order changes occurred.",
        ],
        "orders_sent": False,
        "quik_connected": False,
    }
    (V06_DIR / "investment_tariff_qa_v06.json").write_text(
        json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("\n=== COST STRESS SUMMARY ===")
    show = summary_df[summary_df["period"].isin(["ALL_PERIOD", "LATE_30_TEST"])][
        [
            "cost_bps", "variant", "position_limit", "period",
            "executed_trades", "net_pnl_rub", "return_pct",
            "max_drawdown_pct", "profit_factor_net",
            "daily_sharpe_annualized",
        ]
    ]
    print(show.to_string(index=False))

    print("\n=== PAIRED FILTER DELTA / CONCENTRATION ===")
    print(delta_summary_df.to_string(index=False))

    print("\n=== TRADE ATTRIBUTION ===")
    print(attribution_df.to_string(index=False))

    print("\nQA STATUS:", qa["status"])
    print("Output:", V06_DIR)


if __name__ == "__main__":
    main()
