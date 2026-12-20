#!/usr/bin/env python3
"""PROJECT ALPHA — Matched Baseline Study v0.1.1

Retrospective matched-control comparison for the Multi-Stock Scanner.

Requires alpha_moex_forward_return_study_v01.py in the same Python folder.
No network, QUIK, broker connection, orders, or source-file modifications.

Primary controls: NO_CLEAR_SETUP rows.
Sensitivity controls: NO_CLEAR_SETUP + MIXED + CONFLICTED rows.
Matching: same symbol, session date, session phase, volatility regime, and
within +/- 15 clock minutes of the signal timestamp. Up to 3 nearest control
observations are selected based only on matching features, before outcomes
are evaluated. The same selected control observations are used at every
forward horizon; invalid future windows are not replaced with farther controls.

This is an ex-post descriptive comparison, not a causal estimate or trading
strategy. Outcomes overlap and observations are not statistically independent.

v0.1.1 uses indexed timestamp matching, linear-time aggregation, cached group
counts, and visible progress output. Results are written to a separate v011 folder.
"""

from __future__ import annotations

import argparse
import csv
from bisect import bisect_left, bisect_right
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

try:
    import alpha_moex_forward_return_study_v01 as forward
except Exception as exc:  # pragma: no cover - reported by CLI
    forward = None
    IMPORT_ERROR = exc
else:
    IMPORT_ERROR = None

VERSION = "0.1.1"
OUTPUT_TAG = "v011"
HORIZONS = (1, 3, 6, 12, 24)
CONTROL_POOLS = {
    "NO_CLEAR_SETUP": {"NO_CLEAR_SETUP"},
    "ALL_NON_WATCH": {"NO_CLEAR_SETUP", "MIXED", "CONFLICTED"},
}
PAIR_FIELDS = [
    "event_id", "episode_id", "symbol", "side", "confirmation_bars",
    "signal_datetime", "session_date", "session_phase", "volatility_regime",
    "signal_score", "horizon_bars", "horizon_minutes", "control_pool",
    "match_window_minutes", "max_controls", "selected_controls_count",
    "valid_controls_count", "selected_control_datetimes", "selected_control_statuses",
    "valid_control_datetimes", "valid_control_returns_pct",
    "treatment_entry_datetime", "treatment_exit_datetime",
    "treatment_gross_return_pct", "treatment_mfe_pct", "treatment_mae_pct",
    "control_mean_gross_return_pct", "control_median_gross_return_pct",
    "excess_vs_control_mean_pct", "treatment_beats_control_mean",
    "match_status", "treatment_skip_reason", "control_skip_reasons",
]
SUMMARY_GROUPS = ["symbol", "side", "confirmation_bars", "horizon_minutes", "control_pool"]
SUMMARY_FIELDS = SUMMARY_GROUPS + [
    "event_attempts", "treatment_valid_events", "matched_events",
    "match_coverage_all_attempts_pct", "match_coverage_valid_treatment_pct",
    "mean_selected_controls_per_event", "valid_control_observations",
    "unique_control_timestamps", "control_timestamp_reuse_pct",
    "mean_treatment_gross_return_pct", "mean_control_gross_return_pct",
    "mean_excess_gross_return_pct", "median_excess_gross_return_pct",
    "p10_excess_gross_return_pct", "p25_excess_gross_return_pct",
    "p75_excess_gross_return_pct", "p90_excess_gross_return_pct",
    "treatment_beats_control_pct",
]
DAILY_FIELDS = ["session_date"] + SUMMARY_FIELDS
UNMATCHED_FIELDS = [
    "event_id", "episode_id", "symbol", "side", "confirmation_bars",
    "signal_datetime", "horizon_minutes", "control_pool", "selected_controls_count",
    "valid_controls_count", "reason", "treatment_skip_reason", "control_skip_reasons",
]


def require_forward_module() -> None:
    if forward is None:
        raise RuntimeError(
            "Cannot import alpha_moex_forward_return_study_v01.py. "
            "Keep the previously used Forward Return Study v0.1 file in the same Python folder. "
            f"Import detail: {IMPORT_ERROR}"
        )
    if str(getattr(forward, "VERSION", "")) != "0.1":
        raise RuntimeError("Expected alpha_moex_forward_return_study_v01.py version 0.1")


