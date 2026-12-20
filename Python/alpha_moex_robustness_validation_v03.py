#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PROJECT ALPHA — Robustness Validation v0.3
Cost sensitivity + monthly concentration audit.
Reads v0.2.1 aggregate outputs only; does not modify source data.
"""
from __future__ import annotations
import argparse, json, hashlib, sys
from pathlib import Path
import pandas as pd
import numpy as np

VERSION = "0.3"
COSTS = [0.05, 0.10, 0.15, 0.20, 0.30]  # round-trip percentage points

KEY = ["symbol", "side", "confirmation_bars", "horizon_minutes", "control_pool"]

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def read_csv(path: Path) -> pd.DataFrame:
    # Project CSVs are semicolon-delimited; utf-8-sig tolerates BOM.
    return pd.read_csv(path, sep=";", encoding="utf-8-sig")

def require_columns(df: pd.DataFrame, cols: list[str], label: str):
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise ValueError(f"{label}: missing columns {missing}; found {df.columns.tolist()}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", required=True, help="robustness_validation_v02_1 output folder")
    ap.add_argument("--output-dir", required=True, help="new v0.3 output folder")
    ap.add_argument("--costs", default=",".join(map(str, COSTS)),
                    help="comma-separated round-trip costs in percentage points")
    args = ap.parse_args()

    inp, out = Path(args.input_dir), Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "main": inp / "alpha_robustness_twocluster_v02_1.csv",
        "monthly": inp / "alpha_robustness_monthly_v02_1.csv",
        "holdout": inp / "alpha_robustness_temporal_holdout_v02_1.csv",
        "meta": inp / "alpha_robustness_meta_v02_1.json",
    }
    for label, path in files.items():
        if not path.exists():
            raise FileNotFoundError(f"Missing {label} input: {path}")

    hashes_before = {k: sha256(v) for k, v in files.items()}
    main_df = read_csv(files["main"])
    mon = read_csv(files["monthly"])
    hold = read_csv(files["holdout"])
    meta = json.loads(files["meta"].read_text(encoding="utf-8-sig"))

    require_columns(main_df, KEY + ["matched_observations", "mean_event_excess_pct",
                     "two_way_cluster_p_value", "bh_fdr_q_value"], "two-cluster")
    require_columns(mon, KEY + ["month", "matched_observations", "mean_excess_pct",
                   "beat_control_pct"], "monthly")
    require_columns(hold, KEY + ["period", "matched_observations", "mean_event_excess_pct",
                    "two_way_cluster_p_value", "bh_fdr_q_value_test_family"], "holdout")

    costs = [float(x.strip()) for x in args.costs.split(",") if x.strip()]
    if not costs or any(x < 0 for x in costs):
        raise ValueError("Costs must be non-empty non-negative percentage values.")

    # Cost sensitivity: net paired excess = gross paired excess - assumed treatment round-trip cost.
    cost_rows = []
    for _, r in main_df.iterrows():
        for c in costs:
            net = float(r["mean_event_excess_pct"]) - c
            cost_rows.append({**{k: r[k] for k in KEY},
                "matched_observations": int(r["matched_observations"]),
                "gross_mean_excess_pct": float(r["mean_event_excess_pct"]),
                "assumed_round_trip_cost_pct": c,
                "net_mean_excess_pct": net,
                "gross_bh_q_value": float(r["bh_fdr_q_value"]),
                "gross_two_way_p_value": float(r["two_way_cluster_p_value"]),
                "net_positive_after_cost": bool(net > 0)})
    cost_df = pd.DataFrame(cost_rows)
    cost_df.to_csv(out / "alpha_robustness_cost_sensitivity_v03.csv", sep=";", index=False,
                   encoding="utf-8-sig", float_format="%.8f")

    # Monthly concentration audit. Monthly aggregates are event-count weighted.
    # Leave-one-month-out bounds show whether a single month dominates the average.
    monthly_rows = []
    for key, g in mon.groupby(KEY, dropna=False):
        g = g.copy()
        g["n"] = pd.to_numeric(g["matched_observations"], errors="coerce").fillna(0)
        g["m"] = pd.to_numeric(g["mean_excess_pct"], errors="coerce")
        g = g[(g["n"] > 0) & g["m"].notna()]
        if g.empty:
            continue
        total_n = float(g["n"].sum())
        weighted_mean = float((g["n"] * g["m"]).sum() / total_n)
        positive_months = int((g["m"] > 0).sum())
        # Contribution of each month's signed excess to the total weighted numerator.
        contrib = g["n"] * g["m"]
        positive_contrib = contrib.clip(lower=0)
        positive_total = float(positive_contrib.sum())
        top_month_share = float(positive_contrib.max() / positive_total) if positive_total > 0 else np.nan
        loo = []
        if len(g) > 1:
            for idx in g.index:
                z = g.drop(index=idx)
                zn = float(z["n"].sum())
                if zn > 0:
                    loo.append(float((z["n"] * z["m"]).sum() / zn))
        monthly_rows.append({**dict(zip(KEY, key if isinstance(key, tuple) else (key,))),
            "months_observed": int(len(g)),
            "matched_observations": int(total_n),
            "weighted_monthly_mean_excess_pct": weighted_mean,
            "positive_months": positive_months,
            "positive_month_share_pct": 100.0 * positive_months / len(g),
            "top_positive_month_share_pct": 100.0 * top_month_share if pd.notna(top_month_share) else np.nan,
            "leave_one_month_out_min_pct": min(loo) if loo else np.nan,
            "leave_one_month_out_max_pct": max(loo) if loo else np.nan,
            "all_leave_one_month_out_positive": bool(loo and min(loo) > 0),
            "monthly_mean_matches_main_pct": weighted_mean})
    concentration = pd.DataFrame(monthly_rows)
    concentration.to_csv(out / "alpha_robustness_monthly_concentration_v03.csv", sep=";",
                         index=False, encoding="utf-8-sig", float_format="%.8f")

    # Compact candidate screen: no strategy selection; exposes consistency and costs.
    wide = main_df[KEY + ["matched_observations", "mean_event_excess_pct",
                         "two_way_cluster_p_value", "bh_fdr_q_value"]].merge(
        concentration, on=KEY, how="left", suffixes=("", "_monthly"))
    test = hold[hold["period"].astype(str).str.upper() == "TEST"][KEY + [
        "matched_observations", "mean_event_excess_pct", "two_way_cluster_p_value",
        "bh_fdr_q_value_test_family"]].rename(columns={
            "matched_observations":"test_matched_observations",
            "mean_event_excess_pct":"test_mean_excess_pct",
            "two_way_cluster_p_value":"test_p_value",
            "bh_fdr_q_value_test_family":"test_bh_q_value"})
    wide = wide.merge(test, on=KEY, how="left")
    wide["train_full_effect_sign_matches_test"] = (
        np.sign(pd.to_numeric(wide["mean_event_excess_pct"], errors="coerce")) ==
        np.sign(pd.to_numeric(wide["test_mean_excess_pct"], errors="coerce")))
    wide.to_csv(out / "alpha_robustness_candidate_screen_v03.csv", sep=";", index=False,
                encoding="utf-8-sig", float_format="%.8f")

    hashes_after = {k: sha256(v) for k, v in files.items()}
    unchanged = hashes_before == hashes_after
    report = {
        "module": "alpha_moex_robustness_validation_v03",
        "version": VERSION,
        "status": "COMPLETED" if unchanged else "FAILED_INPUT_INTEGRITY",
        "input_dir": str(inp),
        "output_dir": str(out),
        "source_v02_1_meta_status": meta.get("status"),
        "groups": int(len(main_df)),
        "monthly_rows": int(len(mon)),
        "test_rows": int(len(hold[hold["period"].astype(str).str.upper()=="TEST"])),
        "cost_scenarios_pct": costs,
        "cost_method": "net paired excess = gross treatment-minus-control excess minus assumed treatment round-trip cost; costs are percentage points, not verified broker tariffs",
        "monthly_concentration_method": "event-count-weighted monthly aggregates; positive-month share; top positive month contribution share; leave-one-month-out weighted mean bounds",
        "input_hashes_before": hashes_before,
        "input_hashes_after": hashes_after,
        "input_unchanged": unchanged,
        "limitations": [
            "v0.3 uses v0.2.1 aggregate outputs; it does not reconstruct fills or actual commissions.",
            "Monthly concentration is not a daily or control-observation leave-one-out test.",
            "Daily/control concentration and market-regime attribution require event-level matched-pair rows and daily market-state data; not inferred from monthly aggregates.",
            "Monthly leave-one-out is descriptive and is not a replacement for clustered inference.",
            "No strategy parameters are selected or changed; no live-trading recommendation.",
            "No portfolio equity curve, concurrent positions, sizing, liquidity impact or drawdown is modeled."
        ]
    }
    (out / "alpha_robustness_meta_v03.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("ROBUSTNESS VALIDATION v0.3 COMPLETED")
    print(f"Groups: {len(main_df)}; monthly rows: {len(mon)}; TEST rows: {report['test_rows']}")
    print(f"Cost scenarios: {costs}")
    print(f"Inputs unchanged: {unchanged}")
    print(f"Output: {out}")
    if not unchanged:
        raise SystemExit("Input integrity check failed.")

if __name__ == "__main__":
    main()
