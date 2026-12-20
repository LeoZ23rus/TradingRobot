#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PROJECT ALPHA — CORE39 Data Quality Gate v0.4
Read-only review of Session-Aware Coverage v0.3 outputs.
Does not modify source CSVs, build candles, access network/QUIK, or send orders.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Iterable

VERSION = "0.4"
DEFAULT_HISTORY_DIR = Path(
    r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122"
)
INPUT_DIRNAME = "coverage_session_aware_v03"
OUTPUT_DIRNAME = "core39_data_quality_gate_v04"

REQUIRED_FILES = [
    "alpha_multistock_session_aware_coverage_meta_v03.json",
    "m1_gaps_session_aware_v03.csv",
    "partial_m5_session_aware_v03.csv",
    "m1_active_session_gap_review_top500_v03.csv",
    "symbol_session_aware_quality_v03.csv",
    "partial_m5_by_session_class_v03.csv",
    "m1_gaps_by_session_class_v03.csv",
    "coverage_by_calendar_type_v03.csv",
    "moex_session_calendar_20260825_20261122_v03.csv",
    "README_SESSION_AWARE_V03.md",
]

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))

def write_csv(path: Path, rows: list[dict], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        if not rows:
            raise ValueError(f"Cannot infer CSV columns for empty output: {path}")
        fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)

def as_int(value: object, label: str) -> int:
    try:
        return int(str(value).strip())
    except Exception as exc:
        raise ValueError(f"Invalid integer for {label}: {value!r}") from exc

def as_float(value: object, label: str) -> float:
    try:
        return float(str(value).strip().replace(",", "."))
    except Exception as exc:
        raise ValueError(f"Invalid numeric value for {label}: {value!r}") from exc

def key_gap(r: dict[str, str]) -> tuple[str, str, str]:
    return (r.get("symbol", ""), r.get("previous_m1", ""), r.get("next_m1", ""))

def summarize_counts(rows: list[dict], group_field: str, value_name: str = "records") -> list[dict]:
    counts = Counter(r.get(group_field, "") for r in rows)
    return [{group_field: k, value_name: counts[k]} for k in sorted(counts)]

def classify_gap_review(missing_slots: int) -> tuple[str, int, str]:
    # Operational triage only; no causal diagnosis.
    if missing_slots >= 15:
        return (
            "PRIORITY_1_REVIEW_15PLUS",
            1,
            "Long active-session absence; inspect source trades/quotes and instrument/session status.",
        )
    if missing_slots >= 5:
        return (
            "PRIORITY_2_REVIEW_5_TO_14",
            2,
            "Active-session absence; inspect before using affected intervals in a strict signal baseline.",
        )
    return (
        "ROUTINE_1_TO_4_MISSING_SLOTS",
        3,
        "Low-duration active-session absence; cause remains unresolved, not automatically a feed error.",
    )

def partial_policy(session_class: str) -> tuple[str, str, str]:
    active_classes = {
        "WEEKDAY_ACTIVE_SESSION_PARTIAL",
        "DSVS_ACTIVE_SESSION_PARTIAL",
    }
    if session_class in active_classes:
        return (
            "ACTIVE_SESSION_PARTIAL_CAUSE_UNRESOLVED",
            "NO_FOR_STRICT_BASELINE_PENDING_REVIEW",
            "Retain raw record; preserve separately for sensitivity analysis; do not infer feed failure.",
        )
    return (
        "AUCTION_OR_SESSION_BOUNDARY_PARTIAL",
        "NO_FOR_CONTINUOUS_SESSION_BASELINE",
        "Keep in a separate auction/boundary research bucket; do not mix into continuous-session indicators.",
    )

