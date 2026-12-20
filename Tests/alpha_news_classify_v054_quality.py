"""
PROJECT ALPHA
NEWS CLASSIFIER v0.5.4 — QUALITY AUDIT
Version: 0.2

Purpose:
- Validate the v0.5.4 classifier output structure and values.
- Validate deduplication lineage against the original alpha_news.csv.
- Validate symbol/sector mappings.
- Prepare deterministic manual-review groups.

Safety:
- Source CSV files are read-only.
- No QUIK connection.
- No order execution.
- By default, this script does not create or overwrite files.
- Use --write-audit to create new versioned audit CSV files.
"""

from __future__ import annotations

import argparse
import csv
import html
import math
import random
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any


VERSION = "0.4"
CLASSIFIER_VERSION = "0.5.4"
DELIMITER = ";"
RANDOM_SEED = 53026
OTHER_SAMPLE_SIZE = 100

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "TradingRobotData"

SOURCE_NEWS_FILE = DATA_DIR / "alpha_news.csv"
INPUT_FILE = DATA_DIR / "alpha_news_classified_v054.csv"

OUTPUT_FILES = {
    "MARKET_SHOCK": DATA_DIR / "alpha_news_v054_audit_market_shock_v04.csv",
    "REVIEW": DATA_DIR / "alpha_news_v054_audit_review_v04.csv",
    "MARKET_PARAMETERS": DATA_DIR / "alpha_news_v054_audit_market_parameters_v04.csv",
    "EXCHANGE_RESTRICTION": DATA_DIR / "alpha_news_v054_audit_exchange_restriction_v04.csv",
    "SYMBOL": DATA_DIR / "alpha_news_v054_audit_symbol_v04.csv",
    "OTHER_SAMPLE": DATA_DIR / "alpha_news_v054_audit_other_sample_v04.csv",
}

TEMP_FILES = {
    name: path.with_suffix(path.suffix + ".tmp")
    for name, path in OUTPUT_FILES.items()
}

SOURCE_REQUIRED_FIELDS = {
    "event_id",
}

REQUIRED_FIELDS = {
    "event_id",
    "published_at",
    "received_at",
    "source",
    "title",
    "url",
    "original_event_ids",
    "original_sources",
    "duplicate_count",
    "dedup_method",
    "title_variants",
    "classified_category",
    "classified_scope",
    "classified_symbols",
    "classified_sectors",
    "operational_relevance",
    "classification_status",
    "classification_confidence",
    "preliminary_severity",
    "risk_state",
    "classification_reason",
    "classifier_version",
}

# This set is the output contract implemented by
# Python/alpha_news_classify_v053.py.
# Keep it synchronized when the classifier introduces a new category.
ALLOWED_CATEGORIES = {
    "BONDS",
    "CENTRAL_BANK",
    "CORPORATE",
    "DIVIDEND",
    "EXCHANGE_RESTRICTION",
    "FINANCIAL_REPORT",
    "GEOPOLITICS",
    "MACROECONOMIC_STATISTICS",
    "MARKET_PARAMETERS",
    "MARKET_SHOCK",
    "OTHER",
    "REGULATORY",
    "SANCTIONS",
    "TECHNICAL_EXTERNAL",
    "TECHNICAL_REVIEW",
    "TECHNICAL_TEST",
}

ALLOWED_SCOPES = {
    "SYMBOL",
    "SECTOR",
    "MARKET",
    "GLOBAL",
    "UNRESOLVED",
}

ALLOWED_STATUSES = {
    "CLASSIFIED",
    "REVIEW",
    "UNCLASSIFIED",
}

ALLOWED_OPERATIONAL = {
    "EXTERNAL",
    "NOT_OPERATIONAL",
    "PRODUCTION",
    "TEST",
    "UNRESOLVED",
}

ALLOWED_RISK_STATES = {"UNKNOWN"}

ALLOWED_DEDUP_METHODS = {
    "URL",
    "TITLE_TIME",
    "UNIQUE",
}

