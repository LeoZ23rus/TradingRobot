#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PROJECT ALPHA — Robustness Validation v0.7
Episode-aware inference using:
  * three-way CRVE: session_date × control_key × episode_id
  * shared episode-cluster bootstrap across strategy groups
  * BH, Holm and Bonferroni corrections
  * exact M5 overlap sample from v0.6 mapping audit

This is research-only. It does not modify input files or trading rules.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

VERSION = "0.7"
GROUP_KEYS = ["symbol", "side", "confirmation_bars", "horizon_minutes", "control_pool"]
PAIR_KEY = [
    "event_id", "episode_id", "symbol", "side", "confirmation_bars",
    "session_date", "session_phase", "horizon_minutes", "control_pool"
]
PAIR_COLUMNS = PAIR_KEY + [
    "valid_control_datetimes", "valid_control_returns_pct", "valid_controls_count",
    "treatment_gross_return_pct", "match_status"
]
MAP_COLUMNS = PAIR_KEY + [
    "mapping_status", "entry_bar_index", "exit_bar_index",
    "entry_datetime", "exit_datetime"
]

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def text(v: Any) -> str:
    return "" if v is None else str(v).strip()

def num(v: Any) -> float | None:
    s = text(v)
    if not s or s.lower() in {"nan", "none", "null", "na", "n/a", "<na>", "nat"}:
        return None
    if "," in s and "." not in s:
        s = s.replace(",", ".")
    try:
        x = float(s)
    except Exception:
        return None
    return x if math.isfinite(x) else None

def split_pipe(v: Any) -> list[str]:
    s = text(v)
    if not s or s.lower() in {"nan", "none", "null", "na", "n/a", "<na>", "nat"}:
        return []
    return [x.strip() for x in s.split("|") if x.strip()]

def write_csv(df: pd.DataFrame, path: Path):
    df.to_csv(path, sep=";", index=False, encoding="utf-8-sig", float_format="%.10f")

def bh_adjust(pvalues):
    m = len(pvalues)
    valid = [(i, float(p)) for i, p in enumerate(pvalues)
             if p is not None and math.isfinite(float(p))]
    valid.sort(key=lambda x: x[1])
    out = [None] * m
    running = 1.0
    for rank0 in range(len(valid) - 1, -1, -1):
        idx, p = valid[rank0]
        rank = rank0 + 1
        running = min(running, p * len(valid) / rank)
        out[idx] = min(1.0, running)
    return out

def holm_adjust(pvalues):
    m = len(pvalues)
    valid = [(i, float(p)) for i, p in enumerate(pvalues)
             if p is not None and math.isfinite(float(p))]
    valid.sort(key=lambda x: x[1])
    out = [None] * m
    running = 0.0
    nvalid = len(valid)
    for rank0, (idx, p) in enumerate(valid):
        adjusted = min(1.0, (nvalid - rank0) * p)
        running = max(running, adjusted)
        out[idx] = min(1.0, running)
    return out

def bonferroni_adjust(pvalues):
    m = len([p for p in pvalues if p is not None and math.isfinite(float(p))])
    return [min(1.0, float(p) * m) if p is not None and math.isfinite(float(p)) else None
            for p in pvalues]

def sumsq_corrected(score_map):
    g = len(score_map)
    if not g:
        return None
    ss = sum(v * v for v in score_map.values())
    correction = g / (g - 1) if g > 1 else 1.0
    return ss * correction

