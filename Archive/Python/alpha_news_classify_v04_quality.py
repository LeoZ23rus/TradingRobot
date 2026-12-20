"""
PROJECT ALPHA
NEWS CLASSIFIER — INDEPENDENT QUALITY AUDIT
Version: 0.1

Input:
    TradingRobotData/alpha_news_classified_v04.csv

Output:
    TradingRobotData/alpha_news_classified_v04_audit_samples.csv

Purpose:
    Validate output structure.
    Check duplicates and unexpected values.
    Prepare representative headline samples for manual review.

Safety:
    Read-only audit of classifier output.
    Does not modify source news or classified data.
    No QUIK connection.
    No order execution.
"""

import csv
import sys

from collections import Counter
from pathlib import Path


VERSION = "0.1"
DELIMITER = ";"

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "TradingRobotData"

INPUT_FILE = DATA_DIR / "alpha_news_classified_v04.csv"
OUTPUT_FILE = DATA_DIR / "alpha_news_classified_v04_audit_samples.csv"

REQUIRED_FIELDS = [
    "event_id",
    "published_at",
    "received_at",
    "source",
    "title",
    "url",
    "classified_category",
    "classified_scope",
    "classified_symbols",
    "classified_sectors",
    "classification_status",
    "classification_confidence",
    "preliminary_severity",
    "risk_state",
    "classification_reason",
    "classifier_version",
]

AUDIT_FIELDS = [
    "audit_group",
    "event_id",
    "published_at",
    "source",
    "title",
    "url",
    "classified_category",
    "classified_scope",
    "classified_symbols",
    "classified_sectors",
    "classification_status",
    "classification_confidence",
    "preliminary_severity",
    "risk_state",
    "classification_reason",
    "classifier_version",
]

EXPECTED_CATEGORIES = {
    "BONDS",
    "TECHNICAL_MARKET",
    "SANCTIONS",
    "GEOPOLITICS",
    "MARKET_SHOCK",
    "CENTRAL_BANK",
    "FINANCIAL_REPORT",
    "DIVIDEND",
    "REGULATORY",
    "MACROECONOMIC",
    "CORPORATE",
    "OTHER",
}

EXPECTED_SCOPES = {
    "SYMBOL",
    "SECTOR",
    "MARKET",
    "GLOBAL",
}

EXPECTED_STATUSES = {
    "CLASSIFIED",
    "UNCLASSIFIED",
}

EXPECTED_RISK_STATES = {
    "UNKNOWN",
}


# ============================================================
# HELPERS
# ============================================================

