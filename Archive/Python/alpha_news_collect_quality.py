"""
PROJECT ALPHA
NEWS COLLECTION QUALITY VALIDATOR
Version: 0.1

Checks:
- CSV schema and record integrity
- Required fields
- Event ID duplicates
- Date and timestamp consistency
- Source names
- Categories and scopes
- Severity and confidence ranges
- Symbol and sector mapping
- Expired events
- Placeholder assessment values

READ ONLY.
Does not modify source data.
No trading operations.
"""

import csv
import sys

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


VERSION = "0.1"

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "TradingRobotData"
INPUT_FILE = DATA_DIR / "alpha_news.csv"

EXPECTED_FIELDS = [
    "event_id",
    "published_at",
    "received_at",
    "source",
    "title",
    "url",
    "scope",
    "category",
    "affected_symbols",
    "affected_sectors",
    "severity",
    "confidence",
    "expires_at",
]

ALLOWED_SOURCES = {
    "BANK_OF_RUSSIA_NEWS",
    "BANK_OF_RUSSIA_PRESS",
    "MOEX_ALL_NEWS",
    "MOEX_MAIN_NEWS",
    "MOEX_LISTING_NEWS",
    "MOEX_RISK_NEWS",
}

ALLOWED_SCOPES = {
    "SYMBOL",
    "SECTOR",
    "MARKET",
    "GLOBAL",
}