def three_way_cluster_stats(rows):
    """
    Multiway cluster-robust variance at the event-control-link level.

    An event with k controls contributes z_ij=(T_i-C_ij)/k per link.
    Summing links within event recovers T_i-mean(C_i). The 3-way CGM
    inclusion-exclusion formula is computed for date, control, episode,
    all pairwise intersections and the triple intersection.
    """
    n = len(rows)
    if n == 0:
        return {
            "matched_observations": 0, "unique_episode_clusters": 0,
            "date_clusters": 0, "control_clusters": 0,
            "date_control_clusters": 0, "date_episode_clusters": 0,
            "control_episode_clusters": 0, "date_control_episode_clusters": 0,
            "mean_event_excess_pct": None, "two_way_date_control_se_pct": None,
            "three_way_se_pct": None, "three_way_ci95_low_pct": None,
            "three_way_ci95_high_pct": None, "three_way_z": None,
            "three_way_p_value": None, "three_way_variance_clamped": False
        }

    d_map = defaultdict(float)
    c_map = defaultdict(float)
    e_map = defaultdict(float)
    dc_map = defaultdict(float)
    de_map = defaultdict(float)
    ce_map = defaultdict(float)
    dce_map = defaultdict(float)

    total_excess = 0.0
    for r in rows:
        controls = r["controls"]
        k = len(controls)
        if k <= 0:
            continue
        event_excess = r["treatment"] - sum(v for _, v in controls) / k
        total_excess += event_excess
        d = r["session_date"]
        e = r["episode_id"]
        for cdt, creturn in controls:
            c = f'{r["symbol"]}|{r["horizon_minutes"]}|{cdt}'
            z = (r["treatment"] - creturn) / k
            d_map[d] += z
            c_map[c] += z
            e_map[e] += z
            dc_map[(d, c)] += z
            de_map[(d, e)] += z
            ce_map[(c, e)] += z
            dce_map[(d, c, e)] += z

    mean = total_excess / n
    d_term = sumsq_corrected(d_map)
    c_term = sumsq_corrected(c_map)
    e_term = sumsq_corrected(e_map)
    dc_term = sumsq_corrected(dc_map)
    de_term = sumsq_corrected(de_map)
    ce_term = sumsq_corrected(ce_map)
    dce_term = sumsq_corrected(dce_map)

    # Two-way diagnostic, consistent with date + control - date×control.
    v2 = d_term + c_term - dc_term
    # Three-way Cameron-Gelbach-Miller inclusion-exclusion.
    v3 = d_term + c_term + e_term - dc_term - de_term - ce_term + dce_term

    v2_clamped = math.isfinite(v2) and v2 < 0
    v3_clamped = math.isfinite(v3) and v3 < 0
    if v2_clamped:
        v2 = 0.0
    if v3_clamped:
        v3 = 0.0

    se2 = math.sqrt(v2) / n if v2 is not None and math.isfinite(v2) else None
    se3 = math.sqrt(v3) / n if v3 is not None and math.isfinite(v3) else None
    z3 = mean / se3 if se3 is not None and se3 > 0 else None
    p3 = math.erfc(abs(z3) / math.sqrt(2.0)) if z3 is not None else None

    return {
        "matched_observations": n,
        "unique_episode_clusters": len(e_map),
        "date_clusters": len(d_map),
        "control_clusters": len(c_map),
        "date_control_clusters": len(dc_map),
        "date_episode_clusters": len(de_map),
        "control_episode_clusters": len(ce_map),
        "date_control_episode_clusters": len(dce_map),
        "mean_event_excess_pct": mean,
        "two_way_date_control_se_pct": se2,
        "three_way_se_pct": se3,
        "three_way_ci95_low_pct": mean - 1.96 * se3 if se3 is not None else None,
        "three_way_ci95_high_pct": mean + 1.96 * se3 if se3 is not None else None,
        "three_way_z": z3,
        "three_way_p_value": p3,
        "three_way_variance_clamped": bool(v3_clamped),
        "two_way_variance_clamped": bool(v2_clamped),
        "cgm_date_component": d_term / (n * n) if d_term is not None else None,
        "cgm_control_component": c_term / (n * n) if c_term is not None else None,
        "cgm_episode_component": e_term / (n * n) if e_term is not None else None,
        "cgm_date_control_component": dc_term / (n * n) if dc_term is not None else None,
        "cgm_date_episode_component": de_term / (n * n) if de_term is not None else None,
        "cgm_control_episode_component": ce_term / (n * n) if ce_term is not None else None,
        "cgm_date_control_episode_component": dce_term / (n * n) if dce_term is not None else None,
    }

