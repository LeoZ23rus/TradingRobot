from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

# ============================================================
# PROJECT ALPHA
# MODULE: MULTI-STOCK SCANNER BEHAVIOUR DIAGNOSTICS
# VERSION: 0.1
# MODE: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS
# ============================================================

VERSION = "0.1"
DEFAULT_SYMBOLS = ["GAZP", "LKOH", "SBER", "OZON", "T"]
DELIMITER = ";"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
EXPECTED_INTERVAL_MINUTES = 5
WATCH_LABELS = {"LONG_SETUP_WATCH", "DOWNSIDE_PRESSURE_WATCH"}
KNOWN_LABELS = {
    "LONG_SETUP_WATCH", "DOWNSIDE_PRESSURE_WATCH", "CONFLICTED", "MIXED",
    "NO_CLEAR_SETUP", "DATA_GAP_REVIEW", "WARMUP", "DATA_BLOCKED", "PENDING",
}
REQUIRED = {
    "datetime", "symbol", "session_date", "session_type", "session_phase",
    "scanner_ready", "candidate_status", "long_setup_score", "downside_pressure_score",
    "volatility_regime", "data_continuity_state",
}


def parse_dt(value: str, context: str) -> datetime:
    try:
        return datetime.strptime(value.strip(), TIME_FORMAT)
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"Invalid datetime in {context}: {value!r}") from exc


def number(value: str, context: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid numeric value in {context}: {value!r}") from exc
    if not math.isfinite(result):
        raise ValueError(f"Non-finite numeric value in {context}: {value!r}")
    return result


def read_history(path: Path) -> tuple[dict[str, list[dict[str, str]]], int]:
    if not path.is_file():
        raise FileNotFoundError(f"Scanner history not found: {path}")
    grouped: dict[str, list[dict[str, str]]] = {s: [] for s in DEFAULT_SYMBOLS}
    total = 0
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle, delimiter=DELIMITER)
        columns = set(reader.fieldnames or [])
        missing = sorted(REQUIRED - columns)
        if missing:
            raise ValueError(f"Missing required columns in {path.name}: {missing}")
        for line_no, raw in enumerate(reader, start=2):
            if None in raw:
                raise ValueError(f"Malformed CSV row at {path.name}:{line_no}")
            row = {k: (v or "").strip() for k, v in raw.items() if k is not None}
            symbol = row["symbol"]
            if symbol not in grouped:
                raise ValueError(f"Unexpected symbol {symbol!r} at line {line_no}")
            parse_dt(row["datetime"], f"{path.name}:{line_no}")
            if row["scanner_ready"] not in {"Y", "N"}:
                raise ValueError(f"Invalid scanner_ready at line {line_no}: {row['scanner_ready']!r}")
            if row["scanner_ready"] == "Y":
                for field in ("long_setup_score", "downside_pressure_score"):
                    value = number(row[field], f"{path.name}:{line_no}:{field}")
                    if value < 0 or value > 100 or not value.is_integer():
                        raise ValueError(f"Score outside integer 0..100 at line {line_no}:{field}={value}")
                if row["candidate_status"] not in KNOWN_LABELS:
                    raise ValueError(f"Unknown candidate_status at line {line_no}: {row['candidate_status']!r}")
            grouped[symbol].append(row)
            total += 1

    for symbol, rows in grouped.items():
        if not rows:
            raise ValueError(f"No rows found for required symbol {symbol}")
        prev = None
        seen = set()
        for row in rows:
            stamp = parse_dt(row["datetime"], f"{symbol} order check")
            if row["datetime"] in seen:
                raise ValueError(f"Duplicate timestamp for {symbol}: {row['datetime']}")
            seen.add(row["datetime"])
            if prev is not None and stamp <= prev:
                raise ValueError(f"Non-chronological rows for {symbol}: {row['datetime']}")
            prev = stamp
    return grouped, total


def percentile(values: list[float], q: float) -> float | str:
    if not values:
        return ""
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return ordered[lo]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def fmt(value: Any, digits: int = 2) -> str:
    if value == "" or value is None:
        return ""
    return f"{float(value):.{digits}f}"


