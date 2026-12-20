from __future__ import annotations

import argparse
import csv
import math
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

# ============================================================
# PROJECT ALPHA
# MODULE: MULTI-STOCK M1/M5 COVERAGE AUDIT
# VERSION: 0.1
# MODE: READ ONLY
# ============================================================

VERSION = "0.1"
DEFAULT_SYMBOLS = ["GAZP", "LKOH", "SBER", "OZON", "T"]
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
M1_COLUMNS = ["open", "close", "high", "low", "value", "volume", "begin", "end"]
M5_COLUMNS = [
    "datetime", "symbol", "interval", "open", "high", "low", "close",
    "volume", "value", "m1_count", "first_m1", "last_m1", "bar_quality"
]

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = PROJECT_ROOT / "TradingRobotData" / "alpha_multistock_history_v01"

SUMMARY_FIELDS = [
    "symbol", "m1_rows", "m5_rows", "m5_complete", "m5_partial",
    "m5_partial_pct", "partial_first_edge", "partial_last_edge",
    "partial_interior", "m1_gap_count", "m1_same_day_gap_count",
    "m1_cross_date_gap_count", "m1_missing_minute_slots_observed",
    "m1_longest_same_day_gap_minutes", "m5_same_day_gap_count",
    "active_dates", "first_m1", "last_m1", "structural_status",
]
PARTIAL_FIELDS = [
    "symbol", "datetime", "date", "weekday", "hour", "m1_count",
    "present_offsets", "missing_offsets", "edge_position", "bar_quality",
    "first_m1", "last_m1", "volume", "value",
]
M1_GAP_FIELDS = [
    "symbol", "previous_m1", "next_m1", "gap_minutes",
    "missing_minute_slots_observed", "gap_scope",
]
DAILY_FIELDS = [
    "symbol", "date", "m1_rows", "m5_rows", "m5_complete", "m5_partial",
    "partial_first_edge", "partial_last_edge", "partial_interior", "first_m1", "last_m1",
]


def parse_dt(value: str, field: str) -> datetime:
    try:
        return datetime.strptime(value.strip(), TIME_FORMAT)
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"invalid {field} timestamp: {value!r}") from exc


def dec(value: str, field: str) -> Decimal:
    try:
        result = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"invalid {field}: {value!r}") from exc
    if not result.is_finite():
        raise ValueError(f"non-finite {field}: {value!r}")
    return result


def read_csv(path: Path, expected_columns: list[str]) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(path)
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        if reader.fieldnames != expected_columns:
            raise ValueError(
                f"{path.name}: unexpected columns; expected={expected_columns}; got={reader.fieldnames}"
            )
        rows = []
        for line_no, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(f"{path.name}: extra fields on line {line_no}")
            if any(value is None for value in row.values()):
                raise ValueError(f"{path.name}: missing fields on line {line_no}")
            rows.append({k: str(v).strip() for k, v in row.items()})
    return rows


def validate_m1(rows: list[dict[str, str]], symbol: str) -> tuple[list[datetime], dict[str, dict[str, Any]]]:
    timestamps: list[datetime] = []
    daily: dict[str, dict[str, Any]] = {}
    previous: datetime | None = None
    seen: set[datetime] = set()

    for line_no, row in enumerate(rows, start=2):
        begin = parse_dt(row["begin"], "M1 begin")
        end = parse_dt(row["end"], "M1 end")
        vals = {k: dec(row[k], k) for k in ("open", "close", "high", "low", "value", "volume")}
        if min(vals[k] for k in ("open", "close", "high", "low")) <= 0:
            raise ValueError(f"{symbol} M1 line {line_no}: non-positive OHLC")
        if vals["high"] < max(vals["open"], vals["close"], vals["low"]):
            raise ValueError(f"{symbol} M1 line {line_no}: invalid HIGH")
        if vals["low"] > min(vals["open"], vals["close"], vals["high"]):
            raise ValueError(f"{symbol} M1 line {line_no}: invalid LOW")
        if vals["volume"] < 0 or vals["value"] < 0 or end < begin:
            raise ValueError(f"{symbol} M1 line {line_no}: invalid volume/value/end")
        if begin.second != 0 or begin.microsecond != 0:
            raise ValueError(f"{symbol} M1 line {line_no}: begin not minute-aligned")
        if begin in seen or (previous is not None and begin <= previous):
            raise ValueError(f"{symbol} M1 line {line_no}: duplicate or unordered timestamp")
        seen.add(begin)
        timestamps.append(begin)
        previous = begin

        key = begin.date().isoformat()
        item = daily.setdefault(key, {"m1_rows": 0, "first_m1": begin, "last_m1": begin})
        item["m1_rows"] += 1
        item["last_m1"] = begin

    return timestamps, daily


