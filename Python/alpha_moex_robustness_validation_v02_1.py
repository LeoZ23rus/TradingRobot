#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PROJECT ALPHA — Robustness Validation v0.2.1
Two-way clustered inference by session date and reused control observation.
Parses pipe-delimited control lists within semicolon-delimited CSV rows.
Standard-library only. Reads v0.3 matched-baseline pairs; never modifies inputs.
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

VERSION = "0.2.1"
DEFAULT_INPUT = Path(
    r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01"
    r"\20251122_20261121\coverage_audit_v01\multistock_matched_baseline_v03"
)
DEFAULT_OUTPUT = Path(
    r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01"
    r"\20251122_20261121\coverage_audit_v01\robustness_validation_v02_1"
)
GROUP_FIELDS = ("symbol", "side", "confirmation_bars", "horizon_minutes", "control_pool")
REQUIRED = set(GROUP_FIELDS) | {
    "match_status", "session_date", "episode_id", "event_id",
    "treatment_gross_return_pct", "valid_control_datetimes",
    "valid_control_returns_pct", "treatment_mfe_pct", "treatment_mae_pct",
}

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def fnum(value, default=None):
    try:
        if value is None or str(value).strip() == "":
            return default
        x = float(value)
        return x if math.isfinite(x) else default
    except (TypeError, ValueError):
        return default

def split_list(value):
    """Parse pipe-delimited multi-value fields in the v0.3 source CSV.

    The CSV itself uses semicolon as its column delimiter. Within
    valid_control_datetimes / valid_control_returns_pct, values use '|'.
    """
    if value is None or str(value).strip() == "":
        return []
    return [x.strip() for x in str(value).split("|") if x.strip()]

def bh_adjust(p_values):
    """Benjamini-Hochberg adjusted q-values, preserving input order."""
    n = len(p_values)
    if n == 0:
        return []
    order = sorted(range(n), key=lambda i: (1.0 if p_values[i] is None else p_values[i], i))
    q = [None] * n
    running = 1.0
    for rank_pos in range(n - 1, -1, -1):
        idx = order[rank_pos]
        p = p_values[idx]
        if p is None:
            q[idx] = None
            continue
        rank = rank_pos + 1
        running = min(running, p * n / rank)
        q[idx] = min(1.0, running)
    return q