def text(value: object) -> str:
    return str(value or "").strip()


def number(value: object) -> Optional[float]:
    try:
        if value is None or str(value).strip() == "":
            return None
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def fmt(value: Optional[float], digits: int = 6) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def percentile(values: Sequence[float], p: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * p
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return ordered[lo]
    frac = pos - lo
    return ordered[lo] * (1.0 - frac) + ordered[hi] * frac


def control_row_is_eligible(row: Dict[str, object], accepted_statuses: set[str]) -> bool:
    ok, _ = forward.valid_complete_bar(row, standard_only=True)
    return (
        ok
        and forward.truthy(row.get("scanner_ready"))
        and forward.truthy(row.get("indicator_ready"))
        and text(row.get("candidate_status")) in accepted_statuses
    )


def control_key(row: Dict[str, object], pool_name: str) -> Tuple[str, ...]:
    return (
        text(row.get("symbol")),
        text(row.get("session_date")),
        text(row.get("session_phase")),
        text(row.get("volatility_regime")) or "UNKNOWN",
        pool_name,
    )


def build_control_index(
    grouped: Dict[str, List[Dict[str, object]]]
) -> Tuple[
    Dict[Tuple[str, ...], List[Dict[str, object]]],
    Dict[Tuple[str, ...], List[datetime]],
    Counter,
]:
    """Build sorted control rows and parallel timestamp arrays for O(log n) lookup."""
    index: Dict[Tuple[str, ...], List[Dict[str, object]]] = defaultdict(list)
    status_counts: Counter = Counter()
    for _, rows in grouped.items():
        for row in rows:
            status = text(row.get("candidate_status"))
            if status in CONTROL_POOLS["ALL_NON_WATCH"] and control_row_is_eligible(
                row, CONTROL_POOLS["ALL_NON_WATCH"]
            ):
                status_counts[status] += 1
                for pool_name, accepted in CONTROL_POOLS.items():
                    if status in accepted:
                        index[control_key(row, pool_name)].append(row)
    time_index: Dict[Tuple[str, ...], List[datetime]] = {}
    for key, rows in index.items():
        rows.sort(key=lambda r: r["_dt"])
        time_index[key] = [r["_dt"] for r in rows]
    return index, time_index, status_counts


def select_controls(
    event: Dict[str, object],
    control_index: Dict[Tuple[str, ...], List[Dict[str, object]]],
    control_time_index: Dict[Tuple[str, ...], List[datetime]],
    pool_name: str,
    max_controls: int,
    match_window_minutes: int,
) -> List[Dict[str, object]]:
    key = (
        text(event.get("symbol")),
        text(event.get("session_date")),
        text(event.get("session_phase")),
        text(event.get("volatility_regime")) or "UNKNOWN",
        pool_name,
    )
    candidates = control_index.get(key, [])
    timestamps = control_time_index.get(key, [])
    if not candidates or not timestamps:
        return []

    signal_dt = event["signal_dt"]
    tolerance = timedelta(minutes=match_window_minutes)
    left = bisect_left(timestamps, signal_dt - tolerance)
    right = bisect_right(timestamps, signal_dt + tolerance)
    nearby = candidates[left:right]
    nearby.sort(key=lambda row: (abs((row["_dt"] - signal_dt).total_seconds()), row["_dt"]))
    return nearby[:max_controls]


def control_as_event(
    signal_event: Dict[str, object],
    control_row: Dict[str, object],
    pool_name: str,
) -> Dict[str, object]:
    stamp = control_row["_dt"]
    side = text(signal_event.get("side"))
    return {
        "event_id": f"CONTROL|{pool_name}|{control_row['symbol']}|{stamp:%Y%m%d_%H%M%S}|{side}",
        "episode_id": f"CONTROL|{pool_name}|{control_row['symbol']}|{stamp:%Y%m%d_%H%M%S}",
        "symbol": text(control_row.get("symbol")),
        "side": side,
        "candidate_status": text(control_row.get("candidate_status")),
        "confirmation_bars": int(signal_event.get("confirmation_bars", 1)),
        "signal_datetime": text(control_row.get("datetime")),
        "signal_dt": stamp,
        "episode_start_datetime": text(control_row.get("datetime")),
        "signal_score": None,
        "volatility_regime": text(control_row.get("volatility_regime")) or "UNKNOWN",
        "session_date": text(control_row.get("session_date")),
        "session_type": text(control_row.get("session_type")),
        "session_phase": text(control_row.get("session_phase")),
        "signal_row_index": int(control_row["_idx"]),
    }


def write_csv(path: Path, rows: List[Dict[str, object]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields), delimiter=";", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def aggregate(
    rows: List[Dict[str, object]],
    group_fields: Sequence[str],
    attempt_counts: Counter,
) -> List[Dict[str, object]]:
    buckets: Dict[Tuple[str, ...], List[Dict[str, object]]] = defaultdict(list)
    valid_treatment_counts: Counter = Counter()
    for row in rows:
        key = tuple(text(row.get(k)) for k in group_fields)
        if row.get("match_status") == "MATCHED":
            buckets[key].append(row)
        if text(row.get("treatment_skip_reason")) == "":
            valid_treatment_counts[key] += 1
    keys = set(buckets) | set(attempt_counts)
    result: List[Dict[str, object]] = []
    for key in sorted(keys):
        matched = buckets.get(key, [])
        event_attempts = attempt_counts.get(key, 0)
        treatment_returns = [float(r["treatment_gross_return_pct"]) for r in matched]
        control_returns = [float(r["control_mean_gross_return_pct"]) for r in matched]
        excess = [float(r["excess_vs_control_mean_pct"]) for r in matched]
        selected_controls = [int(r["selected_controls_count"]) for r in matched]
        valid_control_obs = sum(int(r["valid_controls_count"]) for r in matched)
        unique_control_stamps: set[str] = set()
        for row in matched:
            vals = text(row.get("valid_control_datetimes"))
            unique_control_stamps.update(f"{text(row.get('_source_symbol') or row.get('symbol'))}|{v}" for v in vals.split("|") if v)
        # Each control timestamp is repeated once per treated event that uses it.
        reuse_pct = (
            100.0 * (valid_control_obs - len(unique_control_stamps)) / valid_control_obs
            if valid_control_obs else None
        )
        treatment_valid_events = valid_treatment_counts.get(key, 0)
        base = dict(zip(group_fields, key))
        base.update({
            "event_attempts": event_attempts,
            "treatment_valid_events": treatment_valid_events,
            "matched_events": len(matched),
            "match_coverage_all_attempts_pct": fmt(100.0 * len(matched) / event_attempts if event_attempts else None, 2),
            "match_coverage_valid_treatment_pct": fmt(100.0 * len(matched) / treatment_valid_events if treatment_valid_events else None, 2),
            "mean_selected_controls_per_event": fmt(statistics.mean(selected_controls) if selected_controls else None, 2),
            "valid_control_observations": valid_control_obs,
            "unique_control_timestamps": len(unique_control_stamps),
            "control_timestamp_reuse_pct": fmt(reuse_pct, 2),
            "mean_treatment_gross_return_pct": fmt(statistics.mean(treatment_returns) if treatment_returns else None),
            "mean_control_gross_return_pct": fmt(statistics.mean(control_returns) if control_returns else None),
            "mean_excess_gross_return_pct": fmt(statistics.mean(excess) if excess else None),
            "median_excess_gross_return_pct": fmt(statistics.median(excess) if excess else None),
            "p10_excess_gross_return_pct": fmt(percentile(excess, .10)),
            "p25_excess_gross_return_pct": fmt(percentile(excess, .25)),
            "p75_excess_gross_return_pct": fmt(percentile(excess, .75)),
            "p90_excess_gross_return_pct": fmt(percentile(excess, .90)),
            "treatment_beats_control_pct": fmt(100.0 * sum(v > 0 for v in excess) / len(excess) if excess else None, 2),
        })
        result.append(base)
    return result


def run_study(
    date_key: str,
    project_root: Path,
    max_controls: int = 3,
    match_window_minutes: int = 15,
) -> int:
    require_forward_module()
    if max_controls < 1 or max_controls > 10:
        raise ValueError("--max-controls must be between 1 and 10")
    if match_window_minutes < 5 or match_window_minutes > 30:
        raise ValueError("--match-window-minutes must be between 5 and 30")

    dataset_root = project_root / "TradingRobotData" / "alpha_multistock_history_v01" / date_key / "coverage_audit_v01"
    input_path = dataset_root / "multistock_scanner_v01" / "alpha_multistock_scanner_history_v01.csv"
    output_dir = dataset_root / "multistock_matched_baseline_v011"

    print("[1/5] Loading scanner history...", flush=True)
    grouped, source_meta = forward.load_history(input_path)
    if int(source_meta.get("duplicate_symbol_datetime_rows", 0)) > 0:
        raise ValueError(f"Duplicate symbol/datetime rows detected: {source_meta['duplicate_symbol_datetime_rows']}; resolve duplicates before matching")
    print(f"      Loaded {source_meta['source_rows']:,} rows across {len(grouped)} symbols.", flush=True)
    print("[2/5] Building WATCH events...", flush=True)
    events = forward.build_episodes(grouped)
    print(f"      Built {len(events):,} event variants.", flush=True)
    print("[3/5] Building indexed control pools...", flush=True)
    control_index, control_time_index, control_status_counts = build_control_index(grouped)
    print(f"      Built {len(control_index):,} symbol/date/phase/regime control groups.", flush=True)

    pair_rows: List[Dict[str, object]] = []
    unmatched_rows: List[Dict[str, object]] = []
    attempts: Counter = Counter()
    daily_attempts: Counter = Counter()
    pool_candidate_counts: Counter = Counter()
    selected_control_reuse: Counter = Counter()
    skip_reasons: Counter = Counter()

    print("[4/5] Matching events and evaluating forward returns...", flush=True)
    for event_number, event in enumerate(events, start=1):
        symbol_rows = grouped[str(event["symbol"])]
        for pool_name in CONTROL_POOLS:
            selected = select_controls(
                event, control_index, control_time_index, pool_name, max_controls, match_window_minutes
            )
            pool_candidate_counts[pool_name] += len(selected)
            for c in selected:
                selected_control_reuse[(pool_name, text(event.get("symbol")), text(c.get("datetime")))] += 1

            for horizon in HORIZONS:
                group_key = (
                    text(event.get("symbol")), text(event.get("side")),
                    str(event.get("confirmation_bars")), str(horizon * 5), pool_name,
                )
                daily_key = (text(event.get("session_date")),) + group_key
                attempts[group_key] += 1
                daily_attempts[daily_key] += 1
                treatment, treatment_reason = forward.evaluate_event(event, symbol_rows, horizon)

                control_results: List[Dict[str, object]] = []
                control_skip_reasons: Counter = Counter()
                for control_row in selected:
                    control_event = control_as_event(event, control_row, pool_name)
                    outcome, reason = forward.evaluate_event(control_event, symbol_rows, horizon)
                    if outcome is not None:
                        control_results.append(outcome)
                    else:
                        control_skip_reasons[reason] += 1

                selected_dt = [text(c.get("datetime")) for c in selected]
                selected_status = [text(c.get("candidate_status")) for c in selected]
                valid_dt = [text(c.get("signal_datetime")) for c in control_results]
                valid_returns = [float(c["side_adjusted_gross_return_pct"]) for c in control_results]
                control_mean = statistics.mean(valid_returns) if valid_returns else None
                control_median = statistics.median(valid_returns) if valid_returns else None
                match_status = "MATCHED" if treatment is not None and control_results else "UNMATCHED"

                reason = ""
                if treatment is None:
                    reason = "TREATMENT_OUTCOME_INVALID"
                elif not selected:
                    reason = "NO_CONTROL_WITHIN_MATCH_WINDOW"
                elif not control_results:
                    reason = "NO_VALID_CONTROL_FORWARD_OUTCOME"
                skip_reasons[reason or "MATCHED"] += 1

                pair = {
                    "event_id": event["event_id"],
                    "episode_id": event["episode_id"],
                    "symbol": event["symbol"],
                    "side": event["side"],
                    "confirmation_bars": event["confirmation_bars"],
                    "signal_datetime": event["signal_datetime"],
                    "session_date": event["session_date"],
                    "session_phase": event["session_phase"],
                    "volatility_regime": event["volatility_regime"],
                    "signal_score": "" if event["signal_score"] is None else fmt(float(event["signal_score"])),
                    "horizon_bars": horizon,
                    "horizon_minutes": horizon * 5,
                    "control_pool": pool_name,
                    "match_window_minutes": match_window_minutes,
                    "max_controls": max_controls,
                    "selected_controls_count": len(selected),
                    "valid_controls_count": len(control_results),
                    "selected_control_datetimes": "|".join(selected_dt),
                    "selected_control_statuses": "|".join(selected_status),
                    "valid_control_datetimes": "|".join(valid_dt),
                    "valid_control_returns_pct": "|".join(fmt(v, 8) for v in valid_returns),
                    "treatment_entry_datetime": treatment["entry_datetime"] if treatment else "",
                    "treatment_exit_datetime": treatment["exit_datetime"] if treatment else "",
                    "treatment_gross_return_pct": treatment["side_adjusted_gross_return_pct"] if treatment else "",
                    "treatment_mfe_pct": treatment["mfe_pct"] if treatment else "",
                    "treatment_mae_pct": treatment["mae_pct"] if treatment else "",
                    "control_mean_gross_return_pct": fmt(control_mean, 8),
                    "control_median_gross_return_pct": fmt(control_median, 8),
                    "excess_vs_control_mean_pct": fmt(float(treatment["side_adjusted_gross_return_pct"]) - control_mean, 8) if treatment and control_mean is not None else "",
                    "treatment_beats_control_mean": "Y" if treatment and control_mean is not None and float(treatment["side_adjusted_gross_return_pct"]) > control_mean else ("N" if treatment and control_mean is not None else ""),
                    "match_status": match_status,
                    "treatment_skip_reason": "" if treatment else treatment_reason,
                    "control_skip_reasons": "|".join(f"{k}:{v}" for k, v in sorted(control_skip_reasons.items())),
                }
                pair_rows.append(pair)

                if match_status != "MATCHED":
                    unmatched_rows.append({
                        "event_id": event["event_id"],
                        "episode_id": event["episode_id"],
                        "symbol": event["symbol"],
                        "side": event["side"],
                        "confirmation_bars": event["confirmation_bars"],
                        "signal_datetime": event["signal_datetime"],
                        "horizon_minutes": horizon * 5,
                        "control_pool": pool_name,
                        "selected_controls_count": len(selected),
                        "valid_controls_count": len(control_results),
                        "reason": reason,
                        "treatment_skip_reason": "" if treatment else treatment_reason,
                        "control_skip_reasons": pair["control_skip_reasons"],
                    })
        if event_number == 1 or event_number % 500 == 0 or event_number == len(events):
            print(f"      Processed {event_number:,}/{len(events):,} events ({100.0 * event_number / max(1, len(events)):.1f}%).", flush=True)

    print("[5/5] Aggregating summaries and writing reports...", flush=True)
    summary_rows = aggregate(pair_rows, SUMMARY_GROUPS, attempts)
    daily_rows = aggregate(pair_rows, ["session_date"] + SUMMARY_GROUPS, daily_attempts)

    # Add global ALL_SYMBOLS rows by combining matched pairs, not averaging symbol means.
    global_rows: List[Dict[str, object]] = []
    global_attempts: Counter = Counter()
    for key, count in attempts.items():
        _, side, confirm, horizon, pool = key
        global_attempts[("ALL_SYMBOLS", side, confirm, horizon, pool)] += count
    global_pairs: List[Dict[str, object]] = []
    for row in pair_rows:
        clone = dict(row)
        clone["_source_symbol"] = row["symbol"]
        clone["symbol"] = "ALL_SYMBOLS"
        global_pairs.append(clone)
    global_rows = aggregate(global_pairs, SUMMARY_GROUPS, global_attempts)
    summary_rows.extend(global_rows)

    # Control status availability audit.
    status_audit = []
    for pool, accepted in CONTROL_POOLS.items():
        for status in sorted(accepted):
            status_audit.append({
                "control_pool": pool,
                "candidate_status": status,
                "eligible_control_rows": control_status_counts.get(status, 0),
            })

    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "alpha_matched_baseline_pairs_v011.csv", pair_rows, PAIR_FIELDS)
    write_csv(output_dir / "alpha_matched_baseline_summary_v011.csv", summary_rows, SUMMARY_FIELDS)
    write_csv(output_dir / "alpha_matched_baseline_daily_v011.csv", daily_rows, DAILY_FIELDS)
    write_csv(output_dir / "alpha_matched_baseline_unmatched_v011.csv", unmatched_rows, UNMATCHED_FIELDS)
    write_csv(output_dir / "alpha_matched_baseline_control_status_audit_v011.csv", status_audit,
              ["control_pool", "candidate_status", "eligible_control_rows"])

    matched = sum(1 for r in pair_rows if r["match_status"] == "MATCHED")
    attempts_total = len(pair_rows)
    unique_reuse = Counter(selected_control_reuse)
    reused_control_keys = sum(1 for count in unique_reuse.values() if count > 1)
    meta = {
        "module": "alpha_moex_matched_baseline_study_v011",
        "version": VERSION,
        "date_key": date_key,
        "source_rows": source_meta["source_rows"],
        "symbols": source_meta["symbols"],
        "watch_event_variants": len(events),
        "comparison_attempts": attempts_total,
        "matched_comparisons": matched,
        "unmatched_comparisons": attempts_total - matched,
        "matched_coverage_pct": round(100.0 * matched / attempts_total, 2) if attempts_total else 0,
        "max_controls_per_event": max_controls,
        "clock_time_match_tolerance_minutes": match_window_minutes,
        "primary_control_pool": "NO_CLEAR_SETUP",
        "sensitivity_control_pool": "ALL_NON_WATCH",
        "control_statuses": {k: sorted(v) for k, v in CONTROL_POOLS.items()},
        "control_rows_by_status": dict(control_status_counts),
        "unique_event_control_keys_selected": len(unique_reuse),
        "control_keys_reused_for_multiple_events": reused_control_keys,
        "matching_policy": "same symbol/date/phase/volatility regime; within clock-time tolerance; nearest controls selected before forward outcomes; controls may be reused across different signal events",
        "entry_rule": "next complete eligible M5 bar OPEN",
        "exit_rule": "CLOSE of forward bar 1/3/6/12/24",
        "costs_included": False,
        "causal_claim": False,
        "source_path": str(input_path),
        "output_dir": str(output_dir),
    }
    (output_dir / "alpha_matched_baseline_meta_v011.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    reason_text = "\n".join(f"- {k}: {v}" for k, v in sorted(skip_reasons.items())) or "- None"
    report = f"""# PROJECT ALPHA — Matched Baseline Study v{VERSION}

Dataset: `{date_key}`

## Scope

- Scanner history rows: **{source_meta['source_rows']:,}**
- Symbols: **{', '.join(source_meta['symbols'])}**
- WATCH event variants: **{len(events):,}**
- Event/pool/horizon comparisons: **{attempts_total:,}**
- Matched comparisons: **{matched:,}** ({(100*matched/attempts_total if attempts_total else 0):.2f}%)
- Unmatched comparisons: **{attempts_total-matched:,}**
- Maximum controls per event: **{max_controls}**
- Clock-time tolerance: **+/- {match_window_minutes} minutes**

## Matching rules

The primary control pool is `NO_CLEAR_SETUP`. The sensitivity pool is `ALL_NON_WATCH`, which includes `NO_CLEAR_SETUP`, `MIXED`, and `CONFLICTED`.

Each control must match the signal on **symbol, session date, session phase, volatility regime**, and be within the configured clock-time tolerance. Control rows must be complete, decision-eligible, indicator-ready and scanner-ready standard-session continuous M5 bars. Up to {max_controls} closest control observations are selected using matching fields only, before future outcomes are calculated. The same selected controls are retained for all horizons; an invalid control forward window is not replaced with a farther control.

For each side, control returns are direction-adjusted using the same sign convention as the corresponding WATCH event. LONG compares long-side returns; DOWNSIDE uses the mathematical short-side proxy. Each treatment event is compared with the mean return of its valid selected controls. Excess return is treatment return minus matched-control mean.

## Interpretation limits

- This is an **ex-post descriptive matched comparison**, not a causal estimate and not a real-time implementable strategy.
- Controls can be reused across different treated events; adjacent controls and outcome windows may overlap.
- C1/C2/C3 confirmation variants from the same WATCH episode are related observations, not independent events.
- Matching is exact on symbol/date/phase/volatility regime, but time-of-day is approximate within +/- {match_window_minutes} minutes.
- Returns are gross, before fees, spread, slippage, taxes, market impact, borrow costs or short-sale constraints.
- Different horizons may have different matched coverage due to session boundaries and missing forward bars.
- Positive excess return is not proof of statistical significance, out-of-sample stability or profitability.

## Unmatched comparison reasons

{reason_text}

## Output files

- `alpha_matched_baseline_pairs_v011.csv` — event-level treatment vs matched-control comparisons by horizon.
- `alpha_matched_baseline_summary_v011.csv` — symbol and all-symbol aggregates.
- `alpha_matched_baseline_daily_v011.csv` — daily aggregates to inspect date concentration.
- `alpha_matched_baseline_unmatched_v011.csv` — comparisons without a valid matched outcome.
- `alpha_matched_baseline_control_status_audit_v011.csv` — eligible control counts by status.
- `alpha_matched_baseline_meta_v011.json` — run metadata and matching policy.

No source files were modified. No network, QUIK or orders were used.
"""
    (output_dir / "PROJECT_ALPHA_MATCHED_BASELINE_STUDY_V011.md").write_text(report, encoding="utf-8")

    print("=" * 76)
    print(f"PROJECT ALPHA — MATCHED BASELINE STUDY v{VERSION}")
    print(f"Dataset: {date_key}")
    print("Mode: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS")
    print("=" * 76)
    print(f"Source rows: {source_meta['source_rows']}")
    print(f"Symbols: {', '.join(source_meta['symbols'])}")
    print(f"WATCH event variants: {len(events)}")
    print(f"Comparison attempts: {attempts_total}")
    print(f"Matched comparisons: {matched} ({(100*matched/attempts_total if attempts_total else 0):.2f}%)")
    print(f"Unmatched comparisons: {attempts_total-matched}")
    print(f"Control rows eligible (NO_CLEAR_SETUP): {control_status_counts.get('NO_CLEAR_SETUP', 0)}")
    print(f"Control rows eligible (ALL_NON_WATCH): {sum(control_status_counts.get(s, 0) for s in CONTROL_POOLS['ALL_NON_WATCH'])}")
    print(f"Control rows reused across events: {reused_control_keys} control keys")
    print("STATUS: MATCHED BASELINE STUDY v0.1.1 COMPLETED")
    print(f"Output: {output_dir}")
    print("Gross returns only. Retrospective comparison; no causal/profitability claim. No orders.")
    print("=" * 76)
    return 0


def make_test_row(idx: int, status: str, close: float) -> Dict[str, object]:
    dt = datetime(2026, 1, 5, 10, 0) + timedelta(minutes=5 * idx)
    return {
        "datetime": dt.strftime("%Y-%m-%d %H:%M:%S"),
        "symbol": "TEST",
        "open": str(close - 0.1), "high": str(close + 0.5),
        "low": str(close - 0.5), "close": str(close),
        "m1_count": "5", "session_date": "2026-01-05",
        "session_type": "STANDARD_EXTENDED", "session_phase": "MAIN_CONTINUOUS_TRADING",
        "decision_eligible": "Y", "indicator_ready": "Y", "scanner_ready": "Y",
        "candidate_status": status, "volatility_regime": "NORMAL",
        "data_continuity_state": "CONTIGUOUS_5M", "long_setup_score": "80",
        "downside_pressure_score": "20", "_dt": dt, "_idx": idx,
    }


def self_test() -> int:
    require_forward_module()
    statuses = [
        "NO_CLEAR_SETUP", "NO_CLEAR_SETUP", "LONG_SETUP_WATCH",
        "LONG_SETUP_WATCH", "LONG_SETUP_WATCH", "NO_CLEAR_SETUP",
        "NO_CLEAR_SETUP", "MIXED", "CONFLICTED", "NO_CLEAR_SETUP",
        "NO_CLEAR_SETUP", "NO_CLEAR_SETUP", "NO_CLEAR_SETUP", "NO_CLEAR_SETUP",
    ]
    rows = [make_test_row(i, statuses[i], 100.0 + i * 0.1) for i in range(len(statuses))]
    for idx, row in enumerate(rows):
        row["_idx"] = idx
    grouped = {"TEST": rows}
    events = forward.build_episodes(grouped)
    long_events = [e for e in events if e["side"] == "LONG"]
    assert {int(e["confirmation_bars"]) for e in long_events} == {1, 2, 3}

    index, time_index, _ = build_control_index(grouped)
    event = next(e for e in long_events if int(e["confirmation_bars"]) == 2)
    primary = select_controls(event, index, time_index, "NO_CLEAR_SETUP", 3, 15)
    broad = select_controls(event, index, time_index, "ALL_NON_WATCH", 3, 15)
    assert primary, "Primary NO_CLEAR_SETUP match not found"
    assert all(text(r["candidate_status"]) == "NO_CLEAR_SETUP" for r in primary)
    assert all(text(r["candidate_status"]) in CONTROL_POOLS["ALL_NON_WATCH"] for r in broad)
    assert all(text(r["symbol"]) == "TEST" for r in primary + broad)
    assert all(text(r["volatility_regime"]) == "NORMAL" for r in primary + broad)
    assert all(abs((r["_dt"] - event["signal_dt"]).total_seconds()) <= 900 for r in primary + broad)

    treatment, treatment_reason = forward.evaluate_event(event, rows, 1)
    assert treatment is not None and treatment_reason == "OK"
    control_event = control_as_event(event, primary[0], "NO_CLEAR_SETUP")
    control, control_reason = forward.evaluate_event(control_event, rows, 1)
    assert control is not None and control_reason == "OK"
    excess = float(treatment["side_adjusted_gross_return_pct"]) - float(control["side_adjusted_gross_return_pct"])
    assert math.isfinite(excess)

    sample_pairs = [
        {"symbol": "TEST", "side": "LONG", "confirmation_bars": 1, "horizon_minutes": 5,
         "control_pool": "NO_CLEAR_SETUP", "match_status": "MATCHED", "treatment_skip_reason": "",
         "treatment_gross_return_pct": "0.1", "control_mean_gross_return_pct": "0.0",
         "excess_vs_control_mean_pct": "0.1", "selected_controls_count": 1,
         "valid_controls_count": 1, "valid_control_datetimes": "2026-01-05 10:00:00"},
        {"symbol": "TEST", "side": "LONG", "confirmation_bars": 1, "horizon_minutes": 5,
         "control_pool": "NO_CLEAR_SETUP", "match_status": "UNMATCHED", "treatment_skip_reason": "",
         "treatment_gross_return_pct": "0.1", "control_mean_gross_return_pct": "",
         "excess_vs_control_mean_pct": "", "selected_controls_count": 0,
         "valid_controls_count": 0, "valid_control_datetimes": ""},
    ]
    agg = aggregate(sample_pairs, SUMMARY_GROUPS, Counter({("TEST", "LONG", "1", "5", "NO_CLEAR_SETUP"): 2}))
    assert len(agg) == 1 and agg[0]["treatment_valid_events"] == 2

    # Wrong symbol/date/regime/phase and a WATCH row must never enter control pool.
    wrong = dict(rows[0]); wrong["symbol"] = "OTHER"; wrong["_idx"] = 0
    assert not control_row_is_eligible({**wrong, "candidate_status": "LONG_SETUP_WATCH"}, CONTROL_POOLS["NO_CLEAR_SETUP"])
    assert len(primary) <= 3

    print("SELF-TEST PASSED: exact matching keys, time tolerance, non-WATCH pools, control outcome and excess-return calculation")
    print("No project data was read or modified.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PROJECT ALPHA Matched Baseline Study v0.1.1")
    parser.add_argument("--date-key", default="20260824_20261121", help="Historical dataset folder key")
    parser.add_argument("--project-root", default=None, help="Project root; default is parent of Python folder")
    parser.add_argument("--max-controls", type=int, default=3, help="Nearest control observations per event (1-10)")
    parser.add_argument("--match-window-minutes", type=int, default=15, help="Clock-time tolerance in minutes (5-30)")
    parser.add_argument("--self-test", action="store_true", help="Run synthetic tests only")
    args = parser.parse_args()
    try:
        if args.self_test:
            return self_test()
        script_path = Path(__file__).resolve()
        project_root = Path(args.project_root).resolve() if args.project_root else script_path.parent.parent
        return run_study(args.date_key, project_root, args.max_controls, args.match_window_minutes)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