def event_bootstrap_groups(grouped_rows):
    """Pre-aggregate each group's event rows by episode for fast global bootstrap."""
    out = []
    for key, rows in grouped_rows:
        agg = defaultdict(lambda: [0.0, 0])
        for r in rows:
            agg[r["episode_id"]][0] += r["event_excess"]
            agg[r["episode_id"]][1] += 1
        out.append({
            "key": key,
            "episodes": list(agg.keys()),
            "sums": np.array([v[0] for v in agg.values()], dtype=float),
            "counts": np.array([v[1] for v in agg.values()], dtype=float),
        })
    return out

def run_episode_maxT(boot_groups, global_episode_ids, stats_rows,
                     reps=499, seed=20261123, label="baseline"):
    """
    Shared episode-cluster bootstrap across all strategy groups.
    The same episode multiplicities are used in every group in each replicate,
    preserving cross-group dependence induced by common episode_id.
    Does not jointly resample historical control keys; this is explicitly a
    complementary episode-dependence sensitivity, not a full joint bootstrap.
    """
    ep_index = {ep: i for i, ep in enumerate(global_episode_ids)}
    group_indices = []
    for g in boot_groups:
        group_indices.append(np.array([ep_index[e] for e in g["episodes"]], dtype=np.int64))

    means = np.array([r["mean_event_excess_pct"] for r in stats_rows], dtype=float)
    ses = np.array([r["three_way_se_pct"] if r["three_way_se_pct"] is not None else np.nan
                    for r in stats_rows], dtype=float)
    obs_t = np.where(np.isfinite(ses) & (ses > 0), np.abs(means / ses), np.nan)

    boot_means = np.full((reps, len(boot_groups)), np.nan, dtype=float)
    max_t = np.full(reps, np.nan, dtype=float)
    rng = np.random.default_rng(seed)

    G = len(global_episode_ids)
    for b in range(reps):
        sampled = rng.integers(0, G, size=G)
        multiplicities = np.bincount(sampled, minlength=G)
        max_this = 0.0
        have_t = False
        for j, g in enumerate(boot_groups):
            w = multiplicities[group_indices[j]].astype(float)
            denom = float(np.dot(w, g["counts"]))
            if denom <= 0:
                continue
            bm = float(np.dot(w, g["sums"]) / denom)
            boot_means[b, j] = bm
            if np.isfinite(ses[j]) and ses[j] > 0:
                tb = abs((bm - means[j]) / ses[j])
                if math.isfinite(tb):
                    have_t = True
                    if tb > max_this:
                        max_this = tb
        max_t[b] = max_this if have_t else np.nan
        if (b + 1) % 25 == 0 or b + 1 == reps:
            print(f"Episode bootstrap [{label}]: {b+1}/{reps}", flush=True)

    valid_max = max_t[np.isfinite(max_t)]
    result = []
    for j, r in enumerate(stats_rows):
        vals = boot_means[:, j]
        vals = vals[np.isfinite(vals)]
        p_raw = None
        p_maxt = None
        ci_low = ci_high = None
        if len(vals):
            ci_low, ci_high = np.quantile(vals, [0.025, 0.975]).tolist()
            if np.isfinite(obs_t[j]) and ses[j] > 0:
                tvals = np.abs((vals - means[j]) / ses[j])
                p_raw = (1 + int(np.sum(tvals >= obs_t[j]))) / (len(tvals) + 1)
                if len(valid_max):
                    p_maxt = (1 + int(np.sum(valid_max >= obs_t[j]))) / (len(valid_max) + 1)
        result.append({
            "episode_bootstrap_reps": reps,
            "episode_bootstrap_seed": seed,
            "episode_bootstrap_ci95_low_pct": ci_low,
            "episode_bootstrap_ci95_high_pct": ci_high,
            "episode_bootstrap_p_value": p_raw,
            "episode_bootstrap_shared_maxT_p_value": p_maxt,
        })
    return result

