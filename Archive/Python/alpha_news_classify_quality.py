"""
PROJECT ALPHA
NEWS CLASSIFICATION QUALITY AUDIT
Version: 0.1

Read-only independent consistency checks and manual review report.
No source files are modified.
No trading operations.
"""

import csv
import sys

from collections import Counter
from pathlib import Path


VERSION = "0.1"

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "TradingRobotData"

INPUT_FILE = DATA_DIR / "alpha_news_classified.csv"

EXPECTED_STATES = {
    "NORMAL",
    "CAUTION",
    "EMERGENCY",
    "UNKNOWN",
}

EXPECTED_CATEGORIES = {
    "CORPORATE",
    "FINANCIAL_REPORT",
    "DIVIDEND",
    "SANCTIONS",
    "GEOPOLITICS",
    "CENTRAL_BANK",
    "MACROECONOMIC",
    "MARKET_SHOCK",
    "REGULATORY",
    "OTHER",
}

EXPECTED_SCOPES = {
    "SYMBOL",
    "SECTOR",
    "MARKET",
    "GLOBAL",
}

EXPECTED_SYMBOLS = {
    "SBER",
    "GAZP",
    "LKOH",
    "ROSN",
    "YDEX",
}


def expected_risk_state(severity, confidence):
    if confidence < 0.60:
        return "UNKNOWN"

    if severity >= 5:
        return "EMERGENCY"

    if severity >= 3:
        return "CAUTION"

    return "NORMAL"


def short(value, limit=105):
    value = (value or "").replace("\n", " ").strip()

    if len(value) > limit:
        return value[:limit - 3] + "..."

    return value