ALLOWED_CATEGORIES = {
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

MAX_FUTURE_MINUTES = 5


def utc_now():
    return datetime.now(timezone.utc)


def parse_datetime(value):
    if not value or not value.strip():
        raise ValueError("Empty timestamp")

    result = datetime.fromisoformat(
        value.strip().replace("Z", "+00:00")
    )

    if result.tzinfo is None:
        raise ValueError("Timezone is missing")

    return result.astimezone(timezone.utc)


def valid_url(value):
    if not value:
        return False

    try:
        parsed = urlparse(value.strip())

        return (
            parsed.scheme in {"http", "https"}
            and bool(parsed.netloc)
        )

    except Exception:
        return False


def print_section(title):
    print()
    print("-" * 68)
    print(title)
    print("-" * 68)


def main():
    print("=" * 68)
    print("PROJECT ALPHA — NEWS QUALITY VALIDATOR")
    print(f"Version: {VERSION}")
    print("=" * 68)

    if not INPUT_FILE.exists():
        print("ERROR: alpha_news.csv not found.")
        print(f"Expected path: {INPUT_FILE}")
        return 1

    errors = Counter()
    warnings = Counter()
    info = Counter()

    source_counts = Counter()
    category_counts = Counter()
    scope_counts = Counter()

    event_ids = set()
    content_keys = set()

    total_records = 0
    valid_records = 0

    expired_records = 0
    placeholder_records = 0
    empty_url_records = 0

    now = utc_now()

    try:
        with INPUT_FILE.open(
            "r",
            newline="",
            encoding="utf-8-sig",
        ) as file:

            reader = csv.DictReader(
                file,
                delimiter=";",
            )

            if reader.fieldnames != EXPECTED_FIELDS:
                print("ERROR: CSV schema mismatch.")
                print("Expected fields:")
                print(EXPECTED_FIELDS)
                print("Actual fields:")
                print(reader.fieldnames)
                return 1

            for line_number, row in enumerate(
                reader,
                start=2,
            ):
                total_records += 1
                row_errors = 0

                # ------------------------------------------------
                # 1. REQUIRED FIELDS
                # ------------------------------------------------

                required_fields = [
                    "event_id",
                    "published_at",
                    "received_at",
                    "source",
                    "title",
                    "scope",
                    "category",
                    "severity",
                    "confidence",
                    "expires_at",
                ]

                for field in required_fields:
                    if not row.get(field, "").strip():
                        errors["EMPTY_" + field.upper()] += 1
                        row_errors += 1

                if row_errors:
                    errors["INVALID_RECORDS"] += 1
                    continue

                # ------------------------------------------------
                # 2. EVENT ID AND DUPLICATES
                # ------------------------------------------------

                event_id = row["event_id"].strip()

                if event_id in event_ids:
                    errors["DUPLICATE_EVENT_ID"] += 1
                    row_errors += 1
                else:
                    event_ids.add(event_id)

                # Detect identical source/title/publication tuples.
                content_key = (
                    row["source"].strip(),
                    row["title"].strip().casefold(),
                    row["published_at"].strip(),
                )

                if content_key in content_keys:
                    warnings["REPEATED_CONTENT"] += 1
                else:
                    content_keys.add(content_key)

                # ------------------------------------------------
                # 3. SOURCE
                # ------------------------------------------------

                source = row["source"].strip()

                source_counts[source] += 1

                if source not in ALLOWED_SOURCES:
                    errors["UNKNOWN_SOURCE"] += 1
                    row_errors += 1

                # ------------------------------------------------
                # 4. CATEGORY AND SCOPE
                # ------------------------------------------------

                category = row["category"].strip().upper()
                scope = row["scope"].strip().upper()

                category_counts[category] += 1
                scope_counts[scope] += 1

                if category not in ALLOWED_CATEGORIES:
                    errors["INVALID_CATEGORY"] += 1
                    row_errors += 1

                if scope not in ALLOWED_SCOPES:
                    errors["INVALID_SCOPE"] += 1
                    row_errors += 1

                if (
                    scope == "SYMBOL"
                    and not row["affected_symbols"].strip()
                ):
                    errors["SYMBOL_SCOPE_WITHOUT_SYMBOL"] += 1
                    row_errors += 1

                if (
                    scope == "SECTOR"
                    and not row["affected_sectors"].strip()
                ):
                    errors["SECTOR_SCOPE_WITHOUT_SECTOR"] += 1
                    row_errors += 1

                # ------------------------------------------------
                # 5. TIMESTAMPS
                # ------------------------------------------------

                try:
                    published_at = parse_datetime(
                        row["published_at"]
                    )

                    received_at = parse_datetime(
                        row["received_at"]
                    )

                    expires_at = parse_datetime(
                        row["expires_at"]
                    )

                    if received_at < published_at:
                        errors["RECEIVED_BEFORE_PUBLICATION"] += 1
                        row_errors += 1


                    future_limit = now.timestamp() + (
                        MAX_FUTURE_MINUTES * 60
                    )

                    if published_at.timestamp() > future_limit:
                        errors["FUTURE_PUBLICATION"] += 1
                        row_errors += 1

                    if expires_at <= published_at:
                        errors["INVALID_EXPIRATION"] += 1
                        row_errors += 1

                    if now >= expires_at:
                        expired_records += 1

                except (ValueError, TypeError, OverflowError):
                    errors["INVALID_TIMESTAMP"] += 1
                    row_errors += 1

                # ------------------------------------------------
                # 6. SEVERITY AND CONFIDENCE
                # ------------------------------------------------

                try:
                    severity = int(row["severity"])
                    confidence = float(row["confidence"])

                    if not 1 <= severity <= 5:
                        errors["INVALID_SEVERITY"] += 1
                        row_errors += 1

                    if not 0.0 <= confidence <= 1.0:
                        errors["INVALID_CONFIDENCE"] += 1
                        row_errors += 1

                    if (
                        severity == 1
                        and confidence == 0.40
                    ):
                        placeholder_records += 1

                except (ValueError, TypeError):
                    errors["INVALID_ASSESSMENT_VALUE"] += 1
                    row_errors += 1

                # ------------------------------------------------
                # 7. URL
                # ------------------------------------------------

                url = row.get("url", "").strip()

                if not url:
                    empty_url_records += 1
                elif not valid_url(url):
                    warnings["INVALID_URL"] += 1

                # ------------------------------------------------
                # 8. FINAL RECORD STATUS
                # ------------------------------------------------

                if row_errors == 0:
                    valid_records += 1
                else:
                    errors["INVALID_RECORDS"] += 1

    except csv.Error as error:
        print(f"CSV READ ERROR: {error}")
        return 1

    except OSError as error:
        print(f"FILE ERROR: {error}")
        return 1

    # ============================================================
    # REPORT
    # ============================================================

    print_section("GENERAL STATISTICS")

    print(f"Total records: {total_records}")
    print(f"Valid records: {valid_records}")
    print(f"Invalid records: {errors['INVALID_RECORDS']}")
    print(f"Unique event IDs: {len(event_ids)}")

    print_section("SOURCE DISTRIBUTION")

    for source in sorted(ALLOWED_SOURCES):
        print(
            f"{source}: "
            f"{source_counts.get(source, 0)}"
        )

    print_section("CATEGORY DISTRIBUTION")

    for category, count in sorted(
        category_counts.items()
    ):
        print(f"{category}: {count}")

    print_section("SCOPE DISTRIBUTION")

    for scope, count in sorted(
        scope_counts.items()
    ):
        print(f"{scope}: {count}")

    print_section("DATA QUALITY")

    print(f"Expired events: {expired_records}")
    print(f"Empty URLs: {empty_url_records}")
    print(f"Placeholder assessments: {placeholder_records}")

    print_section("ERRORS")

    if errors:
        for name, count in sorted(errors.items()):
            if count:
                print(f"{name}: {count}")
    else:
        print("No errors detected.")

    print_section("WARNINGS")

    if warnings:
        for name, count in sorted(warnings.items()):
            if count:
                print(f"{name}: {count}")
    else:
        print("No warnings detected.")

    print_section("FINAL RESULT")

    print(f"Total records checked: {total_records}")
    print(f"Valid records: {valid_records}")
    print(f"Errors: {sum(errors.values())}")
    print(f"Warnings: {sum(warnings.values())}")

    if placeholder_records:
        print(
            "NOTICE: Assessment values are placeholders, "
            "not verified risk assessments."
        )

    if total_records == 0:
        print("STATUS: EMPTY DATASET")
        result = 1

    elif errors:
        print("STATUS: NEWS DATA VALIDATION FAILED")
        result = 1

    else:
        print("STATUS: NEWS DATA STRUCTURE VALIDATED")
        print("Source file was not modified.")
        print("No trading operations were performed.")
        result = 0

    print("=" * 68)

    return result


if __name__ == "__main__":
    sys.exit(main())