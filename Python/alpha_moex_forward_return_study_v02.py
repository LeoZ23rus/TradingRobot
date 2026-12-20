#!/usr/bin/env python3
"""PROJECT ALPHA — Forward Return Study v0.2

Read-only descriptive event study for the existing Multi-Stock Scanner history.
No network, QUIK, broker connection, orders, or source-file modifications.

Design:
- Baseline universe: STANDARD_EXTENDED, continuous trading phases only.
- Signals: LONG_SETUP_WATCH and DOWNSIDE_PRESSURE_WATCH.
- Event variants: enter after 1, 2, or 3 consecutive WATCH bars.
- Entry: OPEN of the immediately following complete, eligible M5 bar.
- Exit: CLOSE of the 1/3/6/12/24th forward bar (5/15/30/60/120 minutes).
- Forward window must remain in the same session date, session type and phase,
  with complete eligible five-minute bars and no timestamp gaps.
- Returns are gross, before commissions, spread, slippage, taxes or market impact.

The script intentionally does not optimize thresholds or claim profitability.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

VERSION = "0.2"
HORIZONS = (1, 3, 6, 12, 24)
CONFIRMATIONS = (1, 2, 3)
WATCH_TO_SIDE = {
    "LONG_SETUP_WATCH": "LONG",
    "DOWNSIDE_PRESSURE_WATCH": "SHORT",
}
EXPECTED_COLUMNS = {
    "datetime", "symbol", "open", "high", "low", "close", "m1_count",
    "session_date", "session_type", "session_phase", "decision_eligible",
    "indicator_ready", "scanner_ready", "candidate_status",
    "volatility_regime", "data_continuity_state",
}


def truthy(value: object) -> bool:
    return str(value or "").strip().upper() in {"Y", "YES", "TRUE", "1"}


def text(value: object) -> str:
    return str(value or "").strip()


def number(value: object) -> Optional[float]:
    try:
        if value is None or str(value).strip() == "":
            return None
        result = float(value)
        if not math.isfinite(result):
            return None
        return result
    except (TypeError, ValueError):
        return None


def parse_datetime(value: str) -> datetime:
    return datetime.strptime(value.strip(), "%Y-%m-%d %H:%M:%S")


def phase_is_continuous(row: Dict[str, object]) -> bool:
    phase = text(row.get("session_phase"))
    return "CONTINUOUS_TRADING" in phase and not phase.startswith("DSWD")


def valid_complete_bar(row: Dict[str, object], standard_only: bool = True) -> Tuple[bool, str]:
    """Check a full five-minute bar that may be used as a future price bar."""
    if not truthy(row.get("decision_eligible")):
        return False, "NOT_DECISION_ELIGIBLE"
    if standard_only and text(row.get("session_type")) != "STANDARD_EXTENDED":
        return False, "NON_STANDARD_SESSION"
    if not phase_is_continuous(row):
        return False, "NON_CONTINUOUS_PHASE"
    if text(row.get("data_continuity_state")) != "CONTIGUOUS_5M":
        return False, "CONTINUITY_FLAG_NOT_CONTIGUOUS"
    m1_count = number(row.get("m1_count"))
    if m1_count is None or int(m1_count) != 5:
        return False, "INCOMPLETE_M1_COVERAGE"
    o, h, l, c = (number(row.get(k)) for k in ("open", "high", "low", "close"))
    if None in (o, h, l, c) or min(o, h, l, c) <= 0:
        return False, "INVALID_OHLC"
    if h < max(o, c, l) or l > min(o, c, h):
        return False, "INVALID_OHLC_RANGE"
    return True, "OK"


def valid_signal_bar(row: Dict[str, object]) -> Tuple[bool, str]:
    ok, reason = valid_complete_bar(row, standard_only=True)
    if not ok:
        return False, reason
    if not truthy(row.get("scanner_ready")):
        return False, "SCANNER_NOT_READY"
    if not truthy(row.get("indicator_ready")):
        return False, "INDICATORS_NOT_READY"
    if text(row.get("candidate_status")) not in WATCH_TO_SIDE:
        return False, "NOT_A_WATCH_SIGNAL"
    return True, "OK"


def same_window(a: Dict[str, object], b: Dict[str, object]) -> bool:
    return (
        text(a.get("symbol")) == text(b.get("symbol"))
        and text(a.get("session_date")) == text(b.get("session_date"))
        and text(a.get("session_type")) == text(b.get("session_type")) == "STANDARD_EXTENDED"
        and text(a.get("session_phase")) == text(b.get("session_phase"))
        and phase_is_continuous(a)
        and phase_is_continuous(b)
    )


def adjacent_five_minutes(a: Dict[str, object], b: Dict[str, object]) -> bool:
    return b["_dt"] - a["_dt"] == timedelta(minutes=5)


def load_history(path: Path) -> Tuple[Dict[str, List[Dict[str, object]]], Dict[str, object]]:
    if not path.is_file():
        raise FileNotFoundError(f"Scanner history file not found: {path}")

    grouped: Dict[str, List[Dict[str, object]]] = defaultdict(list)
    total_rows = 0
    symbols = set()
    invalid_datetime_rows = 0
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=";")
        columns = set(reader.fieldnames or [])
        missing = EXPECTED_COLUMNS - columns
        if missing:
            raise ValueError("Required columns missing: " + ", ".join(sorted(missing)))
        for line_no, raw in enumerate(reader, start=2):
            total_rows += 1
            symbol = text(raw.get("symbol"))
            if not symbol:
                continue
            try:
                raw["_dt"] = parse_datetime(text(raw.get("datetime")))
            except ValueError:
                invalid_datetime_rows += 1
                continue
            raw["_line_no"] = line_no
            grouped[symbol].append(raw)
            symbols.add(symbol)

    duplicate_datetime_rows = 0
    for symbol, rows in grouped.items():
        rows.sort(key=lambda r: r["_dt"])
        seen = set()
        for row in rows:
            key = row["_dt"]
            if key in seen:
                duplicate_datetime_rows += 1
            seen.add(key)
        for idx, row in enumerate(rows):
            row["_idx"] = idx

    meta = {
        "source_rows": total_rows,
        "loaded_rows": sum(len(v) for v in grouped.values()),
        "symbols": sorted(symbols),
        "invalid_datetime_rows": invalid_datetime_rows,
        "duplicate_symbol_datetime_rows": duplicate_datetime_rows,
        "source_path": str(path),
    }
    return grouped, meta


def build_episodes(grouped: Dict[str, List[Dict[str, object]]]) -> List[Dict[str, object]]:
    """Build one event per uninterrupted WATCH episode and confirmation level."""
    events: List[Dict[str, object]] = []
    for symbol, rows in sorted(grouped.items()):
        episode: List[Dict[str, object]] = []
        current_side: Optional[str] = None

        def flush() -> None:
            nonlocal episode, current_side
            if not episode or current_side is None:
                episode = []
                current_side = None
                return
            first = episode[0]
            side = current_side
            start_dt = first["_dt"]
            episode_id = f"{symbol}|{side}|{start_dt:%Y%m%d_%H%M%S}"
            for confirm in CONFIRMATIONS:
                if len(episode) < confirm:
                    continue
                signal_row = episode[confirm - 1]
                events.append({
                    "event_id": f"{episode_id}|C{confirm}",
                    "episode_id": episode_id,
                    "symbol": symbol,
                    "side": side,
                    "candidate_status": text(signal_row.get("candidate_status")),
                    "confirmation_bars": confirm,
                    "signal_datetime": text(signal_row.get("datetime")),
                    "signal_dt": signal_row["_dt"],
                    "episode_start_datetime": text(first.get("datetime")),
                    "signal_score": number(signal_row.get("long_setup_score" if side == "LONG" else "downside_pressure_score")),
                    "volatility_regime": text(signal_row.get("volatility_regime")),
                    "session_date": text(signal_row.get("session_date")),
                    "session_type": text(signal_row.get("session_type")),
                    "session_phase": text(signal_row.get("session_phase")),
                    "signal_row_index": int(signal_row["_idx"]),
                })
            episode = []
            current_side = None

        for row in rows:
            ok, _ = valid_signal_bar(row)
            side = WATCH_TO_SIDE.get(text(row.get("candidate_status"))) if ok else None
            if side is None:
                flush()
                continue
            if episode and side == current_side and same_window(episode[-1], row) and adjacent_five_minutes(episode[-1], row):
                episode.append(row)
            else:
                flush()
                episode = [row]
                current_side = side
        flush()
    return events


def evaluate_event(
    event: Dict[str, object],
    rows: List[Dict[str, object]],
    horizon_bars: int,
) -> Tuple[Optional[Dict[str, object]], str]:
    signal_idx = int(event["signal_row_index"])
    entry_idx = signal_idx + 1
    if entry_idx >= len(rows):
        return None, "NO_NEXT_SOURCE_BAR"

    signal_row = rows[signal_idx]
    future_rows = rows[entry_idx:entry_idx + horizon_bars]
    if len(future_rows) < horizon_bars:
        return None, "INSUFFICIENT_FORWARD_BARS"

    previous = signal_row
    for j, future in enumerate(future_rows):
        ok, reason = valid_complete_bar(future, standard_only=True)
        if not ok:
            return None, reason
        if not same_window(signal_row, future):
            return None, "SESSION_DATE_OR_PHASE_BOUNDARY"
        if not adjacent_five_minutes(previous, future):
            return None, "MISSING_OR_NON_FIVE_MINUTE_STEP"
        previous = future

    entry_bar = future_rows[0]
    exit_bar = future_rows[-1]
    entry = number(entry_bar.get("open"))
    exit_price = number(exit_bar.get("close"))
    if entry is None or exit_price is None or entry <= 0:
        return None, "INVALID_ENTRY_OR_EXIT_PRICE"

    highs = [number(r.get("high")) for r in future_rows]
    lows = [number(r.get("low")) for r in future_rows]
    if any(v is None for v in highs + lows):
        return None, "INVALID_FORWARD_OHLC"
    max_high = max(v for v in highs if v is not None)
    min_low = min(v for v in lows if v is not None)
    raw_price_return = (exit_price / entry - 1.0) * 100.0
    if text(event["side"]) == "LONG":
        side_return = raw_price_return
        mfe = (max_high / entry - 1.0) * 100.0
        mae = (min_low / entry - 1.0) * 100.0
    else:
        side_return = -raw_price_return
        mfe = (entry / min_low - 1.0) * 100.0
        mae = (entry / max_high - 1.0) * 100.0

    result = {
        "event_id": event["event_id"],
        "episode_id": event["episode_id"],
        "symbol": event["symbol"],
        "side": event["side"],
        "candidate_status": event["candidate_status"],
        "confirmation_bars": event["confirmation_bars"],
        "signal_datetime": event["signal_datetime"],
        "entry_datetime": text(entry_bar.get("datetime")),
        "exit_datetime": text(exit_bar.get("datetime")),
        "session_date": event["session_date"],
        "session_type": event["session_type"],
        "session_phase": event["session_phase"],
        "volatility_regime": event["volatility_regime"],
        "signal_score": "" if event["signal_score"] is None else f"{float(event['signal_score']):.6f}",
        "horizon_bars": horizon_bars,
        "horizon_minutes": horizon_bars * 5,
        "entry_open": f"{entry:.10f}",
        "exit_close": f"{exit_price:.10f}",
        "price_return_pct": f"{raw_price_return:.8f}",
        "side_adjusted_gross_return_pct": f"{side_return:.8f}",
        "mfe_pct": f"{mfe:.8f}",
        "mae_pct": f"{mae:.8f}",
        "costs_included": "N",
    }
    return result, "OK"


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
    return ordered[lo] * (1 - frac) + ordered[hi] * frac


def fmt(value: Optional[float], digits: int = 6) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def aggregate(
    outcomes: List[Dict[str, object]],
    group_fields: Sequence[str],
    attempts: Counter,
) -> List[Dict[str, object]]:
    buckets: Dict[Tuple[str, ...], List[Dict[str, object]]] = defaultdict(list)
    for row in outcomes:
        buckets[tuple(text(row.get(f)) for f in group_fields)].append(row)

    # Include groups with zero valid outcomes so failed coverage is visible.
    all_keys = set(buckets) | set(attempts)
    out: List[Dict[str, object]] = []
    for key in sorted(all_keys):
        rows = buckets.get(key, [])
        returns = [float(r["side_adjusted_gross_return_pct"]) for r in rows]
        mfe = [float(r["mfe_pct"]) for r in rows]
        mae = [float(r["mae_pct"]) for r in rows]
        attempted = attempts.get(key, len(rows))
        base = {field: value for field, value in zip(group_fields, key)}
        base.update({
            "attempted_events": attempted,
            "evaluated_events": len(rows),
            "coverage_pct": fmt(100.0 * len(rows) / attempted if attempted else None, 2),
            "mean_gross_return_pct": fmt(statistics.mean(returns) if returns else None),
            "median_gross_return_pct": fmt(statistics.median(returns) if returns else None),
            "win_rate_pct": fmt(100.0 * sum(v > 0 for v in returns) / len(returns) if returns else None, 2),
            "p10_gross_return_pct": fmt(percentile(returns, .10)),
            "p25_gross_return_pct": fmt(percentile(returns, .25)),
            "p75_gross_return_pct": fmt(percentile(returns, .75)),
            "p90_gross_return_pct": fmt(percentile(returns, .90)),
            "mean_mfe_pct": fmt(statistics.mean(mfe) if mfe else None),
            "mean_mae_pct": fmt(statistics.mean(mae) if mae else None),
        })
        out.append(base)
    return out


def write_csv(path: Path, rows: List[Dict[str, object]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames), delimiter=";", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def run_study(date_key: str, project_root: Path) -> int:
    dataset_root = project_root / "TradingRobotData" / "alpha_multistock_history_v01" / date_key / "coverage_audit_v01"
    scanner_dir = dataset_root / "multistock_scanner_v02"
    input_path = scanner_dir / "alpha_multistock_scanner_history_v02.csv"
    output_dir = dataset_root / "multistock_forward_return_study_v02"

    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(
            f"Output directory already contains files: {output_dir}. "
            "Archive or rename it before rerunning; previous research results are never overwritten."
        )

    grouped, meta = load_history(input_path)
    events = build_episodes(grouped)
    outcomes: List[Dict[str, object]] = []
    skipped: List[Dict[str, object]] = []
    attempts = Counter()
    attempts_by_regime = Counter()
    skip_counts = Counter()

    for event in events:
        rows = grouped[str(event["symbol"])]
        for horizon in HORIZONS:
            attempt_key = (str(event["symbol"]), str(event["side"]), str(event["confirmation_bars"]), str(horizon))
            attempts[attempt_key] += 1
            regime_key = attempt_key + (text(event.get("volatility_regime")) or "UNKNOWN",)
            attempts_by_regime[regime_key] += 1
            outcome, reason = evaluate_event(event, rows, horizon)
            if outcome is not None:
                outcomes.append(outcome)
            else:
                skip_counts[(horizon, reason)] += 1
                skipped.append({
                    "event_id": event["event_id"],
                    "symbol": event["symbol"],
                    "side": event["side"],
                    "confirmation_bars": event["confirmation_bars"],
                    "signal_datetime": event["signal_datetime"],
                    "horizon_bars": horizon,
                    "horizon_minutes": horizon * 5,
                    "skip_reason": reason,
                })

    summary_fields = ["symbol", "side", "confirmation_bars", "horizon_bars"]
    summary = aggregate(outcomes, summary_fields, attempts)
    regime_fields = ["symbol", "side", "confirmation_bars", "horizon_bars", "volatility_regime"]
    by_regime = aggregate(outcomes, regime_fields, attempts_by_regime)

    event_fields = [
        "event_id", "episode_id", "symbol", "side", "candidate_status", "confirmation_bars",
        "signal_datetime", "entry_datetime", "exit_datetime", "session_date", "session_type",
        "session_phase", "volatility_regime", "signal_score", "horizon_bars", "horizon_minutes",
        "entry_open", "exit_close", "price_return_pct", "side_adjusted_gross_return_pct",
        "mfe_pct", "mae_pct", "costs_included",
    ]
    summary_output_fields = summary_fields + [
        "attempted_events", "evaluated_events", "coverage_pct", "mean_gross_return_pct",
        "median_gross_return_pct", "win_rate_pct", "p10_gross_return_pct", "p25_gross_return_pct",
        "p75_gross_return_pct", "p90_gross_return_pct", "mean_mfe_pct", "mean_mae_pct",
    ]
    regime_output_fields = regime_fields + summary_output_fields[len(summary_fields):]
    skipped_fields = ["event_id", "symbol", "side", "confirmation_bars", "signal_datetime", "horizon_bars", "horizon_minutes", "skip_reason"]

    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "alpha_forward_return_outcomes_v02.csv", outcomes, event_fields)
    write_csv(output_dir / "alpha_forward_return_summary_v02.csv", summary, summary_output_fields)
    write_csv(output_dir / "alpha_forward_return_by_regime_v02.csv", by_regime, regime_output_fields)
    write_csv(output_dir / "alpha_forward_return_skipped_v02.csv", skipped, skipped_fields)

    total_attempts = sum(attempts.values())
    evaluated = len(outcomes)
    standard_rows = sum(
        1 for rows in grouped.values() for row in rows
        if text(row.get("session_type")) == "STANDARD_EXTENDED"
        and phase_is_continuous(row)
        and truthy(row.get("decision_eligible"))
    )
    counts_by_side = Counter(str(e["side"]) for e in events)
    counts_by_confirmation = Counter(str(e["confirmation_bars"]) for e in events)
    reasons_text = "\n".join(f"- {reason}: {count}" for (_, reason), count in sorted(skip_counts.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1]))) or "- None"

    report = f"""# PROJECT ALPHA — Forward Return Study v{VERSION}

