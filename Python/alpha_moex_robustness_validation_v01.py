#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PROJECT ALPHA: robustness and statistical validation v0.1.

Read-only analysis of matched-baseline pairs. Standard library only.
Returns are percentage points, matching the source CSV convention.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path

VERSION = "0.1.0"
DEFAULT_INPUT = Path(
    r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01"
    r"\20251122_20261121\coverage_audit_v01\multistock_matched_baseline_v03"
)
DEFAULT_OUTPUT = Path(
    r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01"
    r"\20251122_20261121\coverage_audit_v01\robustness_validation_v01"
)
PAIR_FILE = "alpha_matched_baseline_pairs_v03.csv"
META_FILE = "alpha_matched_baseline_meta_v03.json"

GROUP_KEYS = ("symbol", "side", "confirmation_bars", "horizon_minutes", "control_pool")
NUMERIC_FIELDS = (
    "treatment_gross_return_pct", "control_mean_gross_return_pct",
    "excess_vs_control_mean_pct", "treatment_mfe_pct", "treatment_mae_pct"
)

def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()

def as_float(value):
    if value is None or value.strip() == "":
        return None
    try:
        x = float(value)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None

def percentile(values, p):
    if not values:
        return None
    xs = sorted(values)
    pos = (len(xs) - 1) * p
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return xs[lo]
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)

def mean_or_none(values):
    return statistics.fmean(values) if values else None

def fmt(x, digits=8):
    return "" if x is None else f"{x:.{digits}f}"

def bh_adjust(p_values):
    """Benjamini-Hochberg adjusted p-values; preserves None entries."""
    valid = [(i, p) for i, p in enumerate(p_values) if p is not None and math.isfinite(p)]
    valid.sort(key=lambda z: z[1])
    m = len(valid)
    adjusted = [None] * len(p_values)
    running = 1.0
    for rank_index in range(m - 1, -1, -1):
        original_index, p = valid[rank_index]
        rank = rank_index + 1
        running = min(running, p * m / rank)
        adjusted[original_index] = min(1.0, running)
    return adjusted

def read_pairs(path: Path):
    """Yield source rows without mutating or rewriting the input."""
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        required = set(GROUP_KEYS) | {
            "session_date", "match_status", "excess_vs_control_mean_pct",
            "treatment_gross_return_pct", "control_mean_gross_return_pct",
            "volatility_regime", "session_phase", "episode_id",
            "valid_control_datetimes"
        }
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))
        for row in reader:
            yield row

def parse_group(row):
    return tuple(row[k] for k in GROUP_KEYS)