class Accumulator:
    """Event-weighted mean with pair contributions for two-way cluster sandwich."""
    def __init__(self):
        self.n = 0
        self.sum_excess = 0.0
        self.beats = 0
        self.sum_treatment = 0.0
        self.sum_control = 0.0
        self.sum_mfe = 0.0
        self.n_mfe = 0
        self.sum_mae = 0.0
        self.n_mae = 0
        self.date_scores = defaultdict(float)
        self.control_scores = defaultdict(float)
        self.intersection_scores = defaultdict(float)
        self.month = defaultdict(lambda: [0, 0.0, 0, 0.0])
        self.pair_rows = 0

    def add(self, date, month, treatment, controls, mfe, mae):
        k = len(controls)
        if k == 0:
            return False
        control_mean = sum(v for _, v in controls) / k
        excess = treatment - control_mean
        self.n += 1
        self.pair_rows += k
        self.sum_excess += excess
        self.beats += int(excess > 0)
        self.sum_treatment += treatment
        self.sum_control += control_mean
        if mfe is not None:
            self.sum_mfe += mfe
            self.n_mfe += 1
        if mae is not None:
            self.sum_mae += mae
            self.n_mae += 1
        self.date_scores[date] += excess
        m = self.month[month]
        m[0] += 1
        m[1] += excess
        m[2] += int(excess > 0)
        m[3] += treatment - control_mean
        for control_dt, control_return in controls:
            control_key = control_dt
            contribution = (treatment - control_return) / k
            self.control_scores[control_key] += contribution
            self.intersection_scores[(date, control_key)] += contribution
        return True

    def stats(self):
        n = self.n
        if n == 0:
            return {
                "matched_observations": 0, "mean_event_excess_pct": None,
                "two_way_cluster_se_pct": None, "ci95_low_pct": None,
                "ci95_high_pct": None, "two_way_cluster_z": None,
                "two_way_cluster_p_value": None, "date_cluster_se_pct": None,
                "control_cluster_se_pct": None, "date_clusters": len(self.date_scores),
                "control_clusters": len(self.control_scores),
                "date_control_intersections": len(self.intersection_scores),
                "treatment_beats_control_pct": None, "mean_treatment_gross_pct": None,
                "mean_control_gross_pct": None, "mean_mfe_pct": None, "mean_mae_pct": None,
                "variance_clamped_to_zero": False,
            }
        date_ss = sum(v * v for v in self.date_scores.values())
        control_ss = sum(v * v for v in self.control_scores.values())
        intersection_ss = sum(v * v for v in self.intersection_scores.values())
        gd, gc, gi = len(self.date_scores), len(self.control_scores), len(self.intersection_scores)
        # Cameron-Gelbach-Miller two-way cluster variance with finite-cluster corrections.
        date_component = date_ss * (gd / (gd - 1)) if gd > 1 else float("nan")
        control_component = control_ss * (gc / (gc - 1)) if gc > 1 else float("nan")
        intersection_component = intersection_ss * (gi / (gi - 1)) if gi > 1 else 0.0
        if not math.isfinite(date_component) or not math.isfinite(control_component):
            variance_sum = float("nan")
        else:
            variance_sum = date_component + control_component - intersection_component
        clamped = math.isfinite(variance_sum) and variance_sum < 0
        if clamped:
            variance_sum = 0.0
        se = math.sqrt(variance_sum) / n if math.isfinite(variance_sum) else None
        mean = self.sum_excess / n
        z = mean / se if se is not None and se > 0 else None
        p = math.erfc(abs(z) / math.sqrt(2.0)) if z is not None else None
        # One-way standard errors are diagnostics, not the primary inference.
        dvar = date_component / (n * n) if math.isfinite(date_component) else float("nan")
        cvar = control_component / (n * n) if math.isfinite(control_component) else float("nan")
        return {
            "matched_observations": n,
            "mean_event_excess_pct": mean,
            "two_way_cluster_se_pct": se,
            "ci95_low_pct": mean - 1.96 * se if se is not None else None,
            "ci95_high_pct": mean + 1.96 * se if se is not None else None,
            "two_way_cluster_z": z,
            "two_way_cluster_p_value": p,
            "date_cluster_se_pct": math.sqrt(dvar) if dvar >= 0 and math.isfinite(dvar) else None,
            "control_cluster_se_pct": math.sqrt(cvar) if cvar >= 0 and math.isfinite(cvar) else None,
            "date_clusters": gd,
            "control_clusters": gc,
            "date_control_intersections": gi,
            "treatment_beats_control_pct": 100.0 * self.beats / n,
            "mean_treatment_gross_pct": self.sum_treatment / n,
            "mean_control_gross_pct": self.sum_control / n,
            "mean_mfe_pct": self.sum_mfe / self.n_mfe if self.n_mfe else None,
            "mean_mae_pct": self.sum_mae / self.n_mae if self.n_mae else None,
            "variance_clamped_to_zero": clamped,
        }

def fmt(x, digits=8):
    return "" if x is None else f"{x:.{digits}f}"

