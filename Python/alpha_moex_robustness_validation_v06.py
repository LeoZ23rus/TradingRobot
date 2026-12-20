#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PROJECT ALPHA — Robustness Validation v0.6
Exact M5-bar overlap purge + two-way cluster inference by treatment session date
and reused historical control observation.

Reads:
  1) matched_baseline_pairs_v03.csv
  2) per-symbol M5 CSV files in --m5-dir
  3) session-aware M5 overlay CSV

No source file is modified. Outputs are written to a new directory.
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

VERSION = "0.6"
GROUP_KEYS = ["symbol", "side", "confirmation_bars", "horizon_minutes", "control_pool"]
CONTINUOUS_PHASES = {
    "MORNING_CONTINUOUS_TRADING",
    "MAIN_CONTINUOUS_TRADING",
    "EVENING_CONTINUOUS_TRADING",
}
COMPLETE_QUALITY = "COMPLETE_M1_5_OF_5"

PAIR_REQUIRED = [
    "event_id", "episode_id", "symbol", "side", "confirmation_bars",
    "session_date", "session_phase", "horizon_bars", "horizon_minutes",
    "control_pool", "valid_control_datetimes", "valid_control_returns_pct",
    "valid_controls_count", "treatment_entry_datetime", "treatment_exit_datetime",
    "treatment_gross_return_pct", "match_status",
]
M5_REQUIRED = ["datetime", "symbol", "open", "close", "bar_quality"]
OVERLAY_REQUIRED = [
    "datetime", "symbol", "session_date", "session_type",
    "session_phase", "bar_quality", "decision_eligible",
]

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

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

def text(value: Any) -> str:
    return "" if value is None else str(value).strip()

def parse_dt(value: Any) -> pd.Timestamp | None:
    try:
        x = pd.to_datetime(text(value), errors="coerce")
        if pd.isna(x):
            return None
        return pd.Timestamp(x)
    except Exception:
        return None

def fmt_dt(value: Any) -> str:
    x = parse_dt(value)
    return x.strftime("%Y-%m-%d %H:%M:%S") if x is not None else ""

def split_pipe(value: Any) -> list[str]:
    s = text(value)
    if not s or s.lower() in {"nan", "none", "null", "na", "n/a", "<na>", "nat"}:
        return []
    return [v.strip() for v in s.split("|") if v.strip()]

def bh_adjust(pvalues):
    n = len(pvalues)
    order = sorted(range(n), key=lambda i: (1.0 if pvalues[i] is None else pvalues[i], i))
    q = [None] * n
    running = 1.0
    for pos in range(n - 1, -1, -1):
        i = order[pos]
        p = pvalues[i]
        if p is None or not math.isfinite(float(p)):
            q[i] = None
            continue
        running = min(running, float(p) * n / (pos + 1))
        q[i] = min(1.0, running)
    return q

def cluster_stats(rows):
    """
    Reproduces v0.2.1 two-way CGM structure:
    treatment session_date x control observation key.
    Control score uses pair contribution (treatment-control_return)/k.
    """
    n = len(rows)
    if not n:
        return {
            "matched_observations": 0, "mean_event_excess_pct": None,
            "two_way_cluster_se_pct": None, "ci95_low_pct": None, "ci95_high_pct": None,
            "two_way_cluster_z": None, "two_way_cluster_p_value": None,
            "date_cluster_se_pct": None, "control_cluster_se_pct": None,
            "date_clusters": 0, "control_clusters": 0, "date_control_intersections": 0,
            "variance_clamped_to_zero": False,
        }
    date_scores = defaultdict(float)
    control_scores = defaultdict(float)
    intersection_scores = defaultdict(float)
    total_excess = 0.0
    for r in rows:
        treatment = r["treatment"]
        controls = r["controls"]
        k = len(controls)
        excess = treatment - sum(v for _, v in controls) / k
        total_excess += excess
        date = r["session_date"]
        date_scores[date] += excess
        for control_dt, control_return in controls:
            # Within one strategy group, symbol+horizon are fixed, but include them
            # in the key to preserve an unambiguous identity in the output method.
            ckey = f'{r["symbol"]}|{r["horizon_minutes"]}|{control_dt}'
            contribution = (treatment - control_return) / k
            control_scores[ckey] += contribution
            intersection_scores[(date, ckey)] += contribution

    date_ss = sum(v * v for v in date_scores.values())
    control_ss = sum(v * v for v in control_scores.values())
    intersection_ss = sum(v * v for v in intersection_scores.values())
    gd, gc, gi = len(date_scores), len(control_scores), len(intersection_scores)

    date_component = date_ss * gd / (gd - 1) if gd > 1 else float("nan")
    control_component = control_ss * gc / (gc - 1) if gc > 1 else float("nan")
    intersection_component = intersection_ss * gi / (gi - 1) if gi > 1 else 0.0

    if not math.isfinite(date_component) or not math.isfinite(control_component):
        variance = float("nan")
    else:
        variance = date_component + control_component - intersection_component

    clamped = math.isfinite(variance) and variance < 0
    if clamped:
        variance = 0.0
    se = math.sqrt(variance) / n if math.isfinite(variance) else None
    mean = total_excess / n
    z = mean / se if se is not None and se > 0 else None
    p = math.erfc(abs(z) / math.sqrt(2.0)) if z is not None else None
    dse = math.sqrt(date_component) / n if math.isfinite(date_component) and date_component >= 0 else None
    cse = math.sqrt(control_component) / n if math.isfinite(control_component) and control_component >= 0 else None
    return {
        "matched_observations": n,
        "mean_event_excess_pct": mean,
        "two_way_cluster_se_pct": se,
        "ci95_low_pct": mean - 1.96 * se if se is not None else None,
        "ci95_high_pct": mean + 1.96 * se if se is not None else None,
        "two_way_cluster_z": z,
        "two_way_cluster_p_value": p,
        "date_cluster_se_pct": dse,
        "control_cluster_se_pct": cse,
        "date_clusters": gd,
        "control_clusters": gc,
        "date_control_intersections": gi,
        "variance_clamped_to_zero": clamped,
    }

