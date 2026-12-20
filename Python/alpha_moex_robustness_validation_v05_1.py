#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PROJECT ALPHA — Robustness Validation v0.5
Control reuse caps, inverse reuse weighting, and overlapping-outcome purge.

Important scope:
- Control reuse caps are applied within each strategy comparison group.
- Global control reuse frequency is still measured across the full matched source.
- The source contains already-selected control observations, not every eligible
  alternative control candidate; this module does not rematch controls.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

VERSION = "0.5.1"
GROUP_KEYS = ["symbol", "side", "confirmation", "horizon_minutes", "control_pool"]
CAPS = [1, 2, 3]
SEEDS = [11, 29, 47, 71, 101]
ENTRY_DELAY_MINUTES = 5

ALIASES = {
    "event_id": ["event_id", "eventid", "episode_id"],
    "session_date": ["session_date", "trading_date", "trade_date", "date"],
    "symbol": ["symbol", "ticker", "secid"],
    "side": ["side", "direction", "signal_side"],
    "confirmation": ["confirmation_bars", "confirmation", "confirmation_count",
                     "confirm_bars", "confirmations"],
    "horizon_minutes": ["horizon_minutes", "horizon_min", "forward_horizon_minutes"],
    "horizon_bars": ["horizon_bars", "forward_horizon_bars"],
    "control_pool": ["control_pool", "pool"],
    "treatment": ["treatment_gross_return_pct", "treatment_return_pct",
                  "treatment_gross_return", "treatment_return"],
    "control_datetimes": ["valid_control_datetimes"],
    "control_returns": ["valid_control_returns_pct"],
    "control_count": ["valid_controls_count", "valid_control_count",
                      "matched_controls_count", "controls_count"],
    "event_datetime": ["event_datetime", "signal_datetime", "watch_datetime",
                       "trigger_datetime"],
}

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def norm_col(x: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(x).strip().lower())

def resolve_columns(header: list[str]) -> dict[str, str | None]:
    by_norm = {norm_col(c): c for c in header}
    result = {}
    for logical, choices in ALIASES.items():
        result[logical] = None
        for choice in choices:
            if norm_col(choice) in by_norm:
                result[logical] = by_norm[norm_col(choice)]
                break
    return result

def num(value: Any) -> float | None:
    if value is None:
        return None
    s = str(value).strip()
    if not s or s.lower() in {"nan", "none", "null", "na", "n/a", "<na>", "nat"}:
        return None
    if "," in s and "." not in s:
        s = s.replace(",", ".")
    try:
        x = float(s)
    except Exception:
        return None
    return x if math.isfinite(x) else None

def split_pipe(value: Any) -> list[str]:
    if value is None:
        return []
    s = str(value).strip()
    if not s or s.lower() in {"nan", "none", "null", "na", "n/a", "<na>", "nat"}:
        return []
    return [x.strip() for x in s.split("|") if x.strip()]

def parse_dt(value: str) -> pd.Timestamp | None:
    try:
        x = pd.to_datetime(str(value).strip(), errors="coerce")
        if pd.isna(x):
            return None
        return pd.Timestamp(x)
    except Exception:
        return None

def parse_event_dt(event_id: str, explicit: str | None = None) -> pd.Timestamp | None:
    if explicit:
        x = parse_dt(explicit)
        if x is not None:
            return x
    m = re.search(r"(\d{8}_\d{6})", str(event_id))
    if not m:
        return None
    try:
        return pd.to_datetime(m.group(1), format="%Y%m%d_%H%M%S")
    except Exception:
        return None

def parse_confirmation(event_id: str) -> str:
    m = re.search(r"(?:^|[|_\-])C(\d+)$", str(event_id).strip(), flags=re.I)
    return m.group(1) if m else "UNKNOWN"

def write_csv(df: pd.DataFrame, path: Path):
    df.to_csv(path, sep=";", index=False, encoding="utf-8-sig", float_format="%.10f")