def select_evenly(rows, limit):
    """
    Selects representative rows distributed across the group.

    If the group is smaller than the limit, returns all rows.
    """

    if len(rows) <= limit:
        return list(rows)

    if limit <= 0:
        return []

    if limit == 1:
        return [rows[len(rows) // 2]]

    indexes = []

    for i in range(limit):
        index = round(
            i * (len(rows) - 1) / (limit - 1)
        )
        indexes.append(index)

    return [rows[index] for index in indexes]


def parse_confidence(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None

    if not 0.0 <= number <= 1.0:
        return None

    return number


def parse_severity(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None

    if number not in range(1, 6):
        return None

    return number


def print_section(title):
    print()
    print("=" * 75)
    print(title)
    print("=" * 75)


def print_record(number, row):
    print()
    print(f"[{number}] {row.get('title', '')}")
    print("  Event ID:", row.get("event_id", ""))
    print("  Date:", row.get("published_at", ""))
    print("  Source:", row.get("source", ""))
    print("  Category:", row.get("classified_category", ""))
    print("  Scope:", row.get("classified_scope", ""))
    print("  Symbols:", row.get("classified_symbols", ""))
    print("  Sectors:", row.get("classified_sectors", ""))
    print("  Confidence:", row.get("classification_confidence", ""))
    print("  Preliminary severity:", row.get("preliminary_severity", ""))
    print("  Risk:", row.get("risk_state", ""))
    print("  Reason:", row.get("classification_reason", ""))


# ============================================================
# INPUT
# ============================================================

def load_data():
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
            raise ValueError("CSV header is empty")

        missing = [
            field for field in REQUIRED_FIELDS
            if field not in reader.fieldnames
        ]

        if missing:
            raise ValueError(
                "Missing required columns: "
                + ", ".join(missing)
            )

        rows = list(reader)

    if not rows:
        raise ValueError("Input file contains no records")

    return rows


# ============================================================
# STRUCTURAL AUDIT
# ============================================================

def run_structural_audit(rows):
    errors = []
    warnings = []

    event_ids = []
    categories = Counter()
    scopes = Counter()
    statuses = Counter()
    risks = Counter()
    sources = Counter()

    for number, row in enumerate(rows, start=1):

        event_id = (row.get("event_id") or "").strip()
        title = (row.get("title") or "").strip()

        category = (row.get("classified_category") or "").strip()
        scope = (row.get("classified_scope") or "").strip()
        status = (row.get("classification_status") or "").strip()
        risk = (row.get("risk_state") or "").strip()
        source = (row.get("source") or "").strip()

        if not event_id:
            errors.append(f"Record {number}: empty event_id")
        else:
            event_ids.append(event_id)

        if not title:
            errors.append(f"Record {number}: empty title")

        if category not in EXPECTED_CATEGORIES:
            errors.append(
                f"Record {number}: unexpected category '{category}'"
            )

        if scope not in EXPECTED_SCOPES:
            errors.append(
                f"Record {number}: unexpected scope '{scope}'"
            )

        if status not in EXPECTED_STATUSES:
            errors.append(
                f"Record {number}: unexpected status '{status}'"
            )

        if risk not in EXPECTED_RISK_STATES:
            errors.append(
                f"Record {number}: unexpected risk state '{risk}'"
            )

        confidence = parse_confidence(
            row.get("classification_confidence", "")
        )

        if confidence is None:
            errors.append(
                f"Record {number}: invalid classification_confidence"
            )

        severity = parse_severity(
            row.get("preliminary_severity", "")
        )

        if severity is None:
            errors.append(
                f"Record {number}: invalid preliminary_severity"
            )

        if row.get("classifier_version") != "0.4":
            errors.append(
                f"Record {number}: unexpected classifier version"
            )

        if status == "CLASSIFIED" and category == "OTHER":
            warnings.append(
                f"Record {number}: OTHER marked CLASSIFIED"
            )

        if status == "UNCLASSIFIED" and category != "OTHER":
            warnings.append(
                f"Record {number}: non-OTHER marked UNCLASSIFIED"
            )

        categories[category] += 1
        scopes[scope] += 1
        statuses[status] += 1
        risks[risk] += 1
        sources[source] += 1

    duplicate_ids = [
        event_id
        for event_id, count in Counter(event_ids).items()
        if count > 1
    ]

    for event_id in duplicate_ids:
        errors.append(
            f"Duplicate event_id: {event_id}"
        )

    return {
        "errors": errors,
        "warnings": warnings,
        "categories": categories,
        "scopes": scopes,
        "statuses": statuses,
        "risks": risks,
        "sources": sources,
        "duplicate_ids": duplicate_ids,
    }


# ============================================================
# SAMPLE SELECTION
# ============================================================

def prepare_samples(rows):
    groups = {}

    category_limits = {
        "BONDS": 20,
        "MARKET_SHOCK": 1000,
        "TECHNICAL_MARKET": 1000,
        "CENTRAL_BANK": 1000,
        "FINANCIAL_REPORT": 1000,
        "SANCTIONS": 1000,
        "GEOPOLITICS": 1000,
        "DIVIDEND": 1000,
        "REGULATORY": 1000,
        "MACROECONOMIC": 1000,
        "CORPORATE": 1000,
        "OTHER": 50,
    }

    for category, limit in category_limits.items():
        matching = [
            row for row in rows
            if row.get("classified_category") == category
        ]

        groups[category] = select_evenly(
            matching,
            limit,
        )

    # All records with identified symbols.
    groups["IDENTIFIED_SYMBOLS"] = [
        row for row in rows
        if (row.get("classified_symbols") or "").strip()
    ]

    # Build one combined sample list.
    # A record can belong to several audit groups.
    selected = {}
    row_groups = {}

    for group_name, group_rows in groups.items():
        for row in group_rows:
            key = (
                row.get("event_id")
                or str(id(row))
            )

            selected[key] = row

            row_groups.setdefault(key, [])

            if group_name not in row_groups[key]:
                row_groups[key].append(group_name)

    return groups, selected, row_groups


# ============================================================
# SAMPLE EXPORT
# ============================================================

def export_samples(selected, row_groups):
    if OUTPUT_FILE.exists():
        raise FileExistsError(
            "Audit sample output already exists. "
            "It will not be overwritten: "
            + str(OUTPUT_FILE)
        )

    with OUTPUT_FILE.open(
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

        for key, row in selected.items():
            output_row = dict(row)

            output_row["audit_group"] = ",".join(
                row_groups.get(key, [])
            )

            writer.writerow(output_row)


# ============================================================
# REPORT
# ============================================================

def print_counter(title, counter):
    print_section(title)

    for key in sorted(counter):
        print(f"{key}: {counter[key]}")


def print_samples(groups):
    print_section("MANUAL REVIEW — CATEGORY SAMPLES")

    display_order = [
        "BONDS",
        "MARKET_SHOCK",
        "TECHNICAL_MARKET",
        "CENTRAL_BANK",
        "FINANCIAL_REPORT",
        "SANCTIONS",
        "GEOPOLITICS",
        "DIVIDEND",
        "REGULATORY",
        "MACROECONOMIC",
        "CORPORATE",
        "OTHER",
        "IDENTIFIED_SYMBOLS",
    ]

    for group_name in display_order:
        group_rows = groups.get(group_name, [])

        print()
        print("-" * 75)
        print(
            f"{group_name}: "
            f"{len(group_rows)} selected"
        )

        for number, row in enumerate(group_rows, start=1):
            print_record(number, row)


# ============================================================
# MAIN
# ============================================================

def main():
    print("=" * 75)
    print("PROJECT ALPHA — INDEPENDENT NEWS CLASSIFIER AUDIT")
    print("Version:", VERSION)
    print("=" * 75)

    try:
        rows = load_data()

        print("Input:", INPUT_FILE)
        print("Records loaded:", len(rows))

        audit = run_structural_audit(rows)

        print_counter(
            "CATEGORY COUNTS",
            audit["categories"],
        )

        print_counter(
            "SCOPE COUNTS",
            audit["scopes"],
        )

        print_counter(
            "CLASSIFICATION STATUS COUNTS",
            audit["statuses"],
        )

        print_counter(
            "RISK STATE COUNTS",
            audit["risks"],
        )

        print_counter(
            "SOURCE COUNTS",
            audit["sources"],
        )

        print_section("STRUCTURAL VALIDATION")

        print("Records checked:", len(rows))
        print("Duplicate event IDs:", len(audit["duplicate_ids"]))
        print("Errors:", len(audit["errors"]))
        print("Warnings:", len(audit["warnings"]))

        if audit["errors"]:
            print()
            print("ERROR DETAILS:")

            for error in audit["errors"][:100]:
                print(" -", error)

            if len(audit["errors"]) > 100:
                print(
                    "Additional errors:",
                    len(audit["errors"]) - 100,
                )

        if audit["warnings"]:
            print()
            print("WARNING DETAILS:")

            for warning in audit["warnings"][:100]:
                print(" -", warning)

            if len(audit["warnings"]) > 100:
                print(
                    "Additional warnings:",
                    len(audit["warnings"]) - 100,
                )

        groups, selected, row_groups = prepare_samples(rows)

        print_samples(groups)

        export_samples(selected, row_groups)

        print_section("AUDIT SAMPLE EXPORT")

        print("Unique sample records:", len(selected))
        print("Output:", OUTPUT_FILE)
        print("Delimiter: ;")

        print_section("FINAL STATUS")

        if audit["errors"]:
            print("STATUS: STRUCTURAL AUDIT FAILED")
            print("Manual semantic review is still available.")
            return 1

        print("STATUS: STRUCTURAL AUDIT PASSED")
        print("Semantic accuracy has NOT been established.")
        print("Manual headline review is required.")
        print("No orders were sent.")

        return 0

    except Exception as error:
        print()
        print("AUDIT ERROR:")
        print(type(error).__name__, str(error))
        return 1


if __name__ == "__main__":
    sys.exit(main())