def run(args):
    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    pairs_path = input_dir / PAIR_FILE
    meta_path = input_dir / META_FILE
    if not pairs_path.is_file():
        raise FileNotFoundError(pairs_path)
    if not meta_path.is_file():
        raise FileNotFoundError(meta_path)

    before_hash = sha256_file(pairs_path)
    with meta_path.open("r", encoding="utf-8") as f:
        source_meta = json.load(f)

    # Accumulate only matched rows with a usable excess return.
    monthly = defaultdict(list)
    regimes = defaultdict(list)
    daily = defaultdict(list)
    group_rows = defaultdict(list)
    counts = defaultdict(lambda: {"rows": 0, "matched": 0, "valid_excess": 0,
                                  "unmatched": 0, "episodes": set(),
                                  "control_datetime_tokens": 0})
    total_rows = 0
    matched_rows = 0
    unmatched_rows = 0

    for row in read_pairs(pairs_path):
        total_rows += 1
        key = parse_group(row)
        c = counts[key]
        c["rows"] += 1
        c["episodes"].add(row.get("episode_id", ""))
        status = (row.get("match_status") or "").strip().upper()
        if status == "MATCHED":
            matched_rows += 1
            c["matched"] += 1
        else:
            unmatched_rows += 1
            c["unmatched"] += 1
            continue

        excess = as_float(row.get("excess_vs_control_mean_pct"))
        treatment = as_float(row.get("treatment_gross_return_pct"))
        control = as_float(row.get("control_mean_gross_return_pct"))
        if excess is None:
            continue
        c["valid_excess"] += 1
        date = (row.get("session_date") or "").strip()
        if not date:
            raise ValueError("Matched row has empty session_date")
        month = date[:7]
        regime = (row.get("volatility_regime") or "UNKNOWN").strip() or "UNKNOWN"
        phase = (row.get("session_phase") or "UNKNOWN").strip() or "UNKNOWN"
        monthly[(key, month)].append(excess)
        regimes[(key, regime, phase)].append(excess)
        daily[(key, date)].append(excess)
        group_rows[key].append((date, excess, treatment, control,
                                as_float(row.get("treatment_mfe_pct")),
                                as_float(row.get("treatment_mae_pct"))))

    # Monthly report
    monthly_path = output_dir / "alpha_robustness_monthly_v01.csv"
    with monthly_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([*GROUP_KEYS, "month", "matched_observations",
                    "mean_excess_pct", "median_excess_pct", "beat_control_pct"])
        for (key, month), vals in sorted(monthly.items()):
            beats = sum(v > 0 for v in vals) / len(vals) * 100
            w.writerow([*key, month, len(vals), fmt(mean_or_none(vals)),
                        fmt(statistics.median(vals)), fmt(beats, 4)])

    # Volatility regime and session phase report
    regime_path = output_dir / "alpha_robustness_regimes_v01.csv"
    with regime_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([*GROUP_KEYS, "volatility_regime", "session_phase",
                    "matched_observations", "mean_excess_pct", "median_excess_pct",
                    "beat_control_pct"])
        for (key, regime, phase), vals in sorted(regimes.items()):
            w.writerow([*key, regime, phase, len(vals), fmt(mean_or_none(vals)),
                        fmt(statistics.median(vals)),
                        fmt(sum(v > 0 for v in vals) / len(vals) * 100, 4)])

    # Cluster bootstrap: resample whole session-date clusters (daily means).
    rng = random.Random(args.seed)
    bootstrap_rows = []
    raw_p = []
    for key in sorted(group_rows):
        date_means = [mean_or_none(vals) for (k, _), vals in daily.items() if k == key]
        date_means = [x for x in date_means if x is not None]
        n_dates = len(date_means)
        observed = mean_or_none(date_means)
        if n_dates < args.min_clusters:
            ci_low = ci_high = p_value = None
        else:
            boot = []
            null_extreme = 0
            for _ in range(args.iterations):
                sample = [date_means[rng.randrange(n_dates)] for _ in range(n_dates)]
                boot_mean = statistics.fmean(sample)
                boot.append(boot_mean)
                # Cluster sign-flip randomization test under a zero-mean null.
                null_mean = statistics.fmean(
                    x if rng.getrandbits(1) else -x for x in date_means
                )
                if abs(null_mean) >= abs(observed):
                    null_extreme += 1
            ci_low = percentile(boot, 0.025)
            ci_high = percentile(boot, 0.975)
            p_value = (null_extreme + 1) / (args.iterations + 1)
        raw_p.append(p_value)
        all_excess = [x[1] for x in group_rows[key]]
        treatments = [x[2] for x in group_rows[key] if x[2] is not None]
        controls = [x[3] for x in group_rows[key] if x[3] is not None]
        mfe = [x[4] for x in group_rows[key] if x[4] is not None]
        mae = [x[5] for x in group_rows[key] if x[5] is not None]
        bootstrap_rows.append({
            "key": key, "n": len(all_excess), "dates": n_dates,
            "mean": mean_or_none(all_excess), "daily_mean": observed,
            "ci_low": ci_low, "ci_high": ci_high, "p": p_value,
            "beat": sum(x > 0 for x in all_excess) / len(all_excess) * 100,
            "treatment_mean": mean_or_none(treatments),
            "control_mean": mean_or_none(controls),
            "mfe_mean": mean_or_none(mfe), "mae_mean": mean_or_none(mae),
        })
    bh = bh_adjust(raw_p)
    boot_path = output_dir / "alpha_robustness_cluster_bootstrap_v01.csv"
    with boot_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([*GROUP_KEYS, "matched_observations", "trading_date_clusters",
                    "mean_event_excess_pct", "mean_daily_cluster_excess_pct",
                    "bootstrap_ci95_low_pct", "bootstrap_ci95_high_pct",
                    "cluster_signflip_p_value", "bh_fdr_q_value",
                    "treatment_beats_control_pct", "mean_treatment_gross_pct",
                    "mean_control_gross_pct", "mean_mfe_pct", "mean_mae_pct"])
        for i, r in enumerate(bootstrap_rows):
            w.writerow([*r["key"], r["n"], r["dates"], fmt(r["mean"]),
                        fmt(r["daily_mean"]), fmt(r["ci_low"]), fmt(r["ci_high"]),
                        fmt(r["p"], 6), fmt(bh[i], 6), fmt(r["beat"], 4),
                        fmt(r["treatment_mean"]), fmt(r["control_mean"]),
                        fmt(r["mfe_mean"]), fmt(r["mae_mean"])])

    # Explicit cost scenarios: user inputs are percentage points per side.
    round_trip_cost = (args.commission_entry_pct + args.commission_exit_pct
                       + args.slippage_entry_pct + args.slippage_exit_pct)
    cost_path = output_dir / "alpha_robustness_cost_scenarios_v01.csv"
    with cost_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([*GROUP_KEYS, "matched_observations", "gross_mean_excess_pct",
                    "assumed_round_trip_cost_pct", "net_mean_excess_pct",
                    "gross_positive_event_pct", "net_positive_event_pct"])
        for key in sorted(group_rows):
            vals = [x[1] for x in group_rows[key]]
            net = [x - round_trip_cost for x in vals]
            w.writerow([*key, len(vals), fmt(mean_or_none(vals)),
                        fmt(round_trip_cost), fmt(mean_or_none(net)),
                        fmt(sum(x > 0 for x in vals) / len(vals) * 100, 4),
                        fmt(sum(x > 0 for x in net) / len(net) * 100, 4)])

    # Group-level audit and matched/unmatched coverage.
    audit_path = output_dir / "alpha_robustness_group_audit_v01.csv"
    with audit_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([*GROUP_KEYS, "all_pair_rows", "matched_rows",
                    "unmatched_rows", "valid_excess_rows", "unique_episodes",
                    "match_pct_of_pair_rows"])
        for key, c in sorted(counts.items()):
            w.writerow([*key, c["rows"], c["matched"], c["unmatched"],
                        c["valid_excess"], len(c["episodes"]),
                        fmt(c["matched"] / c["rows"] * 100 if c["rows"] else 0, 4)])

    after_hash = sha256_file(pairs_path)
    if before_hash != after_hash:
        raise RuntimeError("Input pairs file changed during analysis")

    run_meta = {
        "module": "alpha_moex_robustness_validation_v01",
        "version": VERSION,
        "source_pairs": str(pairs_path),
        "source_meta": str(meta_path),
        "source_pairs_sha256_before": before_hash,
        "source_pairs_sha256_after": after_hash,
        "source_pairs_unchanged": before_hash == after_hash,
        "source_meta_summary": {
            "source_rows": source_meta.get("source_rows"),
            "watch_event_variants": source_meta.get("watch_event_variants"),
            "matched_comparisons": source_meta.get("matched_comparisons"),
            "unmatched_comparisons": source_meta.get("unmatched_comparisons"),
            "selected_control_keys_reused_for_multiple_events":
                source_meta.get("selected_control_keys_reused_for_multiple_events"),
        },
        "rows_read": total_rows,
        "matched_rows": matched_rows,
        "unmatched_rows": unmatched_rows,
        "groups": len(counts),
        "bootstrap_iterations": args.iterations,
        "bootstrap_seed": args.seed,
        "minimum_clusters": args.min_clusters,
        "bootstrap_method": "session-date cluster resampling; percentile 95% CI",
        "p_value_method": "session-date cluster sign-flip randomization; Monte Carlo",
        "multiple_testing": "Benjamini-Hochberg FDR across emitted groups",
        "cost_assumptions_pct": {
            "commission_entry": args.commission_entry_pct,
            "commission_exit": args.commission_exit_pct,
            "slippage_entry": args.slippage_entry_pct,
            "slippage_exit": args.slippage_exit_pct,
            "round_trip_total": round_trip_cost,
        },
        "limitations": [
            "Matched comparisons are observational, not randomized causal estimates.",
            "Cluster resampling by session_date does not fully solve repeated-control-key dependence.",
            "The input schema exposes selected control datetimes as a delimited list; this v0.1 does not yet perform two-way clustering by control key.",
            "Costs are user-supplied scenarios, not verified broker tariffs.",
            "MFE/MAE summaries are descriptive; no portfolio equity curve or strategy drawdown is inferred.",
            "No ALL_SYMBOLS aggregate is added; symbols are reported separately to avoid double counting."
        ],
        "status": "COMPLETED"
    }
    with (output_dir / "alpha_robustness_meta_v01.json").open("w", encoding="utf-8") as f:
        json.dump(run_meta, f, ensure_ascii=False, indent=2)
    print("ROBUSTNESS VALIDATION v0.1 COMPLETED")
    print(f"Rows read: {total_rows:,}; matched: {matched_rows:,}; unmatched: {unmatched_rows:,}")
    print(f"Groups: {len(counts)}; bootstrap iterations: {args.iterations}; seed: {args.seed}")
    print(f"Input unchanged: {before_hash == after_hash}")
    print(f"Output: {output_dir}")

def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input-dir", default=str(DEFAULT_INPUT))
    p.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    p.add_argument("--iterations", type=int, default=2000)
    p.add_argument("--seed", type=int, default=20261122)
    p.add_argument("--min-clusters", type=int, default=10)
    p.add_argument("--commission-entry-pct", type=float, default=0.0)
    p.add_argument("--commission-exit-pct", type=float, default=0.0)
    p.add_argument("--slippage-entry-pct", type=float, default=0.0)
    p.add_argument("--slippage-exit-pct", type=float, default=0.0)
    return p

if __name__ == "__main__":
    args = build_parser().parse_args()
    if args.iterations < 100:
        raise SystemExit("--iterations must be >= 100")
    if args.min_clusters < 2:
        raise SystemExit("--min-clusters must be >= 2")
    for name in ("commission_entry_pct", "commission_exit_pct",
                 "slippage_entry_pct", "slippage_exit_pct"):
        if getattr(args, name) < 0:
            raise SystemExit(f"--{name.replace('_', '-')} must be >= 0")
    run(args)