Dataset: `{date_key}`

## Scope and controls

- Input scanner history rows: **{meta['source_rows']:,}**
- Rows with parseable timestamps: **{meta['loaded_rows']:,}**
- Symbols: **{', '.join(meta['symbols'])}**
- Eligible standard continuous-session source bars: **{standard_rows:,}**
- Uninterrupted WATCH episodes expanded into confirmation variants: **{len(events):,}**
- Forward outcome rows evaluated: **{evaluated:,}** / **{total_attempts:,}** attempts (**{(100*evaluated/total_attempts if total_attempts else 0):.2f}% coverage**)
- Duplicate symbol/timestamp rows detected: **{meta['duplicate_symbol_datetime_rows']}**
- Invalid timestamp rows skipped: **{meta['invalid_datetime_rows']}**

Baseline uses `STANDARD_EXTENDED` continuous trading phases only. DSWD/weekend and holiday sessions are excluded by design in this first comparable research pass. A separate DSWD study can be added only after independent session-specific validation. A WATCH event is generated at the first, second, or third consecutive bar of an uninterrupted episode. Entry is at the next complete eligible M5 bar's OPEN. Exit is at the CLOSE of forward bar 1, 3, 6, 12, or 24. Any date/phase boundary, incomplete bar, continuity flag failure, or five-minute timestamp gap invalidates that horizon.