ALLOWED_SOURCES = {
    "BANK_OF_RUSSIA_NEWS",
    "BANK_OF_RUSSIA_PRESS",
    "MOEX_ALL_NEWS",
    "MOEX_MAIN_NEWS",
    "MOEX_LISTING_NEWS",
    "MOEX_RISK_NEWS",
}

SYMBOL_TO_SECTOR = {
    "SBER": "BANKING",
    "GAZP": "OIL_GAS",
    "LKOH": "OIL_GAS",
    "ROSN": "OIL_GAS",
    "YDEX": "TECHNOLOGY",
}

ALLOWED_SYMBOLS = set(SYMBOL_TO_SECTOR)
ALLOWED_SECTORS = set(SYMBOL_TO_SECTOR.values())
EXCHANGE_SYMBOL_PATTERN = re.compile(r"^[A-Z][A-Z0-9]{0,5}$")

AUDIT_FIELDS = [
    "audit_group",
    "event_id",
    "published_at",
    "source",
    "title",
    "url",
    "original_event_ids",
    "original_sources",
    "duplicate_count",
    "dedup_method",
    "title_variants",
    "classified_category",
    "classified_scope",
    "classified_symbols",
    "classified_sectors",
    "operational_relevance",
    "classification_status",
    "classification_confidence",
    "preliminary_severity",
    "risk_state",
    "classification_reason",
    "classifier_version",
]


def expected_exchange_codes_from_title(title: str) -> set[str]:
    """Independent QA extraction for explicit MOEX ticker contexts."""
    raw = html.unescape(str(title or "")).replace("\u00a0", " ")
    has_restriction_context = any(
        phrase in raw.lower().replace("ё", "е")
        for phrase in (
            "дополнительных мер по противодействию дестабилизации цен",
            "ограничении кодов расчетов",
            "ограничения кодов расчетов",
            "ограничение кодов расчетов",
        )
    )
    if not has_restriction_context:
        return set()

    patterns = (
        r"для\s+ценной\s+бумаги\s+([A-Z][A-Z0-9]{0,5})(?![A-Z0-9])",
        r"по\s+акциям(?:\s+обыкновенным)?\s+ПАО\s+[^()]{1,140}\(([A-Z][A-Z0-9]{2,5})\)",
    )
    found: set[str] = set()
    for pattern in patterns:
        for match in re.finditer(pattern, raw):
            found.add(match.group(1).upper())
    return found


def parse_finite_number(value: Any) -> float | None:
    try:
        number = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None

    if not math.isfinite(number):
        return None

    return number


def parse_integer(value: Any) -> int | None:
    text = str(value or "").strip()
    if not text:
        return None

    try:
        number = int(text)
    except (TypeError, ValueError):
        return None

    if str(number) != text:
        return None

    return number


def split_pipe_values(value: Any) -> list[str]:
    return [part.strip() for part in str(value or "").split("|") if part.strip()]


def parse_aware_datetime(value: Any) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None

    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None

    if parsed.tzinfo is None:
        return None

    return parsed


def load_source_event_ids() -> tuple[set[str], list[str]]:
    if not SOURCE_NEWS_FILE.exists():
        raise FileNotFoundError(
            f"Original news file not found: {SOURCE_NEWS_FILE}"
        )

    errors: list[str] = []
    event_ids: set[str] = set()

    with SOURCE_NEWS_FILE.open(
        "r", encoding="utf-8-sig", newline=""
    ) as file:
        reader = csv.DictReader(file, delimiter=DELIMITER)

        if not reader.fieldnames:
            raise ValueError("Original news CSV header is missing")

        missing = SOURCE_REQUIRED_FIELDS - set(reader.fieldnames)
        if missing:
            raise ValueError(
                "Original news CSV is missing columns: "
                + ", ".join(sorted(missing))
            )

        for line_number, row in enumerate(reader, start=2):
            event_id = str(row.get("event_id") or "").strip()
            if not event_id:
                errors.append(f"Source CSV row {line_number}: EMPTY_EVENT_ID")
                continue
            if event_id in event_ids:
                errors.append(
                    f"Source CSV row {line_number}: DUPLICATE_EVENT_ID={event_id}"
                )
            event_ids.add(event_id)

    return event_ids, errors