def run(history_dir: Path, output_dir: Path) -> dict:
    input_dir = history_dir / INPUT_DIRNAME
    missing = [name for name in REQUIRED_FILES if not (input_dir / name).is_file()]
    if missing:
        raise FileNotFoundError(
            "Required Session-Aware v0.3 files are missing:\n" + "\n".join(missing)
        )

    # Hash all source inputs before analysis. This package is read-only.
    input_hashes_before = {
        name: sha256_file(input_dir / name) for name in REQUIRED_FILES
    }

    meta = json.loads((input_dir / REQUIRED_FILES[0]).read_text(encoding="utf-8-sig"))
    gaps = read_csv(input_dir / "m1_gaps_session_aware_v03.csv")
    partials = read_csv(input_dir / "partial_m5_session_aware_v03.csv")
    top500 = read_csv(input_dir / "m1_active_session_gap_review_top500_v03.csv")
    symbol_rows = read_csv(input_dir / "symbol_session_aware_quality_v03.csv")
    calendar = read_csv(input_dir / "moex_session_calendar_20260825_20261122_v03.csv")

    if str(meta.get("version")) != "0.3":
        raise ValueError(f"Expected v0.3 metadata, found {meta.get('version')!r}")

    expected_symbols = int(meta.get("symbol_count", -1))
    symbols = sorted({r.get("symbol", "") for r in symbol_rows if r.get("symbol")})
    if len(symbols) != expected_symbols or len(symbol_rows) != expected_symbols:
        raise ValueError(
            f"Symbol summary mismatch: rows={len(symbol_rows)}, unique={len(symbols)}, expected={expected_symbols}"
        )
    if len(gaps) != int(meta.get("m1_gap_rows", -1)):
        raise ValueError(f"M1 gap row mismatch: {len(gaps)}")
    if len(partials) != int(meta.get("partial_m5_rows", -1)):
        raise ValueError(f"Partial M5 row mismatch: {len(partials)}")
    if len(calendar) != int(meta.get("calendar_days", -1)):
        raise ValueError(f"Calendar row mismatch: {len(calendar)}")

    # All gap causes must remain explicitly unresolved at this stage.
    unresolved_gap = [r for r in gaps if r.get("cause_status") != "UNRESOLVED_FROM_CANDLE_ARCHIVE"]
    unresolved_partial = [
        r for r in partials
        if r.get("cause_status") != "INCOMPLETE_M1_BUCKET_CAUSE_UNRESOLVED"
    ]
    if unresolved_gap or unresolved_partial:
        raise ValueError(
            f"Unexpected cause labels: gap={len(unresolved_gap)}, partial={len(unresolved_partial)}"
        )

    active = []
    for r in gaps:
        if r.get("session_aware_class") != "ACTIVE_SESSION_NO_M1_BAR":
            continue
        slots = as_int(r.get("missing_minute_slots_observed"), "missing_minute_slots_observed")
        nr = dict(r)
        nr["_missing_slots_int"] = slots
        nr["_gap_minutes_float"] = as_float(r.get("gap_minutes"), "gap_minutes")
        active.append(nr)

    same_date_5plus = [
        r for r in gaps
        if r.get("gap_scope") == "SAME_DATE"
        and r.get("missing_minute_slots_observed", "").strip().isdigit()
        and int(r["missing_minute_slots_observed"]) >= 5
    ]
    same_date_5plus_by_class = dict(sorted(Counter(
        r.get("session_aware_class", "") for r in same_date_5plus
    ).items()))

    all_review = []
    for r in active:
        slots = r["_missing_slots_int"]
        if slots >= 5:
            triage, rank, note = classify_gap_review(slots)
            out = {k: v for k, v in r.items() if not k.startswith("_")}
            out["missing_slots_int"] = slots
            out["triage_class"] = triage
            out["triage_rank"] = rank
            out["review_note_v04"] = note
            all_review.append(out)

    all_review.sort(
        key=lambda r: (
            -as_int(r["missing_slots_int"], "missing_slots_int"),
            -as_float(r["gap_minutes"], "gap_minutes"),
            r["symbol"],
            r["previous_m1"],
        )
    )
    for idx, row in enumerate(all_review, start=1):
        row["review_queue_rank"] = idx

    top500_keys = {key_gap(r) for r in top500}
    for row in all_review:
        row["was_in_v03_top500"] = "YES" if key_gap(row) in top500_keys else "NO"

    # Gap triage summary by calendar type and class.
    gap_triage_summary = []
    for calendar_type in sorted({r.get("calendar_type", "") for r in active}):
        subset = [r for r in active if r.get("calendar_type") == calendar_type]
        ge5 = [r for r in subset if r["_missing_slots_int"] >= 5]
        ge15 = [r for r in subset if r["_missing_slots_int"] >= 15]
        gap_triage_summary.append({
            "calendar_type": calendar_type,
            "active_session_gap_records": len(subset),
            "active_gap_1_to_4": sum(1 for r in subset if r["_missing_slots_int"] < 5),
            "active_gap_5plus": len(ge5),
            "active_gap_15plus": len(ge15),
            "missing_slots_in_5plus_events": sum(r["_missing_slots_int"] for r in ge5),
            "cause_status": "UNRESOLVED",
        })

    by_symbol_gap = {}
    for symbol in symbols:
        rows = [r for r in active if r.get("symbol") == symbol]
        by_symbol_gap[symbol] = {
            "active_session_gap_records": len(rows),
            "active_gap_5plus": sum(1 for r in rows if r["_missing_slots_int"] >= 5),
            "active_gap_15plus": sum(1 for r in rows if r["_missing_slots_int"] >= 15),
        }

    # Build bar-level policy annotations; records are not deleted.
    partial_policy_rows = []
    class_counts = Counter()
    for r in partials:
        cls = r.get("session_aware_class", "")
        policy, eligibility, note = partial_policy(cls)
        class_counts[cls] += 1
        out = dict(r)
        out["data_quality_policy_v04"] = policy
        out["strict_continuous_baseline_candidate"] = eligibility
        out["policy_note_v04"] = note
        partial_policy_rows.append(out)

    symbol_output = []
    for s in symbol_rows:
        symbol = s["symbol"]
        out = dict(s)
        for k, v in by_symbol_gap[symbol].items():
            out[k] = v
        out["m5_complete_count_by_count_complement"] = (
            as_int(s["m5_rows"], "m5_rows") - as_int(s["partial_m5"], "partial_m5")
        )
        out["m5_partial_rank_desc"] = 0
        out["active_gap_5plus_rank_desc"] = 0
        out["data_quality_decision"] = "RESEARCH_TRIAGE_ONLY_NOT_TRADING_APPROVAL"
        symbol_output.append(out)

    symbol_output.sort(
        key=lambda r: (
            -as_float(r["partial_m5_pct"], "partial_m5_pct"),
            -as_int(r["active_gap_5plus"], "active_gap_5plus"),
            r["symbol"],
        )
    )
    for idx, row in enumerate(symbol_output, start=1):
        row["m5_partial_rank_desc"] = idx
    gap_sorted = sorted(
        symbol_output,
        key=lambda r: (-as_int(r["active_gap_5plus"], "active_gap_5plus"), r["symbol"])
    )
    gap_ranks = {r["symbol"]: idx for idx, r in enumerate(gap_sorted, start=1)}
    for row in symbol_output:
        row["active_gap_5plus_rank_desc"] = gap_ranks[row["symbol"]]

    session_policy = [
        {
            "source_class": "WEEKDAY_ACTIVE_SESSION_PARTIAL",
            "research_bucket": "WEEKDAY_CONTINUOUS_SESSION",
            "strict_baseline_policy": "EXCLUDE_BAR_PENDING_CAUSE_REVIEW",
            "sensitivity_policy": "RETAIN_WITH_QUALITY_FLAG",
            "causal_conclusion": "UNRESOLVED",
        },
        {
            "source_class": "DSVS_ACTIVE_SESSION_PARTIAL",
            "research_bucket": "DSVS_CONTINUOUS_SESSION",
            "strict_baseline_policy": "EXCLUDE_BAR_PENDING_CAUSE_REVIEW",
            "sensitivity_policy": "RETAIN_WITH_QUALITY_FLAG",
            "causal_conclusion": "UNRESOLVED",
        },
        {
            "source_class": "WEEKDAY_MORNING_OPENING_AUCTION_PARTIAL",
            "research_bucket": "WEEKDAY_OPENING_AUCTION",
            "strict_baseline_policy": "SEPARATE_FROM_CONTINUOUS_SESSION",
            "sensitivity_policy": "SEPARATE_AUCTION_RESEARCH",
            "causal_conclusion": "SESSION_PHASE_NOT_CONTINUOUS_TRADE",
        },
        {
            "source_class": "WEEKDAY_CLOSING_AUCTION_PARTIAL",
            "research_bucket": "WEEKDAY_CLOSING_AUCTION",
            "strict_baseline_policy": "SEPARATE_FROM_CONTINUOUS_SESSION",
            "sensitivity_policy": "SEPARATE_AUCTION_RESEARCH",
            "causal_conclusion": "SESSION_PHASE_NOT_CONTINUOUS_TRADE",
        },
        {
            "source_class": "DSVS_OPENING_AUCTION_PARTIAL",
            "research_bucket": "DSVS_OPENING_AUCTION",
            "strict_baseline_policy": "SEPARATE_FROM_CONTINUOUS_SESSION",
            "sensitivity_policy": "SEPARATE_AUCTION_RESEARCH",
            "causal_conclusion": "SESSION_PHASE_NOT_CONTINUOUS_TRADE",
        },
        {
            "source_class": "WEEKDAY_SESSION_END_PARTIAL",
            "research_bucket": "WEEKDAY_SESSION_END",
            "strict_baseline_policy": "SEPARATE_FROM_CONTINUOUS_SESSION",
            "sensitivity_policy": "RETAIN_AS_SESSION_BOUNDARY",
            "causal_conclusion": "BOUNDARY_BUCKET_CAUSE_UNRESOLVED",
        },
        {
            "source_class": "DSVS_SESSION_END_PARTIAL",
            "research_bucket": "DSVS_SESSION_END",
            "strict_baseline_policy": "SEPARATE_FROM_CONTINUOUS_SESSION",
            "sensitivity_policy": "RETAIN_AS_SESSION_BOUNDARY",
            "causal_conclusion": "BOUNDARY_BUCKET_CAUSE_UNRESOLVED",
        },
        {
            "source_class": "WEEKDAY_FIRST_BAR_AFTER_OPENING_AUCTION_OR_LATE_FIRST_TRADE",
            "research_bucket": "WEEKDAY_POST_OPENING_AUCTION",
            "strict_baseline_policy": "SEPARATE_FROM_CONTINUOUS_SESSION",
            "sensitivity_policy": "RETAIN_WITH_QUALITY_FLAG",
            "causal_conclusion": "CAUSE_UNRESOLVED",
        },
        {
            "source_class": "DSVS_FIRST_BAR_AFTER_OPENING_AUCTION_PARTIAL",
            "research_bucket": "DSVS_POST_OPENING_AUCTION",
            "strict_baseline_policy": "SEPARATE_FROM_CONTINUOUS_SESSION",
            "sensitivity_policy": "RETAIN_WITH_QUALITY_FLAG",
            "causal_conclusion": "CAUSE_UNRESOLVED",
        },
    ]
    # Confirm all observed partial classes are represented by the policy table.
    policy_classes = {r["source_class"] for r in session_policy}
    unexpected_classes = set(class_counts) - policy_classes
    if unexpected_classes:
        raise ValueError(f"Policy missing classes: {sorted(unexpected_classes)}")

    # Session eligibility is intentionally a review template, not guessed.
    eligibility_template = []
    for symbol in symbols:
        eligibility_template.append({
            "symbol": symbol,
            "dsvs_admitted": "",
            "morning_session_admitted": "",
            "evening_session_admitted": "",
            "valid_from": "",
            "valid_to": "",
            "official_source_url": "https://www.moex.com/ru/SecuritiesListing.aspx",
            "verification_status": "UNVERIFIED_HISTORICAL_SNAPSHOT_REQUIRED",
            "notes": "Verify instrument-level admission for each effective period; do not infer from calendar or observed bars alone.",
        })

    # Summary of evidence and limitations.
    summary = {
        "version": VERSION,
        "input_version": "0.3",
        "symbol_count": expected_symbols,
        "calendar_days": len(calendar),
        "active_session_gap_rows": len(active),
        "active_session_gap_1_to_4": sum(1 for r in active if r["_missing_slots_int"] < 5),
        "active_session_gap_5plus": len(all_review),
        "active_session_gap_15plus": sum(1 for r in active if r["_missing_slots_int"] >= 15),
        "same_date_gap_5plus_all_session_classes": len(same_date_5plus),
        "same_date_gap_5plus_by_session_class": same_date_5plus_by_class,
        "same_date_non_active_5plus": len(same_date_5plus) - len(all_review),
        "full_review_queue_rows": len(all_review),
        "v03_top500_rows": len(top500),
        "v03_top500_coverage_pct_of_full_5plus_queue": round(
            (len(top500) / len(all_review) * 100) if all_review else 0, 4
        ),
        "partial_m5_rows": len(partials),
        "partial_m5_classes": dict(sorted(class_counts.items())),
        "source_input_sha256_before": input_hashes_before,
        "source_input_sha256_after": {},
        "source_inputs_unchanged": None,
        "network_access": False,
        "quik_connection": False,
        "orders_sent": False,
        "candles_created": False,
        "gap_causes_confirmed": False,
        "partial_m5_causes_confirmed": False,
        "trading_eligibility_approved": False,
        "policy_scope": "triage and provisional bar/session separation; no instrument is approved for trading",
        "limitations": [
            "No M1 absence is proven to be a feed omission from candle archive alone.",
            "The previous v0.3 queue contains only its top 500 rows; v0.4 rebuilds all active-session events with >=5 missing M1 slots.",
            "The session calendar does not prove per-instrument admission to DSVS, morning, or evening sessions for every historical effective date.",
            "This stage does not create a cleaned M5 file or recalculate indicators.",
            "Bar exclusion labels are provisional research policy for strict continuous-session baselines, not evidence that raw source rows are erroneous.",
        ],
    }

    # Check that the v0.3 top500 is contained within the expanded queue.
    all_keys = {key_gap(r) for r in all_review}
    top_missing = sorted(top500_keys - all_keys)
    if top_missing:
        raise ValueError(f"v0.3 top500 has {len(top_missing)} keys not found in expanded >=5 queue")

    output_dir.mkdir(parents=True, exist_ok=True)

    write_csv(output_dir / "m1_active_session_gap_review_all_5plus_v04.csv", all_review)
    write_csv(output_dir / "m1_active_gap_triage_by_calendar_v04.csv", gap_triage_summary)
    write_csv(output_dir / "symbol_data_quality_triage_v04.csv", symbol_output)
    write_csv(output_dir / "partial_m5_policy_v04.csv", partial_policy_rows)
    write_csv(output_dir / "session_class_policy_v04.csv", session_policy)
    write_csv(output_dir / "instrument_session_eligibility_template_v04.csv", eligibility_template)

    # Read-only input hashes after analysis.
    input_hashes_after = {
        name: sha256_file(input_dir / name) for name in REQUIRED_FILES
    }
    summary["source_input_sha256_after"] = input_hashes_after
    summary["source_inputs_unchanged"] = input_hashes_before == input_hashes_after
    if not summary["source_inputs_unchanged"]:
        raise RuntimeError("Input source hashes changed during read-only analysis")

    (output_dir / "core39_data_quality_gate_meta_v04.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    report = f"""# CORE39 Data Quality Gate v0.4 — фактический результат

## Общий статус
`COMPLETED` — структурная аналитическая обработка входов Session-Aware v0.3 завершена.
Это не approval для торговли и не доказательство причин отсутствующих свечей.

## Ключевые числа
- Инструментов: {expected_symbols}
- Активных M1 gap-событий: {len(active):,}
- Активных gap 1–4 отсутствующие минуты: {summary['active_session_gap_1_to_4']:,}
- Активных gap >=5 отсутствующих минут: {len(all_review):,}
- Активных gap >=15 отсутствующих минут: {summary['active_session_gap_15plus']:,}
- Очередь v0.3 top-500: {len(top500):,}; покрывает {summary['v03_top500_coverage_pct_of_full_5plus_queue']:.2f}% всех событий >=5 минут
- Неполных M5: {len(partials):,}
- Исходные файлы не изменены: {summary['source_inputs_unchanged']}

## Важное уточнение по очереди
В v0.3 файл `m1_active_session_gap_review_top500_v03.csv` содержал только 500 записей.
В полном массиве найдено {len(all_review):,} активных событий с >=5 отсутствующими M1 слотами.
Поэтому v0.4 формирует полный review-файл из {len(all_review):,} событий, включая {max(0, len(all_review)-len(top500)):,} строк сверх предыдущего top-500.

## Распределение >=5 пропущенных M1 слотов по календарному типу
{chr(10).join(f"- {r['calendar_type']}: {r['active_gap_5plus']:,}; из них >=15 минут: {r['active_gap_15plus']:,}" for r in gap_triage_summary)}

## Сверка с прежним same-date количеством
Все same-date gap events с >=5 отсутствующими слотами: {len(same_date_5plus):,}.
В active-session review включено: {len(all_review):,}.
Отдельно остаются auction/boundary-классы: {len(same_date_5plus) - len(all_review):,} ({json.dumps(same_date_5plus_by_class, ensure_ascii=False)}).
Это объясняет разницу между общим same-date числом и узкой active-session review-очередью.

## Правило для неполных M5
- Неполные M5 в активной сессии помечаются `ACTIVE_SESSION_PARTIAL_CAUSE_UNRESOLVED`.
- Для строгого непрерывного baseline эти бары временно не допускаются до разбора причины.
- В sensitivity-наборе они сохраняются с явным quality flag.
- Аукционы, первые/последние краевые интервалы отделяются от непрерывной сессии.
- Никакие исходные строки не удаляются и не изменяются.

## Ограничения
1. Нет подтверждения, что отсутствующая M1-свеча означает потерю данных: возможны отсутствие сделок, низкая активность, halt/режим торгов или проблема выгрузки.
2. Календарная сессия не подтверждает допуск каждого тикера к ДСВД/УДС/ВДС в конкретную историческую дату.
3. В v0.4 не создаётся очищенный M5 набор и не пересчитываются индикаторы.
4. Ни один тикер не получил торговый допуск.

## Следующий этап
Получить historical per-instrument session eligibility (ДСВД/УДС/ВДС) из официального справочника/ISS с датами действия, затем построить strict weekday-main-session M5 candidate и отдельные sensitivity partitions для morning/evening/DSVS. После этого запускать независимую проверку M5/EMA/RSI/ATR/Momentum.
"""
    (output_dir / "CORE39_DATA_QUALITY_GATE_FINDINGS_V04.md").write_text(report, encoding="utf-8")

    return summary

def self_test() -> int:
    # Pure in-memory checks; no project files are read or written.
    tests = [
        (classify_gap_review(1)[0] == "ROUTINE_1_TO_4_MISSING_SLOTS"),
        (classify_gap_review(5)[0] == "PRIORITY_2_REVIEW_5_TO_14"),
        (classify_gap_review(14)[0] == "PRIORITY_2_REVIEW_5_TO_14"),
        (classify_gap_review(15)[0] == "PRIORITY_1_REVIEW_15PLUS"),
        (partial_policy("WEEKDAY_ACTIVE_SESSION_PARTIAL")[0] == "ACTIVE_SESSION_PARTIAL_CAUSE_UNRESOLVED"),
        (partial_policy("WEEKDAY_CLOSING_AUCTION_PARTIAL")[0] == "AUCTION_OR_SESSION_BOUNDARY_PARTIAL"),
        (partial_policy("DSVS_ACTIVE_SESSION_PARTIAL")[1] == "NO_FOR_STRICT_BASELINE_PENDING_REVIEW"),
    ]
    if not all(tests):
        print("SELF-TEST: FAILED")
        return 1
    print("SELF-TEST: PASSED")
    print("No project files read or written.")
    return 0

def main() -> int:
    parser = argparse.ArgumentParser(description="CORE39 Data Quality Gate v0.4")
    parser.add_argument("--history-dir", type=Path, default=DEFAULT_HISTORY_DIR)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return self_test()

    output_dir = args.output_dir or (args.history_dir / OUTPUT_DIRNAME)
    try:
        print("========== CORE39 DATA QUALITY GATE V0.4 ==========")
        result = run(args.history_dir, output_dir)
        print(f"Symbols: {result['symbol_count']}")
        print(f"Active-session gaps: {result['active_session_gap_rows']:,}")
        print(f"Active gaps >=5 missing M1: {result['active_session_gap_5plus']:,}")
        print(f"Active gaps >=15 missing M1: {result['active_session_gap_15plus']:,}")
        print(f"v0.3 top500 covers: {result['v03_top500_coverage_pct_of_full_5plus_queue']:.2f}% of full >=5 queue")
        print(f"Partial M5 policy rows: {result['partial_m5_rows']:,}")
        print(f"Source inputs unchanged: {result['source_inputs_unchanged']}")
        print(f"Output: {output_dir}")
        print("STATUS: CORE39 DATA QUALITY GATE V0.4 COMPLETED")
        print("No network/QUIK connection. No candles created. No orders sent.")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