## Event counts by direction

- LONG events: **{counts_by_side['LONG']:,}**
- SHORT-proxy events (from DOWNSIDE_PRESSURE_WATCH): **{counts_by_side['SHORT']:,}**
- Confirmation variants: **{dict(counts_by_confirmation)}**

## Interpretation limits

- Returns are **gross**, before commissions, bid/ask spread, slippage, taxes, market impact, and borrow/short-sale constraints.
- SHORT is a mathematical downside proxy, not evidence that short selling is available or suitable for the instrument/account.
- Events from the same instrument and nearby dates may overlap in their forward windows and are not independent observations.
- This is an exploratory event study, not a portfolio backtest, execution simulation, walk-forward test, or profitability proof. Scanner v0.2 is the sole signal source; scanner v0.1 outputs are not used.
- The score is heuristic, not a probability. No score thresholds or strategy parameters are optimized here.
- A confirmation variant is entered later by design; comparisons must account for that delay and smaller event sample.

## Skipped horizon reasons

{reasons_text}

## Files

- `alpha_forward_return_outcomes_v02.csv` — one row per successfully evaluated event and horizon.
- `alpha_forward_return_summary_v02.csv` — direction/symbol/confirmation/horizon statistics.
- `alpha_forward_return_by_regime_v02.csv` — same statistics split by volatility regime.
- `alpha_forward_return_skipped_v02.csv` — event/horizon attempts excluded by data or session constraints.
"""
    (output_dir / "PROJECT_ALPHA_FORWARD_RETURN_STUDY_V02.md").write_text(report, encoding="utf-8")
    meta_out = dict(meta)
    meta_out.update({
        "module": "alpha_moex_forward_return_study_v02",
        "version": VERSION,
        "date_key": date_key,
        "events": len(events),
        "attempts": total_attempts,
        "evaluated_outcomes": evaluated,
        "skipped_outcomes": len(skipped),
        "output_dir": str(output_dir),
        "baseline_session_type": "STANDARD_EXTENDED",
        "entry_rule": "next complete eligible M5 bar OPEN",
        "horizons_bars": list(HORIZONS),
        "confirmations_bars": list(CONFIRMATIONS),
        "costs_included": False,
    })
    (output_dir / "alpha_forward_return_meta_v02.json").write_text(json.dumps(meta_out, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 76)
    print(f"PROJECT ALPHA — FORWARD RETURN STUDY v{VERSION}")
    print(f"Dataset: {date_key}")
    print("Mode: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS")
    print("=" * 76)
    print(f"Source rows: {meta['source_rows']}")
    print(f"Symbols: {', '.join(meta['symbols'])}")
    print(f"Standard continuous eligible bars: {standard_rows}")
    print(f"WATCH event variants: {len(events)}")
    print(f"Forward outcomes: {evaluated} / {total_attempts} ({(100*evaluated/total_attempts if total_attempts else 0):.2f}%)")
    print(f"Skipped outcomes: {len(skipped)}")
    print(f"Duplicate symbol/timestamp rows: {meta['duplicate_symbol_datetime_rows']}")
    print(f"STATUS: {'STUDY COMPLETED' if outcomes else 'NO VALID FORWARD OUTCOMES — REVIEW INPUT'}")
    print(f"Output: {output_dir}")
    print("Gross returns only. No profitability conclusion. No orders.")
    print("=" * 76)
    return 0 if outcomes else 2


def synthetic_row(symbol: str, idx: int, status: str, open_price: float, high: float, low: float, close: float) -> Dict[str, object]:
    dt = datetime(2026, 1, 5, 10, 0) + timedelta(minutes=5 * idx)
    return {
        "datetime": dt.strftime("%Y-%m-%d %H:%M:%S"),
        "symbol": symbol,
        "open": str(open_price), "high": str(high), "low": str(low), "close": str(close),
        "m1_count": "5", "session_date": "2026-01-05", "session_type": "STANDARD_EXTENDED",
        "session_phase": "DAY_CONTINUOUS_TRADING", "decision_eligible": "Y", "indicator_ready": "Y",
        "scanner_ready": "Y", "candidate_status": status, "volatility_regime": "NORMAL",
        "data_continuity_state": "CONTIGUOUS_5M", "long_setup_score": "80", "downside_pressure_score": "75",
        "_dt": dt, "_idx": idx,
    }


def self_test() -> int:
    # Three-bar long episode, followed by neutral bars, then a three-bar downside episode.
    statuses = [
        "LONG_SETUP_WATCH", "LONG_SETUP_WATCH", "LONG_SETUP_WATCH",
        "NO_CLEAR_SETUP", "NO_CLEAR_SETUP", "DOWNSIDE_PRESSURE_WATCH",
        "DOWNSIDE_PRESSURE_WATCH", "DOWNSIDE_PRESSURE_WATCH", "NO_CLEAR_SETUP",
        "NO_CLEAR_SETUP", "NO_CLEAR_SETUP", "NO_CLEAR_SETUP",
    ]
    prices = [
        (100, 101, 99, 100), (100, 103, 100, 102), (102, 104, 101, 103),
        (103, 105, 102, 104), (104, 105, 103, 104), (104, 105, 102, 103),
        (103, 104, 100, 101), (101, 102, 98, 99), (99, 100, 97, 98),
        (98, 99, 96, 97), (97, 99, 96, 98), (98, 100, 97, 99),
    ]
    rows = [synthetic_row("TEST", i, statuses[i], *prices[i]) for i in range(len(statuses))]
    episodes = build_episodes({"TEST": rows})
    long_events = [e for e in episodes if e["side"] == "LONG"]
    short_events = [e for e in episodes if e["side"] == "SHORT"]
    assert {int(e["confirmation_bars"]) for e in long_events} == {1, 2, 3}, "Long confirmation variants missing"
    assert {int(e["confirmation_bars"]) for e in short_events} == {1, 2, 3}, "Short confirmation variants missing"

    long_c1 = next(e for e in long_events if int(e["confirmation_bars"]) == 1)
    result, reason = evaluate_event(long_c1, rows, 1)
    assert reason == "OK" and result is not None
    assert abs(float(result["side_adjusted_gross_return_pct"]) - 2.0) < 1e-8, "Long gross return calculation failed"

    short_c1 = next(e for e in short_events if int(e["confirmation_bars"]) == 1)
    result, reason = evaluate_event(short_c1, rows, 1)
    assert reason == "OK" and result is not None
    assert float(result["side_adjusted_gross_return_pct"]) > 0, "Short-side direction adjustment failed"

    # A time gap must invalidate a forward window rather than silently skipping bars.
    gap_rows = [dict(r) for r in rows]
    gap_rows[6]["_dt"] = gap_rows[6]["_dt"] + timedelta(minutes=5)
    gap_rows[6]["datetime"] = gap_rows[6]["_dt"].strftime("%Y-%m-%d %H:%M:%S")
    gap_event = next(e for e in build_episodes({"TEST": gap_rows}) if e["side"] == "LONG" and int(e["confirmation_bars"]) == 3)
    _, gap_reason = evaluate_event(gap_event, gap_rows, 6)
    assert gap_reason != "OK", "Time gap was not rejected"

    print("SELF-TEST PASSED: episode starts, 1/2/3-bar confirmation, next-bar entry, long/short gross returns and gap rejection")
    print("No project data was read or modified.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PROJECT ALPHA Forward Return Study v0.2")
    parser.add_argument("--date-key", default="20251122_20261121", help="Historical dataset folder key")
    parser.add_argument("--project-root", default=None, help="Project root; default is parent of Python folder")
    parser.add_argument("--self-test", action="store_true", help="Run synthetic tests only")
    args = parser.parse_args()

    if args.self_test:
        return self_test()

    script_path = Path(__file__).resolve()
    project_root = Path(args.project_root).resolve() if args.project_root else script_path.parent.parent
    try:
        return run_study(args.date_key, project_root)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