def load_matched_and_mapping(pairs_path: Path, mapping_path: Path):
    pair_header = pd.read_csv(pairs_path, sep=";", encoding="utf-8-sig", nrows=0).columns.tolist()
    map_header = pd.read_csv(mapping_path, sep=";", encoding="utf-8-sig", nrows=0).columns.tolist()
    missing_pair = [c for c in PAIR_COLUMNS if c not in pair_header]
    missing_map = [c for c in MAP_COLUMNS if c not in map_header]
    if missing_pair:
        raise ValueError(f"Pairs CSV missing columns: {missing_pair}")
    if missing_map:
        raise ValueError(f"v0.6 mapping audit missing columns: {missing_map}")

    pairs = pd.read_csv(pairs_path, sep=";", encoding="utf-8-sig",
                        usecols=PAIR_COLUMNS, dtype=str, keep_default_na=False, low_memory=False)
    pairs["match_status"] = pairs["match_status"].str.upper().str.strip()
    pairs = pairs[pairs["match_status"] == "MATCHED"].copy()

    mapping = pd.read_csv(mapping_path, sep=";", encoding="utf-8-sig",
                          usecols=MAP_COLUMNS, dtype=str, keep_default_na=False, low_memory=False)
    mapping["mapping_status"] = mapping["mapping_status"].str.upper().str.strip()

    if pairs.duplicated(PAIR_KEY).any():
        raise ValueError("Pairs contains duplicate composite keys.")
    if mapping.duplicated(PAIR_KEY).any():
        raise ValueError("M5 mapping audit contains duplicate composite keys.")

    # Match mapping audit one-to-one to source pairs, using exact composite key.
    joined = pairs.merge(mapping, on=PAIR_KEY, how="left", validate="one_to_one",
                         suffixes=("_pair", "_map"), indicator=True)
    missing_map = int((joined["_merge"] != "both").sum())
    extra_map = int(len(mapping) - int((mapping["mapping_status"] == "VALID").sum()))
    if missing_map:
        raise RuntimeError(f"{missing_map} matched source rows missing from mapping audit.")
    if (joined["mapping_status"] != "VALID").any():
        counts = joined["mapping_status"].value_counts(dropna=False).to_dict()
        raise RuntimeError(f"Mapping audit contains non-VALID matched rows: {counts}")

    # episode_id appears in the join key; validate exact integer bar indices.
    for c in ["entry_bar_index", "exit_bar_index"]:
        joined[c] = pd.to_numeric(joined[c], errors="coerce")
    invalid_index = joined[["entry_bar_index", "exit_bar_index"]].isna().any(axis=1)
    if invalid_index.any():
        raise RuntimeError(f"{int(invalid_index.sum())} VALID mapping rows have missing bar indices.")
    if (joined["exit_bar_index"] < joined["entry_bar_index"]).any():
        raise RuntimeError("Found exit_bar_index before entry_bar_index.")

    return joined, {
        "matched_source_rows": int(len(pairs)),
        "mapping_audit_rows": int(len(mapping)),
        "mapping_rows_nonvalid": extra_map,
        "matched_rows_without_mapping": missing_map,
    }

def parse_event_records(joined):
    records = []
    malformed = Counter()
    cols = list(joined.columns)
    pos = {c: i for i, c in enumerate(cols)}
    for i, tup in enumerate(joined.itertuples(index=False, name=None), start=1):
        if i % 50000 == 0 or i == len(joined):
            print(f"Parsing episode-aware matched rows: {i}/{len(joined)}", flush=True)
        get = lambda name: tup[pos[name]]
        event_id = text(get("event_id"))
        episode_id = text(get("episode_id"))
        symbol = text(get("symbol")).upper()
        side = text(get("side")).upper()
        conf = text(get("confirmation_bars"))
        session_date = text(get("session_date"))[:10]
        phase = text(get("session_phase"))
        horizon = num(get("horizon_minutes"))
        pool = text(get("control_pool"))
        treatment = num(get("treatment_gross_return_pct"))
        dts = split_pipe(get("valid_control_datetimes"))
        vals = split_pipe(get("valid_control_returns_pct"))
        declared = num(get("valid_controls_count"))
        entry_idx = num(get("entry_bar_index"))
        exit_idx = num(get("exit_bar_index"))
        entry_dt = text(get("entry_datetime"))
        exit_dt = text(get("exit_datetime"))

        if not all([event_id, episode_id, symbol, side, conf, session_date, phase, pool]):
            malformed["missing_identity"] += 1
            continue
        if horizon is None or treatment is None:
            malformed["invalid_treatment_or_horizon"] += 1
            continue
        if not dts or len(dts) != len(vals):
            malformed["control_list_mismatch"] += 1
            continue
        if declared is not None and int(declared) != len(dts):
            malformed["control_count_mismatch"] += 1
            continue
        controls = []
        bad = False
        for dt_s, val_s in zip(dts, vals):
            dt = pd.to_datetime(dt_s, errors="coerce")
            v = num(val_s)
            if pd.isna(dt) or v is None:
                malformed["invalid_control_item"] += 1
                bad = True
                break
            controls.append((pd.Timestamp(dt).strftime("%Y-%m-%d %H:%M:%S"), float(v)))
        if bad:
            continue
        if len(set(dt for dt, _ in controls)) != len(controls):
            malformed["duplicate_control_in_row"] += 1
            continue

        control_mean = float(np.mean([v for _, v in controls]))
        records.append({
            "event_id": event_id,
            "episode_id": episode_id,
            "symbol": symbol,
            "side": side,
            "confirmation_bars": conf,
            "session_date": session_date,
            "session_phase": phase,
            "horizon_minutes": int(round(horizon)),
            "control_pool": pool,
            "treatment": float(treatment),
            "controls": controls,
            "event_excess": float(treatment - control_mean),
            "entry_bar_index": int(entry_idx),
            "exit_bar_index": int(exit_idx),
            "entry_datetime": entry_dt,
            "exit_datetime": exit_dt,
        })
    return records, dict(malformed)