def write_csv(df: pd.DataFrame, path: Path):
    df.to_csv(path, sep=";", index=False, encoding="utf-8-sig", float_format="%.10f")

def load_m5_index(m5_dir: Path, overlay_path: Path, symbols: set[str]):
    if not overlay_path.exists():
        raise FileNotFoundError(f"Session-aware overlay not found: {overlay_path}")
    overlay_header = pd.read_csv(overlay_path, sep=";", encoding="utf-8-sig", nrows=0).columns.tolist()
    missing = [c for c in OVERLAY_REQUIRED if c not in overlay_header]
    if missing:
        raise ValueError(f"Overlay is missing columns: {missing}")
    overlay = pd.read_csv(
        overlay_path, sep=";", encoding="utf-8-sig",
        usecols=OVERLAY_REQUIRED, dtype=str, keep_default_na=False, low_memory=False
    )
    overlay["symbol"] = overlay["symbol"].str.upper()
    overlay["datetime"] = overlay["datetime"].str.strip()
    if overlay.duplicated(["symbol", "datetime"]).any():
        dup = int(overlay.duplicated(["symbol", "datetime"]).sum())
        raise ValueError(f"Overlay has {dup} duplicate symbol/datetime keys.")

    index_map = {}
    timeline_map = {}
    m5_stats = {}
    m5_hashes = {}
    overlay_by_symbol = {s: overlay[overlay["symbol"] == s].copy() for s in symbols}

    for symbol in sorted(symbols):
        path = m5_dir / f"{symbol}_m5.csv"
        if not path.exists():
            raise FileNotFoundError(f"M5 file missing for {symbol}: {path}")
        m5_hashes[symbol] = sha256(path)
        header = pd.read_csv(path, sep=";", encoding="utf-8-sig", nrows=0).columns.tolist()
        missing = [c for c in M5_REQUIRED if c not in header]
        if missing:
            raise ValueError(f"{path.name} missing M5 columns: {missing}")
        m5 = pd.read_csv(
            path, sep=";", encoding="utf-8-sig", usecols=M5_REQUIRED,
            dtype=str, keep_default_na=False, low_memory=False
        )
        m5["symbol"] = m5["symbol"].str.upper()
        m5["datetime"] = m5["datetime"].str.strip()
        if m5.duplicated(["symbol", "datetime"]).any():
            raise ValueError(f"{symbol} M5 contains duplicate symbol/datetime rows.")

        ov = overlay_by_symbol[symbol]
        merged = m5.merge(
            ov, on=["symbol", "datetime"], how="left",
            suffixes=("_m5", "_overlay"), validate="one_to_one", indicator=True
        )
        overlay_missing = int((merged["_merge"] != "both").sum())
        merged = merged.drop(columns=["_merge"])
        merged["dt_parsed"] = pd.to_datetime(merged["datetime"], errors="coerce")
        merged = merged.sort_values("dt_parsed", kind="mergesort").reset_index(drop=True)

        # Overlay has bar_quality; M5 has bar_quality_m5.
        merged["bar_quality_final"] = merged["bar_quality_overlay"].where(
            merged["bar_quality_overlay"].astype(str).str.strip() != "",
            merged["bar_quality_m5"]
        )
        if "bar_quality_m5" in merged and "bar_quality_overlay" in merged:
            merged["bar_quality_mismatch"] = (
                (merged["bar_quality_m5"].astype(str).str.strip() != "") &
                (merged["bar_quality_overlay"].astype(str).str.strip() != "") &
                (merged["bar_quality_m5"].astype(str) != merged["bar_quality_overlay"].astype(str))
            )
        else:
            merged["bar_quality_mismatch"] = False

        # Keep the complete raw sequence within each session date + phase, including
        # ineligible bars. This ensures a missing/incomplete bar cannot be skipped
        # when counting the exact forward bar span.
        for (session_date, phase), sub in merged.groupby(
            ["session_date", "session_phase"], sort=False, dropna=False
        ):
            sub = sub.sort_values("dt_parsed", kind="mergesort")
            timeline_key = (symbol, str(session_date), str(phase))
            bars = []
            for pos, r in enumerate(sub.itertuples(index=False)):
                dt_s = text(getattr(r, "datetime"))
                dt_obj = parse_dt(dt_s)
                bar = {
                    "symbol": symbol,
                    "datetime": dt_s,
                    "dt": dt_obj,
                    "session_date": str(session_date),
                    "session_type": text(getattr(r, "session_type")),
                    "session_phase": str(phase),
                    "decision_eligible": text(getattr(r, "decision_eligible")),
                    "bar_quality": text(getattr(r, "bar_quality_final")),
                    "bar_quality_mismatch": bool(getattr(r, "bar_quality_mismatch")),
                    "open": num(getattr(r, "open")),
                    "close": num(getattr(r, "close")),
                    "bar_index": pos,
                }
                bars.append(bar)
                index_map[(symbol, dt_s)] = (timeline_key, pos)
            timeline_map[timeline_key] = bars

        m5_stats[symbol] = {
            "m5_rows": int(len(m5)),
            "overlay_rows_for_symbol": int(len(ov)),
            "overlay_missing_m5_rows": overlay_missing,
            "bar_quality_mismatch_rows": int(merged["bar_quality_mismatch"].sum()),
            "duplicate_m5_rows": 0,
        }
        print(f"Loaded M5 index {symbol}: {len(m5):,} bars; overlay misses={overlay_missing:,}",
              flush=True)

    return index_map, timeline_map, m5_stats, m5_hashes, sha256(overlay_path)

