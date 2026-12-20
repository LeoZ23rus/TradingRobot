#!/usr/bin/env python3
"""PROJECT ALPHA — Matched Baseline Study v0.3.0

Strict historical/as-of baseline study.

Controls are restricted to completed standard sessions strictly BEFORE each
WATCH event's session date. Matching keys: symbol, session phase,
volatility regime and time-of-day tolerance. At most one control is selected
per prior session, up to max_controls, from the most recent lookback sessions.
No same-day or future controls are allowed.

Requires alpha_moex_forward_return_study_v02.py in the same Python folder.
Local read-only; no network, QUIK, broker connection or orders.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

try:
    import alpha_moex_forward_return_study_v02 as forward
except Exception as exc:  # pragma: no cover
    forward = None
    IMPORT_ERROR = exc
else:
    IMPORT_ERROR = None

VERSION = "0.3.0"
HORIZONS = tuple(getattr(forward, "HORIZONS", (1, 3, 6, 12, 24)))
CONTROL_POOLS = {
    "HISTORICAL_NO_CLEAR_SETUP": {"NO_CLEAR_SETUP"},
    "HISTORICAL_ALL_NON_WATCH": {"NO_CLEAR_SETUP", "MIXED", "CONFLICTED"},
}

PAIR_FIELDS = [
    "event_id", "episode_id", "symbol", "side", "confirmation_bars",
    "signal_datetime", "session_date", "session_phase", "volatility_regime",
    "signal_score", "horizon_bars", "horizon_minutes", "control_pool",
    "lookback_sessions", "time_tolerance_minutes", "max_controls",
    "selected_controls_count", "valid_controls_count",
    "selected_control_datetimes", "selected_control_statuses",
    "selected_control_session_lags", "selected_control_time_offsets_minutes",
    "valid_control_datetimes", "valid_control_returns_pct",
    "valid_control_session_lags", "valid_control_time_offsets_minutes",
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
    "mean_prior_sessions_ago", "mean_abs_clock_time_offset_minutes",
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
SELECTION_AUDIT_FIELDS = [
    "symbol", "side", "confirmation_bars", "horizon_minutes", "control_pool",
    "valid_treatment_events", "matched_events", "valid_but_unmatched_events",
    "matched_treatment_mean_pct", "unmatched_treatment_mean_pct",
    "matched_treatment_median_pct", "unmatched_treatment_median_pct",
]
STATUS_AUDIT_FIELDS = ["control_pool", "candidate_status", "eligible_control_rows"]


def require_forward_module() -> None:
    if forward is None:
        raise RuntimeError(
            "Cannot import alpha_moex_forward_return_study_v02.py. "
            "Keep the validated Forward Return Study v0.2 file in the same Python folder. "
            f"Import detail: {IMPORT_ERROR}"
        )
    if str(getattr(forward, "VERSION", "")) != "0.2":
        raise RuntimeError("Expected alpha_moex_forward_return_study_v02.py version 0.2")


def text(value: object) -> str:
    return str(value or "").strip()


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


def tod_minute(dt: datetime) -> int:
    return dt.hour * 60 + dt.minute


def control_row_is_eligible(row: Dict[str, object], accepted_statuses: set[str]) -> bool:
    ok, _ = forward.valid_complete_bar(row, standard_only=True)
    return (
        ok
        and forward.truthy(row.get("scanner_ready"))
        and forward.truthy(row.get("indicator_ready"))
        and text(row.get("candidate_status")) in accepted_statuses
    )


def historical_control_key(row: Dict[str, object], pool_name: str) -> Tuple[str, ...]:
    return (
        text(row.get("symbol")),
        text(row.get("session_phase")),
        text(row.get("volatility_regime")) or "UNKNOWN",
        pool_name,
        text(row.get("session_date")),
    )


def build_historical_control_index(
    grouped: Dict[str, List[Dict[str, object]]]
) -> Tuple[
    Dict[Tuple[str, ...], List[Dict[str, object]]],
    Dict[Tuple[str, ...], List[int]],
    Dict[str, List[str]],
    Counter,
]:
    """Index eligible controls by symbol/phase/regime/pool/session-date and TOD."""
    index: Dict[Tuple[str, ...], List[Dict[str, object]]] = defaultdict(list)
    status_counts: Counter = Counter()
    sessions_by_symbol: Dict[str, set[str]] = defaultdict(set)

    for symbol, rows in grouped.items():
        for row in rows:
            valid_bar, _ = forward.valid_complete_bar(row, standard_only=True)
            if not valid_bar:
                continue
            session_date = text(row.get("session_date"))
            if not session_date:
                continue
            sessions_by_symbol[symbol].add(session_date)

            status = text(row.get("candidate_status"))
            if not control_row_is_eligible(row, CONTROL_POOLS["HISTORICAL_ALL_NON_WATCH"]):
                continue

            row["_tod_minute"] = tod_minute(row["_dt"])
            status_counts[status] += 1
            for pool_name, accepted in CONTROL_POOLS.items():
                if status in accepted:
                    index[historical_control_key(row, pool_name)].append(row)

    time_index: Dict[Tuple[str, ...], List[int]] = {}
    for key, rows in index.items():
        rows.sort(key=lambda r: (int(r["_tod_minute"]), r["_dt"]))
        time_index[key] = [int(r["_tod_minute"]) for r in rows]

    sorted_sessions = {sym: sorted(dates) for sym, dates in sessions_by_symbol.items()}
    return index, time_index, sorted_sessions, status_counts


def select_historical_controls(
    event: Dict[str, object],
    control_index: Dict[Tuple[str, ...], List[Dict[str, object]]],
    control_time_index: Dict[Tuple[str, ...], List[int]],
    sessions_by_symbol: Dict[str, List[str]],
    pool_name: str,
    max_controls: int,
    time_tolerance_minutes: int,
    lookback_sessions: int,
) -> List[Tuple[Dict[str, object], int, int]]:
    """
    Return (control row, prior-session lag, signed TOD offset) tuples.
    Controls are from distinct sessions strictly preceding the event session.
    At most one nearest-TOD control is selected per prior session.
    """
    symbol = text(event.get("symbol"))
    event_date = text(event.get("session_date"))
    phase = text(event.get("session_phase"))
    regime = text(event.get("volatility_regime")) or "UNKNOWN"
    signal_dt = event["signal_dt"]
    target_tod = tod_minute(signal_dt)

    all_sessions = sessions_by_symbol.get(symbol, [])
    event_pos = {d: i for i, d in enumerate(all_sessions)}.get(event_date)
    prior_sessions = [d for d in all_sessions if d < event_date][-lookback_sessions:]

    selected: List[Tuple[Dict[str, object], int, int]] = []
    # Most recent prior sessions are considered first.
    for control_date in reversed(prior_sessions):
        key = (symbol, phase, regime, pool_name, control_date)
        candidates = control_index.get(key, [])
        times = control_time_index.get(key, [])
        if not candidates or not times:
            continue

        left = bisect_left(times, target_tod - time_tolerance_minutes)
        right = bisect_right(times, target_tod + time_tolerance_minutes)
        nearby = candidates[left:right]
        if not nearby:
            continue

        nearby.sort(key=lambda r: (
            abs(int(r["_tod_minute"]) - target_tod),
            int(r["_tod_minute"]),
            r["_dt"],
        ))
        chosen = nearby[0]  # One control maximum from each prior session.
        offset = int(chosen["_tod_minute"]) - target_tod
        control_pos = {d: i for i, d in enumerate(all_sessions)}.get(control_date)
        lag = (event_pos - control_pos) if event_pos is not None and control_pos is not None else 0

        # Hard guard: same-day and future controls must never enter this study.
        if text(chosen.get("session_date")) >= event_date:
            raise AssertionError("Historical control is not strictly prior to event session")
        selected.append((chosen, lag, offset))
        if len(selected) >= max_controls:
            break

    return selected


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
        attempts = attempt_counts.get(key, 0)
        treatment_returns = [float(r["treatment_gross_return_pct"]) for r in matched]
        control_returns = [float(r["control_mean_gross_return_pct"]) for r in matched]
        excess = [float(r["excess_vs_control_mean_pct"]) for r in matched]
        selected_counts = [int(r["selected_controls_count"]) for r in matched]
        valid_control_obs = sum(int(r["valid_controls_count"]) for r in matched)

        unique_control_stamps: set[str] = set()
        session_lags: List[int] = []
        abs_tod_offsets: List[int] = []
        for row in matched:
            vals = text(row.get("valid_control_datetimes"))
            unique_control_stamps.update(
                f"{text(row.get('_source_symbol') or row.get('symbol'))}|{v}"
                for v in vals.split("|") if v
            )
            lag_text = text(row.get("valid_control_session_lags"))
            session_lags.extend(int(v) for v in lag_text.split("|") if v)
            offset_text = text(row.get("valid_control_time_offsets_minutes"))
            abs_tod_offsets.extend(abs(int(v)) for v in offset_text.split("|") if v)

        reuse_pct = (
            100.0 * (valid_control_obs - len(unique_control_stamps)) / valid_control_obs
            if valid_control_obs else None
        )
        base = dict(zip(group_fields, key))
        valid_treatments = valid_treatment_counts.get(key, 0)
        base.update({
            "event_attempts": attempts,
            "treatment_valid_events": valid_treatments,
            "matched_events": len(matched),
            "match_coverage_all_attempts_pct": fmt(100.0 * len(matched) / attempts if attempts else None, 2),
            "match_coverage_valid_treatment_pct": fmt(100.0 * len(matched) / valid_treatments if valid_treatments else None, 2),
            "mean_selected_controls_per_event": fmt(statistics.mean(selected_counts) if selected_counts else None, 2),
            "valid_control_observations": valid_control_obs,
            "unique_control_timestamps": len(unique_control_stamps),
            "control_timestamp_reuse_pct": fmt(reuse_pct, 2),
            "mean_prior_sessions_ago": fmt(statistics.mean(session_lags) if session_lags else None, 2),
            "mean_abs_clock_time_offset_minutes": fmt(statistics.mean(abs_tod_offsets) if abs_tod_offsets else None, 2),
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


def build_selection_audit(pair_rows: List[Dict[str, object]]) -> List[Dict[str, object]]:
    """Compare valid treatment returns in matched vs valid-but-unmatched rows."""
    groups: Dict[Tuple[str, ...], List[Dict[str, object]]] = defaultdict(list)
    for row in pair_rows:
        key = (
            text(row.get("symbol")), text(row.get("side")),
            str(row.get("confirmation_bars")), str(row.get("horizon_minutes")),
            text(row.get("control_pool")),
        )
        if text(row.get("treatment_skip_reason")) == "":
            groups[key].append(row)

    out: List[Dict[str, object]] = []
    for key, rows in sorted(groups.items()):
        matched = [float(r["treatment_gross_return_pct"]) for r in rows if r["match_status"] == "MATCHED"]
        unmatched = [float(r["treatment_gross_return_pct"]) for r in rows if r["match_status"] != "MATCHED"]
        out.append({
            "symbol": key[0], "side": key[1], "confirmation_bars": key[2],
            "horizon_minutes": key[3], "control_pool": key[4],
            "valid_treatment_events": len(rows),
            "matched_events": len(matched),
            "valid_but_unmatched_events": len(unmatched),
            "matched_treatment_mean_pct": fmt(statistics.mean(matched) if matched else None),
            "unmatched_treatment_mean_pct": fmt(statistics.mean(unmatched) if unmatched else None),
            "matched_treatment_median_pct": fmt(statistics.median(matched) if matched else None),
            "unmatched_treatment_median_pct": fmt(statistics.median(unmatched) if unmatched else None),
        })
    return out


def run_study(
    date_key: str,
    project_root: Path,
    lookback_sessions: int = 20,
    max_controls: int = 3,
    time_tolerance_minutes: int = 15,
) -> int:
    require_forward_module()
    if lookback_sessions < 3 or lookback_sessions > 60:
        raise ValueError("--lookback-sessions must be between 3 and 60")
    if max_controls < 1 or max_controls > 10:
        raise ValueError("--max-controls must be between 1 and 10")
    if time_tolerance_minutes < 5 or time_tolerance_minutes > 30:
        raise ValueError("--time-tolerance-minutes must be between 5 and 30")

    dataset_root = project_root / "TradingRobotData" / "alpha_multistock_history_v01" / date_key / "coverage_audit_v01"
    input_path = dataset_root / "multistock_scanner_v02" / "alpha_multistock_scanner_history_v02.csv"
    output_dir = dataset_root / "multistock_matched_baseline_v03"
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(
            f"Output directory already contains files: {output_dir}. "
            "To preserve previous results, archive or rename that folder before running again."
        )

    print("[1/5] Loading scanner history...", flush=True)
    grouped, source_meta = forward.load_history(input_path)
    if int(source_meta.get("duplicate_symbol_datetime_rows", 0)) > 0:
        raise ValueError(
            f"Duplicate symbol/datetime rows detected: {source_meta['duplicate_symbol_datetime_rows']}; "
            "resolve duplicates before matching"
        )
    print(f"      Loaded {source_meta['source_rows']:,} rows across {len(grouped)} symbols.", flush=True)

    print("[2/5] Building WATCH events...", flush=True)
    events = forward.build_episodes(grouped)
    print(f"      Built {len(events):,} event variants.", flush=True)

    print("[3/5] Building strict historical control index...", flush=True)
    control_index, control_time_index, sessions_by_symbol, control_status_counts = build_historical_control_index(grouped)
    print(
        f"      Indexed {sum(control_status_counts.values()):,} eligible non-WATCH rows "
        f"across {sum(len(v) for v in sessions_by_symbol.values())} symbol/session dates.",
        flush=True,
    )

    pair_rows: List[Dict[str, object]] = []
    unmatched_rows: List[Dict[str, object]] = []
    attempts: Counter = Counter()
    daily_attempts: Counter = Counter()
    selected_control_reuse: Counter = Counter()
    skip_reasons: Counter = Counter()
    future_control_selections = 0

    print("[4/5] Matching events to prior completed sessions...", flush=True)
    for event_number, event in enumerate(events, start=1):
        symbol_rows = grouped[str(event["symbol"])]
        for pool_name in CONTROL_POOLS:
            selected = select_historical_controls(
                event, control_index, control_time_index, sessions_by_symbol,
                pool_name, max_controls, time_tolerance_minutes, lookback_sessions,
            )
            for control_row, _, _ in selected:
                if text(control_row.get("session_date")) >= text(event.get("session_date")):
                    future_control_selections += 1
                    raise AssertionError("Future or same-day control selected")
                selected_control_reuse[
                    (pool_name, text(event.get("symbol")), text(control_row.get("datetime")))
                ] += 1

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
                valid_control_lags: List[int] = []
                valid_control_offsets: List[int] = []
                control_skip_reasons: Counter = Counter()

                for control_row, lag, offset in selected:
                    control_event = control_as_event(event, control_row, pool_name)
                    outcome, reason = forward.evaluate_event(control_event, symbol_rows, horizon)
                    if outcome is not None:
                        control_results.append(outcome)
                        valid_control_lags.append(lag)
                        valid_control_offsets.append(offset)
                    else:
                        control_skip_reasons[reason] += 1

                selected_dt = [text(item[0].get("datetime")) for item in selected]
                selected_status = [text(item[0].get("candidate_status")) for item in selected]
                selected_lags = [str(item[1]) for item in selected]
                selected_offsets = [str(item[2]) for item in selected]
                valid_dt = [text(c.get("signal_datetime")) for c in control_results]
                valid_returns = [float(c["side_adjusted_gross_return_pct"]) for c in control_results]

                control_mean = statistics.mean(valid_returns) if valid_returns else None
                control_median = statistics.median(valid_returns) if valid_returns else None
                match_status = "MATCHED" if treatment is not None and control_results else "UNMATCHED"

                if treatment is None:
                    reason = "TREATMENT_OUTCOME_INVALID"
                elif not selected:
                    reason = "NO_HISTORICAL_CONTROL_WITHIN_LOOKBACK"
                elif not control_results:
                    reason = "NO_VALID_HISTORICAL_CONTROL_FORWARD_OUTCOME"
                else:
                    reason = ""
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
                    "lookback_sessions": lookback_sessions,
                    "time_tolerance_minutes": time_tolerance_minutes,
                    "max_controls": max_controls,
                    "selected_controls_count": len(selected),
                    "valid_controls_count": len(control_results),
                    "selected_control_datetimes": "|".join(selected_dt),
                    "selected_control_statuses": "|".join(selected_status),
                    "selected_control_session_lags": "|".join(selected_lags),
                    "selected_control_time_offsets_minutes": "|".join(selected_offsets),
                    "valid_control_datetimes": "|".join(valid_dt),
                    "valid_control_returns_pct": "|".join(fmt(v, 8) for v in valid_returns),
                    "valid_control_session_lags": "|".join(str(v) for v in valid_control_lags),
                    "valid_control_time_offsets_minutes": "|".join(str(v) for v in valid_control_offsets),
                    "treatment_entry_datetime": treatment["entry_datetime"] if treatment else "",
                    "treatment_exit_datetime": treatment["exit_datetime"] if treatment else "",
                    "treatment_gross_return_pct": treatment["side_adjusted_gross_return_pct"] if treatment else "",
                    "treatment_mfe_pct": treatment["mfe_pct"] if treatment else "",
                    "treatment_mae_pct": treatment["mae_pct"] if treatment else "",
                    "control_mean_gross_return_pct": fmt(control_mean, 8),
                    "control_median_gross_return_pct": fmt(control_median, 8),
                    "excess_vs_control_mean_pct": (
                        fmt(float(treatment["side_adjusted_gross_return_pct"]) - control_mean, 8)
                        if treatment and control_mean is not None else ""
                    ),
                    "treatment_beats_control_mean": (
                        "Y" if treatment and control_mean is not None
                        and float(treatment["side_adjusted_gross_return_pct"]) > control_mean
                        else ("N" if treatment and control_mean is not None else "")
                    ),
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
            print(
                f"      Processed {event_number:,}/{len(events):,} events "
                f"({100.0 * event_number / max(1, len(events)):.1f}%).",
                flush=True,
            )

    print("[5/5] Aggregating and writing reports...", flush=True)
    summary_rows = aggregate(pair_rows, SUMMARY_GROUPS, attempts)
    daily_rows = aggregate(pair_rows, ["session_date"] + SUMMARY_GROUPS, daily_attempts)

    # Add pooled ALL_SYMBOLS aggregates from event-level rows, not symbol averages.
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
    summary_rows.extend(aggregate(global_pairs, SUMMARY_GROUPS, global_attempts))

    selection_audit = build_selection_audit(pair_rows)
    status_audit = []
    for pool, accepted in CONTROL_POOLS.items():
        for status in sorted(accepted):
            status_audit.append({
                "control_pool": pool,
                "candidate_status": status,
                "eligible_control_rows": control_status_counts.get(status, 0),
            })

    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "alpha_matched_baseline_pairs_v03.csv", pair_rows, PAIR_FIELDS)
    write_csv(output_dir / "alpha_matched_baseline_summary_v03.csv", summary_rows, SUMMARY_FIELDS)
    write_csv(output_dir / "alpha_matched_baseline_daily_v03.csv", daily_rows, DAILY_FIELDS)
    write_csv(output_dir / "alpha_matched_baseline_unmatched_v03.csv", unmatched_rows, UNMATCHED_FIELDS)
    write_csv(output_dir / "alpha_matched_baseline_selection_audit_v03.csv", selection_audit, SELECTION_AUDIT_FIELDS)
    write_csv(output_dir / "alpha_matched_baseline_control_status_audit_v03.csv", status_audit, STATUS_AUDIT_FIELDS)

    matched = sum(1 for r in pair_rows if r["match_status"] == "MATCHED")
    attempts_total = len(pair_rows)
    reuse_counter = Counter(selected_control_reuse)
    reused_keys = sum(1 for n in reuse_counter.values() if n > 1)
    unique_keys = len(reuse_counter)
    valid_treatment_attempts = attempts_total - sum(
        1 for r in pair_rows if text(r["treatment_skip_reason"]) != ""
    )
    meta = {
        "module": "alpha_moex_matched_baseline_study_v03",
        "version": VERSION,
        "date_key": date_key,
        "source_rows": source_meta["source_rows"],
        "symbols": source_meta["symbols"],
        "watch_event_variants": len(events),
        "unique_watch_episodes": len({e["episode_id"] for e in events}),
        "comparison_attempts": attempts_total,
        "matched_comparisons": matched,
        "unmatched_comparisons": attempts_total - matched,
        "matched_coverage_all_attempts_pct": round(100.0 * matched / attempts_total, 2) if attempts_total else 0,
        "valid_treatment_comparison_attempts": valid_treatment_attempts,
        "matched_coverage_valid_treatment_pct": round(100.0 * matched / valid_treatment_attempts, 2) if valid_treatment_attempts else 0,
        "historical_lookback_sessions": lookback_sessions,
        "max_controls_per_event": max_controls,
        "max_one_control_per_prior_session": True,
        "time_of_day_tolerance_minutes": time_tolerance_minutes,
        "strictly_prior_session_only": True,
        "same_day_controls_allowed": False,
        "future_controls_allowed": False,
        "control_pools": {k: sorted(v) for k, v in CONTROL_POOLS.items()},
        "eligible_control_rows_by_status": dict(control_status_counts),
        "unique_selected_control_keys": unique_keys,
        "selected_control_keys_reused_for_multiple_events": reused_keys,
        "selected_control_keys_reuse_pct": round(100.0 * reused_keys / unique_keys, 2) if unique_keys else 0,
        "future_control_selections": future_control_selections,
        "entry_rule": "next complete eligible M5 bar OPEN",
        "exit_rule": "CLOSE of forward bar 1/3/6/12/24",
        "control_selection": "most recent prior standard sessions within lookback; same symbol/phase/volatility regime; nearest time-of-day row within tolerance; at most one control per prior session",
        "costs_included": False,
        "causal_claim": False,
        "source_path": str(input_path),
        "output_dir": str(output_dir),
    }
    (output_dir / "alpha_matched_baseline_meta_v03.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    reason_text = "\n".join(f"- {k}: {v}" for k, v in sorted(skip_reasons.items())) or "- None"
    report = f"""# PROJECT ALPHA — Matched Baseline Study v{VERSION}

