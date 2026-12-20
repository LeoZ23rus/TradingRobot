#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PROJECT ALPHA — diagnostic classification of CORE39 historical coverage.

Reads Coverage Audit v0.1 CSVs and writes a separate v0.2 diagnostic directory.
It does NOT edit source M1/M5/indicator archives, does NOT create candles, does
NOT connect to QUIK/MOEX, and does NOT send orders.

Only standard-library modules are used.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Iterable

DEFAULT_HISTORY = Path(
    r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122"
)
INPUT_FILES = {
    "partial": "alpha_multistock_partial_m5_v01.csv",
    "gaps": "alpha_multistock_m1_gaps_v01.csv",
    "daily": "alpha_multistock_daily_coverage_v01.csv",
}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"Required input file not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=";")
        if not reader.fieldnames:
            raise ValueError(f"CSV has no header: {path}")
        return [dict(row) for row in reader]


def parse_dt(value: str) -> datetime:
    return datetime.strptime(value.strip(), "%Y-%m-%d %H:%M:%S")


def as_int(value: str | None, default: int = 0) -> int:
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


def as_float(value: str | None, default: float = 0.0) -> float:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def pct(n: int, d: int) -> float:
    return round((100.0 * n / d), 4) if d else 0.0


def sorted_counter_rows(counter: Counter, key_name: str, count_name: str = "records") -> list[dict]:
    return [
        {key_name: key, count_name: count, "share_pct": pct(count, sum(counter.values()))}
        for key, count in sorted(counter.items(), key=lambda item: (-item[1], str(item[0])))
    ]


def missing_slots(row: dict[str, str]) -> int | None:
    raw = (row.get("missing_minute_slots_observed") or "").strip()
    if raw and raw.upper() != "CROSS_DATE_NOT_COUNTED":
        try:
            return int(float(raw))
        except ValueError:
            pass
    if (row.get("gap_scope") or "").strip().upper() == "SAME_DATE":
        # gap_minutes is the elapsed timestamp difference; absent M1 slots are delta - 1.
        return max(0, int(round(as_float(row.get("gap_minutes")) - 1)))
    return None


def gap_class(scope: str, slots: int | None) -> str:
    if scope.upper() != "SAME_DATE":
        return "CROSS_DATE_EXCLUDED_FROM_INTRADAY"
    if slots is None:
        return "SAME_DATE_UNKNOWN_SLOT_COUNT"
    if slots <= 0:
        return "SAME_DATE_NO_MISSING_SLOT"
    if slots == 1:
        return "INTRADAY_1_MISSING_M1"
    if slots <= 4:
        return "INTRADAY_2_TO_4_MISSING_M1"
    if slots <= 14:
        return "INTRADAY_5_TO_14_MISSING_M1"
    if slots <= 59:
        return "INTRADAY_15_TO_59_MISSING_M1"
    return "INTRADAY_60_PLUS_MISSING_M1"


def run_self_test() -> None:
    # GAZP sample from the user's log: 18:54 -> 18:57 means two absent M1 slots.
    sample = {"gap_scope": "SAME_DATE", "gap_minutes": "3.00", "missing_minute_slots_observed": "2"}
    assert missing_slots(sample) == 2
    assert gap_class("SAME_DATE", 2) == "INTRADAY_2_TO_4_MISSING_M1"
    cross = {"gap_scope": "CROSS_DATE", "gap_minutes": "430.00", "missing_minute_slots_observed": "CROSS_DATE_NOT_COUNTED"}
    assert missing_slots(cross) is None
    assert gap_class("CROSS_DATE", None) == "CROSS_DATE_EXCLUDED_FROM_INTRADAY"
    assert pct(1, 4) == 25.0


