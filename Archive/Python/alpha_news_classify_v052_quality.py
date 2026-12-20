"""
PROJECT ALPHA
NEWS CLASSIFIER QUALITY AUDIT
Version: 0.1

Input:
    TradingRobotData/alpha_news_classified_v052.csv

Outputs:
    alpha_news_v052_audit_market_shock.csv
    alpha_news_v052_audit_review.csv
    alpha_news_v052_audit_market_parameters.csv
    alpha_news_v052_audit_symbol.csv
    alpha_news_v052_audit_other_sample.csv

Safety:
    Read-only audit.
    Source CSV is never modified.
    Previous classifier outputs are never modified.
    No QUIK connection.
    No order execution.
"""

import csv
import random
import sys

from collections import Counter
from pathlib import Path


VERSION = "0.1"
DELIMITER = ";"
RANDOM_SEED = 52026
OTHER_SAMPLE_SIZE = 100

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "TradingRobotData"

INPUT_FILE = DATA_DIR / "alpha_news_classified_v052.csv"

OUTPUT_FILES = {
    "MARKET_SHOCK": DATA_DIR / "alpha_news_v052_audit_market_shock.csv",
    "REVIEW": DATA_DIR / "alpha_news_v052_audit_review.csv",
    "MARKET_PARAMETERS": DATA_DIR / "alpha_news_v052_audit_market_parameters.csv",
    "SYMBOL": DATA_DIR / "alpha_news_v052_audit_symbol.csv",
    "OTHER_SAMPLE": DATA_DIR / "alpha_news_v052_audit_other_sample.csv",
}

TEMP_FILES = {
    name: path.with_suffix(".tmp")
    for name, path in OUTPUT_FILES.items()
}