Dataset: `{date_key}`

## Scope

- Scanner history rows: **{source_meta['source_rows']:,}**
- Symbols: **{', '.join(source_meta['symbols'])}**
- WATCH event variants: **{len(events):,}**
- Unique WATCH episodes: **{len({e['episode_id'] for e in events}):,}**
- Event/pool/horizon comparisons: **{attempts_total:,}**
- Matched comparisons: **{matched:,}** ({(100*matched/attempts_total if attempts_total else 0):.2f}% of all attempts)
- Valid treatment comparisons: **{valid_treatment_attempts:,}**
- Matched coverage among valid treatment comparisons: **{(100*matched/valid_treatment_attempts if valid_treatment_attempts else 0):.2f}%**
- Historical lookback: **{lookback_sessions} prior standard sessions**
- Maximum controls: **{max_controls}**, at most one per prior session
- Time-of-day tolerance: **+/- {time_tolerance_minutes} minutes**
- Future or same-day controls selected: **{future_control_selections}**

## Matching rules

The input is the validated Scanner v0.2 history and the event/outcome rules are aligned to Forward Return Study v0.2. The control pools are `HISTORICAL_NO_CLEAR_SETUP` and `HISTORICAL_ALL_NON_WATCH`. A control must be a complete, decision-eligible, scanner-ready and indicator-ready standard-session continuous M5 bar from a session date strictly earlier than the WATCH event's session date. Controls match on symbol, session phase, volatility regime and time-of-day within the configured tolerance. The most recent prior sessions with a candidate are considered first; no more than one nearest-time control is selected from each prior session, up to the configured maximum.