def main() -> int:
    parser = argparse.ArgumentParser(description="Classify CORE39 coverage audit records (read-only inputs).")
    parser.add_argument("--history", type=Path, default=DEFAULT_HISTORY,
                        help="History dataset directory containing coverage_audit_v01")
    parser.add_argument("--audit-dir", type=Path, default=None,
                        help="Override input audit directory; default: <history>/coverage_audit_v01")
    parser.add_argument("--output-dir", type=Path, default=None,
                        help="Output directory; default: <history>/coverage_classification_v02")
    parser.add_argument("--self-test", action="store_true", help="Run synthetic logic checks and exit")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        print("SELF-TEST: PASSED")
        print("No files read or written.")
        return 0

    history = args.history.expanduser().resolve()
    audit_dir = (args.audit_dir or (history / "coverage_audit_v01")).expanduser().resolve()
    output_dir = (args.output_dir or (history / "coverage_classification_v02")).expanduser().resolve()

    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(
            f"Output directory already exists and is not empty: {output_dir}\n"
            "Choose a new --output-dir; existing results are never overwritten."
        )
    output_dir.mkdir(parents=True, exist_ok=True)

    inputs = {name: audit_dir / filename for name, filename in INPUT_FILES.items()}
    before_hash = {name: hash_file(path) for name, path in inputs.items()}

    partial = read_csv(inputs["partial"])
    gaps = read_csv(inputs["gaps"])
    daily = read_csv(inputs["daily"])

    required_partial = {"symbol", "datetime", "date", "weekday", "hour", "m1_count", "edge_position", "bar_quality"}
    required_gaps = {"symbol", "previous_m1", "next_m1", "gap_minutes", "gap_scope"}
    required_daily = {"symbol", "date", "m1_rows", "m5_rows", "m5_complete", "m5_partial", "first_m1", "last_m1"}
    for label, rows, required in (("partial", partial, required_partial), ("gaps", gaps, required_gaps), ("daily", daily, required_daily)):
        if not rows:
            raise ValueError(f"Input {label} CSV is empty.")
        missing = required - set(rows[0])
        if missing:
            raise ValueError(f"Input {label} CSV is missing columns: {sorted(missing)}")

    # PARTIAL M5: separate opening/closing edges from interior buckets.
    edge_counts = Counter((r.get("edge_position") or "UNKNOWN").strip() for r in partial)
    quality_counts = Counter((r.get("bar_quality") or "UNKNOWN").strip() for r in partial)
    hour_counts = Counter((r.get("hour") or "UNKNOWN").strip() for r in partial)
    weekday_counts = Counter((r.get("weekday") or "UNKNOWN").strip() for r in partial)
    symbol_stats: dict[str, Counter] = defaultdict(Counter)
    for r in partial:
        sym = (r.get("symbol") or "UNKNOWN").strip()
        edge = (r.get("edge_position") or "UNKNOWN").strip()
        symbol_stats[sym]["partial_total"] += 1
        symbol_stats[sym][edge] += 1
        symbol_stats[sym]["m1_rows_in_partial_bars"] += as_int(r.get("m1_count"))

    edge_rows = sorted_counter_rows(edge_counts, "edge_position")
    quality_rows = sorted_counter_rows(quality_counts, "bar_quality")
    hour_rows = sorted_counter_rows(hour_counts, "hour")
    weekday_rows = sorted_counter_rows(weekday_counts, "weekday")
    symbol_rows = []
    for sym, counts in sorted(symbol_stats.items()):
        total = counts["partial_total"]
        interior = counts.get("INTERIOR_M5_BUCKET", 0)
        symbol_rows.append({
            "symbol": sym,
            "partial_total": total,
            "first_edge": counts.get("FIRST_M5_OF_DAY", 0),
            "last_edge": counts.get("LAST_M5_OF_DAY", 0),
            "interior_partial": interior,
            "interior_share_of_partials_pct": pct(interior, total),
            "m1_rows_inside_partial_bars": counts.get("m1_rows_in_partial_bars", 0),
        })
    symbol_rows.sort(key=lambda r: (-r["interior_partial"], -r["partial_total"], r["symbol"]))

    partial_detail_rows = []
    for r in partial:
        dt = parse_dt(r["datetime"])
        partial_detail_rows.append({
            "symbol": r.get("symbol", ""), "datetime": r.get("datetime", ""),
            "date": r.get("date", ""), "weekday": r.get("weekday", ""),
            "hour": r.get("hour", ""), "m1_count": as_int(r.get("m1_count")),
            "present_offsets": r.get("present_offsets", ""), "missing_offsets": r.get("missing_offsets", ""),
            "edge_position": r.get("edge_position", ""), "bar_quality": r.get("bar_quality", ""),
            "first_m1": r.get("first_m1", ""), "last_m1": r.get("last_m1", ""),
            "diagnostic_class": (
                "SESSION_EDGE_CANDIDATE_DO_NOT_ASSUME_FEED_ERROR"
                if r.get("edge_position", "").strip() in {"FIRST_M5_OF_DAY", "LAST_M5_OF_DAY"}
                else "INTERIOR_PARTIAL_REQUIRES_REVIEW_NOT_AUTOMATICALLY_BAD"
            ),
        })

    # M1 gaps: cross-date is kept for reference but excluded from intraday gap buckets.
    scope_counts = Counter((r.get("gap_scope") or "UNKNOWN").strip() for r in gaps)
    gap_class_counts = Counter()
    gap_symbol_counts: dict[str, Counter] = defaultdict(Counter)
    gap_hour_counts = Counter()
    gap_weekday_counts = Counter()
    gap_detail_rows = []
    for r in gaps:
        scope = (r.get("gap_scope") or "UNKNOWN").strip()
        slots = missing_slots(r)
        cls = gap_class(scope, slots)
        gap_class_counts[cls] += 1
        sym = (r.get("symbol") or "UNKNOWN").strip()
        gap_symbol_counts[sym][cls] += 1
        prev = parse_dt(r["previous_m1"])
        nxt = parse_dt(r["next_m1"])
        if scope.upper() == "SAME_DATE":
            gap_hour_counts[f"{prev.hour:02d}"] += 1
            gap_weekday_counts[prev.strftime("%A")] += 1
        gap_detail_rows.append({
            "symbol": sym, "previous_m1": r.get("previous_m1", ""), "next_m1": r.get("next_m1", ""),
            "gap_minutes": as_float(r.get("gap_minutes")),
            "missing_minute_slots_observed": slots if slots is not None else "CROSS_DATE_NOT_COUNTED",
            "gap_scope": scope, "diagnostic_class": cls,
            "review_note": (
                "Intraday absence: could be no trade, trading pause, or data omission; verify before treating as defect."
                if scope.upper() == "SAME_DATE" else
                "Between-date/session transition; exclude from intraday missing-minute statistics."
            ),
        })

    gap_symbol_rows = []
    for sym, counts in sorted(gap_symbol_counts.items()):
        row = {"symbol": sym, "all_gap_records": sum(counts.values())}
        for cls in sorted(gap_class_counts):
            row[cls] = counts.get(cls, 0)
        gap_symbol_rows.append(row)
    gap_symbol_rows.sort(key=lambda r: (-sum(v for k, v in r.items() if k.startswith("INTRADAY_")), r["symbol"]))

    # Daily coverage is a separate session-shape view; this does not impose an exchange calendar.
    daily_by_symbol: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in daily:
        daily_by_symbol[(r.get("symbol") or "UNKNOWN").strip()].append(r)
    daily_edge_rows = []
    for sym, rows in sorted(daily_by_symbol.items()):
        first_times = [parse_dt(r["first_m1"]).strftime("%H:%M:%S") for r in rows if r.get("first_m1")]
        last_times = [parse_dt(r["last_m1"]).strftime("%H:%M:%S") for r in rows if r.get("last_m1")]
        first_counts, last_counts = Counter(first_times), Counter(last_times)
        total_m1 = sum(as_int(r.get("m1_rows")) for r in rows)
        total_m5 = sum(as_int(r.get("m5_rows")) for r in rows)
        complete = sum(as_int(r.get("m5_complete")) for r in rows)
        partial_n = sum(as_int(r.get("m5_partial")) for r in rows)
        daily_edge_rows.append({
            "symbol": sym, "observed_dates": len(rows), "total_m1_rows": total_m1,
            "total_m5_rows": total_m5, "complete_m5": complete, "partial_m5": partial_n,
            "complete_m5_pct": pct(complete, total_m5),
            "most_common_first_m1": first_counts.most_common(1)[0][0] if first_counts else "",
            "most_common_first_m1_days": first_counts.most_common(1)[0][1] if first_counts else 0,
            "most_common_last_m1": last_counts.most_common(1)[0][0] if last_counts else "",
            "most_common_last_m1_days": last_counts.most_common(1)[0][1] if last_counts else 0,
            "interpretation": "Observed data edges only; compare with official session calendar before classifying as valid/invalid."
        })

    # Largest same-date gaps are emitted for analyst review, not labelled feed failures.
    same_date_details = [r for r in gap_detail_rows if r["gap_scope"].upper() == "SAME_DATE"]
    same_date_details.sort(key=lambda r: (-as_float(str(r["missing_minute_slots_observed"])), r["symbol"], r["previous_m1"]))
    review_queue = same_date_details[:500]

    write_csv(output_dir / "partial_m5_by_edge_v02.csv", edge_rows, ["edge_position", "records", "share_pct"])
    write_csv(output_dir / "partial_m5_by_quality_v02.csv", quality_rows, ["bar_quality", "records", "share_pct"])
    write_csv(output_dir / "partial_m5_by_hour_v02.csv", hour_rows, ["hour", "records", "share_pct"])
    write_csv(output_dir / "partial_m5_by_weekday_v02.csv", weekday_rows, ["weekday", "records", "share_pct"])
    write_csv(output_dir / "partial_m5_by_symbol_v02.csv", symbol_rows, [
        "symbol", "partial_total", "first_edge", "last_edge", "interior_partial",
        "interior_share_of_partials_pct", "m1_rows_inside_partial_bars"])
    write_csv(output_dir / "partial_m5_detail_classified_v02.csv", partial_detail_rows, list(partial_detail_rows[0].keys()))
    write_csv(output_dir / "m1_gaps_by_scope_v02.csv", sorted_counter_rows(scope_counts, "gap_scope"), ["gap_scope", "records", "share_pct"])
    write_csv(output_dir / "m1_gaps_by_class_v02.csv", sorted_counter_rows(gap_class_counts, "diagnostic_class"), ["diagnostic_class", "records", "share_pct"])
    write_csv(output_dir / "m1_gaps_by_hour_v02.csv", sorted_counter_rows(gap_hour_counts, "previous_m1_hour"), ["previous_m1_hour", "records", "share_pct"])
    write_csv(output_dir / "m1_gaps_by_weekday_v02.csv", sorted_counter_rows(gap_weekday_counts, "previous_m1_weekday"), ["previous_m1_weekday", "records", "share_pct"])
    gap_sym_fields = ["symbol", "all_gap_records"] + sorted(gap_class_counts)
    write_csv(output_dir / "m1_gaps_by_symbol_v02.csv", gap_symbol_rows, gap_sym_fields)
    write_csv(output_dir / "m1_gaps_detail_classified_v02.csv", gap_detail_rows, list(gap_detail_rows[0].keys()))
    write_csv(output_dir / "m1_intraday_gap_review_queue_top500_v02.csv", review_queue, list(review_queue[0].keys()) if review_queue else ["symbol", "previous_m1", "next_m1"])
    write_csv(output_dir / "daily_session_edge_profile_v02.csv", daily_edge_rows, list(daily_edge_rows[0].keys()))

    after_hash = {name: hash_file(path) for name, path in inputs.items()}
    source_unchanged = before_hash == after_hash
    symbols = sorted({(r.get("symbol") or "").strip() for r in daily if r.get("symbol")})
    same_day_n = scope_counts.get("SAME_DATE", 0)
    cross_date_n = scope_counts.get("CROSS_DATE", 0)
    total_partial = len(partial)
    interior_n = edge_counts.get("INTERIOR_M5_BUCKET", 0)
    edge_n = total_partial - interior_n

    report = [
        "# PROJECT ALPHA — CORE39 Coverage Classification v0.2",
        "",
        "## Purpose and safety",
        "This is a diagnostic classification of existing Coverage Audit v0.1 rows. It does not establish the cause of missing M1 records. A missing minute in a historical trade-candle series may reflect no executed trades, a trading pause/session condition, or a data omission; the CSV alone cannot distinguish these causes.",
        "",
        "Source files are read-only. No M1/M5/indicator archive is changed, no candles are synthesized, there is no network/QUIK connection, and no orders are sent.",
        "",
        "## Input totals",
        f"- Symbols found in daily coverage: **{len(symbols)}**",
        f"- Partial M5 records: **{total_partial:,}**",
        f"- Partial M5 interior buckets: **{interior_n:,}** ({pct(interior_n, total_partial):.2f}% of partial records)",
        f"- Partial M5 day-edge buckets (first/last): **{edge_n:,}** ({pct(edge_n, total_partial):.2f}%)",
        f"- M1 gap records, SAME_DATE: **{same_day_n:,}**",
        f"- M1 gap records, CROSS_DATE: **{cross_date_n:,}** (excluded from intraday gap buckets)",
        f"- Daily coverage rows: **{len(daily):,}**",
        "",
        "## Partial M5 breakdown by edge position",
    ]
    report += [f"- `{r['edge_position']}`: {r['records']:,} ({r['share_pct']:.2f}%)" for r in edge_rows]
    report += ["", "## Partial M5 breakdown by bar quality"]
    report += [f"- `{r['bar_quality']}`: {r['records']:,} ({r['share_pct']:.2f}%)" for r in quality_rows]
    report += ["", "## M1 gap classification"]
    report += [f"- `{r['diagnostic_class']}`: {r['records']:,} ({r['share_pct']:.2f}%)" for r in sorted_counter_rows(gap_class_counts, "diagnostic_class")]
    report += [
        "",
        "## Interpretation rules",
        "1. `FIRST_M5_OF_DAY` and `LAST_M5_OF_DAY` are boundary candidates. Validate against the official MOEX trading calendar/session structure before deciding whether to exclude or retain them.",
        "2. `INTERIOR_M5_BUCKET` is not a normal first/last data boundary in the observed date. It requires investigation, but it is **not automatically a feed error**.",
        "3. SAME_DATE M1 gaps are grouped by absent minute slots. CROSS_DATE transitions are kept in the detail file but excluded from intraday gap-size statistics.",
        "4. The daily first/last M1 profile describes observed records only; it does not substitute for the exchange calendar, auction schedule, halts, or an independent quote/trade feed.",
        "5. Do not forward-fill, interpolate, or synthesize M1/M5 bars for research signals.",
        "",
        "## Main output files",
        "- `partial_m5_by_edge_v02.csv`, `partial_m5_by_quality_v02.csv`, `partial_m5_by_hour_v02.csv`, `partial_m5_by_weekday_v02.csv`, `partial_m5_by_symbol_v02.csv`",
        "- `partial_m5_detail_classified_v02.csv`",
        "- `m1_gaps_by_scope_v02.csv`, `m1_gaps_by_class_v02.csv`, `m1_gaps_by_hour_v02.csv`, `m1_gaps_by_weekday_v02.csv`, `m1_gaps_by_symbol_v02.csv`",
        "- `m1_gaps_detail_classified_v02.csv`, `m1_intraday_gap_review_queue_top500_v02.csv`",
        "- `daily_session_edge_profile_v02.csv`",
        "",
        "## Integrity and status",
        f"- Input hashes unchanged after run: **{source_unchanged}**",
        f"- Expected CORE39 symbol count observed: **{len(symbols) == 39}** (observed {len(symbols)})",
        "- Diagnostic output does not approve data for signal generation or trading.",
        "- Final status: **PASS** if inputs parsed and hashes are unchanged; this is a file/logic QA status only.",
        "",
    ]
    (output_dir / "PROJECT_ALPHA_COVERAGE_CLASSIFICATION_V02.md").write_text("\n".join(report), encoding="utf-8")
    metadata = {
        "version": "0.2",
        "history_dir": str(history),
        "input_audit_dir": str(audit_dir),
        "output_dir": str(output_dir),
        "symbol_count": len(symbols),
        "partial_m5_rows": len(partial),
        "m1_gap_rows": len(gaps),
        "same_date_gap_rows": same_day_n,
        "cross_date_gap_rows": cross_date_n,
        "daily_coverage_rows": len(daily),
        "source_unchanged": source_unchanged,
        "input_sha256_before": before_hash,
        "input_sha256_after": after_hash,
        "created_local": datetime.now().astimezone().isoformat(timespec="seconds"),
        "network_access": False,
        "quik_connection": False,
        "orders_sent": False,
    }
    (output_dir / "alpha_multistock_coverage_classification_meta_v02.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("\n========== COVERAGE CLASSIFICATION V0.2 ==========")
    print(f"Symbols: {len(symbols)}")
    print(f"Partial M5: {len(partial):,}; interior: {interior_n:,}; day-edge: {edge_n:,}")
    print(f"M1 gap records: same-date {same_day_n:,}; cross-date {cross_date_n:,}")
    print(f"Daily coverage rows: {len(daily):,}")
    print(f"Source CSV SHA256 unchanged: {source_unchanged}")
    print(f"Output: {output_dir}")
    print("STATUS: COVERAGE CLASSIFICATION V0.2 PASSED" if source_unchanged else "STATUS: FAILED — SOURCE HASH CHANGED")
    print("No candles created. No network/QUIK connection. No orders sent.")
    return 0 if source_unchanged else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