def exact_nonoverlap(records):
    groups = defaultdict(list)
    for r in records:
        key = tuple(r[k] for k in GROUP_KEYS)
        groups[key].append(r)
    selected = []
    summaries = []
    for gkey, rows in groups.items():
        ordered = sorted(rows, key=lambda r: (
            r["session_date"], r["session_phase"],
            r["entry_bar_index"], r["exit_bar_index"], r["event_id"]
        ))
        last_end = {}
        kept = []
        for r in ordered:
            timeline = (r["symbol"], r["session_date"], r["session_phase"])
            prev = last_end.get(timeline)
            if prev is None or r["entry_bar_index"] > prev:
                kept.append(r)
                last_end[timeline] = r["exit_bar_index"]
        selected.extend(kept)
        summaries.append({
            **dict(zip(GROUP_KEYS, gkey)),
            "baseline_rows": len(rows),
            "exact_nonoverlap_rows": len(kept),
            "purged_rows": len(rows)-len(kept),
            "retention_pct": 100.0*len(kept)/len(rows) if rows else None,
            "baseline_mean_excess_pct": float(np.mean([r["event_excess"] for r in rows])),
            "exact_nonoverlap_mean_excess_pct": float(np.mean([r["event_excess"] for r in kept])) if kept else None,
        })
    return selected, summaries

def grouped(records):
    d = defaultdict(list)
    for r in records:
        d[tuple(r[k] for k in GROUP_KEYS)].append(r)
    return sorted(d.items(), key=lambda kv: tuple(str(x) for x in kv[0]))

def inference_table(records, reps, seed, label):
    grps = grouped(records)
    stat_rows = []
    for i, (key, rows) in enumerate(grps, start=1):
        st = three_way_cluster_stats(rows)
        st.update(dict(zip(GROUP_KEYS, key)))
        st["positive_mean_excess"] = bool(st["mean_event_excess_pct"] is not None and st["mean_event_excess_pct"] > 0)
        stat_rows.append(st)
        if i % 25 == 0 or i == len(grps):
            print(f"Three-way cluster inference [{label}]: {i}/{len(grps)}", flush=True)

    p = [r["three_way_p_value"] for r in stat_rows]
    q = bh_adjust(p)
    h = holm_adjust(p)
    b = bonferroni_adjust(p)
    for r, qv, hv, bv in zip(stat_rows, q, h, b):
        r["bh_fdr_q_value"] = qv
        r["holm_fwer_adjusted_p_value"] = hv
        r["bonferroni_adjusted_p_value"] = bv
    boot_groups = event_bootstrap_groups(grps)
    episode_ids = sorted({r["episode_id"] for r in records})
    boot = run_episode_maxT(boot_groups, episode_ids, stat_rows,
                            reps=reps, seed=seed, label=label)
    for r, br in zip(stat_rows, boot):
        r.update(br)
    return pd.DataFrame(stat_rows), {
        "group_count": len(stat_rows),
        "bh_q_lt_0_05": int(pd.to_numeric(pd.DataFrame(stat_rows)["bh_fdr_q_value"], errors="coerce").lt(0.05).sum()),
        "holm_p_lt_0_05": int(pd.to_numeric(pd.DataFrame(stat_rows)["holm_fwer_adjusted_p_value"], errors="coerce").lt(0.05).sum()),
        "bonferroni_p_lt_0_05": int(pd.to_numeric(pd.DataFrame(stat_rows)["bonferroni_adjusted_p_value"], errors="coerce").lt(0.05).sum()),
        "episode_bootstrap_maxT_p_lt_0_05": int(pd.to_numeric(pd.DataFrame(stat_rows)["episode_bootstrap_shared_maxT_p_value"], errors="coerce").lt(0.05).sum()),
        "bootstrap_reps": reps,
    }