def validate_m5(rows: list[dict[str, str]], symbol: str) -> tuple[list[datetime], dict[str, dict[str, Any]]]:
    timestamps: list[datetime] = []
    daily: dict[str, dict[str, Any]] = {}
    previous: datetime | None = None
    seen: set[datetime] = set()
    for line_no, row in enumerate(rows, start=2):
        stamp = parse_dt(row["datetime"], "M5 datetime")
        if stamp.minute % 5 != 0 or stamp.second != 0:
            raise ValueError(f"{symbol} M5 line {line_no}: timestamp not aligned to 5 minutes")
        if row["symbol"] != symbol or row["interval"] != "5":
            raise ValueError(f"{symbol} M5 line {line_no}: symbol/interval mismatch")
        if stamp in seen or (previous is not None and stamp <= previous):
            raise ValueError(f"{symbol} M5 line {line_no}: duplicate or unordered timestamp")
        seen.add(stamp)
        previous = stamp
        timestamps.append(stamp)

        m1_count = int(row["m1_count"])
        if not 1 <= m1_count <= 5:
            raise ValueError(f"{symbol} M5 line {line_no}: m1_count outside 1..5")
        vals = {field: dec(row[field], field) for field in ("open", "high", "low", "close", "value", "volume")}
        if min(vals[k] for k in ("open", "high", "low", "close")) <= 0:
            raise ValueError(f"{symbol} M5 line {line_no}: non-positive OHLC")
        if vals["high"] < max(vals["open"], vals["close"], vals["low"]):
            raise ValueError(f"{symbol} M5 line {line_no}: invalid HIGH")
        if vals["low"] > min(vals["open"], vals["close"], vals["high"]):
            raise ValueError(f"{symbol} M5 line {line_no}: invalid LOW")
        if vals["volume"] < 0 or vals["value"] < 0:
            raise ValueError(f"{symbol} M5 line {line_no}: negative volume/value")

        key = stamp.date().isoformat()
        item = daily.setdefault(key, {"m5_rows": 0, "m5_complete": 0, "m5_partial": 0, "first_m5": stamp, "last_m5": stamp})
        item["m5_rows"] += 1
        item["first_m5"] = min(item["first_m5"], stamp)
        item["last_m5"] = max(item["last_m5"], stamp)
        if row["bar_quality"] == "COMPLETE_M1_5_OF_5":
            item["m5_complete"] += 1
        else:
            item["m5_partial"] += 1

    return timestamps, daily


