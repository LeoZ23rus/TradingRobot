#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PROJECT ALPHA — Robustness Validation v0.4
Event-level dependence audit:
  * leave-one-trading-day-out
  * leave-one-control-observation-out
  * event contribution concentration
  * global control reuse audit
  * optional market-regime summary if a regime field exists in source

Input: alpha_matched_baseline_pairs_v03.csv (semicolon CSV; pipe-delimited control lists).
Output is written to a new directory. No input is modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

VERSION = "0.4.2"
GROUP_KEYS = ["symbol", "side", "confirmation", "horizon_minutes", "control_pool"]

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
    "market_regime": ["market_regime", "regime", "market_state"],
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
    if not s:
        return None
    # Decimal comma is accepted only when there is no decimal point.
    if "," in s and "." not in s:
        s = s.replace(",", ".")
    try:
        x = float(s)
    except Exception:
        return None
    return x if math.isfinite(x) else None

def parse_confirmation(event_id: str) -> str:
    m = re.search(r"(?:^|[|_\-])C(\d+)$", str(event_id).strip(), flags=re.I)
    return m.group(1) if m else "UNKNOWN"

def parse_datetime(value: str) -> pd.Timestamp | None:
    try:
        x = pd.to_datetime(str(value).strip(), errors="coerce")
        if pd.isna(x):
            return None
        return pd.Timestamp(x)
    except Exception:
        return None

def parse_event_datetime(event_id: str, explicit: str | None = None) -> pd.Timestamp | None:
    if explicit:
        x = parse_datetime(explicit)
        if x is not None:
            return x
    m = re.search(r"(\d{8}_\d{6})", str(event_id))
    if not m:
        return None
    try:
        return pd.to_datetime(m.group(1), format="%Y%m%d_%H%M%S")
    except Exception:
        return None

def split_pipe(value: Any) -> list[str]:
    if value is None:
        return []
    s = str(value).strip()
    if not s or s.lower() in {"nan", "none", "null"}:
        return []
    return [x.strip() for x in s.split("|") if x.strip()]

def write_csv(df: pd.DataFrame, path: Path):
    df.to_csv(path, sep=";", index=False, encoding="utf-8-sig", float_format="%.10f")