def map_exact_window(row, index_map, timeline_map, return_tolerance):
    symbol = row["symbol"]
    entry_s = row["entry_datetime"]
    exit_s = row["exit_datetime"]
    if not entry_s:
        return {"status": "MISSING_ENTRY_DATETIME"}
    if not exit_s:
        return {"status": "MISSING_EXIT_DATETIME"}
    entry_ref = index_map.get((symbol, entry_s))
    exit_ref = index_map.get((symbol, exit_s))
    if entry_ref is None:
        return {"status": "ENTRY_M5_BAR_NOT_FOUND"}
    if exit_ref is None:
        return {"status": "EXIT_M5_BAR_NOT_FOUND"}
    entry_timeline, entry_pos = entry_ref
    exit_timeline, exit_pos = exit_ref
    if entry_timeline != exit_timeline:
        return {"status": "ENTRY_EXIT_DATE_OR_PHASE_MISMATCH"}
    timeline = timeline_map[entry_timeline]
    if exit_pos < entry_pos:
        return {"status": "EXIT_BEFORE_ENTRY"}
    window = timeline[entry_pos:exit_pos + 1]
    if len(window) != row["horizon_bars"]:
        return {
            "status": "WRONG_FORWARD_BAR_COUNT",
            "entry_bar_index": entry_pos,
            "exit_bar_index": exit_pos,
            "observed_window_bars": len(window),
        }
    prev_dt = None
    for b in window:
        if b["dt"] is None:
            return {"status": "INVALID_BAR_DATETIME"}
        if b["session_date"] != row["session_date"]:
            return {"status": "SESSION_DATE_MISMATCH"}
        if b["session_phase"] != row["session_phase"]:
            return {"status": "SESSION_PHASE_MISMATCH"}
        if b["session_type"] != "STANDARD_EXTENDED":
            return {"status": "NON_STANDARD_SESSION"}
        if b["session_phase"] not in CONTINUOUS_PHASES:
            return {"status": "NON_CONTINUOUS_PHASE"}
        if b["decision_eligible"].upper() != "Y":
            return {"status": "BAR_NOT_DECISION_ELIGIBLE"}
        if b["bar_quality"] != COMPLETE_QUALITY:
            return {"status": "INCOMPLETE_M5_BAR"}
        if b["bar_quality_mismatch"]:
            return {"status": "M5_OVERLAY_QUALITY_MISMATCH"}
        if prev_dt is not None and b["dt"] - prev_dt != pd.Timedelta(minutes=5):
            return {"status": "NON_CONTIGUOUS_FIVE_MINUTE_BARS"}
        prev_dt = b["dt"]

    entry_open = window[0]["open"]
    exit_close = window[-1]["close"]
    if entry_open is None or exit_close is None or entry_open <= 0:
        return {"status": "INVALID_ENTRY_OR_EXIT_PRICE"}
    price_return = (exit_close / entry_open - 1.0) * 100.0
    side_return = price_return if row["side"] == "LONG" else -price_return
    return_diff = side_return - row["treatment"]
    if abs(return_diff) > return_tolerance:
        return {
            "status": "TREATMENT_RETURN_RECONCILIATION_MISMATCH",
            "entry_bar_index": entry_pos,
            "exit_bar_index": exit_pos,
            "observed_window_bars": len(window),
            "recomputed_treatment_return_pct": side_return,
            "treatment_return_difference_pct": return_diff,
        }
    return {
        "status": "VALID",
        "timeline_key": entry_timeline,
        "entry_bar_index": entry_pos,
        "exit_bar_index": exit_pos,
        "observed_window_bars": len(window),
        "entry_open": entry_open,
        "exit_close": exit_close,
        "recomputed_treatment_return_pct": side_return,
        "treatment_return_difference_pct": return_diff,
    }