def cross_group_audits(records):
    control = defaultdict(lambda: {"rows": 0, "events": set(), "episodes": set(), "groups": set(), "dates": set()})
    episode = defaultdict(lambda: {"rows": 0, "groups": set(), "dates": set(), "symbols": set()})
    for r in records:
        gtxt = "|".join(str(r[k]) for k in GROUP_KEYS)
        for dt, _ in r["controls"]:
            key = f'{r["symbol"]}|{r["horizon_minutes"]}|{dt}'
            x = control[key]
            x["rows"] += 1
            x["events"].add(r["event_id"])
            x["episodes"].add(r["episode_id"])
            x["groups"].add(gtxt)
            x["dates"].add(r["session_date"])
        x = episode[r["episode_id"]]
        x["rows"] += 1
        x["groups"].add(gtxt)
        x["dates"].add(r["session_date"])
        x["symbols"].add(r["symbol"])

    controls = []
    for key, x in control.items():
        symbol, horizon, dt = key.split("|", 2)
        controls.append({
            "control_key": key, "symbol": symbol, "horizon_minutes": int(horizon),
            "control_datetime": dt, "matched_pair_control_links": x["rows"],
            "unique_event_ids": len(x["events"]), "unique_episodes": len(x["episodes"]),
            "strategy_groups": len(x["groups"]), "treatment_dates": len(x["dates"])
        })
    episodes = []
    for ep, x in episode.items():
        episodes.append({
            "episode_id": ep, "matched_pair_rows": x["rows"],
            "strategy_groups": len(x["groups"]), "treatment_dates": len(x["dates"]),
            "symbols": "|".join(sorted(x["symbols"]))
        })
    return pd.DataFrame(controls), pd.DataFrame(episodes)