def main():
    ap = argparse.ArgumentParser(description="PROJECT ALPHA Robustness Validation v0.4")
    ap.add_argument("--input", required=True, help="Path to alpha_matched_baseline_pairs_v03.csv")
    ap.add_argument("--output-dir", required=True, help="New v0.4 output directory")
    ap.add_argument("--max-malformed-rate", type=float, default=0.01,
                    help="Fail if malformed matched rows exceed this share (default 0.01)")
    args = ap.parse_args()

    src = Path(args.input)
    out = Path(args.output_dir)
    if not src.exists():
        raise FileNotFoundError(f"Input file not found: {src}")
    if not 0 <= args.max_malformed_rate < 1:
        raise ValueError("--max-malformed-rate must be in [0, 1)")

    out.mkdir(parents=True, exist_ok=True)
    source_hash_before = sha256(src)

    # Read header first, then only the necessary fields to keep memory use reasonable.
    header = pd.read_csv(src, sep=";", encoding="utf-8-sig", nrows=0).columns.tolist()
    cols = resolve_columns(header)
    needed_logical = ["event_id", "session_date", "symbol", "side", "confirmation",
                      "horizon_minutes", "horizon_bars", "control_pool", "treatment",
                      "control_datetimes", "control_returns", "control_count",
                      "event_datetime", "market_regime"]
    usecols = [cols[k] for k in needed_logical if cols.get(k)]
    if not usecols:
        raise ValueError("Could not resolve required input columns.")
    raw = pd.read_csv(src, sep=";", encoding="utf-8-sig", usecols=usecols, dtype=str,
                      keep_default_na=False, low_memory=False)
    rename = {v: k for k, v in cols.items() if v and v in raw.columns}
    raw = raw.rename(columns=rename)

    mandatory = ["event_id", "session_date", "control_pool", "treatment",
                 "control_datetimes", "control_returns"]
    missing = [c for c in mandatory if c not in raw.columns]
    if missing:
        raise ValueError(f"Missing required fields after column mapping: {missing}. "
                         f"Available: {raw.columns.tolist()}")

    if "horizon_minutes" not in raw.columns:
        if "horizon_bars" in raw.columns:
            raw["horizon_minutes"] = pd.to_numeric(raw["horizon_bars"], errors="coerce") * 5
        else:
            raise ValueError("No horizon_minutes or horizon_bars field found.")
    if "symbol" not in raw.columns:
        raw["symbol"] = raw["event_id"].astype(str).str.split("|").str[0]
    if "side" not in raw.columns:
        raw["side"] = raw["event_id"].astype(str).str.split("|").str[1]
    if "confirmation" not in raw.columns:
        raw["confirmation"] = raw["event_id"].map(parse_confirmation)
    else:
        raw["confirmation"] = raw["confirmation"].replace("", np.nan)
        derived = raw["event_id"].map(parse_confirmation)
        raw["confirmation"] = raw["confirmation"].fillna(derived)

    # Matched candidates: both pipe-delimited control fields have content.
    dts_text = raw["control_datetimes"].astype(str).str.strip()
    rets_text = raw["control_returns"].astype(str).str.strip()
    # Source exports may encode missing cells as blank strings or literal tokens.
    empty_tokens = {"", "nan", "none", "null", "na", "n/a", "<na>", "nat"}
    dts_empty = dts_text.str.lower().isin(empty_tokens)
    rets_empty = rets_text.str.lower().isin(empty_tokens)
    both_empty = dts_empty & rets_empty
    one_empty = dts_empty ^ rets_empty
    treatment_num = raw["treatment"].map(num)
    horizon_num = raw["horizon_minutes"].map(num)

    # A row is a matched candidate only when the treatment outcome and horizon
    # are valid AND at least one side of the parallel control lists is present.
    # Rows with control text but missing treatment/horizon are unmatched/incomplete,
    # not malformed matched rows. Rows with valid treatment/horizon and no controls
    # are also unmatched.
    valid_treatment = treatment_num.notna()
    valid_horizon = horizon_num.notna()
    outcome_and_horizon_valid = valid_treatment & valid_horizon
    matched_candidate = outcome_and_horizon_valid & (~both_empty)
    matched_candidates = int(matched_candidate.sum())
    unmatched_rows = int(len(raw) - matched_candidates)

    unmatched_reason_counts = {
        "missing_or_invalid_treatment_or_horizon": int((~outcome_and_horizon_valid).sum()),
        "both_control_lists_empty_or_missing": int((both_empty & outcome_and_horizon_valid).sum()),
        "total_unmatched_rows": unmatched_rows
    }

    parsed_rows = []
    malformed_reasons = defaultdict(int)
    malformed = 0

    # Validate parallel pipe-delimited lists only after the row qualifies as matched.
    candidate_indices = raw.index[matched_candidate]
    print(f"Parsing matched candidates: 0/{matched_candidates}", flush=True)
    for candidate_no, idx in enumerate(candidate_indices, start=1):
        row = raw.loc[idx]
        if candidate_no % 50000 == 0 or candidate_no == matched_candidates:
            print(f"Parsing matched candidates: {candidate_no}/{matched_candidates}", flush=True)
        if one_empty.loc[idx]:
            malformed += 1
            malformed_reasons["one_control_list_empty"] += 1
            continue

        event_id = str(row["event_id"]).strip()
        symbol = str(row["symbol"]).strip().upper()
        side = str(row["side"]).strip().upper()
        confirmation = str(row["confirmation"]).strip()
        pool = str(row["control_pool"]).strip()
        session_date = str(row["session_date"]).strip()[:10]
        horizon = horizon_num.loc[idx]
        tr = treatment_num.loc[idx]
        dt_list = split_pipe(row["control_datetimes"])
        ret_parts = split_pipe(row["control_returns"])
        if not all([event_id, symbol, side, confirmation, pool, session_date]):
            malformed += 1
            malformed_reasons["missing_group_or_event_key"] += 1
            continue
        if horizon is None or tr is None:
            malformed += 1
            malformed_reasons["invalid_horizon_or_treatment"] += 1
            continue
        if not dt_list or len(dt_list) != len(ret_parts):
            malformed += 1
            malformed_reasons["control_list_length_mismatch"] += 1
            continue
        if "control_count" in raw.columns:
            expected = num(row["control_count"])
            if expected is not None and int(expected) != len(dt_list):
                malformed += 1
                malformed_reasons["control_count_mismatch"] += 1
                continue
        parsed_dts, parsed_rets = [], []
        bad_dt = False
        bad_ret = False
        for dt_s, ret_s in zip(dt_list, ret_parts):
            dt_obj = parse_datetime(dt_s)
            ret = num(ret_s)
            if dt_obj is None:
                bad_dt = True
                break
            if ret is None:
                bad_ret = True
                break
            parsed_dts.append(dt_obj.strftime("%Y-%m-%d %H:%M:%S"))
            parsed_rets.append(float(ret))
        if bad_dt:
            malformed += 1
            malformed_reasons["invalid_control_datetime"] += 1
            continue
        if bad_ret:
            malformed += 1
            malformed_reasons["invalid_control_return"] += 1
            continue
        if len(set(parsed_dts)) != len(parsed_dts):
            malformed += 1
            malformed_reasons["duplicate_control_datetime_in_row"] += 1
            continue
        if pd.isna(pd.to_datetime(session_date, errors="coerce")):
            malformed += 1
            malformed_reasons["invalid_session_date"] += 1
            continue
        regime = str(row["market_regime"]).strip() if "market_regime" in raw.columns else ""
        event_dt = parse_event_datetime(event_id, str(row["event_datetime"]).strip()
                                        if "event_datetime" in raw.columns else None)
        ctrl_keys = [f"{symbol}|{int(horizon)}|{dt}" for dt in parsed_dts]
        parsed_rows.append({
            "event_id": event_id, "session_date": session_date,
            "symbol": symbol, "side": side, "confirmation": confirmation,
            "horizon_minutes": int(horizon), "control_pool": pool,
            "treatment_return_pct": float(tr),
            "control_datetimes": parsed_dts, "control_returns": parsed_rets,
            "control_keys": ctrl_keys, "control_n": len(parsed_rets),
            "control_mean_return_pct": float(np.mean(parsed_rets)),
            "event_excess_pct": float(tr - np.mean(parsed_rets)),
            "market_regime": regime, "event_datetime": event_dt
        })

    malformed_rate = malformed / max(matched_candidates, 1)
    if malformed_rate > args.max_malformed_rate:
        raise RuntimeError(
            f"FAIL CLOSED: malformed matched rows {malformed}/{matched_candidates} "
            f"({malformed_rate:.3%}) exceed limit {args.max_malformed_rate:.3%}. "
            f"Reasons: {dict(malformed_reasons)}"
        )
    if not parsed_rows:
        raise RuntimeError("No valid matched rows were parsed.")

    df = pd.DataFrame(parsed_rows)
    for k in GROUP_KEYS:
        if df[k].isna().any() or (df[k].astype(str).str.strip() == "").any():
            raise RuntimeError(f"Null/blank group key encountered: {k}")

    group_records = []
    day_detail = []
    day_summary = []
    control_detail = []
    control_summary = []
    concentration_rows = []
    regime_rows = []
    global_control_map = defaultdict(lambda: {
        "event_rows": 0, "event_ids": set(), "sessions": set(), "groups": set()
    })

    # Global control reuse inventory.
    for _, r in df.iterrows():
        group_key = tuple(r[k] for k in GROUP_KEYS)
        for ckey in r["control_keys"]:
            entry = global_control_map[ckey]
            entry["event_rows"] += 1
            entry["event_ids"].add(r["event_id"])
            entry["sessions"].add(r["session_date"])
            entry["groups"].add("|".join(map(str, group_key)))

    grouped = list(df.groupby(GROUP_KEYS, sort=False, dropna=False))
    print(f"Running group-level leave-one-out audits: 0/{len(grouped)}", flush=True)
    for group_no, (gkey, g) in enumerate(grouped, start=1):
        g = g.reset_index(drop=True)
        if group_no % 10 == 0 or group_no == len(grouped):
            print(f"Running group-level leave-one-out audits: {group_no}/{len(grouped)}", flush=True)
        n = len(g)
        x = g["event_excess_pct"].to_numpy(dtype=float)
        baseline = float(np.mean(x))
        days = g["session_date"].astype(str).to_numpy()
        ids = g["event_id"].astype(str).to_numpy()
        controls = g["control_keys"].tolist()
        ret_lists = g["control_returns"].tolist()
        n_controls = np.array([len(v) for v in ret_lists], dtype=int)
        sums_controls = np.array([sum(v) for v in ret_lists], dtype=float)
        treatments = g["treatment_return_pct"].to_numpy(dtype=float)
        abs_x = np.abs(x)
        abs_total = float(abs_x.sum())
        pos_total = float(x[x > 0].sum())
        neg_total = float(np.abs(x[x < 0]).sum())
        sorted_abs = np.sort(abs_x)[::-1]

        # Group-level record.
        group_records.append({
            **dict(zip(GROUP_KEYS, gkey)),
            "matched_event_rows": n,
            "unique_event_ids": int(g["event_id"].nunique()),
            "duplicate_event_id_rows": int(n - g["event_id"].nunique()),
            "distinct_session_dates": int(g["session_date"].nunique()),
            "distinct_control_keys": int(len({c for cs in controls for c in cs})),
            "mean_event_excess_pct": baseline,
            "median_event_excess_pct": float(np.median(x)),
            "positive_event_share_pct": float(100 * np.mean(x > 0)),
            "event_excess_min_pct": float(np.min(x)),
            "event_excess_max_pct": float(np.max(x)),
            "mean_controls_per_event": float(np.mean(n_controls))
        })

        # Leave-one-trading-day-out, using daily sums/counts (linear, not repeated full-array scans).
        day_stats = pd.DataFrame({"session_date": days, "event_excess_pct": x}).groupby(
            "session_date", sort=True)["event_excess_pct"].agg(["sum", "count"])
        group_sum = float(np.sum(x))
        lodo_vals = []
        for day, day_stat in day_stats.iterrows():
            removed_n = int(day_stat["count"])
            remaining = n - removed_n
            loo_mean = float((group_sum - float(day_stat["sum"])) / remaining) if remaining else np.nan
            if pd.notna(loo_mean):
                lodo_vals.append(loo_mean)
            day_detail.append({
                **dict(zip(GROUP_KEYS, gkey)),
                "excluded_session_date": str(day),
                "excluded_event_rows": removed_n,
                "remaining_event_rows": remaining,
                "mean_excess_after_excluding_day_pct": loo_mean,
                "change_vs_full_sample_pct": loo_mean - baseline if remaining else np.nan,
                "effect_stays_positive": bool(loo_mean > 0) if remaining else False
            })
        lodo_n = len(lodo_vals)
        day_summary.append({
            **dict(zip(GROUP_KEYS, gkey)),
            "session_dates_tested": lodo_n,
            "full_sample_mean_excess_pct": baseline,
            "lodo_min_mean_excess_pct": min(lodo_vals) if lodo_n else np.nan,
            "lodo_max_mean_excess_pct": max(lodo_vals) if lodo_n else np.nan,
            "lodo_positive_share_pct": 100 * np.mean(np.array(lodo_vals) > 0) if lodo_n else np.nan,
            "all_lodo_means_positive": bool(lodo_n and min(lodo_vals) > 0),
            "worst_day_exclusion_change_pct": min((v - baseline) for v in lodo_vals) if lodo_n else np.nan,
            "best_day_exclusion_change_pct": max((v - baseline) for v in lodo_vals) if lodo_n else np.nan
        })

        # Leave-one-control-observation-out:
        # remove one control key from every event row that uses it. If a row has
        # only that one control, that event row becomes unpaired and is omitted.
        occurrence_map = defaultdict(list)
        for row_i, (ckeys, crets) in enumerate(zip(controls, ret_lists)):
            for ckey, cret in zip(ckeys, crets):
                occurrence_map[ckey].append((row_i, float(cret)))
        loo_control_values = []
        group_sum = float(np.sum(x))
        for ckey, occs in occurrence_map.items():
            affected_rows = {ri for ri, _ in occs}
            delta_sum = 0.0
            removed_rows = 0
            for ri, control_ret in occs:
                if n_controls[ri] == 1:
                    removed_rows += 1
                    delta_sum -= x[ri]
                else:
                    new_control_mean = (sums_controls[ri] - control_ret) / (n_controls[ri] - 1)
                    new_event_excess = treatments[ri] - new_control_mean
                    delta_sum += new_event_excess - x[ri]
            new_sum = group_sum + delta_sum
            new_n = n - removed_rows
            loo_mean = new_sum / new_n if new_n > 0 else np.nan
            if pd.notna(loo_mean):
                loo_control_values.append(float(loo_mean))
            symbol, horizon_str, control_dt = ckey.split("|", 2)
            control_detail.append({
                **dict(zip(GROUP_KEYS, gkey)),
                "control_observation_key": ckey,
                "control_datetime": control_dt,
                "events_affected": len(affected_rows),
                "control_references": len(occs),
                "events_unpaired_and_removed": removed_rows,
                "remaining_event_rows": new_n,
                "mean_excess_after_excluding_control_pct": loo_mean,
                "change_vs_full_sample_pct": loo_mean - baseline if pd.notna(loo_mean) else np.nan,
                "effect_stays_positive": bool(loo_mean > 0) if pd.notna(loo_mean) else False
            })
        cn = len(loo_control_values)
        control_summary.append({
            **dict(zip(GROUP_KEYS, gkey)),
            "control_observations_tested": len(occurrence_map),
            "full_sample_mean_excess_pct": baseline,
            "control_loo_min_mean_excess_pct": min(loo_control_values) if cn else np.nan,
            "control_loo_max_mean_excess_pct": max(loo_control_values) if cn else np.nan,
            "control_loo_positive_share_pct": 100 * np.mean(np.array(loo_control_values) > 0) if cn else np.nan,
            "all_control_loo_means_positive": bool(cn and min(loo_control_values) > 0),
            "control_loo_sign_flip_count": int(np.sum(np.sign(loo_control_values) != np.sign(baseline))) if cn else 0,
            "control_loo_sign_flip_share_pct": 100 * np.mean(np.sign(loo_control_values) != np.sign(baseline)) if cn else np.nan
        })

        # Event contribution concentration.
        def top_share(frac: float) -> float:
            if abs_total <= 0:
                return np.nan
            k = max(1, int(math.ceil(n * frac)))
            return float(sorted_abs[:k].sum() / abs_total * 100)
        pos_vals = x[x > 0]
        neg_vals = np.abs(x[x < 0])
        concentration_rows.append({
            **dict(zip(GROUP_KEYS, gkey)),
            "matched_event_rows": n,
            "unique_event_ids": int(g["event_id"].nunique()),
            "duplicate_event_id_rows": int(n - g["event_id"].nunique()),
            "mean_event_excess_pct": baseline,
            "positive_event_share_pct": float(100 * np.mean(x > 0)),
            "absolute_contribution_top_1pct_share_pct": top_share(0.01),
            "absolute_contribution_top_5pct_share_pct": top_share(0.05),
            "absolute_contribution_top_10pct_share_pct": top_share(0.10),
            "largest_positive_event_share_of_positive_sum_pct":
                float(pos_vals.max() / pos_total * 100) if len(pos_vals) and pos_total > 0 else np.nan,
            "largest_negative_event_share_of_negative_sum_pct":
                float(neg_vals.max() / neg_total * 100) if len(neg_vals) and neg_total > 0 else np.nan,
            "sum_positive_event_excess_pct": pos_total,
            "sum_absolute_event_excess_pct": abs_total,
            "event_excess_std_pct": float(np.std(x, ddof=1)) if n > 1 else np.nan
        })

        # Optional regime split. Descriptive only; do not infer causality.
        if "market_regime" in g.columns and (g["market_regime"].astype(str).str.strip() != "").any():
            for regime, rg in g[g["market_regime"].astype(str).str.strip() != ""].groupby("market_regime"):
                regime_rows.append({
                    **dict(zip(GROUP_KEYS, gkey)),
                    "market_regime": str(regime),
                    "matched_event_rows": int(len(rg)),
                    "unique_event_ids": int(rg["event_id"].nunique()),
                    "mean_event_excess_pct": float(rg["event_excess_pct"].mean()),
                    "positive_event_share_pct": float(100 * (rg["event_excess_pct"] > 0).mean())
                })

    # Global control reuse details.
    reuse_rows = []
    for ckey, value in global_control_map.items():
        symbol, horizon_str, control_dt = ckey.split("|", 2)
        reuse_rows.append({
            "control_observation_key": ckey,
            "symbol": symbol,
            "horizon_minutes": int(horizon_str),
            "control_datetime": control_dt,
            "event_row_references": value["event_rows"],
            "unique_event_ids": len(value["event_ids"]),
            "distinct_treatment_dates": len(value["sessions"]),
            "distinct_strategy_groups": len(value["groups"])
        })
    reuse_df = pd.DataFrame(reuse_rows)
    if not reuse_df.empty:
        reuse_df = reuse_df.sort_values(
            ["event_row_references", "unique_event_ids"], ascending=False).reset_index(drop=True)

    # Output tables.
    group_df = pd.DataFrame(group_records)
    day_detail_df = pd.DataFrame(day_detail)
    day_summary_df = pd.DataFrame(day_summary)
    control_detail_df = pd.DataFrame(control_detail)
    control_summary_df = pd.DataFrame(control_summary)
    concentration_df = pd.DataFrame(concentration_rows)
    regime_df = pd.DataFrame(regime_rows)

    write_csv(group_df, out / "alpha_robustness_group_baseline_v04.csv")
    write_csv(day_detail_df, out / "alpha_robustness_day_leaveout_v04.csv")
    write_csv(day_summary_df, out / "alpha_robustness_day_summary_v04.csv")
    write_csv(control_detail_df, out / "alpha_robustness_control_leaveout_v04.csv")
    write_csv(control_summary_df, out / "alpha_robustness_control_summary_v04.csv")
    write_csv(concentration_df, out / "alpha_robustness_event_concentration_v04.csv")
    write_csv(reuse_df, out / "alpha_robustness_control_reuse_v04.csv")
    write_csv(regime_df, out / "alpha_robustness_market_regime_v04.csv")

    source_hash_after = sha256(src)
    input_unchanged = source_hash_before == source_hash_after
    regime_available = len(regime_df) > 0
    meta = {
        "module": "alpha_moex_robustness_validation_v04_2",
        "version": VERSION,
        "status": "COMPLETED" if input_unchanged else "FAILED_INPUT_INTEGRITY",
        "input": str(src),
        "output_dir": str(out),
        "source_sha256_before": source_hash_before,
        "source_sha256_after": source_hash_after,
        "input_unchanged": input_unchanged,
        "source_rows_read": int(len(raw)),
        "unmatched_rows": unmatched_rows,
        "unmatched_reason_counts": unmatched_reason_counts,
        "matched_candidate_rows": matched_candidates,
        "matched_candidate_rule": "valid numeric treatment outcome AND valid numeric horizon AND non-empty control datetime/return lists; rows lacking any component are unmatched/incomplete, not malformed matched rows",
        "valid_matched_rows_used": int(len(df)),
        "malformed_matched_rows_skipped": malformed,
        "malformed_rate_pct": malformed_rate * 100,
        "malformed_reasons": dict(malformed_reasons),
        "groups": int(len(group_df)),
        "distinct_session_dates": int(df["session_date"].nunique()),
        "distinct_event_ids": int(df["event_id"].nunique()),
        "distinct_global_control_observation_keys": int(len(reuse_df)),
        "controls_reused_more_than_once": int((reuse_df["event_row_references"] > 1).sum()) if len(reuse_df) else 0,
        "market_regime_analysis_available": regime_available,
        "market_regime_rows": int(len(regime_df)),
        "methods": {
            "paired_event_excess": "treatment_gross_return_pct minus arithmetic mean of that row's valid_control_returns_pct; event-row weighted within each group",
            "leave_one_day_out": "drop all treatment event rows on one session_date and recompute the group mean paired excess",
            "leave_one_control_out": "remove one control observation key from every event row that references it; recalculate each affected row's mean of remaining controls; drop an event row only when no control remains",
            "event_concentration": "concentration of absolute event-level paired-excess contributions; also reports positive/negative contribution concentration",
            "control_identity": "symbol|horizon_minutes|normalized_control_datetime"
        },
        "limitations": [
            "The source is observational matched-pair data; leave-one-out checks sensitivity, not causality.",
            "Event-row weighted results may include repeated event IDs if the source contains them; duplicate counts are reported and rows are not silently deduplicated.",
            "Control keys are defined as symbol+horizon+control datetime; this assumes the same symbol/horizon identifies a control observation in the source.",
            "Overlapping forward outcome windows are not separately purged in v0.4; source does not expose a verified bar-index key for overlap-safe purging.",
            "Market-regime results are produced only if a populated market_regime/regime/market_state field exists in the input. No regime is inferred from outcomes.",
            "No fees, slippage, portfolio equity curve, position sizing, liquidity or drawdown is modeled.",
            "This audit does not select or modify any trading strategy."
        ]
    }
    (out / "alpha_robustness_meta_v04.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("ROBUSTNESS VALIDATION v0.4.2 COMPLETED")
    print(f"Source rows: {len(raw)}; matched candidates: {matched_candidates}; unmatched/incomplete: {unmatched_rows}")
    print(f"Unmatched breakdown: {unmatched_reason_counts}")
    print(f"Valid matched rows used: {len(df)}; malformed matched rows skipped: {malformed} ({malformed_rate:.3%})")
    print(f"Groups: {len(group_df)}; dates: {df['session_date'].nunique()}; unique events: {df['event_id'].nunique()}")
    print(f"Unique control keys: {len(reuse_df)}; reused >1 time: {meta['controls_reused_more_than_once']}")
    print(f"Market regime field available: {regime_available}")
    print(f"Input unchanged: {input_unchanged}")
    print(f"Output: {out}")
    if not input_unchanged:
        raise SystemExit("Input integrity check failed.")

if __name__ == "__main__":
    main()