def main():
    ap = argparse.ArgumentParser(description="PROJECT ALPHA Robustness Validation v0.6")
    ap.add_argument("--pairs", required=True, help="Matched baseline pairs v03 CSV")
    ap.add_argument("--m5-dir", required=True, help="Folder with SYMBOL_m5.csv files")
    ap.add_argument("--overlay", required=True, help="Session-aware M5 overlay CSV")
    ap.add_argument("--output-dir", required=True, help="New v0.6 result folder")
    ap.add_argument("--max-malformed-rate", type=float, default=0.01)
    ap.add_argument("--return-tolerance", type=float, default=0.00001,
                    help="Maximum absolute treatment return reconciliation difference, percentage points")
    args = ap.parse_args()

    pairs_path = Path(args.pairs)
    m5_dir = Path(args.m5_dir)
    overlay_path = Path(args.overlay)
    out = Path(args.output_dir)
    if not pairs_path.exists():
        raise FileNotFoundError(pairs_path)
    if not m5_dir.exists():
        raise FileNotFoundError(m5_dir)
    if not overlay_path.exists():
        raise FileNotFoundError(overlay_path)
    if args.return_tolerance <= 0:
        raise ValueError("--return-tolerance must be positive")

    out.mkdir(parents=True, exist_ok=True)
    pair_hash_before = sha256(pairs_path)

    # Select only source columns required to reproduce matched excess and exact windows.
    pair_header = pd.read_csv(pairs_path, sep=";", encoding="utf-8-sig", nrows=0).columns.tolist()
    missing = [c for c in PAIR_REQUIRED if c not in pair_header]
    if missing:
        raise ValueError(f"Pairs CSV missing required fields: {missing}")
    pairs = pd.read_csv(
        pairs_path, sep=";", encoding="utf-8-sig",
        usecols=PAIR_REQUIRED, dtype=str, keep_default_na=False, low_memory=False
    )
    pairs["match_status"] = pairs["match_status"].str.strip().str.upper()
    matched = pairs[pairs["match_status"] == "MATCHED"].copy()
    matched_candidates = len(matched)
    unmatched = len(pairs) - matched_candidates
    print(f"Pairs loaded: {len(pairs):,}; matched rows: {matched_candidates:,}; unmatched: {unmatched:,}",
          flush=True)

    # Parse matched pairs with itertuples.
    records = []
    malformed = Counter()
    cols = list(matched.columns)
    pos = {c: i for i, c in enumerate(cols)}
    get = lambda tup, name: tup[pos[name]]
    print(f"Parsing matched outcomes and exact timestamps: 0/{matched_candidates}", flush=True)
    for i, tup in enumerate(matched.itertuples(index=False, name=None), start=1):
        if i % 50000 == 0 or i == matched_candidates:
            print(f"Parsing matched outcomes and exact timestamps: {i}/{matched_candidates}", flush=True)
        event_id = text(get(tup, "event_id"))
        episode_id = text(get(tup, "episode_id"))
        symbol = text(get(tup, "symbol")).upper()
        side = text(get(tup, "side")).upper()
        confirmation = text(get(tup, "confirmation_bars"))
        session_date = text(get(tup, "session_date"))[:10]
        phase = text(get(tup, "session_phase"))
        horizon_bars_v = num(get(tup, "horizon_bars"))
        horizon_min_v = num(get(tup, "horizon_minutes"))
        treatment = num(get(tup, "treatment_gross_return_pct"))
        entry_s = fmt_dt(get(tup, "treatment_entry_datetime"))
        exit_s = fmt_dt(get(tup, "treatment_exit_datetime"))
        pool = text(get(tup, "control_pool"))
        dts = split_pipe(get(tup, "valid_control_datetimes"))
        vals = split_pipe(get(tup, "valid_control_returns_pct"))
        declared = num(get(tup, "valid_controls_count"))

        if not all([event_id, symbol, side, confirmation, session_date, phase, pool]):
            malformed["missing_group_or_event_key"] += 1
            continue
        if horizon_bars_v is None or horizon_min_v is None or treatment is None:
            malformed["invalid_horizon_or_treatment"] += 1
            continue
        if not entry_s or not exit_s:
            malformed["missing_treatment_entry_or_exit_datetime"] += 1
            continue
        if not dts or len(dts) != len(vals):
            malformed["control_datetime_return_count_mismatch"] += 1
            continue
        if declared is not None and int(declared) != len(dts):
            malformed["valid_controls_count_mismatch"] += 1
            continue
        controls = []
        bad = False
        for dt_s, ret_s in zip(dts, vals):
            dt = fmt_dt(dt_s)
            rv = num(ret_s)
            if not dt:
                malformed["invalid_control_datetime"] += 1
                bad = True
                break
            if rv is None:
                malformed["invalid_control_return"] += 1
                bad = True
                break
            controls.append((dt, float(rv)))
        if bad:
            continue
        if len(set(dt for dt, _ in controls)) != len(controls):
            malformed["duplicate_control_datetime_in_row"] += 1
            continue
        if horizon_bars_v <= 0 or horizon_min_v <= 0:
            malformed["nonpositive_horizon"] += 1
            continue
        records.append({
            "event_id": event_id,
            "episode_id": episode_id or event_id,
            "symbol": symbol,
            "side": side,
            "confirmation_bars": confirmation,
            "session_date": session_date,
            "session_phase": phase,
            "horizon_bars": int(round(horizon_bars_v)),
            "horizon_minutes": int(round(horizon_min_v)),
            "control_pool": pool,
            "treatment": float(treatment),
            "entry_datetime": entry_s,
            "exit_datetime": exit_s,
            "controls": controls,
            "event_excess": float(treatment - np.mean([v for _, v in controls])),
        })

    malformed_n = sum(malformed.values())
    malformed_rate = malformed_n / max(matched_candidates, 1)
    if malformed_rate > args.max_malformed_rate:
        raise RuntimeError(
            f"FAIL CLOSED: malformed matched {malformed_n}/{matched_candidates} "
            f"({malformed_rate:.3%}) > {args.max_malformed_rate:.3%}; reasons={dict(malformed)}"
        )
    if not records:
        raise RuntimeError("No valid matched pairs survived parsing.")
    print(f"Valid matched parsed: {len(records):,}; malformed: {malformed_n:,}", flush=True)

    symbols = {r["symbol"] for r in records}
    index_map, timeline_map, m5_stats, m5_hashes, overlay_hash_before = load_m5_index(
        m5_dir, overlay_path, symbols
    )

    # Exact M5 map for every matched row.
    mapping_rows = []
    valid_mapped = []
    mapping_counts = Counter()
    for i, r in enumerate(records, start=1):
        if i % 50000 == 0 or i == len(records):
            print(f"Mapping exact M5 entry/exit windows: {i}/{len(records)}", flush=True)
        mapped = map_exact_window(r, index_map, timeline_map, args.return_tolerance)
        status = mapped["status"]
        mapping_counts[(r["symbol"], r["horizon_minutes"], status)] += 1
        outrow = {
            "event_id": r["event_id"], "episode_id": r["episode_id"],
            "symbol": r["symbol"], "side": r["side"],
            "confirmation_bars": r["confirmation_bars"],
            "session_date": r["session_date"], "session_phase": r["session_phase"],
            "horizon_minutes": r["horizon_minutes"], "control_pool": r["control_pool"],
            "entry_datetime": r["entry_datetime"], "exit_datetime": r["exit_datetime"],
            "mapping_status": status,
            "entry_bar_index": mapped.get("entry_bar_index", ""),
            "exit_bar_index": mapped.get("exit_bar_index", ""),
            "observed_window_bars": mapped.get("observed_window_bars", ""),
            "recomputed_treatment_return_pct": mapped.get("recomputed_treatment_return_pct", ""),
            "treatment_return_difference_pct": mapped.get("treatment_return_difference_pct", ""),
        }
        mapping_rows.append(outrow)
        if status == "VALID":
            r2 = dict(r)
            r2.update({
                "timeline_key": mapped["timeline_key"],
                "entry_bar_index": int(mapped["entry_bar_index"]),
                "exit_bar_index": int(mapped["exit_bar_index"]),
            })
            valid_mapped.append(r2)

    # Exact non-overlap purge on discrete M5 bar indices.
    # Intervals are closed on bar indices: [entry_bar_index, exit_bar_index].
    purge_selected = []
    purge_summary_rows = []
    group_list = list(pd.DataFrame(valid_mapped).groupby(GROUP_KEYS, sort=False, dropna=False))
    print(f"Applying exact M5 overlap purge: 0/{len(group_list)} groups", flush=True)
    for group_no, (gkey, gdf) in enumerate(group_list, start=1):
        if group_no % 10 == 0 or group_no == len(group_list):
            print(f"Applying exact M5 overlap purge: {group_no}/{len(group_list)} groups", flush=True)
        rows = gdf.to_dict("records")
        rows.sort(key=lambda r: (
            r["session_date"], r["session_phase"],
            r["entry_bar_index"], r["exit_bar_index"], r["event_id"]
        ))
        last_end_by_timeline = {}
        kept = []
        for r in rows:
            timeline = (r["symbol"], r["session_date"], r["session_phase"])
            last_end = last_end_by_timeline.get(timeline)
            if last_end is None or r["entry_bar_index"] > last_end:
                kept.append(r)
                last_end_by_timeline[timeline] = r["exit_bar_index"]
        for r in kept:
            purge_selected.append(r)
        purge_summary_rows.append({
            **dict(zip(GROUP_KEYS, gkey)),
            "exactly_mapped_events": len(rows),
            "retained_nonoverlap_events": len(kept),
            "overlapping_events_purged": len(rows) - len(kept),
            "retention_pct_of_mapped": 100.0 * len(kept) / len(rows) if rows else np.nan,
            "mean_event_excess_before_purge_pct": float(np.mean([r["event_excess"] for r in rows])) if rows else np.nan,
            "mean_event_excess_after_purge_pct": float(np.mean([r["event_excess"] for r in kept])) if kept else np.nan,
        })

    # Baseline and exact non-overlap two-way cluster inference.
    baseline_groups = defaultdict(list)
    exact_groups = defaultdict(list)
    for r in records:
        baseline_groups[tuple(r[k] for k in GROUP_KEYS)].append(r)
    for r in purge_selected:
        exact_groups[tuple(r[k] for k in GROUP_KEYS)].append(r)

    all_keys = sorted(baseline_groups.keys())
    baseline_stats = []
    exact_stats = []
    for key in all_keys:
        bs = cluster_stats(baseline_groups[key])
        es = cluster_stats(exact_groups.get(key, []))
        baseline_stats.append({**dict(zip(GROUP_KEYS, key)), **bs})
        exact_stats.append({**dict(zip(GROUP_KEYS, key)), **es})

    bq = bh_adjust([r["two_way_cluster_p_value"] for r in baseline_stats])
    eq = bh_adjust([r["two_way_cluster_p_value"] for r in exact_stats])
    for r, q in zip(baseline_stats, bq):
        r["bh_fdr_q_value"] = q
        r["positive_after_0_05pct_cost"] = (
            r["mean_event_excess_pct"] is not None and r["mean_event_excess_pct"] > 0.05
        )
    for r, q in zip(exact_stats, eq):
        r["bh_fdr_q_value"] = q
        r["positive_after_0_05pct_cost"] = (
            r["mean_event_excess_pct"] is not None and r["mean_event_excess_pct"] > 0.05
        )

    # Cross-group dependency inventory by control key and episode.
    control_group_use = defaultdict(lambda: {"rows": 0, "events": set(), "groups": set(), "dates": set()})
    episode_group_use = defaultdict(lambda: {"rows": 0, "groups": set(), "dates": set(), "symbols": set()})
    for r in records:
        group_text = "|".join(str(r[k]) for k in GROUP_KEYS)
        for dt, _ in r["controls"]:
            key = f'{r["symbol"]}|{r["horizon_minutes"]}|{dt}'
            a = control_group_use[key]
            a["rows"] += 1
            a["events"].add(r["event_id"])
            a["groups"].add(group_text)
            a["dates"].add(r["session_date"])
        a = episode_group_use[r["episode_id"]]
        a["rows"] += 1
        a["groups"].add(group_text)
        a["dates"].add(r["session_date"])
        a["symbols"].add(r["symbol"])

    cross_control_rows = []
    for key, a in control_group_use.items():
        sym, hor, dt = key.split("|", 2)
        cross_control_rows.append({
            "control_key": key, "symbol": sym, "horizon_minutes": int(hor),
            "control_datetime": dt, "matched_pair_rows_referencing_control": a["rows"],
            "distinct_treatment_event_ids": len(a["events"]),
            "distinct_strategy_groups": len(a["groups"]),
            "distinct_treatment_dates": len(a["dates"])
        })
    cross_control_df = pd.DataFrame(cross_control_rows)
    if len(cross_control_df):
        cross_control_df = cross_control_df.sort_values(
            ["distinct_strategy_groups", "distinct_treatment_event_ids",
             "matched_pair_rows_referencing_control"], ascending=False
        ).reset_index(drop=True)

    episode_rows = []
    for ep, a in episode_group_use.items():
        episode_rows.append({
            "episode_id": ep, "pair_rows": a["rows"],
            "distinct_strategy_groups": len(a["groups"]),
            "distinct_treatment_dates": len(a["dates"]),
            "symbols": "|".join(sorted(a["symbols"]))
        })
    episode_df = pd.DataFrame(episode_rows)

    # Mapping summaries by symbol/horizon/status and compact exceptions table.
    mapping_df = pd.DataFrame(mapping_rows)
    mapping_summary = mapping_df.groupby(
        ["symbol", "horizon_minutes", "mapping_status"], dropna=False
    ).size().rename("rows").reset_index()
    mapping_exceptions = mapping_df[mapping_df["mapping_status"] != "VALID"].copy()

    # Exact bar validation summary.
    bars_summary_rows = []
    for (symbol, horizon), g in mapping_df.groupby(["symbol", "horizon_minutes"]):
        n = len(g)
        valid_n = int((g["mapping_status"] == "VALID").sum())
        bars_summary_rows.append({
            "symbol": symbol, "horizon_minutes": int(horizon),
            "matched_rows": n, "exactly_mapped_rows": valid_n,
            "mapping_failure_rows": n - valid_n,
            "exact_mapping_coverage_pct": 100 * valid_n / n if n else np.nan,
        })
    bars_summary = pd.DataFrame(bars_summary_rows)

    baseline_df = pd.DataFrame(baseline_stats)
    exact_df = pd.DataFrame(exact_stats)
    purge_df = pd.DataFrame(purge_summary_rows)
    comparison = baseline_df[GROUP_KEYS + [
        "matched_observations", "mean_event_excess_pct", "two_way_cluster_se_pct",
        "two_way_cluster_p_value", "bh_fdr_q_value", "date_clusters",
        "control_clusters", "date_control_intersections"
    ]].merge(
        exact_df[GROUP_KEYS + [
            "matched_observations", "mean_event_excess_pct", "two_way_cluster_se_pct",
            "two_way_cluster_p_value", "bh_fdr_q_value", "date_clusters",
            "control_clusters", "date_control_intersections"
        ]],
        on=GROUP_KEYS, how="left", suffixes=("_baseline", "_exact_nonoverlap")
    ).merge(purge_df[GROUP_KEYS + [
        "exactly_mapped_events", "retained_nonoverlap_events",
        "overlapping_events_purged", "retention_pct_of_mapped"
    ]], on=GROUP_KEYS, how="left")
    comparison["baseline_positive_after_cost_0_05pct"] = (
        pd.to_numeric(comparison["mean_event_excess_pct_baseline"], errors="coerce") > 0.05
    )
    comparison["exact_nonoverlap_positive_after_cost_0_05pct"] = (
        pd.to_numeric(comparison["mean_event_excess_pct_exact_nonoverlap"], errors="coerce") > 0.05
    )

    pair_hash_after = sha256(pairs_path)
    overlay_hash_after = sha256(overlay_path)
    m5_hashes_after = {s: sha256(m5_dir / f"{s}_m5.csv") for s in m5_hashes}
    inputs_unchanged = (
        pair_hash_before == pair_hash_after and
        overlay_hash_before == overlay_hash_after and
        m5_hashes == m5_hashes_after
    )

    # Write outputs. Row-level mapping file is available for exact audit.
    write_csv(mapping_df, out / "alpha_robustness_exact_bar_mapping_audit_v06.csv")
    write_csv(mapping_summary, out / "alpha_robustness_exact_bar_mapping_summary_v06.csv")
    write_csv(mapping_exceptions, out / "alpha_robustness_exact_bar_mapping_exceptions_v06.csv")
    write_csv(bars_summary, out / "alpha_robustness_exact_bar_coverage_v06.csv")
    write_csv(purge_df, out / "alpha_robustness_exact_overlap_purge_summary_v06.csv")
    write_csv(pd.DataFrame([{
        **{k: r[k] for k in GROUP_KEYS},
        "event_id": r["event_id"], "episode_id": r["episode_id"],
        "session_date": r["session_date"], "session_phase": r["session_phase"],
        "entry_datetime": r["entry_datetime"], "exit_datetime": r["exit_datetime"],
        "entry_bar_index": r["entry_bar_index"], "exit_bar_index": r["exit_bar_index"],
        "event_excess_pct": r["event_excess"],
        "valid_control_keys": "|".join(
            f'{r["symbol"]}|{r["horizon_minutes"]}|{dt}' for dt, _ in r["controls"]
        )
    } for r in purge_selected]), out / "alpha_robustness_exact_overlap_selected_events_v06.csv")
    write_csv(baseline_df, out / "alpha_robustness_cluster_inference_baseline_v06.csv")
    write_csv(exact_df, out / "alpha_robustness_cluster_inference_exact_nonoverlap_v06.csv")
    write_csv(cross_control_df, out / "alpha_robustness_cross_group_control_reuse_v06.csv")
    write_csv(episode_df, out / "alpha_robustness_episode_cross_group_reuse_v06.csv")
    write_csv(comparison, out / "alpha_robustness_variant_comparison_v06.csv")

    def q_sig(df):
        if df.empty:
            return 0
        q = pd.to_numeric(df["bh_fdr_q_value"], errors="coerce")
        return int((q < 0.05).sum())

    meta = {
        "module": "alpha_moex_robustness_validation_v06",
        "version": VERSION,
        "status": "COMPLETED" if inputs_unchanged else "FAILED_INPUT_INTEGRITY",
        "pairs_path": str(pairs_path),
        "m5_dir": str(m5_dir),
        "overlay_path": str(overlay_path),
        "output_dir": str(out),
        "input_hashes_unchanged": inputs_unchanged,
        "pairs_sha256_before": pair_hash_before,
        "pairs_sha256_after": pair_hash_after,
        "overlay_sha256_before": overlay_hash_before,
        "overlay_sha256_after": overlay_hash_after,
        "m5_sha256_before": m5_hashes,
        "m5_sha256_after": m5_hashes_after,
        "m5_load_stats": m5_stats,
        "pairs_rows_read": int(len(pairs)),
        "matched_status_rows": int(matched_candidates),
        "unmatched_rows": int(unmatched),
        "valid_matched_rows_used": int(len(records)),
        "malformed_matched_rows": int(malformed_n),
        "malformed_rate_pct": malformed_rate * 100,
        "malformed_reasons": dict(malformed),
        "groups": int(len(baseline_df)),
        "distinct_session_dates": int(len(set(r["session_date"] for r in records))),
        "distinct_event_ids": int(len(set(r["event_id"] for r in records))),
        "exact_m5_mapping_valid_rows": int(len(valid_mapped)),
        "exact_m5_mapping_failure_rows": int(len(records) - len(valid_mapped)),
        "exact_m5_mapping_coverage_pct": 100 * len(valid_mapped) / len(records),
        "exact_nonoverlap_retained_rows": int(len(purge_selected)),
        "exact_overlap_purged_rows": int(len(valid_mapped) - len(purge_selected)),
        "exact_nonoverlap_retention_of_matched_pct": 100 * len(purge_selected) / len(records),
        "baseline_groups_bh_q_lt_0_05": q_sig(baseline_df),
        "exact_nonoverlap_groups_bh_q_lt_0_05": q_sig(exact_df),
        "cluster_method": "Cameron-Gelbach-Miller two-way cluster sandwich by treatment session_date and reused control observation key; event row contribution is treatment minus mean control; each control score receives (treatment-control_return)/k; date×control intersection subtracted; finite-cluster correction and normal-reference p-values.",
        "bh_method": "Benjamini-Hochberg across 300 strategy groups, separately for baseline and exact non-overlap group families.",
        "exact_bar_mapping_method": "Map stored treatment_entry_datetime and treatment_exit_datetime onto exact (symbol, datetime) rows in M5 CSV joined one-to-one to Session-Aware overlay; require same session date/phase, STANDARD_EXTENDED continuous phase, decision_eligible=Y, COMPLETE_M1_5_OF_5, five-minute adjacency, exact horizon_bars span, and side-adjusted OPEN-to-CLOSE return reconciliation.",
        "overlap_purge_method": "Within each strategy group, sort exact index intervals by session date/phase/entry bar index; greedily retain a window only if entry_bar_index > previous retained exit_bar_index in that session phase. Windows are closed on bar indices.",
        "limitations": [
            "This uses stored treatment entry/exit timestamps and validates them against raw M5+overlay; it does not independently rebuild WATCH episodes or matching decisions.",
            "Two-way cluster inference follows the v0.2.1 date/control contribution structure. It does not add episode clustering within a group; episode_id and cross-group reuse are separately audited.",
            "BH correction is performed separately for baseline and exact-purged 300-group families. Dependence across strategies may remain.",
            "Control clusters use keys symbol|horizon_minutes|control_datetime; controls can be reused across groups, and per-group variance does not model covariance between separate group-level hypothesis tests.",
            "Exact overlap purge is treatment-window overlap within each strategy group. It does not purge overlaps among historical control outcome windows.",
            "Greedy earliest-start purge is deterministic but is not a maximum-weight/maximum-event interval scheduling optimizer.",
            "Normal-reference p-values may be approximate with few clusters; no wild cluster bootstrap is included.",
            "No transaction costs, real fill simulation, liquidity impact, portfolio sizing, equity curve or drawdown are modeled.",
            "This analysis does not select or modify trading rules."
        ]
    }
    (out / "alpha_robustness_meta_v06.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("ROBUSTNESS VALIDATION v0.6 COMPLETED")
    print(f"Pairs rows: {len(pairs)}; matched status rows: {matched_candidates}; unmatched: {unmatched}")
    print(f"Valid matched parsed: {len(records)}; malformed: {malformed_n} ({malformed_rate:.3%})")
    print(f"Groups: {len(baseline_df)}; exact M5 mapped: {len(valid_mapped)}; mapping failures: {len(records)-len(valid_mapped)}")
    print(f"Exact non-overlap retained: {len(purge_selected)}; purged: {len(valid_mapped)-len(purge_selected)}")
    print(f"BH q<0.05 baseline: {meta['baseline_groups_bh_q_lt_0_05']}; exact non-overlap: {meta['exact_nonoverlap_groups_bh_q_lt_0_05']}")
    print(f"Inputs unchanged: {inputs_unchanged}")
    print(f"Output: {out}")
    if not inputs_unchanged:
        raise SystemExit("Input integrity check failed.")

if __name__ == "__main__":
    main()