def main():
    ap = argparse.ArgumentParser(description="PROJECT ALPHA Robustness Validation v0.7")
    ap.add_argument("--pairs", required=True, help="Matched baseline pairs v03 CSV")
    ap.add_argument("--mapping-audit", required=True, help="Exact M5 mapping audit v06 CSV")
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--bootstrap-reps", type=int, default=499)
    ap.add_argument("--seed", type=int, default=20261123)
    ap.add_argument("--max-malformed-rate", type=float, default=0.01)
    args = ap.parse_args()

    pairs_path = Path(args.pairs)
    mapping_path = Path(args.mapping_audit)
    out = Path(args.output_dir)
    if not pairs_path.exists():
        raise FileNotFoundError(pairs_path)
    if not mapping_path.exists():
        raise FileNotFoundError(mapping_path)
    if args.bootstrap_reps < 99:
        raise ValueError("--bootstrap-reps must be at least 99 for usable bootstrap resolution.")
    if not 0 <= args.max_malformed_rate < 1:
        raise ValueError("--max-malformed-rate must be in [0,1).")
    out.mkdir(parents=True, exist_ok=True)

    hashes_before = {"pairs": sha256(pairs_path), "mapping_audit": sha256(mapping_path)}
    joined, join_meta = load_matched_and_mapping(pairs_path, mapping_path)
    records, malformed = parse_event_records(joined)
    malformed_n = sum(malformed.values())
    malformed_rate = malformed_n / max(len(joined), 1)
    if malformed_rate > args.max_malformed_rate:
        raise RuntimeError(
            f"FAIL CLOSED: malformed rows {malformed_n}/{len(joined)} "
            f"({malformed_rate:.3%}) > {args.max_malformed_rate:.3%}; {malformed}"
        )
    if len(records) != len(joined):
        raise RuntimeError(f"Valid parsed rows {len(records)} do not equal matched+mapping rows {len(joined)}.")

    print(f"Valid episode-aware matched rows: {len(records):,}; malformed: {malformed_n}", flush=True)
    purged_records, purge_summary = exact_nonoverlap(records)
    print(f"Exact M5 non-overlap rows: {len(purged_records):,}; purged: {len(records)-len(purged_records):,}", flush=True)

    baseline_df, baseline_meta = inference_table(
        records, reps=args.bootstrap_reps, seed=args.seed, label="baseline"
    )
    exact_df, exact_meta = inference_table(
        purged_records, reps=args.bootstrap_reps, seed=args.seed, label="exact_nonoverlap"
    )

    control_audit, episode_audit = cross_group_audits(records)
    purge_df = pd.DataFrame(purge_summary)

    comparison_cols = GROUP_KEYS + [
        "matched_observations", "mean_event_excess_pct", "two_way_date_control_se_pct",
        "three_way_se_pct", "three_way_p_value", "bh_fdr_q_value",
        "holm_fwer_adjusted_p_value", "bonferroni_adjusted_p_value",
        "episode_bootstrap_shared_maxT_p_value"
    ]
    comparison = baseline_df[comparison_cols].merge(
        exact_df[comparison_cols], on=GROUP_KEYS, how="outer",
        suffixes=("_baseline", "_exact_nonoverlap"), validate="one_to_one"
    ).merge(purge_df, on=GROUP_KEYS, how="left", validate="one_to_one")
    comparison["baseline_positive_mean"] = pd.to_numeric(
        comparison["mean_event_excess_pct_baseline"], errors="coerce") > 0
    comparison["exact_positive_mean"] = pd.to_numeric(
        comparison["mean_event_excess_pct_exact_nonoverlap"], errors="coerce") > 0

    hashes_after = {"pairs": sha256(pairs_path), "mapping_audit": sha256(mapping_path)}
    unchanged = hashes_before == hashes_after

    write_csv(baseline_df, out / "alpha_robustness_episode_cluster_baseline_v07.csv")
    write_csv(exact_df, out / "alpha_robustness_episode_cluster_exact_nonoverlap_v07.csv")
    write_csv(comparison, out / "alpha_robustness_episode_aware_comparison_v07.csv")
    write_csv(purge_df, out / "alpha_robustness_exact_overlap_purge_audit_v07.csv")
    write_csv(control_audit, out / "alpha_robustness_control_cross_group_audit_v07.csv")
    write_csv(episode_audit, out / "alpha_robustness_episode_cross_group_audit_v07.csv")

    # Summary audit of episode nesting and within-group duplicates.
    episode_date_counts = episode_audit["treatment_dates"].value_counts().to_dict()
    episode_group_counts = episode_audit["strategy_groups"].value_counts().to_dict()
    control_group_counts = control_audit["strategy_groups"].value_counts().to_dict()
    meta = {
        "module": "alpha_moex_robustness_validation_v07",
        "version": VERSION,
        "status": "COMPLETED" if unchanged else "FAILED_INPUT_INTEGRITY",
        "pairs_path": str(pairs_path),
        "mapping_audit_path": str(mapping_path),
        "output_dir": str(out),
        "input_hashes_before": hashes_before,
        "input_hashes_after": hashes_after,
        "inputs_unchanged": unchanged,
        "join_audit": join_meta,
        "matched_rows_parsed": len(records),
        "malformed_rows": malformed_n,
        "malformed_reasons": malformed,
        "groups": int(len(baseline_df)),
        "baseline_rows": len(records),
        "exact_nonoverlap_rows": len(purged_records),
        "overlap_purged_rows": len(records)-len(purged_records),
        "overlap_retention_pct": 100.0*len(purged_records)/len(records),
        "episode_clusters_global": int(episode_audit["episode_id"].nunique()) if len(episode_audit) else 0,
        "episode_ids_with_multiple_dates": int((episode_audit["treatment_dates"] > 1).sum()) if len(episode_audit) else 0,
        "episode_group_count_distribution": {str(k): int(v) for k,v in episode_group_counts.items()},
        "control_key_count_distribution_by_strategy_groups": {str(k): int(v) for k,v in control_group_counts.items()},
        "baseline_inference": baseline_meta,
        "exact_nonoverlap_inference": exact_meta,
        "variance_method": "Three-way Cameron-Gelbach-Miller cluster sandwich on atomic event-control contributions by treatment session_date, historical control key (symbol|horizon|control_datetime), and episode_id. Contributions are (treatment-control_return)/k; inclusion-exclusion over all seven non-empty cluster subsets; finite G/(G-1) correction per subset; normal-reference p-values.",
        "multiple_testing": "BH FDR, Holm FWER and Bonferroni across 300 groups separately for baseline and exact non-overlap. Holm/Bonferroni are valid under arbitrary dependence among the 300 tests, conditional on valid marginal p-values.",
        "shared_episode_bootstrap": f"{args.bootstrap_reps} global episode-cluster resamples shared across strategy groups; reports per-group percentile CI, raw episode-bootstrap p and shared maxT-adjusted p. This captures cross-group dependence induced by shared episode_id.",
        "important_bootstrap_limit": "The shared maxT bootstrap resamples episode_id clusters globally but does not jointly resample historical control-key clusters. Treat it as episode-dependence sensitivity, not complete cross-way family-wise inference. Holm/Bonferroni on 3-way cluster p-values are also reported.",
        "limitations": [
            "Three-way CGM variance is approximate with finite cluster counts; normal-reference p-values can be poor when the number of clusters is small.",
            "The episode-bootstrap maxT distribution captures cross-group episode dependence but does not resample shared control keys jointly.",
            "Controls are already selected in source; this module does not rematch or replace control observations.",
            "Control outcome windows are not independently overlap-purged.",
            "Overlap purge repeats the v0.6 deterministic earliest-start greedy selection within strategy group using exact M5 bar indices; it is not a maximum-weight interval scheduling optimizer.",
            "Multiple-testing corrections are run separately for baseline and exact non-overlap 300-group families.",
            "No transaction costs, fill simulation, liquidity impact, portfolio sizing, equity curve or drawdown are modeled.",
            "No trading rule is selected or modified."
        ]
    }
    (out / "alpha_robustness_meta_v07.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    master_source = Path(__file__).with_name("PROJECT_ALPHA_MASTER.md")
    if master_source.exists():
        shutil.copy2(master_source, out / "PROJECT_ALPHA_MASTER.md")
    else:
        print("WARNING: PROJECT_ALPHA_MASTER.md was not found next to the script; results still completed.", flush=True)
    print("ROBUSTNESS VALIDATION v0.7 COMPLETED")
    print(f"Matched parsed: {len(records)}; malformed: {malformed_n}; groups: {len(baseline_df)}")
    print(f"Exact non-overlap rows: {len(purged_records)}; purged: {len(records)-len(purged_records)}")
    print(f"BH q<0.05: baseline={baseline_meta['bh_q_lt_0_05']}; exact={exact_meta['bh_q_lt_0_05']}")
    print(f"Holm p<0.05: baseline={baseline_meta['holm_p_lt_0_05']}; exact={exact_meta['holm_p_lt_0_05']}")
    print(f"Bonferroni p<0.05: baseline={baseline_meta['bonferroni_p_lt_0_05']}; exact={exact_meta['bonferroni_p_lt_0_05']}")
    print(f"Episode maxT p<0.05: baseline={baseline_meta['episode_bootstrap_maxT_p_lt_0_05']}; exact={exact_meta['episode_bootstrap_maxT_p_lt_0_05']}")
    print(f"Inputs unchanged: {unchanged}")
    print(f"Output: {out}")
    if not unchanged:
        raise SystemExit("Input integrity check failed.")

if __name__ == "__main__":
    main()