No control from the WATCH event date or a later date is allowed. Selected controls are not replaced if their forward outcome is invalid. Every control outcome is evaluated entirely within its own earlier completed session, so its return window does not overlap the treatment session.

## Interpretation limits

- This is a historical as-of benchmark, not a causal estimate or a trading strategy.
- A control row can be reused for multiple later WATCH events; reuse is reported.
- C1/C2/C3 variants from one WATCH episode are related observations; event and horizon windows may overlap.
- Controls are historical prior sessions, so this baseline does not control for a market-wide shock specific to the treatment date.
- Results are gross, before fees, spread, slippage, taxes, market impact, borrow costs or short-sale constraints.
- Different horizons can have different valid coverage due to missing or incomplete future bars.
- Positive excess return is not proof of statistical significance, out-of-sample stability or profitability.

## Unmatched reasons

{reason_text}

## Output files

- `alpha_matched_baseline_pairs_v03.csv` — treatment vs historical control comparisons.
- `alpha_matched_baseline_summary_v03.csv` — symbol and all-symbol aggregates.
- `alpha_matched_baseline_daily_v03.csv` — daily aggregates.
- `alpha_matched_baseline_unmatched_v03.csv` — unmatched comparisons and reasons.
- `alpha_matched_baseline_selection_audit_v03.csv` — matched vs valid-but-unmatched treatment returns.
- `alpha_matched_baseline_control_status_audit_v03.csv` — eligible historical control rows by status.
- `alpha_matched_baseline_meta_v03.json` — matching policy and run metadata.