def main():
    print("=" * 72)
    print("PROJECT ALPHA — CLASSIFICATION QUALITY AUDIT")
    print(f"Version: {VERSION}")
    print("=" * 72)

    if not INPUT_FILE.exists():
        print(f"ERROR: File not found: {INPUT_FILE}")
        return 1

    errors = Counter()
    warnings = Counter()

    states = Counter()
    categories = Counter()
    scopes = Counter()
    original_categories = Counter()

    records = []
    event_ids = set()

    required_fields = {
        "event_id",
        "title",
        "source",
        "category",
        "classified_category",
        "classified_scope",
        "classified_symbols",
        "classified_sectors",
        "assessed_severity",
        "assessment_confidence",
        "risk_state",
        "assessment_reason",
        "classifier_version",
    }

    try:
        with INPUT_FILE.open(
            "r",
            newline="",
            encoding="utf-8-sig",
        ) as file:

            reader = csv.DictReader(file, delimiter=";")

            if not reader.fieldnames:
                print("ERROR: CSV header missing.")
                return 1

            missing = required_fields - set(reader.fieldnames)

            if missing:
                print("ERROR: Missing fields:")
                for field in sorted(missing):
                    print(f" - {field}")
                return 1

            for line_number, row in enumerate(reader, start=2):
                records.append(row)

                event_id = row["event_id"].strip()

                if not event_id:
                    errors["EMPTY_EVENT_ID"] += 1
                elif event_id in event_ids:
                    errors["DUPLICATE_EVENT_ID"] += 1
                else:
                    event_ids.add(event_id)

                category = row["classified_category"].strip()
                scope = row["classified_scope"].strip()
                state = row["risk_state"].strip()

                categories[category] += 1
                scopes[scope] += 1
                states[state] += 1

                original_categories[
                    row["category"].strip().upper()
                ] += 1

                if category not in EXPECTED_CATEGORIES:
                    errors["INVALID_CATEGORY"] += 1

                if scope not in EXPECTED_SCOPES:
                    errors["INVALID_SCOPE"] += 1

                if state not in EXPECTED_STATES:
                    errors["INVALID_RISK_STATE"] += 1

                try:
                    severity = int(row["assessed_severity"])
                    confidence = float(
                        row["assessment_confidence"]
                    )

                    if not 1 <= severity <= 5:
                        errors["INVALID_SEVERITY"] += 1

                    if not 0.0 <= confidence <= 1.0:
                        errors["INVALID_CONFIDENCE"] += 1

                    expected = expected_risk_state(
                        severity,
                        confidence,
                    )

                    if state != expected:
                        errors["RISK_STATE_RULE_MISMATCH"] += 1

                except (ValueError, TypeError):
                    errors["INVALID_NUMERIC_VALUE"] += 1

                symbols = [
                    item.strip()
                    for item in row["classified_symbols"].split(",")
                    if item.strip()
                ]

                for symbol in symbols:
                    if symbol not in EXPECTED_SYMBOLS:
                        warnings["UNKNOWN_SYMBOL"] += 1

                if scope == "SYMBOL" and not symbols:
                    warnings["SYMBOL_SCOPE_WITHOUT_SYMBOL"] += 1

                if (
                    scope == "SECTOR"
                    and not row["classified_sectors"].strip()
                ):
                    warnings["SECTOR_SCOPE_WITHOUT_SECTOR"] += 1

                if (
                    row["classifier_version"].strip()
                    != "0.1"
                ):
                    warnings["UNEXPECTED_CLASSIFIER_VERSION"] += 1

    except (OSError, csv.Error) as error:
        print(f"FILE ERROR: {error}")
        return 1

    print()
    print("-" * 72)
    print("GENERAL VALIDATION")
    print("-" * 72)

    print(f"Records: {len(records)}")
    print(f"Unique event IDs: {len(event_ids)}")

    print()
    print("RISK STATES:")

    for state in sorted(EXPECTED_STATES):
        print(f"{state}: {states[state]}")

    print()
    print("CLASSIFIED CATEGORIES:")

    for category, count in sorted(categories.items()):
        print(f"{category}: {count}")

    print()
    print("CLASSIFIED SCOPES:")

    for scope, count in sorted(scopes.items()):
        print(f"{scope}: {count}")

    print()
    print("ORIGINAL COLLECTOR CATEGORIES:")

    for category, count in sorted(original_categories.items()):
        print(f"{category}: {count}")

    print()
    print("-" * 72)
    print("ERRORS")
    print("-" * 72)

    if errors:
        for name, count in sorted(errors.items()):
            print(f"{name}: {count}")
    else:
        print("No errors detected.")

    print()
    print("-" * 72)
    print("WARNINGS")
    print("-" * 72)

    if warnings:
        for name, count in sorted(warnings.items()):
            print(f"{name}: {count}")
    else:
        print("No warnings detected.")

    # --------------------------------------------------------
    # MANUAL REVIEW: all NORMAL / CAUTION / EMERGENCY records
    # --------------------------------------------------------

    review_records = [
        row for row in records
        if row["risk_state"].strip()
        in {"NORMAL", "CAUTION", "EMERGENCY"}
    ]

    print()
    print("-" * 72)
    print("MANUAL REVIEW: NON-UNKNOWN EVENTS")
    print("-" * 72)

    if not review_records:
        print("No non-UNKNOWN events.")
    else:
        for index, row in enumerate(review_records, start=1):
            print()
            print(
                f"[{index}] "
                f"{row['risk_state']} | "
                f"{row['classified_category']} | "
                f"{row['classified_scope']}"
            )
            print(f"Title: {short(row['title'], 180)}")
            print(f"Source: {row['source']}")
            print(f"Symbols: {row['classified_symbols']}")
            print(f"Sectors: {row['classified_sectors']}")
            print(
                f"Severity: {row['assessed_severity']} | "
                f"Confidence: {row['assessment_confidence']}"
            )
            print(f"Reason: {row['assessment_reason']}")

    # --------------------------------------------------------
    # MANUAL REVIEW: first 30 UNKNOWN events
    # --------------------------------------------------------

    unknown_records = [
        row for row in records
        if row["risk_state"].strip() == "UNKNOWN"
    ]

    print()
    print("-" * 72)
    print("MANUAL REVIEW: FIRST 30 UNKNOWN EVENTS")
    print("-" * 72)

    for index, row in enumerate(unknown_records[:30], start=1):
        print()
        print(
            f"[{index}] "
            f"Original category: {row['category']} | "
            f"Source: {row['source']}"
        )
        print(f"Title: {short(row['title'], 180)}")
        print(f"Reason: {row['assessment_reason']}")

    print()
    print("-" * 72)
    print("FINAL RESULT")
    print("-" * 72)

    print(f"Records checked: {len(records)}")
    print(f"Errors: {sum(errors.values())}")
    print(f"Warnings: {sum(warnings.values())}")

    if errors:
        print("STATUS: CLASSIFICATION AUDIT FAILED")
        result = 1
    else:
        print("STATUS: CLASSIFICATION CONSISTENCY CHECK PASSED")
        print("Manual review is still required.")
        print("No files modified.")
        print("No orders sent.")
        result = 0

    print("=" * 72)

    return result


if __name__ == "__main__":
    sys.exit(main())