def make_key(symbol: str, horizon: int, dt_string: str) -> str:
    return f"{symbol}|{horizon}|{dt_string}"

def run():
    ap = argparse.ArgumentParser(description="PROJECT ALPHA Robustness Validation v0.5")
    ap.add_argument("--input", required=True, help="Path to alpha_matched_baseline_pairs_v03.csv")
    ap.add_argument("--output-dir", required=True, help="New v0.5 output directory")
    ap.add_argument("--max-malformed-rate", type=float, default=0.01)
    ap.add_argument("--seeds", default=",".join(map(str, SEEDS)),
                    help="Comma-separated deterministic greedy selection seeds")
    args = ap.parse_args()

    src = Path(args.input)
    out = Path(args.output_dir)
    if not src.exists():
        raise FileNotFoundError(f"Input file not found: {src}")
    if not 0 <= args.max_malformed_rate < 1:
        raise ValueError("--max-malformed-rate must be in [0, 1)")

    seeds = [int(x.strip()) for x in args.seeds.split(",") if x.strip()]
    if not seeds:
        raise ValueError("At least one seed is required.")

    out.mkdir(parents=True, exist_ok=True)
    source_hash_before = sha256(src)

    header = pd.read_csv(src, sep=";", encoding="utf-8-sig", nrows=0).columns.tolist()
    cols = resolve_columns(header)
    logical_needed = ["event_id", "session_date", "symbol", "side", "confirmation",
                      "horizon_minutes", "horizon_bars", "control_pool", "treatment",
                      "control_datetimes", "control_returns", "control_count", "event_datetime"]
    usecols = [cols[k] for k in logical_needed if cols.get(k)]
    raw = pd.read_csv(src, sep=";", encoding="utf-8-sig", usecols=usecols, dtype=str,
                      keep_default_na=False, low_memory=False)
    raw = raw.rename(columns={v: k for k, v in cols.items() if v and v in raw.columns})

    required = ["event_id", "session_date", "control_pool", "treatment",
                "control_datetimes", "control_returns"]
    missing = [c for c in required if c not in raw.columns]
    if missing:
        raise ValueError(f"Missing required fields: {missing}; available={raw.columns.tolist()}")

    if "horizon_minutes" not in raw.columns:
        if "horizon_bars" not in raw.columns:
            raise ValueError("Neither horizon_minutes nor horizon_bars is present.")
        raw["horizon_minutes"] = raw["horizon_bars"].map(num).map(
            lambda x: x * 5 if x is not None else None)
    if "symbol" not in raw.columns:
        raw["symbol"] = raw["event_id"].astype(str).str.split("|").str[0]
    if "side" not in raw.columns:
        raw["side"] = raw["event_id"].astype(str).str.split("|").str[1]
    if "confirmation" not in raw.columns:
        raw["confirmation"] = raw["event_id"].map(parse_confirmation)
    else:
        derived = raw["event_id"].map(parse_confirmation)
        raw["confirmation"] = raw["confirmation"].replace("", np.nan).fillna(derived)

    treatment_values = raw["treatment"].map(num)
    horizon_values = raw["horizon_minutes"].map(num)
    empty_tokens = {"", "nan", "none", "null", "na", "n/a", "<na>", "nat"}
    dts = raw["control_datetimes"].astype(str).str.strip()
    rets = raw["control_returns"].astype(str).str.strip()
    dts_empty = dts.str.lower().isin(empty_tokens)
    rets_empty = rets.str.lower().isin(empty_tokens)
    both_empty = dts_empty & rets_empty
    one_empty = dts_empty ^ rets_empty
    valid_outcome_horizon = treatment_values.notna() & horizon_values.notna()
    matched_mask = valid_outcome_horizon & (~both_empty)
    matched_candidates = int(matched_mask.sum())
    unmatched_rows = int(len(raw) - matched_candidates)
    unmatched_breakdown = {
        "missing_or_invalid_treatment_or_horizon": int((~valid_outcome_horizon).sum()),
        "both_control_lists_empty_or_missing_with_valid_outcome_horizon":
            int((both_empty & valid_outcome_horizon).sum()),
        "total_unmatched_rows": unmatched_rows
    }

    parsed = []
    malformed_counts = Counter()

    # v0.5.1 performance change: use itertuples instead of raw.loc[idx] for
    # every candidate. Keep the same row-level validation and deterministic data.
    candidate_frame = raw.loc[matched_mask]
    candidate_columns = list(candidate_frame.columns)
    col_pos = {name: i for i, name in enumerate(candidate_columns)}
    one_empty_values = one_empty.loc[matched_mask].to_numpy(dtype=bool)
    candidate_count = len(candidate_frame)

    def get_value(row_tuple, name, default=None):
        pos = col_pos.get(name)
        return row_tuple[pos] if pos is not None else default

    print(f"Parsing matched candidates: 0/{matched_candidates}", flush=True)
    for i, (row, is_one_empty) in enumerate(
        zip(candidate_frame.itertuples(index=False, name=None), one_empty_values), start=1
    ):
        if i % 50000 == 0 or i == candidate_count:
            print(f"Parsing matched candidates: {i}/{candidate_count}", flush=True)
        if is_one_empty:
            malformed_counts["one_control_list_empty"] += 1
            continue

        event_id = str(get_value(row, "event_id", "")).strip()
        symbol = str(get_value(row, "symbol", "")).strip().upper()
        side = str(get_value(row, "side", "")).strip().upper()
        confirmation = str(get_value(row, "confirmation", "")).strip()
        pool = str(get_value(row, "control_pool", "")).strip()
        session_date = str(get_value(row, "session_date", "")).strip()[:10]
        horizon = num(get_value(row, "horizon_minutes"))
        treatment = num(get_value(row, "treatment"))
        dt_parts = split_pipe(get_value(row, "control_datetimes"))
        ret_parts = split_pipe(get_value(row, "control_returns"))

        if not all([event_id, symbol, side, confirmation, pool, session_date]):
            malformed_counts["missing_group_or_event_key"] += 1
            continue
        if horizon is None or treatment is None:
            malformed_counts["invalid_horizon_or_treatment"] += 1
            continue
        if not dt_parts or len(dt_parts) != len(ret_parts):
            malformed_counts["control_list_length_mismatch"] += 1
            continue
        if "control_count" in col_pos:
            expected = num(get_value(row, "control_count"))
            if expected is not None and int(expected) != len(dt_parts):
                malformed_counts["control_count_mismatch"] += 1
                continue

        parsed_dt, parsed_ret = [], []
        bad_dt = bad_ret = False
        for ds, rs in zip(dt_parts, ret_parts):
            dt = parse_dt(ds)
            rv = num(rs)
            if dt is None:
                bad_dt = True
                break
            if rv is None:
                bad_ret = True
                break
            parsed_dt.append(dt.strftime("%Y-%m-%d %H:%M:%S"))
            parsed_ret.append(float(rv))
        if bad_dt:
            malformed_counts["invalid_control_datetime"] += 1
            continue
        if bad_ret:
            malformed_counts["invalid_control_return"] += 1
            continue
        if len(set(parsed_dt)) != len(parsed_dt):
            malformed_counts["duplicate_control_datetime_in_row"] += 1
            continue
        if pd.isna(pd.to_datetime(session_date, errors="coerce")):
            malformed_counts["invalid_session_date"] += 1
            continue

        horizon_i = int(round(horizon))
        control_keys = [make_key(symbol, horizon_i, dt) for dt in parsed_dt]
        event_datetime_value = get_value(row, "event_datetime")
        event_dt = parse_event_dt(
            event_id,
            str(event_datetime_value).strip() if event_datetime_value is not None else None
        )
        control_mean = float(np.mean(parsed_ret))
        parsed.append({
            "event_id": event_id,
            "session_date": session_date,
            "symbol": symbol,
            "side": side,
            "confirmation": confirmation,
            "horizon_minutes": horizon_i,
            "control_pool": pool,
            "treatment_return_pct": float(treatment),
            "control_datetimes": parsed_dt,
            "control_returns": parsed_ret,
            "control_keys": control_keys,
            "control_n": len(control_keys),
            "control_mean_return_pct": control_mean,
            "event_excess_pct": float(treatment - control_mean),
            "event_datetime": event_dt
        })

    malformed_total = int(sum(malformed_counts.values()))
    malformed_rate = malformed_total / max(matched_candidates, 1)
    if malformed_rate > args.max_malformed_rate:
        raise RuntimeError(
            f"FAIL CLOSED: malformed matched rows {malformed_total}/{matched_candidates} "
            f"({malformed_rate:.3%}) exceed limit {args.max_malformed_rate:.3%}; "
            f"reasons={dict(malformed_counts)}"
        )
    if not parsed:
        raise RuntimeError("No valid matched rows parsed.")

    df = pd.DataFrame(parsed)
    if df[GROUP_KEYS].isna().any().any():
        raise RuntimeError("Null strategy group key found after parsing.")

    # Global reuse inventory: each selected control reference across all matched source rows.
    global_ref_count = Counter()
    global_event_ids = defaultdict(set)
    global_sessions = defaultdict(set)
    for r in parsed:
        for key in r["control_keys"]:
            global_ref_count[key] += 1
            global_event_ids[key].add(r["event_id"])
            global_sessions[key].add(r["session_date"])

    reuse_global_rows = []
    for key, count in global_ref_count.items():
        sym, hor, ctrl_dt = key.split("|", 2)
        reuse_global_rows.append({
            "control_observation_key": key,
            "symbol": sym,
            "horizon_minutes": int(hor),
            "control_datetime": ctrl_dt,
            "global_reference_count": int(count),
            "global_unique_event_ids": len(global_event_ids[key]),
            "global_distinct_treatment_dates": len(global_sessions[key]),
            "reused_more_than_once": bool(count > 1)
        })
    reuse_global = pd.DataFrame(reuse_global_rows)
    if not reuse_global.empty:
        reuse_global = reuse_global.sort_values(
            ["global_reference_count", "global_unique_event_ids"],
            ascending=False).reset_index(drop=True)

    group_baseline_rows = []
    cap_run_rows = []
    cap_selected_rows = []
    inverse_rows = []
    overlap_rows = []
    overlap_selected_rows = []

    group_list = list(df.groupby(GROUP_KEYS, sort=False, dropna=False))
    print(f"Processing strategy groups: 0/{len(group_list)}", flush=True)

    for group_no, (gkey, gdf) in enumerate(group_list, start=1):
        if group_no % 10 == 0 or group_no == len(group_list):
            print(f"Processing strategy groups: {group_no}/{len(group_list)}", flush=True)
        records = gdf.to_dict("records")
        n = len(records)
        x = np.array([r["event_excess_pct"] for r in records], dtype=float)
        original_mean = float(np.mean(x))
        unique_events = len({r["event_id"] for r in records})
        group_control_freq = Counter(k for r in records for k in r["control_keys"])
        group_unique_controls = len(group_control_freq)

        group_baseline_rows.append({
            **dict(zip(GROUP_KEYS, gkey)),
            "matched_event_rows": n,
            "unique_event_ids": unique_events,
            "duplicate_event_id_rows": n - unique_events,
            "distinct_control_keys": group_unique_controls,
            "mean_event_excess_pct": original_mean,
            "median_event_excess_pct": float(np.median(x)),
            "positive_event_share_pct": float(np.mean(x > 0) * 100),
            "mean_controls_per_event": float(np.mean([r["control_n"] for r in records]))
        })

        # A. Caps on within-group control reuse. Multiple deterministic random orders
        # quantify the sensitivity of this greedy selection to row-order choices.
        for cap in CAPS:
            for seed in seeds:
                rng = np.random.default_rng(seed)
                order = rng.permutation(n)
                usage = Counter()
                selected = []
                selected_event_ids = set()
                for row_i in order:
                    r = records[int(row_i)]
                    if r["event_id"] in selected_event_ids:
                        continue
                    keys = r["control_keys"]
                    if all(usage[k] < cap for k in keys):
                        selected.append(int(row_i))
                        selected_event_ids.add(r["event_id"])
                        for k in keys:
                            usage[k] += 1

                if selected:
                    sel_excess = np.array([records[i]["event_excess_pct"] for i in selected], dtype=float)
                    sel_ids = [records[i]["event_id"] for i in selected]
                    sel_controls = {k for i in selected for k in records[i]["control_keys"]}
                    max_usage = max(usage.values()) if usage else 0
                    mean_excess = float(np.mean(sel_excess))
                    positive_share = float(np.mean(sel_excess > 0) * 100)
                else:
                    sel_excess = np.array([], dtype=float)
                    sel_ids = []
                    sel_controls = set()
                    max_usage = 0
                    mean_excess = np.nan
                    positive_share = np.nan

                cap_run_rows.append({
                    **dict(zip(GROUP_KEYS, gkey)),
                    "max_control_reuse_cap": cap,
                    "seed": seed,
                    "original_event_rows": n,
                    "selected_event_rows": len(selected),
                    "retained_share_pct": 100 * len(selected) / n if n else np.nan,
                    "selected_unique_controls": len(sel_controls),
                    "max_selected_control_reuse": max_usage,
                    "mean_event_excess_pct": mean_excess,
                    "median_event_excess_pct": float(np.median(sel_excess)) if len(sel_excess) else np.nan,
                    "positive_event_share_pct": positive_share,
                    "selection_order_method": "seeded random greedy; accept row only if every control key remains below cap"
                })
                for i in selected:
                    cap_selected_rows.append({
                        **dict(zip(GROUP_KEYS, gkey)),
                        "max_control_reuse_cap": cap,
                        "seed": seed,
                        "event_id": records[i]["event_id"],
                        "event_excess_pct": records[i]["event_excess_pct"],
                        "control_keys": json.dumps(records[i]["control_keys"], ensure_ascii=False)
                    })

        # B. Inverse global reuse weighting.
        inv_event_excess = []
        inv_event_weights = []
        inv_control_means = []
        event_mean_inv_freq = []
        for r in records:
            inv_freq_weights = np.array([1.0 / global_ref_count[k] for k in r["control_keys"]], dtype=float)
            ctrl_returns = np.array(r["control_returns"], dtype=float)
            weighted_ctrl_mean = float(np.average(ctrl_returns, weights=inv_freq_weights))
            inv_excess = float(r["treatment_return_pct"] - weighted_ctrl_mean)
            # Weight the event by the amount of unique-control information in its basket.
            event_weight = float(np.sum(inv_freq_weights))
            inv_control_means.append(weighted_ctrl_mean)
            inv_event_excess.append(inv_excess)
            inv_event_weights.append(event_weight)
            event_mean_inv_freq.append(float(np.mean(inv_freq_weights)))

        inv_equal_weight = float(np.average(inv_event_excess))
        inv_weighted_mean = float(np.average(inv_event_excess, weights=inv_event_weights))
        original_control_mean = float(np.mean([r["control_mean_return_pct"] for r in records]))
        inverse_rows.append({
            **dict(zip(GROUP_KEYS, gkey)),
            "matched_event_rows": n,
            "original_equal_weight_mean_excess_pct": original_mean,
            "inverse_reuse_control_and_event_weighted_mean_excess_pct": inv_weighted_mean,
            "inverse_reuse_reweighted_control_equal_event_mean_excess_pct": inv_equal_weight,
            "mean_event_inverse_reuse_weight": float(np.mean(inv_event_weights)),
            "min_event_inverse_reuse_weight": float(np.min(inv_event_weights)),
            "max_event_inverse_reuse_weight": float(np.max(inv_event_weights)),
            "mean_global_control_references_per_event": float(np.mean([
                np.mean([global_ref_count[k] for k in r["control_keys"]]) for r in records
            ])),
            "weighted_effect_positive": bool(inv_weighted_mean > 0),
            "positive_after_0_05pct_cost": bool(inv_weighted_mean - 0.05 > 0)
        })

        # C. Purge overlapping treatment outcome windows.
        # Within each group horizon is fixed. Use next M5 bar (event time + 5m)
        # as approximate entry, then horizon_minutes as the holding interval.
        timed = []
        missing_dt = 0
        for i, r in enumerate(records):
            dt = r["event_datetime"]
            if dt is None or pd.isna(dt):
                missing_dt += 1
                continue
            start = pd.Timestamp(dt) + pd.Timedelta(minutes=ENTRY_DELAY_MINUTES)
            end = start + pd.Timedelta(minutes=int(r["horizon_minutes"]))
            timed.append((start, end, r["event_id"], i))
        timed.sort(key=lambda z: (z[0], z[1], z[2]))
        kept = []
        last_end = None
        for start, end, event_id, row_i in timed:
            # Intervals are treated as half-open: touching at a boundary is not overlap.
            if last_end is None or start >= last_end:
                kept.append(row_i)
                last_end = end
        kept_set = set(kept)
        if kept:
            ov_excess = np.array([records[i]["event_excess_pct"] for i in kept], dtype=float)
            ov_mean = float(np.mean(ov_excess))
            ov_positive_share = float(np.mean(ov_excess > 0) * 100)
        else:
            ov_excess = np.array([], dtype=float)
            ov_mean = np.nan
            ov_positive_share = np.nan
        overlap_rows.append({
            **dict(zip(GROUP_KEYS, gkey)),
            "original_event_rows": n,
            "unique_event_ids": unique_events,
            "events_with_parsed_datetime": len(timed),
            "events_missing_datetime": missing_dt,
            "retained_nonoverlap_events": len(kept),
            "overlapping_or_purged_events": len(timed) - len(kept),
            "retention_share_of_all_events_pct": 100 * len(kept) / n if n else np.nan,
            "mean_event_excess_pct_before_purge": original_mean,
            "mean_event_excess_pct_after_purge": ov_mean,
            "median_event_excess_pct_after_purge": float(np.median(ov_excess)) if len(ov_excess) else np.nan,
            "positive_event_share_pct_after_purge": ov_positive_share,
            "window_start_rule": f"event_datetime + {ENTRY_DELAY_MINUTES} minutes",
            "window_end_rule": "window_start + horizon_minutes"
        })
        for i in kept:
            overlap_selected_rows.append({
                **dict(zip(GROUP_KEYS, gkey)),
                "event_id": records[i]["event_id"],
                "event_datetime": records[i]["event_datetime"].strftime("%Y-%m-%d %H:%M:%S"),
                "horizon_minutes": records[i]["horizon_minutes"],
                "event_excess_pct": records[i]["event_excess_pct"],
                "control_keys": json.dumps(records[i]["control_keys"], ensure_ascii=False)
            })

    baseline_df = pd.DataFrame(group_baseline_rows)
    cap_runs_df = pd.DataFrame(cap_run_rows)
    cap_selected_df = pd.DataFrame(cap_selected_rows)
    inverse_df = pd.DataFrame(inverse_rows)
    overlap_df = pd.DataFrame(overlap_rows)
    overlap_selected_df = pd.DataFrame(overlap_selected_rows)

    # Summarise randomized greedy runs across seeds.
    cap_summary = cap_runs_df.groupby(GROUP_KEYS + ["max_control_reuse_cap"], dropna=False).agg(
        seeds_tested=("seed", "nunique"),
        selected_rows_min=("selected_event_rows", "min"),
        selected_rows_median=("selected_event_rows", "median"),
        selected_rows_max=("selected_event_rows", "max"),
        retained_share_median_pct=("retained_share_pct", "median"),
        mean_excess_min_pct=("mean_event_excess_pct", "min"),
        mean_excess_median_pct=("mean_event_excess_pct", "median"),
        mean_excess_max_pct=("mean_event_excess_pct", "max"),
        positive_share_median_pct=("positive_event_share_pct", "median"),
        max_selected_control_reuse=("max_selected_control_reuse", "max")
    ).reset_index()
    cap_summary["cap_constraint_passed"] = (
        cap_summary["max_selected_control_reuse"] <= cap_summary["max_control_reuse_cap"]
    )

    # Merge all variants for fast candidate comparison.
    comparison = baseline_df.merge(
        cap_summary, on=GROUP_KEYS, how="left"
    ).merge(inverse_df, on=GROUP_KEYS, how="left").merge(overlap_df, on=GROUP_KEYS, how="left",
                                                         suffixes=("", "_overlap"))
    for col in ["mean_event_excess_pct", "mean_excess_median_pct",
                "inverse_reuse_control_and_event_weighted_mean_excess_pct",
                "mean_event_excess_pct_after_purge"]:
        if col in comparison.columns:
            comparison[f"{col}_positive_after_0_05pct_cost"] = pd.to_numeric(
                comparison[col], errors="coerce"
            ) > 0.05

    # Global key reuse summary.
    if len(reuse_global):
        total_refs = int(reuse_global["global_reference_count"].sum())
        reuse_stats = {
            "unique_control_keys": int(len(reuse_global)),
            "control_keys_reused_more_than_once": int((reuse_global["global_reference_count"] > 1).sum()),
            "control_key_reuse_share_pct": float((reuse_global["global_reference_count"] > 1).mean() * 100),
            "total_control_references": total_refs,
            "mean_references_per_control_key": float(reuse_global["global_reference_count"].mean()),
            "median_references_per_control_key": float(reuse_global["global_reference_count"].median()),
            "max_references_to_one_control_key": int(reuse_global["global_reference_count"].max())
        }
    else:
        reuse_stats = {}

    # Integrity check.
    source_hash_after = sha256(src)
    input_unchanged = source_hash_before == source_hash_after

    write_csv(baseline_df, out / "alpha_robustness_group_baseline_v05.csv")
    write_csv(reuse_global, out / "alpha_robustness_control_reuse_global_v05.csv")
    write_csv(cap_runs_df, out / "alpha_robustness_reuse_cap_runs_v05.csv")
    write_csv(cap_summary, out / "alpha_robustness_reuse_cap_summary_v05.csv")
    write_csv(cap_selected_df, out / "alpha_robustness_reuse_cap_selected_events_v05.csv")
    write_csv(inverse_df, out / "alpha_robustness_inverse_reuse_weighting_v05.csv")
    write_csv(overlap_df, out / "alpha_robustness_overlap_purge_summary_v05.csv")
    write_csv(overlap_selected_df, out / "alpha_robustness_overlap_purge_selected_events_v05.csv")
    write_csv(comparison, out / "alpha_robustness_variant_comparison_v05.csv")

    meta = {
        "module": "alpha_moex_robustness_validation_v05_1",
        "version": VERSION,
        "status": "COMPLETED" if input_unchanged else "FAILED_INPUT_INTEGRITY",
        "input": str(src),
        "output_dir": str(out),
        "source_sha256_before": source_hash_before,
        "source_sha256_after": source_hash_after,
        "input_unchanged": input_unchanged,
        "source_rows_read": int(len(raw)),
        "matched_candidate_rows": int(matched_candidates),
        "unmatched_incomplete_rows": int(unmatched_rows),
        "unmatched_breakdown": unmatched_breakdown,
        "valid_matched_rows_used": int(len(df)),
        "malformed_matched_rows": malformed_total,
        "malformed_reasons": dict(malformed_counts),
        "groups": int(len(baseline_df)),
        "distinct_session_dates": int(df["session_date"].nunique()),
        "distinct_event_ids": int(df["event_id"].nunique()),
        "control_reuse_global": reuse_stats,
        "reuse_cap_scope": "within each symbol x side x confirmation x horizon_minutes x control_pool group; controls may still be shared across different groups",
        "reuse_cap_values": CAPS,
        "reuse_cap_seeds": seeds,
        "reuse_cap_method": "seeded random greedy selection; a row is retained only if all its control keys remain below cap; not a maximum-cardinality optimizer",
        "inverse_reuse_weighting": {
            "global_control_frequency": "count of control-key references across all matched rows and groups",
            "within_event_control_weights": "1 / global reference count for each control key",
            "event_weight": "sum of within-event inverse-frequency control weights",
            "estimator": "weighted mean of (treatment return minus inverse-frequency-weighted control basket mean), using event_weight"
        },
        "overlap_purge": {
            "scope": "within each strategy group",
            "event_time_source": "event_datetime field if present, otherwise timestamp embedded in event_id",
            "entry_time_approximation": f"event_datetime + {ENTRY_DELAY_MINUTES} minutes (next M5 bar approximation)",
            "exit_time_approximation": "entry_time + horizon_minutes",
            "selection": "earliest-start greedy non-overlap schedule; within each group horizon is fixed",
            "interval_convention": "half-open; a new window starting exactly when previous window ends is accepted",
            "only_treatment_windows": True
        },
        "limitations": [
            "The source contains already-selected controls, not all eligible alternative control candidates; v0.5 cannot rematch to a replacement control when one is excluded.",
            "Reuse caps are enforced within each strategy group, not globally across all 300 groups. Shared controls across different strategy groups remain a cross-group dependence.",
            "Greedy cap selection is not guaranteed to maximize retained sample size. Five deterministic seeds quantify selection-order sensitivity but do not remove it.",
            "Inverse-reuse weighting is a sensitivity estimator, not a causal estimator or a formal cluster-robust variance correction.",
            "Overlap purge uses event_id timestamp and assumes entry at the next 5-minute bar; verify this approximation against actual source bar-index/entry timestamps before treating as exact.",
            "Overlap purge is applied to treatment event windows within each strategy group; historical control windows are not separately overlap-purged.",
            "No p-values, multiple-testing correction, transaction costs, portfolio equity curve, position sizing, liquidity or drawdown are modeled.",
            "No trading rule is selected or changed."
        ]
    }
    (out / "alpha_robustness_meta_v05.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("ROBUSTNESS VALIDATION v0.5.1 COMPLETED")
    print(f"Source rows: {len(raw)}; matched candidates: {matched_candidates}; unmatched/incomplete: {unmatched_rows}")
    print(f"Valid matched rows used: {len(df)}; malformed: {malformed_total} ({malformed_rate:.3%})")
    print(f"Groups: {len(baseline_df)}; dates: {df['session_date'].nunique()}; unique events: {df['event_id'].nunique()}")
    print(f"Unique global control keys: {len(reuse_global)}; total references: {reuse_stats.get('total_control_references', 0)}")
    print(f"Reuse caps: {CAPS}; seeds: {seeds}")
    print(f"Input unchanged: {input_unchanged}")
    print(f"Output: {out}")
    if not input_unchanged:
        raise SystemExit("Input integrity check failed.")

if __name__ == "__main__":
    run()