def write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("x", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, delimiter=DELIMITER, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def ready_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [r for r in rows if r["scanner_ready"] == "Y"]


def find_episodes(symbol: str, rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    episodes: list[dict[str, Any]] = []
    active_label: str | None = None
    active_rows: list[dict[str, str]] = []

    def flush() -> None:
        nonlocal active_label, active_rows
        if not active_rows or active_label is None:
            active_label, active_rows = None, []
            return
        first, last = active_rows[0], active_rows[-1]
        start = parse_dt(first["datetime"], "episode start")
        end = parse_dt(last["datetime"], "episode end")
        episodes.append({
            "symbol": symbol,
            "watch_type": active_label,
            "start_datetime": first["datetime"],
            "end_datetime": last["datetime"],
            "bar_count": len(active_rows),
            "elapsed_span_minutes": int((end - start).total_seconds() / 60),
            "start_session_date": first["session_date"],
            "end_session_date": last["session_date"],
            "start_long_score": first["long_setup_score"],
            "end_long_score": last["long_setup_score"],
            "start_downside_score": first["downside_pressure_score"],
            "end_downside_score": last["downside_pressure_score"],
        })
        active_label, active_rows = None, []

    prev_stamp: datetime | None = None
    for row in rows:
        stamp = parse_dt(row["datetime"], f"{symbol} episode")
        label = row["candidate_status"]
        is_watch = label in WATCH_LABELS
        contiguous = prev_stamp is not None and (stamp - prev_stamp).total_seconds() == EXPECTED_INTERVAL_MINUTES * 60
        if not is_watch:
            flush()
        elif active_label is None:
            active_label, active_rows = label, [row]
        elif not contiguous or label != active_label:
            flush()
            active_label, active_rows = label, [row]
        else:
            active_rows.append(row)
        prev_stamp = stamp
    flush()
    return episodes


def analyse_symbol(symbol: str, all_rows: list[dict[str, str]]) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    rows = ready_rows(all_rows)
    statuses = Counter(r["candidate_status"] for r in rows)
    vol_states = Counter(r["volatility_regime"] for r in rows)
    continuity = Counter(r["data_continuity_state"] for r in rows)
    long_scores = [number(r["long_setup_score"], f"{symbol} long score") for r in rows]
    down_scores = [number(r["downside_pressure_score"], f"{symbol} downside score") for r in rows]
    episodes = find_episodes(symbol, rows)
    long_eps = [e for e in episodes if e["watch_type"] == "LONG_SETUP_WATCH"]
    down_eps = [e for e in episodes if e["watch_type"] == "DOWNSIDE_PRESSURE_WATCH"]

    def score_stats(values: list[float], prefix: str, out: dict[str, Any]) -> None:
        out[f"{prefix}_mean"] = fmt(statistics.fmean(values) if values else "")
        out[f"{prefix}_median"] = fmt(statistics.median(values) if values else "")
        out[f"{prefix}_p90"] = fmt(percentile(values, 0.90))
        out[f"{prefix}_max"] = fmt(max(values) if values else "")

    out: dict[str, Any] = {
        "symbol": symbol,
        "source_rows": len(all_rows),
        "scanner_ready_rows": len(rows),
        "scanner_ready_pct_of_source": fmt(100 * len(rows) / len(all_rows) if all_rows else 0),
    }
    for label in sorted(KNOWN_LABELS):
        count = statuses[label]
        key = label.lower()
        out[f"{key}_rows"] = count
        out[f"{key}_pct"] = fmt(100 * count / len(rows) if rows else 0)
    score_stats(long_scores, "long_score", out)
    score_stats(down_scores, "downside_score", out)
    out.update({
        "long_watch_episodes": len(long_eps),
        "long_watch_median_bars": fmt(statistics.median(e["bar_count"] for e in long_eps)) if long_eps else "",
        "long_watch_max_bars": max((e["bar_count"] for e in long_eps), default=0),
        "downside_watch_episodes": len(down_eps),
        "downside_watch_median_bars": fmt(statistics.median(e["bar_count"] for e in down_eps)) if down_eps else "",
        "downside_watch_max_bars": max((e["bar_count"] for e in down_eps), default=0),
        "volatility_regime_counts": " | ".join(f"{k}:{v}" for k, v in sorted(vol_states.items())),
        "continuity_state_counts": " | ".join(f"{k}:{v}" for k, v in sorted(continuity.items())),
        "first_scanner_datetime": rows[0]["datetime"] if rows else "",
        "last_scanner_datetime": rows[-1]["datetime"] if rows else "",
    })

    # Score bucket counts, separately for long and downside scores.
    bucket_defs = [(0, 19, "00_19"), (20, 39, "20_39"), (40, 59, "40_59"),
                   (60, 69, "60_69"), (70, 79, "70_79"), (80, 89, "80_89"), (90, 100, "90_100")]
    bucket_rows: list[dict[str, Any]] = []
    for side, vals in (("LONG", long_scores), ("DOWNSIDE", down_scores)):
        for lo, hi, name in bucket_defs:
            count = sum(1 for v in vals if lo <= v <= hi)
            bucket_rows.append({"symbol": symbol, "score_side": side, "score_bucket": name,
                                "score_min": lo, "score_max": hi, "row_count": count,
                                "row_pct": fmt(100 * count / len(vals) if vals else 0)})

    # Count transitions only across adjacent five-minute scanner bars.
    trans = Counter()
    for prev, cur in zip(rows, rows[1:]):
        prev_dt = parse_dt(prev["datetime"], "transition previous")
        cur_dt = parse_dt(cur["datetime"], "transition current")
        if (cur_dt - prev_dt).total_seconds() == EXPECTED_INTERVAL_MINUTES * 60:
            trans[(prev["candidate_status"], cur["candidate_status"])] += 1
    transition_rows = [{"symbol": symbol, "from_status": a, "to_status": b, "transition_count": n}
                       for (a, b), n in sorted(trans.items())]
    return out, bucket_rows, episodes, transition_rows


def build_daily_last(grouped: dict[str, list[dict[str, str]]]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for symbol, all_rows in grouped.items():
        latest_by_day: dict[str, dict[str, str]] = {}
        for row in all_rows:
            if row["scanner_ready"] == "Y":
                latest_by_day[row["session_date"]] = row
        for day, row in sorted(latest_by_day.items()):
            output.append({
                "session_date": day, "symbol": symbol, "last_scanner_datetime": row["datetime"],
                "candidate_status": row["candidate_status"],
                "long_setup_score": row["long_setup_score"],
                "downside_pressure_score": row["downside_pressure_score"],
                "volatility_regime": row["volatility_regime"],
                "data_continuity_state": row["data_continuity_state"],
                "session_type": row["session_type"], "session_phase": row["session_phase"],
            })
    return sorted(output, key=lambda r: (r["session_date"], r["symbol"]))


def build_cross_section(daily: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in daily:
        by_day[row["session_date"]].append(row)
    result = []
    for day, rows in sorted(by_day.items()):
        long_watch = sum(r["candidate_status"] == "LONG_SETUP_WATCH" for r in rows)
        down_watch = sum(r["candidate_status"] == "DOWNSIDE_PRESSURE_WATCH" for r in rows)
        ranked_long = sorted(rows, key=lambda r: (-int(r["long_setup_score"]), r["symbol"]))
        ranked_down = sorted(rows, key=lambda r: (-int(r["downside_pressure_score"]), r["symbol"]))
        best_long = ranked_long[0] if ranked_long else {}
        best_down = ranked_down[0] if ranked_down else {}
        result.append({
            "session_date": day, "symbols_with_daily_scanner_row": len(rows),
            "long_watch_symbols": long_watch, "downside_watch_symbols": down_watch,
            "best_long_symbol": best_long.get("symbol", ""),
            "best_long_score": best_long.get("long_setup_score", ""),
            "best_downside_symbol": best_down.get("symbol", ""),
            "best_downside_score": best_down.get("downside_pressure_score", ""),
        })
    return result


def write_report(path: Path, date_key: str, total_rows: int, symbol_summaries: list[dict[str, Any]], daily: list[dict[str, Any]], episodes: list[dict[str, Any]]) -> None:
    ready_total = sum(int(s["scanner_ready_rows"]) for s in symbol_summaries)
    lines = [
        "# PROJECT ALPHA — Multi-Stock Scanner Behaviour Diagnostics v0.1", "",
        f"Dataset: `{date_key}`", "", "## Scope", "",
        "Read-only descriptive analysis of the already-produced Scanner v0.1 history file.",
        "No source files are changed. No network, QUIK, broker connection, or orders.", "",
        f"- Source history rows: **{total_rows:,}**",
        f"- Scanner-ready rows analysed: **{ready_total:,}**",
        f"- Daily symbol snapshots: **{len(daily):,}**",
        f"- Watch episodes: **{len(episodes):,}**", "",
        "## Per-symbol status and score summary", "",
        "| Symbol | Ready rows | Long watch | Downside watch | Mixed/conflicted | No clear | Gap review | Long episodes | Downside episodes |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for s in symbol_summaries:
        lines.append(
            f"| {s['symbol']} | {int(s['scanner_ready_rows']):,} | {int(s['long_setup_watch_rows']):,} "
            f"({s['long_setup_watch_pct']}%) | {int(s['downside_pressure_watch_rows']):,} "
            f"({s['downside_pressure_watch_pct']}%) | "
            f"{int(s['mixed_rows'] + s['conflicted_rows']):,} | {int(s['no_clear_setup_rows']):,} | "
            f"{int(s['data_gap_review_rows']):,} | {int(s['long_watch_episodes']):,} | "
            f"{int(s['downside_watch_episodes']):,} |"
        )
    lines += ["", "## Interpretation guardrails", "",
              "- Scores are heuristic points, not probabilities.",
              "- A watch label is a research flag, not a buy/sell recommendation.",
              "- Repeated adjacent five-minute rows are not independent observations.",
              "- Daily snapshots and episode lengths describe signal behaviour only; they do not measure returns.",
              "- No profitability conclusion can be drawn without forward-return analysis, transaction costs, slippage, and walk-forward/out-of-sample testing.",
              "- This dataset ends with an incomplete latest session; treat the final session snapshot as provisional.", "",
              "## Generated files", "",
              "- `scanner_diagnostics_by_symbol_v01.csv` — per-symbol status frequencies, score statistics, volatility and continuity counts.",
              "- `scanner_diagnostics_score_buckets_v01.csv` — long/downside score histograms.",
              "- `scanner_diagnostics_watch_episodes_v01.csv` — uninterrupted five-minute watch episodes.",
              "- `scanner_diagnostics_transitions_v01.csv` — adjacent five-minute label transitions.",
              "- `scanner_diagnostics_daily_last_v01.csv` — final scanner-ready bar per symbol per session date.",
              "- `scanner_diagnostics_daily_cross_section_v01.csv` — cross-sectional daily watch counts and strongest scores.", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def run_self_test() -> None:
    vals = [1.0, 2.0, 3.0, 4.0]
    assert percentile(vals, 0.5) == 2.5
    assert percentile([7.0], 0.9) == 7.0
    base = {"symbol": "SBER", "session_date": "2026-01-01", "long_setup_score": "75",
            "downside_pressure_score": "20", "candidate_status": "LONG_SETUP_WATCH"}
    times = ["2026-01-01 10:00:00", "2026-01-01 10:05:00", "2026-01-01 10:15:00",
             "2026-01-01 10:20:00", "2026-01-01 10:25:00"]
    labels = ["LONG_SETUP_WATCH", "LONG_SETUP_WATCH", "LONG_SETUP_WATCH",
              "DOWNSIDE_PRESSURE_WATCH", "DOWNSIDE_PRESSURE_WATCH"]
    rows = []
    for t, label in zip(times, labels):
        row = dict(base, datetime=t, candidate_status=label)
        rows.append(row)
    eps = find_episodes("SBER", rows)
    assert len(eps) == 3, eps
    assert [e["bar_count"] for e in eps] == [2, 1, 2], eps
    assert eps[0]["elapsed_span_minutes"] == 5
    print("SELF-TEST PASSED: quantiles, watch episodes, gap splitting and label switching")
    print("No project data was read or modified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="PROJECT ALPHA scanner behaviour diagnostics v0.1")
    parser.add_argument("--date-key", default="20260824_20261121")
    parser.add_argument("--scanner-dir", default="", help="Optional explicit scanner output directory")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        return 0

    project_root = Path(__file__).resolve().parents[1]
    if args.scanner_dir:
        scanner_dir = Path(args.scanner_dir).expanduser().resolve()
    else:
        scanner_dir = (project_root / "TradingRobotData" / "alpha_multistock_history_v01" /
                       args.date_key / "coverage_audit_v01" / "multistock_scanner_v01")
    history_path = scanner_dir / "alpha_multistock_scanner_history_v01.csv"
    output_dir = scanner_dir.parent / "multistock_scanner_diagnostics_v01"

    print("=" * 76)
    print("PROJECT ALPHA — MULTI-STOCK SCANNER BEHAVIOUR DIAGNOSTICS v0.1")
    print(f"Dataset: {args.date_key}")
    print("Mode: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS")
    print("=" * 76)
    print(f"Input: {history_path}")
    grouped, total_rows = read_history(history_path)

    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"Refusing to overwrite non-empty diagnostics folder: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    summary_rows: list[dict[str, Any]] = []
    score_bucket_rows: list[dict[str, Any]] = []
    episode_rows: list[dict[str, Any]] = []
    transition_rows: list[dict[str, Any]] = []
    for symbol in DEFAULT_SYMBOLS:
        summary, buckets, episodes, transitions = analyse_symbol(symbol, grouped[symbol])
        summary_rows.append(summary)
        score_bucket_rows.extend(buckets)
        episode_rows.extend(episodes)
        transition_rows.extend(transitions)

    daily_rows = build_daily_last(grouped)
    cross_rows = build_cross_section(daily_rows)

    summary_fields = list(summary_rows[0].keys())
    write_csv(output_dir / "scanner_diagnostics_by_symbol_v01.csv", summary_fields, summary_rows)
    write_csv(output_dir / "scanner_diagnostics_score_buckets_v01.csv",
              ["symbol", "score_side", "score_bucket", "score_min", "score_max", "row_count", "row_pct"], score_bucket_rows)
    write_csv(output_dir / "scanner_diagnostics_watch_episodes_v01.csv",
              ["symbol", "watch_type", "start_datetime", "end_datetime", "bar_count", "elapsed_span_minutes",
               "start_session_date", "end_session_date", "start_long_score", "end_long_score",
               "start_downside_score", "end_downside_score"], episode_rows)
    write_csv(output_dir / "scanner_diagnostics_transitions_v01.csv",
              ["symbol", "from_status", "to_status", "transition_count"], transition_rows)
    write_csv(output_dir / "scanner_diagnostics_daily_last_v01.csv",
              ["session_date", "symbol", "last_scanner_datetime", "candidate_status", "long_setup_score",
               "downside_pressure_score", "volatility_regime", "data_continuity_state", "session_type", "session_phase"], daily_rows)
    write_csv(output_dir / "scanner_diagnostics_daily_cross_section_v01.csv",
              ["session_date", "symbols_with_daily_scanner_row", "long_watch_symbols", "downside_watch_symbols",
               "best_long_symbol", "best_long_score", "best_downside_symbol", "best_downside_score"], cross_rows)
    write_report(output_dir / "PROJECT_ALPHA_SCANNER_BEHAVIOUR_DIAGNOSTICS_V01.md",
                 args.date_key, total_rows, summary_rows, daily_rows, episode_rows)

    ready_total = sum(int(r["scanner_ready_rows"]) for r in summary_rows)
    print(f"Source rows: {total_rows}")
    print(f"Scanner-ready rows analysed: {ready_total}")
    print(f"Daily symbol snapshots: {len(daily_rows)}")
    print(f"Watch episodes: {len(episode_rows)}")
    print("\nPER-SYMBOL STATUS FREQUENCY")
    for r in summary_rows:
        print(f"{r['symbol']}: ready={r['scanner_ready_rows']}; "
              f"long={r['long_setup_watch_rows']} ({r['long_setup_watch_pct']}%); "
              f"downside={r['downside_pressure_watch_rows']} ({r['downside_pressure_watch_pct']}%); "
              f"gap_review={r['data_gap_review_rows']}; "
              f"long_episodes={r['long_watch_episodes']}; downside_episodes={r['downside_watch_episodes']}")
    print(f"\nSTATUS: DIAGNOSTICS COMPLETED")
    print(f"Output: {output_dir}")
    print("Original scanner files were not modified. No orders.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        raise SystemExit(1)