def write_csv(path, fieldnames, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";", extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow(row)

def load_source(source_path, cutoff_date):
    accum = {}
    audits = {}
    monthly = []
    all_dates = set()
    rows_read = matched_rows = unmatched_rows = malformed = 0
    malformed_reasons = defaultdict(int)
    with source_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))
        for row in reader:
            rows_read += 1
            key = tuple(row.get(k, "") for k in GROUP_FIELDS)
            audit = audits.setdefault(key, {"all_pair_rows": 0, "matched_rows": 0, "unmatched_rows": 0, "valid_excess_rows": 0, "episodes": set(), "malformed_rows": 0})
            audit["all_pair_rows"] += 1
            ep = row.get("episode_id", "")
            if ep:
                audit["episodes"].add(ep)
            status = (row.get("match_status") or "").strip().upper()
            if status != "MATCHED":
                unmatched_rows += 1
                audit["unmatched_rows"] += 1
                continue
            matched_rows += 1
            audit["matched_rows"] += 1
            date = (row.get("session_date") or "").strip()
            treatment = fnum(row.get("treatment_gross_return_pct"))
            control_dates = split_list(row.get("valid_control_datetimes"))
            control_returns_raw = split_list(row.get("valid_control_returns_pct"))
            reason = None
            if not date:
                reason = "missing_session_date"
            elif treatment is None:
                reason = "invalid_treatment_return"
            elif not control_dates:
                reason = "missing_control_datetime"
            elif not control_returns_raw:
                reason = "missing_control_return"
            elif len(control_dates) != len(control_returns_raw):
                reason = "control_date_return_count_mismatch"
            declared_valid = row.get("valid_controls_count", "")
            if reason is None and str(declared_valid).strip():
                try:
                    if int(float(declared_valid)) != len(control_dates):
                        reason = "valid_controls_count_mismatch"
                except (TypeError, ValueError):
                    reason = "invalid_valid_controls_count"
            controls = []
            if reason is None:
                for dt, ret in zip(control_dates, control_returns_raw):
                    value = fnum(ret)
                    if value is None:
                        reason = "invalid_control_return"
                        break
                    controls.append((dt, value))
            if reason is not None or not controls:
                malformed += 1
                malformed_reasons[reason or "empty_control_pairs"] += 1
                audit["malformed_rows"] += 1
                continue
            # Use the calendar month of the session date; preserve source date text.
            month = date[:7]
            all_dates.add(date)
            mfe = fnum(row.get("treatment_mfe_pct"))
            mae = fnum(row.get("treatment_mae_pct"))
            for period in ("ALL", "TRAIN" if cutoff_date and date < cutoff_date else "TEST"):
                akey = (key, period)
                acc = accum.setdefault(akey, Accumulator())
                acc.add(date, month, treatment, controls, mfe, mae)
            audit["valid_excess_rows"] += 1
    return accum, audits, rows_read, matched_rows, unmatched_rows, malformed, sorted(all_dates), dict(malformed_reasons)