def load_classified_rows() -> tuple[list[dict[str, str]], int, list[str]]:
    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Classified file not found: {INPUT_FILE}"
        )

    rows: list[dict[str, str]] = []
    malformed_rows = 0
    schema_errors: list[str] = []

    with INPUT_FILE.open(
        "r", encoding="utf-8-sig", newline=""
    ) as file:
        reader = csv.DictReader(file, delimiter=DELIMITER)

        if not reader.fieldnames:
            raise ValueError("Classified CSV header is missing")

        missing = REQUIRED_FIELDS - set(reader.fieldnames)
        if missing:
            raise ValueError(
                "Classified CSV is missing columns: "
                + ", ".join(sorted(missing))
            )

        for line_number, row in enumerate(reader, start=2):
            if None in row or any(value is None for value in row.values()):
                malformed_rows += 1
                schema_errors.append(
                    f"Classified CSV row {line_number}: MALFORMED_COLUMN_COUNT"
                )
                continue
            rows.append(row)

    return rows, malformed_rows, schema_errors


def validate_rows(
    rows: list[dict[str, str]],
    source_event_ids: set[str],
    source_errors: list[str],
    malformed_rows: int,
    schema_errors: list[str],
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    errors.extend(source_errors)
    errors.extend(schema_errors)

    category_counts: Counter[str] = Counter()
    scope_counts: Counter[str] = Counter()
    status_counts: Counter[str] = Counter()
    operational_counts: Counter[str] = Counter()
    risk_counts: Counter[str] = Counter()
    dedup_counts: Counter[str] = Counter()

    primary_event_ids: Counter[str] = Counter()
    all_original_ids: Counter[str] = Counter()
    represented_source_ids: set[str] = set()

    for row_number, row in enumerate(rows, start=2):
        prefix = f"Classified CSV row {row_number}"

        event_id = row.get("event_id", "").strip()
        title = row.get("title", "").strip()
        category = row.get("classified_category", "").strip()
        scope = row.get("classified_scope", "").strip()
        status = row.get("classification_status", "").strip()
        operational = row.get("operational_relevance", "").strip()
        risk = row.get("risk_state", "").strip()
        dedup_method = row.get("dedup_method", "").strip()

        category_counts[category] += 1
        scope_counts[scope] += 1
        status_counts[status] += 1
        operational_counts[operational] += 1
        risk_counts[risk] += 1
        dedup_counts[dedup_method] += 1

        if not event_id:
            errors.append(f"{prefix}: EMPTY_EVENT_ID")
        else:
            primary_event_ids[event_id] += 1

        if not title:
            errors.append(f"{prefix}: EMPTY_TITLE")

        if category not in ALLOWED_CATEGORIES:
            errors.append(f"{prefix}: INVALID_CATEGORY={category}")

        if scope not in ALLOWED_SCOPES:
            errors.append(f"{prefix}: INVALID_SCOPE={scope}")

        if status not in ALLOWED_STATUSES:
            errors.append(f"{prefix}: INVALID_STATUS={status}")

        if operational not in ALLOWED_OPERATIONAL:
            errors.append(f"{prefix}: INVALID_OPERATIONAL={operational}")

        if risk not in ALLOWED_RISK_STATES:
            errors.append(f"{prefix}: RISK_STATE_NOT_UNKNOWN={risk}")

        if dedup_method not in ALLOWED_DEDUP_METHODS:
            errors.append(f"{prefix}: INVALID_DEDUP_METHOD={dedup_method}")

        confidence_text = row.get("classification_confidence", "").strip()
        confidence = parse_finite_number(confidence_text)
        if confidence is None or not 0.0 <= confidence <= 1.0:
            errors.append(
                f"{prefix}: INVALID_CONFIDENCE={confidence_text}"
            )

        severity_text = row.get("preliminary_severity", "").strip()
        severity = parse_integer(severity_text)
        if severity is None or severity not in range(1, 6):
            errors.append(f"{prefix}: INVALID_SEVERITY={severity_text}")

        if row.get("classifier_version", "").strip() != CLASSIFIER_VERSION:
            errors.append(
                f"{prefix}: UNEXPECTED_CLASSIFIER_VERSION="
                f"{row.get('classifier_version', '').strip()}"
            )

        if not row.get("classification_reason", "").strip():
            errors.append(f"{prefix}: EMPTY_CLASSIFICATION_REASON")

        if category == "EXCHANGE_RESTRICTION":
            reasons_text = row.get("classification_reason", "")
            if "MOEX_EXCHANGE_RESTRICTION" not in reasons_text:
                errors.append(f"{prefix}: EXCHANGE_RESTRICTION_REASON_MISSING")
            if status != "REVIEW":
                errors.append(f"{prefix}: EXCHANGE_RESTRICTION_MUST_BE_REVIEW")
            if risk != "UNKNOWN":
                errors.append(f"{prefix}: EXCHANGE_RESTRICTION_RISK_MUST_REMAIN_UNKNOWN")

        # Publication and receipt timestamps must be parseable and timezone-aware.
        published = parse_aware_datetime(row.get("published_at"))
        received = parse_aware_datetime(row.get("received_at"))
        if published is None:
            errors.append(f"{prefix}: INVALID_PUBLISHED_AT")
        if received is None:
            errors.append(f"{prefix}: INVALID_RECEIVED_AT")
        if published is not None and received is not None and received < published:
            errors.append(f"{prefix}: RECEIVED_BEFORE_PUBLICATION")

        expires = parse_aware_datetime(row.get("expires_at"))
        if expires is None:
            errors.append(f"{prefix}: INVALID_EXPIRES_AT")
        elif published is not None and expires <= published:
            errors.append(f"{prefix}: EXPIRATION_NOT_AFTER_PUBLICATION")

        if row.get("source", "").strip() not in ALLOWED_SOURCES:
            errors.append(
                f"{prefix}: INVALID_PRIMARY_SOURCE={row.get('source', '').strip()}"
            )

        # Deduplication lineage: every source record must be represented once.
        original_ids_text = row.get("original_event_ids", "")
        original_ids = split_pipe_values(original_ids_text)
        duplicate_count_text = row.get("duplicate_count", "").strip()
        duplicate_count = parse_integer(duplicate_count_text)

        if not original_ids:
            errors.append(f"{prefix}: EMPTY_ORIGINAL_EVENT_IDS")
        else:
            if len(original_ids) != len(set(original_ids)):
                errors.append(f"{prefix}: DUPLICATE_ID_INSIDE_GROUP")

            for original_id in original_ids:
                all_original_ids[original_id] += 1
                represented_source_ids.add(original_id)

            if event_id and event_id not in original_ids:
                errors.append(f"{prefix}: PRIMARY_EVENT_ID_NOT_IN_GROUP")

        if duplicate_count is None or duplicate_count < 1:
            errors.append(
                f"{prefix}: INVALID_DUPLICATE_COUNT={duplicate_count_text}"
            )
        elif duplicate_count != len(original_ids):
            errors.append(
                f"{prefix}: DUPLICATE_COUNT_MISMATCH="
                f"declared={duplicate_count}, ids={len(original_ids)}"
            )

        if dedup_method == "UNIQUE" and duplicate_count not in (None, 1):
            errors.append(f"{prefix}: UNIQUE_METHOD_WITH_MULTIPLE_RECORDS")

        original_sources_text = row.get("original_sources", "")
        original_sources = split_pipe_values(original_sources_text)
        if not original_sources:
            errors.append(f"{prefix}: EMPTY_ORIGINAL_SOURCES")
        else:
            if len(original_sources) != len(set(original_sources)):
                errors.append(f"{prefix}: DUPLICATE_SOURCE_INSIDE_GROUP")
            invalid_sources = set(original_sources) - ALLOWED_SOURCES
            if invalid_sources:
                errors.append(
                    f"{prefix}: INVALID_ORIGINAL_SOURCES="
                    f"{','.join(sorted(invalid_sources))}"
                )
            if row.get("source", "").strip() not in original_sources:
                errors.append(f"{prefix}: PRIMARY_SOURCE_NOT_IN_ORIGINAL_SOURCES")

        title_variants = [
            value.strip()
            for value in row.get("title_variants", "").split(" || ")
            if value.strip()
        ]
        if not title_variants:
            errors.append(f"{prefix}: EMPTY_TITLE_VARIANTS")
        elif title and title not in title_variants:
            errors.append(f"{prefix}: PRIMARY_TITLE_NOT_IN_TITLE_VARIANTS")
        if len(title_variants) != len(set(title_variants)):
            errors.append(f"{prefix}: DUPLICATE_TITLE_VARIANT")

        # Symbol and sector consistency.
        symbols = split_pipe_values(row.get("classified_symbols", ""))
        sectors = split_pipe_values(row.get("classified_sectors", ""))

        if category == "EXCHANGE_RESTRICTION":
            expected_exchange_codes = expected_exchange_codes_from_title(title)
            if set(symbols) != expected_exchange_codes:
                errors.append(
                    f"{prefix}: EXCHANGE_TICKER_EXTRACTION_MISMATCH="
                    f"actual={sorted(symbols)}, expected={sorted(expected_exchange_codes)}"
                )

        if len(symbols) != len(set(symbols)):
            errors.append(f"{prefix}: DUPLICATE_CLASSIFIED_SYMBOL")
        if len(sectors) != len(set(sectors)):
            errors.append(f"{prefix}: DUPLICATE_CLASSIFIED_SECTOR")

        invalid_symbols = {
            symbol for symbol in symbols
            if not EXCHANGE_SYMBOL_PATTERN.fullmatch(symbol)
        }
        if invalid_symbols:
            errors.append(
                f"{prefix}: INVALID_SYMBOL_FORMAT={','.join(sorted(invalid_symbols))}"
            )

        unregistered_symbols = set(symbols) - ALLOWED_SYMBOLS
        if unregistered_symbols and category != "EXCHANGE_RESTRICTION":
            errors.append(
                f"{prefix}: UNREGISTERED_SYMBOL_OUTSIDE_EXCHANGE_NOTICE="
                f"{','.join(sorted(unregistered_symbols))}"
            )

        unknown_sectors = set(sectors) - ALLOWED_SECTORS
        if unknown_sectors:
            errors.append(
                f"{prefix}: UNKNOWN_SECTORS={','.join(sorted(unknown_sectors))}"
            )

        expected_sectors = {
            SYMBOL_TO_SECTOR[symbol]
            for symbol in symbols
            if symbol in SYMBOL_TO_SECTOR
        }
        if set(sectors) != expected_sectors:
            errors.append(
                f"{prefix}: SYMBOL_SECTOR_MAPPING_MISMATCH="
                f"symbols={sorted(symbols)}, sectors={sorted(sectors)}, "
                f"expected={sorted(expected_sectors)}"
            )

        if scope == "SYMBOL" and not symbols:
            errors.append(f"{prefix}: SYMBOL_SCOPE_WITHOUT_SYMBOL")
        if scope != "SYMBOL" and symbols:
            errors.append(f"{prefix}: SYMBOLS_PRESENT_WITH_NON_SYMBOL_SCOPE")
        if scope == "SECTOR" and not sectors:
            errors.append(f"{prefix}: SECTOR_SCOPE_WITHOUT_SECTOR")

    # One original event must not appear in more than one deduplication group.
    repeated_original_ids = {
        event_id: count
        for event_id, count in all_original_ids.items()
        if count > 1
    }
    for event_id, count in repeated_original_ids.items():
        errors.append(
            f"ORIGINAL_EVENT_IN_MULTIPLE_GROUPS: {event_id} ({count} times)"
        )

    duplicate_primary_ids = {
        event_id: count
        for event_id, count in primary_event_ids.items()
        if count > 1
    }
    for event_id, count in duplicate_primary_ids.items():
        errors.append(f"DUPLICATE_PRIMARY_EVENT_ID: {event_id} ({count} rows)")

    missing_source_ids = source_event_ids - represented_source_ids
    extra_classified_ids = represented_source_ids - source_event_ids

    if missing_source_ids:
        errors.append(
            f"SOURCE_EVENTS_MISSING_FROM_CLASSIFIER: {len(missing_source_ids)}"
        )
    if extra_classified_ids:
        errors.append(
            f"CLASSIFIER_EVENTS_NOT_IN_SOURCE: {len(extra_classified_ids)}"
        )

    if malformed_rows:
        errors.append(f"MALFORMED_CLASSIFIED_ROWS: {malformed_rows}")
    if not rows:
        errors.append("EMPTY_CLASSIFIED_DATASET")

    # The classifier contract currently assigns UNKNOWN to every event.
    if rows and risk_counts != Counter({"UNKNOWN": len(rows)}):
        errors.append("RISK_STATE_CONTRACT_VIOLATION")

    return {
        "errors": errors,
        "warnings": warnings,
        "category_counts": category_counts,
        "scope_counts": scope_counts,
        "status_counts": status_counts,
        "operational_counts": operational_counts,
        "risk_counts": risk_counts,
        "dedup_counts": dedup_counts,
        "unique_source_events": len(source_event_ids),
        "represented_source_events": len(represented_source_ids),
        "repeated_original_ids": repeated_original_ids,
        "duplicate_primary_ids": duplicate_primary_ids,
        "missing_source_ids": missing_source_ids,
        "extra_classified_ids": extra_classified_ids,
    }


def build_audit_groups(rows: list[dict[str, str]]) -> dict[str, list[dict[str, str]]]:
    market_shock = [
        row for row in rows
        if row["classified_category"] == "MARKET_SHOCK"
    ]

    review = [
        row for row in rows
        if row["classification_status"] == "REVIEW"
    ]

    market_parameters = [
        row for row in rows
        if row["classified_category"] == "MARKET_PARAMETERS"
    ]

    exchange_restrictions = [
        row for row in rows
        if row["classified_category"] == "EXCHANGE_RESTRICTION"
    ]

    symbol = [
        row for row in rows
        if row["classified_scope"] == "SYMBOL"
    ]

    other = [
        row for row in rows
        if row["classified_category"] == "OTHER"
    ]

    generator = random.Random(RANDOM_SEED)
    other_sample = list(other)
    if len(other_sample) > OTHER_SAMPLE_SIZE:
        other_sample = generator.sample(other_sample, OTHER_SAMPLE_SIZE)

    return {
        "MARKET_SHOCK": market_shock,
        "REVIEW": review,
        "MARKET_PARAMETERS": market_parameters,
        "EXCHANGE_RESTRICTION": exchange_restrictions,
        "SYMBOL": symbol,
        "OTHER_SAMPLE": other_sample,
    }


def write_audit_files(groups: dict[str, list[dict[str, str]]]) -> None:
    existing = [
        str(path)
        for path in list(OUTPUT_FILES.values()) + list(TEMP_FILES.values())
        if path.exists()
    ]
    if existing:
        raise FileExistsError(
            "Audit output files already exist. No files were overwritten:\n"
            + "\n".join(existing)
        )

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    prepared: list[tuple[Path, Path]] = []
    finalized: list[Path] = []

    try:
        for group_name, rows in groups.items():
            temp_path = TEMP_FILES[group_name]
            final_path = OUTPUT_FILES[group_name]

            with temp_path.open("x", encoding="utf-8-sig", newline="") as file:
                writer = csv.DictWriter(
                    file,
                    fieldnames=AUDIT_FIELDS,
                    delimiter=DELIMITER,
                    extrasaction="ignore",
                )
                writer.writeheader()
                for row in rows:
                    output_row = {
                        field: row.get(field, "")
                        for field in AUDIT_FIELDS
                    }
                    output_row["audit_group"] = group_name
                    writer.writerow(output_row)

            prepared.append((temp_path, final_path))

        for temp_path, final_path in prepared:
            temp_path.replace(final_path)
            finalized.append(final_path)

    except Exception:
        for path in finalized:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        for path in TEMP_FILES.values():
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def print_counter(title: str, counter: Counter[str]) -> None:
    print(f"\n{title}")
    for name, count in sorted(counter.items()):
        print(f"  {name or '<EMPTY>'}: {count}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate PROJECT ALPHA News Classifier v0.5.4 output."
    )
    parser.add_argument(
        "--write-audit",
        action="store_true",
        help="Create new versioned audit CSV files after successful validation.",
    )
    args = parser.parse_args()

    print("=" * 76)
    print("PROJECT ALPHA — NEWS CLASSIFIER v0.5.4 QUALITY AUDIT")
    print(f"Quality audit version: {VERSION}")
    print(f"Classifier version expected: {CLASSIFIER_VERSION}")
    print("=" * 76)

    try:
        source_event_ids, source_errors = load_source_event_ids()
        rows, malformed_rows, schema_errors = load_classified_rows()
        report = validate_rows(
            rows,
            source_event_ids,
            source_errors,
            malformed_rows,
            schema_errors,
        )

        print("\n--- INPUT FILES ---")
        print("Original news:", SOURCE_NEWS_FILE)
        print("Original news event IDs:", len(source_event_ids))
        print("Classified news:", INPUT_FILE)
        print("Classified groups:", len(rows))
        print("Malformed classified rows:", malformed_rows)

        print_counter("--- CATEGORY COUNTS ---", report["category_counts"])
        print_counter("--- SCOPE COUNTS ---", report["scope_counts"])
        print_counter("--- CLASSIFICATION STATUS ---", report["status_counts"])
        print_counter("--- OPERATIONAL RELEVANCE ---", report["operational_counts"])
        print_counter("--- RISK STATES ---", report["risk_counts"])
        print_counter("--- DEDUPLICATION METHODS ---", report["dedup_counts"])

        print("\n--- DEDUPLICATION LINEAGE ---")
        print("Original source event IDs:", report["unique_source_events"])
        print("Represented source event IDs:", report["represented_source_events"])
        print("IDs repeated across groups:", len(report["repeated_original_ids"]))
        print("Duplicate primary IDs:", len(report["duplicate_primary_ids"]))
        print("Missing source IDs:", len(report["missing_source_ids"]))
        print("Extra classified IDs:", len(report["extra_classified_ids"]))

        print("\n--- VALIDATION RESULT ---")
        print("Errors:", len(report["errors"]))
        print("Warnings:", len(report["warnings"]))

        if report["errors"]:
            print("\nFIRST ERRORS:")
            for error in report["errors"][:50]:
                print("  ERROR:", error)
            if len(report["errors"]) > 50:
                print("  ... additional errors:", len(report["errors"]) - 50)

            print("\nSTATUS: VALIDATION FAILED")
            print("No audit files were created.")
            print("Source files were not modified.")
            print("No trading operations were performed.")
            return 1

        groups = build_audit_groups(rows)
        print("\n--- MANUAL AUDIT GROUPS ---")
        for name, group_rows in groups.items():
            print(f"{name}: {len(group_rows)}")

        if args.write_audit:
            write_audit_files(groups)
            print("\n--- AUDIT FILES CREATED ---")
            for name, path in OUTPUT_FILES.items():
                print(f"{name}: {path}")
        else:
            print("\nAudit CSV creation skipped (default safe mode).")
            print("Use --write-audit to create new versioned audit files.")

        print("\nSTATUS: VALIDATION PASSED")
        print("Source files were not modified.")
        print("No QUIK connection.")
        print("No orders were sent.")
        print("=" * 76)
        return 0

    except Exception as error:
        print("\nAUDIT ERROR:")
        print(type(error).__name__, str(error))
        print("Source files were not modified.")
        print("No trading operations were performed.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