No source files were modified. No network, QUIK or orders were used.
"""
    (output_dir / "PROJECT_ALPHA_MATCHED_BASELINE_STUDY_V03.md").write_text(report, encoding="utf-8")

    print("=" * 76)
    print(f"PROJECT ALPHA — MATCHED BASELINE STUDY v{VERSION}")
    print(f"Dataset: {date_key}")
    print("Mode: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS")
    print("=" * 76)
    print(f"Source rows: {source_meta['source_rows']}")
    print(f"Symbols: {', '.join(source_meta['symbols'])}")
    print(f"WATCH event variants: {len(events)}")
    print(f"Unique WATCH episodes: {len({e['episode_id'] for e in events})}")
    print(f"Comparison attempts: {attempts_total}")
    print(f"Matched comparisons: {matched} ({100*matched/attempts_total if attempts_total else 0:.2f}%)")
    print(f"Valid treatment comparison attempts: {valid_treatment_attempts}")
    print(f"Matched coverage among valid treatments: {100*matched/valid_treatment_attempts if valid_treatment_attempts else 0:.2f}%")
    print(f"Selected control keys reused: {reused_keys} / {unique_keys}")
    print(f"Future/same-day controls selected: {future_control_selections}")
    print("STATUS: MATCHED BASELINE STUDY v0.3.0 COMPLETED")
    print(f"Output: {output_dir}")
    print("Gross returns only. Historical as-of comparison; no causal/profitability claim. No orders.")
    print("=" * 76)
    return 0


def synthetic_row(symbol: str, session_date: str, bar_no: int, status: str, close: float) -> Dict[str, str]:
    from datetime import datetime, timedelta
    day = datetime.strptime(session_date, "%Y-%m-%d")
    dt = day.replace(hour=10, minute=0) + timedelta(minutes=5 * bar_no)
    return {
        "datetime": dt.strftime("%Y-%m-%d %H:%M:%S"),
        "symbol": symbol,
        "open": f"{close - 0.01:.4f}",
        "high": f"{close + 0.10:.4f}",
        "low": f"{close - 0.10:.4f}",
        "close": f"{close:.4f}",
        "volume": "1000",
        "value": "100000",
        "m1_count": "5",
        "session_date": session_date,
        "session_type": "STANDARD_EXTENDED",
        "session_phase": "MAIN_CONTINUOUS_TRADING",
        "decision_eligible": "Y",
        "indicator_ready": "Y",
        "scanner_ready": "Y",
        "candidate_status": status,
        "volatility_regime": "NORMAL",
        "data_continuity_state": "CONTIGUOUS_5M",
        "long_setup_score": "80",
        "downside_pressure_score": "20",
    }


def self_test() -> int:
    require_forward_module()
    dates = [f"2026-01-{d:02d}" for d in range(5, 12)]
    grouped_rows: List[Dict[str, object]] = []
    for day_i, day in enumerate(dates):
        for bar_no in range(40):
            status = "NO_CLEAR_SETUP"
            if day == "2026-01-10" and bar_no in (20, 21, 22):
                status = "LONG_SETUP_WATCH"
            raw = synthetic_row("TEST", day, bar_no, status, 100.0 + day_i * 0.2 + bar_no * 0.02)
            grouped_rows.append(raw)

    # Load through the validated Forward Return loader so _dt and _idx mirror production.
    import tempfile
    with tempfile.TemporaryDirectory(prefix="alpha_baseline_v03_selftest_") as tmp:
        tmp_path = Path(tmp) / "scanner.csv"
        fields = list(grouped_rows[0].keys())
        with tmp_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, delimiter=";")
            writer.writeheader()
            writer.writerows(grouped_rows)
        grouped, meta = forward.load_history(tmp_path)
        events = forward.build_episodes(grouped)
        long_events = [e for e in events if e["side"] == "LONG"]
        assert {int(e["confirmation_bars"]) for e in long_events} == {1, 2, 3}

        index, time_index, sessions, _ = build_historical_control_index(grouped)
        event = next(e for e in long_events if int(e["confirmation_bars"]) == 1)
        selected = select_historical_controls(
            event, index, time_index, sessions,
            "HISTORICAL_NO_CLEAR_SETUP", 3, 15, 20,
        )
        assert len(selected) == 3, f"Expected 3 historical controls, got {len(selected)}"
        selected_dates = [text(r[0].get("session_date")) for r in selected]
        assert selected_dates == sorted(selected_dates, reverse=True), "Controls must use most recent prior sessions first"
        assert len(set(selected_dates)) == len(selected_dates), "At most one control per prior session"
        assert all(d < text(event.get("session_date")) for d in selected_dates), "Same/future control detected"
        assert all(abs(int(r[2])) <= 15 for r in selected), "Clock-time tolerance violated"

        treatment, reason = forward.evaluate_event(event, grouped["TEST"], 1)
        assert treatment is not None and reason == "OK"
        control_event = control_as_event(event, selected[0][0], "HISTORICAL_NO_CLEAR_SETUP")
        control, reason = forward.evaluate_event(control_event, grouped["TEST"], 1)
        assert control is not None and reason == "OK"
        assert math.isfinite(float(treatment["side_adjusted_gross_return_pct"]) -
                             float(control["side_adjusted_gross_return_pct"]))

    print("SELF-TEST PASSED: prior-session-only controls, one control per date, lookback, TOD tolerance and forward-return comparison")
    print("Temporary synthetic data only. No project data was read or modified.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PROJECT ALPHA Matched Baseline Study v0.3.0")
    parser.add_argument("--date-key", default="20251122_20261121", help="Historical dataset folder key")
    parser.add_argument("--project-root", default=None, help="Project root; default is parent of Python folder")
    parser.add_argument("--lookback-sessions", type=int, default=20, help="Number of prior standard sessions to search (3-60)")
    parser.add_argument("--max-controls", type=int, default=3, help="Maximum historical controls; max 1 per prior session (1-10)")
    parser.add_argument("--time-tolerance-minutes", type=int, default=15, help="Time-of-day tolerance (5-30)")
    parser.add_argument("--self-test", action="store_true", help="Run synthetic tests only")
    args = parser.parse_args()
    try:
        if args.self_test:
            return self_test()
        script_path = Path(__file__).resolve()
        project_root = Path(args.project_root).resolve() if args.project_root else script_path.parent.parent
        return run_study(
            args.date_key,
            project_root,
            args.lookback_sessions,
            args.max_controls,
            args.time_tolerance_minutes,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