REQUIRED_FIELDS = {
    "event_id",
    "published_at",
    "source",
    "title",
    "url",
    "original_event_ids",
    "original_sources",
    "duplicate_count",
    "dedup_method",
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

ALLOWED_CATEGORIES = {
    "BONDS",
    "CENTRAL_BANK",
    "MACROECONOMIC_STATISTICS",
    "MARKET_PARAMETERS",
    "MARKET_SHOCK",
    "OTHER",
    "REGULATORY",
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

ALLOWED_RISK_STATES = {
    "UNKNOWN",
}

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


def parse_number(value):
    try:
        number = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None

    return number


def parse_integer(value):
    try:
        text = str(value).strip()

        if not text:
            return None

        number = int(text)

        return number

    except (TypeError, ValueError):
        return None


def load_rows():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Input file not found: {INPUT_FILE}"
        )

    with INPUT_FILE.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as file:

        reader = csv.DictReader(
            file,
            delimiter=DELIMITER,
        )

        if not reader.fieldnames:
            raise ValueError("CSV header is missing")

        fields = set(reader.fieldnames)

        missing = REQUIRED_FIELDS - fields

        if missing:
            raise ValueError(
                "Required columns are missing: "
                + ", ".join(sorted(missing))
            )

        rows = []
        malformed_rows = 0

        for row in reader:
            if None in row:
                malformed_rows += 1
                continue

            rows.append(row)

    return rows, malformed_rows, reader.fieldnames


def validate_rows(rows, malformed_rows):
    errors = []
    warnings = []

    event_ids = Counter()
    category_counts = Counter()
    scope_counts = Counter()
    status_counts = Counter()
    operational_counts = Counter()
    risk_counts = Counter()

    for number, row in enumerate(rows, start=2):
        prefix = f"CSV row {number}"

        event_id = row.get("event_id", "").strip()

        if not event_id:
            errors.append(f"{prefix}: EMPTY_EVENT_ID")
        else:
            event_ids[event_id] += 1

        title = row.get("title", "").strip()

        if not title:
            errors.append(f"{prefix}: EMPTY_TITLE")

        category = row.get("classified_category", "").strip()
        scope = row.get("classified_scope", "").strip()
        status = row.get("classification_status", "").strip()
        operational = row.get("operational_relevance", "").strip()
        risk = row.get("risk_state", "").strip()

        category_counts[category] += 1
        scope_counts[scope] += 1
        status_counts[status] += 1
        operational_counts[operational] += 1
        risk_counts[risk] += 1

        if category not in ALLOWED_CATEGORIES:
            errors.append(
                f"{prefix}: INVALID_CATEGORY={category}"
            )

        if scope not in ALLOWED_SCOPES:
            errors.append(
                f"{prefix}: INVALID_SCOPE={scope}"
            )

        if status not in ALLOWED_STATUSES:
            errors.append(
                f"{prefix}: INVALID_STATUS={status}"
            )

        if operational not in ALLOWED_OPERATIONAL:
            errors.append(
                f"{prefix}: INVALID_OPERATIONAL={operational}"
            )

        if risk not in ALLOWED_RISK_STATES:
            errors.append(
                f"{prefix}: RISK_STATE_NOT_UNKNOWN={risk}"
            )

        confidence_text = row.get(
            "classification_confidence", ""
        ).strip()

        if confidence_text:
            confidence = parse_number(confidence_text)

            if confidence is None or not 0.0 <= confidence <= 1.0:
                errors.append(
                    f"{prefix}: INVALID_CONFIDENCE={confidence_text}"
                )

        severity_text = row.get(
            "preliminary_severity", ""
        ).strip()

        if severity_text:
            severity = parse_integer(severity_text)

            if severity is None or severity not in range(1, 6):
                errors.append(
                    f"{prefix}: INVALID_SEVERITY={severity_text}"
                )

        duplicate_text = row.get("duplicate_count", "").strip()
        duplicate_count = parse_integer(duplicate_text)

        if duplicate_count is None or duplicate_count < 1:
            errors.append(
                f"{prefix}: INVALID_DUPLICATE_COUNT={duplicate_text}"
            )

        if not row.get("published_at", "").strip():
            warnings.append(f"{prefix}: EMPTY_PUBLISHED_AT")

        if not row.get("url", "").strip():
            warnings.append(f"{prefix}: EMPTY_URL")

        if not row.get("classification_reason", "").strip():
            warnings.append(f"{prefix}: EMPTY_CLASSIFICATION_REASON")

        if (
            status == "UNCLASSIFIED"
            and category != "OTHER"
        ):
            warnings.append(
                f"{prefix}: UNCLASSIFIED_WITH_NON_OTHER_CATEGORY"
            )

        if (
            scope == "SYMBOL"
            and not row.get("classified_symbols", "").strip()
        ):
            warnings.append(
                f"{prefix}: SYMBOL_SCOPE_WITHOUT_SYMBOL"
            )

        if (
            scope != "SYMBOL"
            and row.get("classified_symbols", "").strip()
        ):
            warnings.append(
                f"{prefix}: SYMBOLS_PRESENT_WITH_NON_SYMBOL_SCOPE"
            )

    duplicate_event_ids = {
        event_id: count
        for event_id, count in event_ids.items()
        if count > 1
    }

    for event_id, count in duplicate_event_ids.items():
        errors.append(
            f"DUPLICATE_EVENT_ID: {event_id} ({count} rows)"
        )

    if malformed_rows:
        errors.append(
            f"MALFORMED_CSV_ROWS: {malformed_rows}"
        )

    if not rows:
        errors.append("EMPTY_DATASET")

    return {
        "errors": errors,
        "warnings": warnings,
        "category_counts": category_counts,
        "scope_counts": scope_counts,
        "status_counts": status_counts,
        "operational_counts": operational_counts,
        "risk_counts": risk_counts,
        "duplicate_event_ids": duplicate_event_ids,
    }


def select_evenly(rows, limit):
    if len(rows) <= limit:
        return list(rows)

    if limit <= 0:
        return []

    if limit == 1:
        return [rows[len(rows) // 2]]

    indexes = []

    for index in range(limit):
        position = round(
            index * (len(rows) - 1) / (limit - 1)
        )
        indexes.append(position)

    return [rows[index] for index in indexes]


def build_audit_groups(rows):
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

    symbol = [
        row for row in rows
        if row["classified_scope"] == "SYMBOL"
    ]

    other = [
        row for row in rows
        if row["classified_category"] == "OTHER"
    ]

    random_generator = random.Random(RANDOM_SEED)
    other_sample = list(other)

    if len(other_sample) > OTHER_SAMPLE_SIZE:
        other_sample = random_generator.sample(
            other_sample,
            OTHER_SAMPLE_SIZE,
        )

    return {
        "MARKET_SHOCK": market_shock,
        "REVIEW": review,
        "MARKET_PARAMETERS": market_parameters,
        "SYMBOL": symbol,
        "OTHER_SAMPLE": other_sample,
    }


def write_audit_files(groups):
    existing = [
        str(path)
        for path in list(OUTPUT_FILES.values())
        + list(TEMP_FILES.values())
        if path.exists()
    ]

    if existing:
        raise FileExistsError(
            "Audit output files already exist. "
            "No files were overwritten:\n"
            + "\n".join(existing)
        )

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    prepared = []

    try:
        for group_name, rows in groups.items():
            temp_path = TEMP_FILES[group_name]
            final_path = OUTPUT_FILES[group_name]

            with temp_path.open(
                "w",
                encoding="utf-8-sig",
                newline="",
            ) as file:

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

        # Finalize only after all temporary files were written.
        for temp_path, final_path in prepared:
            temp_path.replace(final_path)

    except Exception:
        for temp_path in TEMP_FILES.values():
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except OSError:
                    pass

        raise


def print_counter(title, counter):
    print()
    print(title)

    for name, count in sorted(counter.items()):
        print(f"  {name or '<EMPTY>'}: {count}")


def main():
    print("=" * 72)
    print("PROJECT ALPHA — NEWS CLASSIFIER QUALITY AUDIT")
    print(f"Version: {VERSION}")
    print("=" * 72)

    try:
        rows, malformed_rows, fieldnames = load_rows()

        print()
        print("--- INPUT ---")
        print("File:", INPUT_FILE)
        print("Records loaded:", len(rows))
        print("Columns:", len(fieldnames))
        print("Malformed rows:", malformed_rows)

        report = validate_rows(rows, malformed_rows)

        print_counter(
            "--- CATEGORY COUNTS ---",
            report["category_counts"],
        )

        print_counter(
            "--- SCOPE COUNTS ---",
            report["scope_counts"],
        )

        print_counter(
            "--- CLASSIFICATION STATUS ---",
            report["status_counts"],
        )

        print_counter(
            "--- OPERATIONAL RELEVANCE ---",
            report["operational_counts"],
        )

        print_counter(
            "--- RISK STATES ---",
            report["risk_counts"],
        )

        print()
        print("--- STRUCTURAL VALIDATION ---")
        print("Errors:", len(report["errors"]))
        print("Warnings:", len(report["warnings"]))
        print(
            "Duplicate event IDs:",
            len(report["duplicate_event_ids"]),
        )

        if report["errors"]:
            print()
            print("FIRST ERRORS:")

            for error in report["errors"][:30]:
                print("  ERROR:", error)

            if len(report["errors"]) > 30:
                print(
                    "  ... additional errors:",
                    len(report["errors"]) - 30,
                )

        if report["warnings"]:
            print()
            print("FIRST WARNINGS:")

            for warning in report["warnings"][:20]:
                print("  WARNING:", warning)

            if len(report["warnings"]) > 20:
                print(
                    "  ... additional warnings:",
                    len(report["warnings"]) - 20,
                )

        groups = build_audit_groups(rows)

        print()
        print("--- MANUAL AUDIT GROUPS ---")

        for name, group_rows in groups.items():
            print(f"{name}: {len(group_rows)} records")

        # Do not create audit reports if structural errors exist.
        if report["errors"]:
            print()
            print("Audit CSV files were NOT created.")
            print("Fix structural errors before manual review.")
            print()
            print("STATUS: STRUCTURAL VALIDATION FAILED")
            print("Source file was not modified.")
            print("No trading operations were performed.")
            return 1

        write_audit_files(groups)

        print()
        print("--- AUDIT FILES CREATED ---")

        for name, path in OUTPUT_FILES.items():
            print(f"{name}: {path}")

        print()
        print("=" * 72)
        print("STATUS: STRUCTURAL VALIDATION PASSED")
        print("Manual audit samples are ready.")
        print("Source classifier CSV was not modified.")
        print("Previous classifier outputs were not modified.")
        print("No QUIK connection.")
        print("No orders were sent.")
        print("=" * 72)

        return 0

    except Exception as error:
        print()
        print("AUDIT ERROR:")
        print(type(error).__name__, str(error))
        print("Source file was not modified.")
        print("No trading operations were performed.")
        return 1


if __name__ == "__main__":
    sys.exit(main())