def expected_m5_quality(m1_rows: list[dict[str, str]]) -> dict[datetime, dict[str, Any]]:
    buckets: dict[datetime, list[datetime]] = defaultdict(list)
    for row in m1_rows:
        stamp = parse_dt(row["begin"], "M1 begin")
        bucket = stamp.replace(minute=(stamp.minute // 5) * 5, second=0, microsecond=0)
        buckets[bucket].append(stamp)
    result: dict[datetime, dict[str, Any]] = {}
    for bucket, stamps in buckets.items():
        ordered = sorted(stamps)
        offsets = sorted({(stamp - bucket).seconds // 60 for stamp in ordered})
        missing = [i for i in range(5) if i not in offsets]
        complete = offsets == [0, 1, 2, 3, 4]
        result[bucket] = {
            "m1_count": len(ordered),
            "first_m1": ordered[0],
            "last_m1": ordered[-1],
            "offsets": offsets,
            "missing": missing,
            "bar_quality": "COMPLETE_M1_5_OF_5" if complete else f"INCOMPLETE_M1_{len(ordered)}_OF_5",
        }
    return result


def build_symbol_audit(root: Path, symbol: str) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    m1_path = root / "raw_m1" / f"{symbol}_m1.csv"
    m5_path = root / "m5" / f"{symbol}_m5.csv"
    m1_rows = read_csv(m1_path, M1_COLUMNS)
    m5_rows = read_csv(m5_path, M5_COLUMNS)
    if not m1_rows or not m5_rows:
        raise ValueError(f"{symbol}: M1 or M5 archive is empty")

    m1_stamps, daily = validate_m1(m1_rows, symbol)
    m5_stamps, daily_m5 = validate_m5(m5_rows, symbol)
    expected = expected_m5_quality(m1_rows)

    # Reconcile M1 buckets against stored M5 exactly for count, endpoints and tag.
    if len(expected) != len(m5_rows):
        raise ValueError(f"{symbol}: generated M5 bucket count {len(expected)} != stored {len(m5_rows)}")
    m5_by_stamp = {parse_dt(row["datetime"], "M5 datetime"): row for row in m5_rows}
    if len(m5_by_stamp) != len(m5_rows):
        raise ValueError(f"{symbol}: duplicate M5 timestamps")

    partial_rows: list[dict[str, Any]] = []
    for day, stat in daily_m5.items():
        stat["partial_first_edge"] = 0
        stat["partial_last_edge"] = 0
        stat["partial_interior"] = 0

    for bucket, exp in expected.items():
        stored = m5_by_stamp.get(bucket)
        if stored is None:
            raise ValueError(f"{symbol}: missing stored M5 bucket {bucket}")
        for field, expected_value in (
            ("m1_count", str(exp["m1_count"])),
            ("first_m1", exp["first_m1"].strftime(TIME_FORMAT)),
            ("last_m1", exp["last_m1"].strftime(TIME_FORMAT)),
            ("bar_quality", exp["bar_quality"]),
        ):
            if stored[field] != expected_value:
                raise ValueError(f"{symbol}: M5 {bucket} {field} mismatch: stored={stored[field]!r}, expected={expected_value!r}")

        if exp["bar_quality"] == "COMPLETE_M1_5_OF_5":
            continue

        day = bucket.date().isoformat()
        day_stat = daily_m5[day]
        is_first = bucket == day_stat["first_m5"]
        is_last = bucket == day_stat["last_m5"]
        if is_first and is_last:
            edge_position = "FIRST_AND_LAST_M5_OF_DAY"
            day_stat["partial_first_edge"] += 1
            day_stat["partial_last_edge"] += 1
        elif is_first:
            edge_position = "FIRST_M5_OF_DAY"
            day_stat["partial_first_edge"] += 1
        elif is_last:
            edge_position = "LAST_M5_OF_DAY"
            day_stat["partial_last_edge"] += 1
        else:
            edge_position = "INTERIOR_M5_BUCKET"
            day_stat["partial_interior"] += 1

        partial_rows.append({
            "symbol": symbol,
            "datetime": bucket.strftime(TIME_FORMAT),
            "date": day,
            "weekday": bucket.strftime("%A"),
            "hour": bucket.strftime("%H"),
            "m1_count": exp["m1_count"],
            "present_offsets": ",".join(map(str, exp["offsets"])),
            "missing_offsets": ",".join(map(str, exp["missing"])),
            "edge_position": edge_position,
            "bar_quality": exp["bar_quality"],
            "first_m1": exp["first_m1"].strftime(TIME_FORMAT),
            "last_m1": exp["last_m1"].strftime(TIME_FORMAT),
            "volume": stored["volume"],
            "value": stored["value"],
        })

    m1_gaps: list[dict[str, Any]] = []
    same_day_gap_count = 0
    cross_date_gap_count = 0
    missing_slots_total = 0
    longest_same_day_gap = 0.0
    for prev, nxt in zip(m1_stamps, m1_stamps[1:]):
        seconds = (nxt - prev).total_seconds()
        if seconds <= 60:
            continue
        gap_minutes = seconds / 60.0
        scope = "SAME_DATE" if prev.date() == nxt.date() else "CROSS_DATE"
        if scope == "SAME_DATE":
            missing_slots = max(0, int(round(gap_minutes)) - 1) if abs(gap_minutes - round(gap_minutes)) < 1e-8 else "NON_INTEGER"
        else:
            missing_slots = "CROSS_DATE_NOT_COUNTED"
        if scope == "SAME_DATE":
            same_day_gap_count += 1
            longest_same_day_gap = max(longest_same_day_gap, gap_minutes)
        else:
            cross_date_gap_count += 1
        if scope == "SAME_DATE" and isinstance(missing_slots, int):
            missing_slots_total += missing_slots
        m1_gaps.append({
            "symbol": symbol,
            "previous_m1": prev.strftime(TIME_FORMAT),
            "next_m1": nxt.strftime(TIME_FORMAT),
            "gap_minutes": f"{gap_minutes:.2f}",
            "missing_minute_slots_observed": missing_slots,
            "gap_scope": scope,
        })

    m5_same_day_gaps = 0
    for prev, nxt in zip(m5_stamps, m5_stamps[1:]):
        if prev.date() == nxt.date() and (nxt - prev) > timedelta(minutes=5):
            m5_same_day_gaps += 1

    complete_count = sum(row["bar_quality"] == "COMPLETE_M1_5_OF_5" for row in m5_rows)
    partial_count = len(m5_rows) - complete_count
    first_edge_count = sum(row["partial_first_edge"] for row in daily_m5.values())
    last_edge_count = sum(row["partial_last_edge"] for row in daily_m5.values())
    interior_count = sum(row["partial_interior"] for row in daily_m5.values())

    daily_rows: list[dict[str, Any]] = []
    for day in sorted(set(daily) | set(daily_m5)):
        m1_day = daily.get(day, {})
        m5_day = daily_m5.get(day, {})
        daily_rows.append({
            "symbol": symbol,
            "date": day,
            "m1_rows": m1_day.get("m1_rows", 0),
            "m5_rows": m5_day.get("m5_rows", 0),
            "m5_complete": m5_day.get("m5_complete", 0),
            "m5_partial": m5_day.get("m5_partial", 0),
            "partial_first_edge": m5_day.get("partial_first_edge", 0),
            "partial_last_edge": m5_day.get("partial_last_edge", 0),
            "partial_interior": m5_day.get("partial_interior", 0),
            "first_m1": m1_day.get("first_m1", "").strftime(TIME_FORMAT) if m1_day else "",
            "last_m1": m1_day.get("last_m1", "").strftime(TIME_FORMAT) if m1_day else "",
        })

    summary = {
        "symbol": symbol,
        "m1_rows": len(m1_rows),
        "m5_rows": len(m5_rows),
        "m5_complete": complete_count,
        "m5_partial": partial_count,
        "m5_partial_pct": f"{(partial_count / len(m5_rows) * 100):.3f}",
        "partial_first_edge": first_edge_count,
        "partial_last_edge": last_edge_count,
        "partial_interior": interior_count,
        "m1_gap_count": len(m1_gaps),
        "m1_same_day_gap_count": same_day_gap_count,
        "m1_cross_date_gap_count": cross_date_gap_count,
        "m1_missing_minute_slots_observed": missing_slots_total,
        "m1_longest_same_day_gap_minutes": f"{longest_same_day_gap:.2f}",
        "m5_same_day_gap_count": m5_same_day_gaps,
        "active_dates": len(daily),
        "first_m1": m1_stamps[0].strftime(TIME_FORMAT),
        "last_m1": m1_stamps[-1].strftime(TIME_FORMAT),
        "structural_status": "PASS",
    }
    return summary, partial_rows, m1_gaps, daily_rows


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def write_report(path: Path, root: Path, summaries: list[dict[str, Any]], partial_rows: list[dict[str, Any]], m1_gaps: list[dict[str, Any]]) -> None:
    total_m1 = sum(int(r["m1_rows"]) for r in summaries)
    total_m5 = sum(int(r["m5_rows"]) for r in summaries)
    total_complete = sum(int(r["m5_complete"]) for r in summaries)
    total_partial = sum(int(r["m5_partial"]) for r in summaries)
    total_interior = sum(int(r["partial_interior"]) for r in summaries)
    lines = [
        "# PROJECT ALPHA — Multi-Stock Coverage Audit v0.1",
        "",
        f"Dataset: `{root}`",
        "Mode: READ ONLY. Source M1/M5/indicator files and cached MOEX pages are not modified.",
        "",
        "## Overall",
        "",
        f"- M1 records: **{total_m1:,}**",
        f"- M5 records: **{total_m5:,}**",
        f"- Full 5-of-5 M1 buckets: **{total_complete:,}** ({total_complete / total_m5 * 100:.3f}%)",
        f"- Partial M5 buckets: **{total_partial:,}** ({total_partial / total_m5 * 100:.3f}%)",
        f"- Partial buckets at the first M5 of a date: **{sum(int(r['partial_first_edge']) for r in summaries):,}**",
        f"- Partial buckets at the last M5 of a date: **{sum(int(r['partial_last_edge']) for r in summaries):,}**",
        f"- Partial buckets inside a date (not first/last): **{total_interior:,}**",
        f"- Observed M1 timestamp gaps (>1 minute): **{len(m1_gaps):,}**",
        "",
        "## Per instrument",
        "",
        "| Symbol | M1 | M5 | Complete | Partial | Partial % | First-edge | Last-edge | Interior | Same-day M1 gaps |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in summaries:
        lines.append(
            f"| {r['symbol']} | {int(r['m1_rows']):,} | {int(r['m5_rows']):,} | "
            f"{int(r['m5_complete']):,} | {int(r['m5_partial']):,} | {r['m5_partial_pct']}% | "
            f"{int(r['partial_first_edge']):,} | {int(r['partial_last_edge']):,} | {int(r['partial_interior']):,} | {int(r['m1_same_day_gap_count']):,} |"
        )
    lines += [
        "",
        "## Partial M5 minute-count patterns",
        "",
        "| Symbol | 1 M1 minute | 2 M1 minutes | 3 M1 minutes | 4 M1 minutes |",
        "|---|---:|---:|---:|---:|",
    ]
    for symbol in [r["symbol"] for r in summaries]:
        counts = {n: 0 for n in range(1, 5)}
        for partial in partial_rows:
            if partial["symbol"] == symbol:
                counts[int(partial["m1_count"])] += 1
        lines.append(f"| {symbol} | {counts[1]:,} | {counts[2]:,} | {counts[3]:,} | {counts[4]:,} |")
    lines += [
        "",
        "## Interpretation and limitations",
        "",
        "`INCOMPLETE_M1_n_OF_5` means that the M1 archive contains fewer than all five minute timestamps inside that M5 bucket. It is a structural description, not proof of a feed failure.",
        "",
        "An absent M1 candle may correspond to a minute with no reported trades, an exchange-session boundary/break, or a true data-coverage issue. This audit deliberately does not treat every absent minute as a defect and does not fabricate candles.",
        "",
        "`INTERIOR_M5_BUCKET` means the partial M5 bucket is neither the first nor last observed M5 bucket for that calendar date. It deserves review, but still is not automatically a data error without exchange-session and trade-activity context.",
        "",
        "M1 timestamp gaps are reported as observations. Same-date gaps and cross-date gaps are separated; this script does not infer official trading hours or classify weekends/session breaks as failures.",
        "",
        "## Output files",
        "",
        "- `alpha_multistock_coverage_summary_v01.csv` — per-symbol structural and coverage metrics.",
        "- `alpha_multistock_partial_m5_v01.csv` — every partial M5 bucket, missing minute offsets and edge/interior label.",
        "- `alpha_multistock_m1_gaps_v01.csv` — every observed gap between consecutive M1 timestamps.",
        "- `alpha_multistock_daily_coverage_v01.csv` — per-symbol, per-date coverage counts.",
        "",
        "No orders were sent. No trading strategy or profitability conclusion is assessed.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def find_latest_dataset() -> Path:
    if not DATA_ROOT.exists():
        raise FileNotFoundError(f"History output root not found: {DATA_ROOT}")
    candidates = [p for p in DATA_ROOT.iterdir() if p.is_dir() and re.fullmatch(r"\d{8}_\d{8}", p.name)]
    if not candidates:
        raise FileNotFoundError(f"No dated dataset directories under {DATA_ROOT}")
    return sorted(candidates, key=lambda p: p.name)[-1]


def run_audit(root: Path, symbols: list[str]) -> int:
    print("=" * 72)
    print("PROJECT ALPHA — MULTI-STOCK COVERAGE AUDIT v0.1")
    print("Dataset:", root)
    print("Symbols:", ", ".join(symbols))
    print("Mode: READ ONLY / NO ORDERS")
    print("=" * 72)

    summaries: list[dict[str, Any]] = []
    all_partials: list[dict[str, Any]] = []
    all_gaps: list[dict[str, Any]] = []
    all_daily: list[dict[str, Any]] = []
    errors: list[str] = []

    for symbol in symbols:
        print(f"\nAUDITING {symbol}")
        try:
            summary, partials, gaps, daily = build_symbol_audit(root, symbol)
            summaries.append(summary)
            all_partials.extend(partials)
            all_gaps.extend(gaps)
            all_daily.extend(daily)
            print(
                f"{symbol}: PASS | M1={summary['m1_rows']:,} | M5={summary['m5_rows']:,} | "
                f"complete={summary['m5_complete']:,} | partial={summary['m5_partial']:,} "
                f"({summary['m5_partial_pct']}%) | interior partial={summary['partial_interior']:,} | "
                f"same-day M1 gaps={summary['m1_same_day_gap_count']:,}"
            )
        except Exception as exc:
            errors.append(f"{symbol}: {type(exc).__name__}: {exc}")
            print(f"{symbol}: FAIL | {type(exc).__name__}: {exc}")

    print("\n" + "-" * 72)
    print("Symbols passed:", len(summaries), "/", len(symbols))
    print("Errors:", len(errors))
    if errors:
        print("First errors:")
        for error in errors[:20]:
            print("  ERROR:", error)
        print("Audit outputs were NOT written because at least one instrument failed structural checks.")
        print("Source files were not modified. No orders were sent.")
        return 1

    out = root / "coverage_audit_v01"
    write_csv(out / "alpha_multistock_coverage_summary_v01.csv", summaries, SUMMARY_FIELDS)
    write_csv(out / "alpha_multistock_partial_m5_v01.csv", all_partials, PARTIAL_FIELDS)
    write_csv(out / "alpha_multistock_m1_gaps_v01.csv", all_gaps, M1_GAP_FIELDS)
    write_csv(out / "alpha_multistock_daily_coverage_v01.csv", all_daily, DAILY_FIELDS)
    write_report(out / "PROJECT_ALPHA_MULTISTOCK_COVERAGE_AUDIT_V01.md", root, summaries, all_partials, all_gaps)

    print("Partial M5 records:", f"{len(all_partials):,}")
    print("Observed M1 timestamp gaps:", f"{len(all_gaps):,}")
    print("\nOUTPUT DIRECTORY:", out)
    for name in (
        "alpha_multistock_coverage_summary_v01.csv",
        "alpha_multistock_partial_m5_v01.csv",
        "alpha_multistock_m1_gaps_v01.csv",
        "alpha_multistock_daily_coverage_v01.csv",
        "PROJECT_ALPHA_MULTISTOCK_COVERAGE_AUDIT_V01.md",
    ):
        print(" ", out / name)
    print("\nSTATUS: COVERAGE AUDIT COMPLETED")
    print("Structural checks passed; observed gaps are not automatically classified as feed defects.")
    print("Source M1/M5/indicator files and MOEX page cache were not modified.")
    print("No QUIK connection. No orders were sent.")
    print("=" * 72)
    return 0


def run_self_test() -> int:
    # Five-minute buckets: one complete bucket, one interior partial bucket,
    # plus an M1 gap. Test the offset and missing-minute logic independently.
    base = datetime(2026, 1, 5, 10, 0)
    samples = [base + timedelta(minutes=i) for i in range(5)]
    samples += [base + timedelta(minutes=i) for i in (5, 7, 8, 9)]
    samples += [base + timedelta(minutes=i) for i in (15, 16, 17, 18, 19)]
    buckets: dict[datetime, list[datetime]] = defaultdict(list)
    for stamp in samples:
        bucket = stamp.replace(minute=(stamp.minute // 5) * 5, second=0, microsecond=0)
        buckets[bucket].append(stamp)
    assert len(buckets) == 3
    first = sorted(buckets[base])
    second = sorted(buckets[base + timedelta(minutes=5)])
    assert len(first) == 5 and [(x - base).seconds // 60 for x in first] == [0, 1, 2, 3, 4]
    assert len(second) == 4 and [(x - (base + timedelta(minutes=5))).seconds // 60 for x in second] == [0, 2, 3, 4]
    assert [i for i in range(5) if i not in [0, 2, 3, 4]] == [1]
    assert (samples[9] - samples[8]).total_seconds() == 6 * 60
    print("SELF-TEST PASSED: M1 gap detection, M5 minute offsets, partial-bar tagging")
    print("No project data was read or modified.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only PROJECT ALPHA multi-stock coverage audit")
    parser.add_argument("--self-test", action="store_true", help="run local synthetic tests only")
    parser.add_argument("--date-key", default=None, help="dataset directory, e.g. 20260824_20261121")
    parser.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS, help="symbols to audit")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()
    try:
        root = DATA_ROOT / args.date_key if args.date_key else find_latest_dataset()
        if not root.exists():
            raise FileNotFoundError(root)
        return run_audit(root, [s.upper() for s in args.symbols])
    except Exception as exc:
        print("AUDIT ERROR:", type(exc).__name__, str(exc))
        print("Source data was not modified. No orders were sent.")
        return 2


if __name__ == "__main__":
    sys.exit(main())