def main():
    ap = argparse.ArgumentParser(description="PROJECT ALPHA two-way cluster robustness validation v0.2.1")
    ap.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    ap.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    ap.add_argument("--round-trip-cost-pct", type=float, default=0.0,
                    help="Scenario cost in percentage points; default 0.0 (gross-only)")
    ap.add_argument("--train-fraction", type=float, default=0.70)
    args = ap.parse_args()
    if not 0.5 <= args.train_fraction <= 0.9:
        raise SystemExit("--train-fraction must be between 0.5 and 0.9")
    if args.round_trip_cost_pct < 0:
        raise SystemExit("--round-trip-cost-pct cannot be negative")
    source = args.input_dir / "alpha_matched_baseline_pairs_v03.csv"
    source_meta = args.input_dir / "alpha_matched_baseline_meta_v03.json"
    if not source.exists() or not source_meta.exists():
        raise SystemExit(f"Required input not found: {source} (and source meta)")
    before = sha256_file(source)
    dates = set()
    # First lightweight pass determines a chronological global holdout boundary.
    with source.open("r", encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f, delimiter=";")
        if "session_date" not in (r.fieldnames or []):
            raise SystemExit("session_date column is missing")
        for row in r:
            if (row.get("match_status") or "").strip().upper() == "MATCHED":
                d = (row.get("session_date") or "").strip()
                if d:
                    dates.add(d)
    sorted_dates = sorted(dates)
    if len(sorted_dates) < 20:
        raise SystemExit("Not enough distinct matched session dates for temporal holdout")
    split_idx = min(len(sorted_dates) - 1, max(1, int(len(sorted_dates) * args.train_fraction)))
    cutoff = sorted_dates[split_idx]
    accum, audits, rows_read, matched_rows, unmatched_rows, malformed, used_dates, malformed_reasons = load_source(source, cutoff)
    # Fail closed: do not publish analytical outputs if parsing still drops an
    # unexpectedly large share of matched rows.
    malformed_rate = malformed / matched_rows if matched_rows else 1.0
    if malformed_rate > 0.01:
        raise SystemExit(
            f"SAFETY STOP: {malformed:,}/{matched_rows:,} matched rows are malformed "
            f"({malformed_rate:.2%}, limit 1.00%). No analysis outputs written. "
            f"Reasons: {malformed_reasons}"
        )
    source_hash_after = sha256_file(source)
    if before != source_hash_after:
        raise RuntimeError("Input pairs file changed during analysis")

    # Build primary full-sample results, then BH-adjust the two-way clustered p-values.
    primary = []
    primary_keys = []
    monthly_rows = []
    temporal_rows = []
    cost_rows = []
    for key in sorted(audits):
        acc = accum.get((key, "ALL"), Accumulator())
        st = acc.stats()
        row = dict(zip(GROUP_FIELDS, key))
        row.update(st)
        primary.append(row)
        primary_keys.append(key)
        for period in ("TRAIN", "TEST"):
            ps = accum.get((key, period), Accumulator()).stats()
            tr = dict(zip(GROUP_FIELDS, key))
            tr["period"] = period
            tr["holdout_cutoff_date"] = cutoff
            tr.update(ps)
            temporal_rows.append(tr)
        for month, m in sorted(acc.month.items()):
            mr = dict(zip(GROUP_FIELDS, key))
            mr.update({
                "month": month, "matched_observations": m[0],
                "mean_excess_pct": m[1] / m[0],
                "beat_control_pct": 100.0 * m[2] / m[0],
            })
            monthly_rows.append(mr)
        mean = st["mean_event_excess_pct"]
        cost_row = dict(zip(GROUP_FIELDS, key))
        cost_row.update({
            "matched_observations": st["matched_observations"],
            "gross_mean_excess_pct": fmt(mean),
            "assumed_round_trip_cost_pct": fmt(args.round_trip_cost_pct),
            "scenario_net_mean_excess_pct": fmt(mean - args.round_trip_cost_pct) if mean is not None else "",
            "gross_positive_event_pct": fmt(st["treatment_beats_control_pct"], 4),
            "scenario_mean_excess_positive": (mean - args.round_trip_cost_pct) > 0 if mean is not None else "",
        })
        cost_rows.append(cost_row)
    pvals = [r["two_way_cluster_p_value"] for r in primary]
    qvals = bh_adjust(pvals)
    for r, q in zip(primary, qvals):
        r["bh_fdr_q_value"] = q
    # Temporal holdout p-values corrected separately across the test-period family.
    test_indices = [i for i, r in enumerate(temporal_rows) if r["period"] == "TEST"]
    test_q = bh_adjust([temporal_rows[i].get("two_way_cluster_p_value") for i in test_indices])
    for i, q in zip(test_indices, test_q):
        temporal_rows[i]["bh_fdr_q_value_test_family"] = q
    for r in temporal_rows:
        r.setdefault("bh_fdr_q_value_test_family", "")

    audit_rows = []
    for key in sorted(audits):
        a = audits[key]
        ar = dict(zip(GROUP_FIELDS, key))
        ar.update({
            "all_pair_rows": a["all_pair_rows"], "matched_rows": a["matched_rows"],
            "unmatched_rows": a["unmatched_rows"], "valid_excess_rows": a["valid_excess_rows"],
            "unique_episodes": len(a["episodes"]), "malformed_rows": a["malformed_rows"],
            "match_pct_of_pair_rows": 100.0 * a["matched_rows"] / a["all_pair_rows"] if a["all_pair_rows"] else 0.0,
        })
        audit_rows.append(ar)

    out = args.output_dir
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "alpha_robustness_twocluster_v02_1.csv",
              list(GROUP_FIELDS) + ["matched_observations","mean_event_excess_pct","two_way_cluster_se_pct","ci95_low_pct","ci95_high_pct","two_way_cluster_z","two_way_cluster_p_value","bh_fdr_q_value","date_cluster_se_pct","control_cluster_se_pct","date_clusters","control_clusters","date_control_intersections","treatment_beats_control_pct","mean_treatment_gross_pct","mean_control_gross_pct","mean_mfe_pct","mean_mae_pct","variance_clamped_to_zero"], primary)
    write_csv(out / "alpha_robustness_temporal_holdout_v02_1.csv",
              list(GROUP_FIELDS) + ["period","holdout_cutoff_date","matched_observations","mean_event_excess_pct","two_way_cluster_se_pct","ci95_low_pct","ci95_high_pct","two_way_cluster_z","two_way_cluster_p_value","bh_fdr_q_value_test_family","date_clusters","control_clusters","date_control_intersections","treatment_beats_control_pct"], temporal_rows)
    write_csv(out / "alpha_robustness_monthly_v02_1.csv",
              list(GROUP_FIELDS) + ["month","matched_observations","mean_excess_pct","beat_control_pct"], monthly_rows)
    write_csv(out / "alpha_robustness_cost_scenarios_v02_1.csv",
              list(GROUP_FIELDS) + ["matched_observations","gross_mean_excess_pct","assumed_round_trip_cost_pct","scenario_net_mean_excess_pct","gross_positive_event_pct","scenario_mean_excess_positive"], cost_rows)
    write_csv(out / "alpha_robustness_group_audit_v02_1.csv",
              list(GROUP_FIELDS) + ["all_pair_rows","matched_rows","unmatched_rows","valid_excess_rows","unique_episodes","malformed_rows","match_pct_of_pair_rows"], audit_rows)

    source_info = {}
    try:
        source_info = json.loads(source_meta.read_text(encoding="utf-8-sig"))
    except Exception:
        source_info = {"warning": "Source meta could not be parsed"}
    meta = {
        "module": "alpha_moex_robustness_validation_v02_1",
        "version": VERSION,
        "source_pairs": str(source.resolve()),
        "source_meta": str(source_meta.resolve()),
        "source_pairs_sha256_before": before,
        "source_pairs_sha256_after": source_hash_after,
        "source_pairs_unchanged": before == source_hash_after,
        "rows_read": rows_read,
        "matched_rows_in_source": matched_rows,
        "unmatched_rows_in_source": unmatched_rows,
        "valid_matched_rows_used": sum(a["valid_excess_rows"] for a in audits.values()),
        "malformed_matched_rows_skipped": malformed,
        "malformed_reason_counts": malformed_reasons,
        "malformed_rate_of_matched_rows": malformed_rate,
        "control_list_delimiter": "|",
        "control_list_semantics": "pipe-delimited parallel lists; one date/return pair per selected valid control",
        "groups": len(primary),
        "distinct_matched_session_dates": len(used_dates),
        "train_fraction": args.train_fraction,
        "holdout_cutoff_date": cutoff,
        "holdout_rule": "chronological global session-date split; dates before cutoff=TRAIN, cutoff and later=TEST",
        "inference": "two-way cluster-robust sandwich variance by session_date and symbol|valid_control_datetime; date×control intersection subtracted; finite-cluster corrections; normal-reference p-values and 95% CI",
        "multiple_testing": "Benjamini-Hochberg FDR across 300 full-sample groups; separate BH family for TEST-period groups",
        "cost_assumptions_pct": {"round_trip_scenario_cost": args.round_trip_cost_pct},
        "source_meta_summary": source_info.get("source_meta_summary", source_info.get("summary", {})),
        "limitations": [
            "Two-way clustering addresses session-date and reused control-observation dependence, but not every possible dependence from overlapping event episodes or strategy variants.",
            "The two-way cluster sandwich uses a normal reference distribution; inference can be unstable for small cluster counts or near-zero/negative variance estimates.",
            "Temporal holdout is a descriptive chronological split, not a fully untouched external market period; parameters were not trained here.",
            "Monthly median is intentionally not reported in v0.2 because the streaming accumulator does not retain event-level values.",
            "Costs are user-supplied scenario assumptions, not verified broker tariffs or reconstructed fills.",
            "Matched comparisons are observational and do not establish causal effects or live trading profitability.",
            "No portfolio equity curve, position sizing, concurrency, funding, liquidity impact or strategy drawdown is inferred.",
            "Symbols are reported separately; no ALL_SYMBOLS aggregate is added."
        ],
        "status": "COMPLETED_WITH_AUDIT" if malformed == 0 else "COMPLETED_WITH_LOW_RATE_SKIPS",
    }
    (out / "alpha_robustness_meta_v02_1.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("ROBUSTNESS VALIDATION v0.2.1 COMPLETED")
    print(f"Rows read: {rows_read}; matched source rows: {matched_rows}; unmatched: {unmatched_rows}")
    print(f"Valid matched rows used: {meta['valid_matched_rows_used']}; malformed matched rows skipped: {malformed}")
    print(f"Groups: {len(primary)}; distinct matched dates: {len(used_dates)}; TEST cutoff: {cutoff}")
    print(f"Input unchanged: {before == source_hash_after}")
    print(f"Output: {out.resolve()}")

if __name__ == "__main__":
    main()
