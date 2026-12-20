"""
PROJECT ALPHA
News Risk Classifier
Version: 0.1

Analysis only.
No trading operations.
No QUIK connection.
No order execution.
"""

import csv
import sys
from datetime import datetime, timezone
from pathlib import Path


VERSION = "0.1"

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "TradingRobotData"

INPUT_FILE = DATA_DIR / "alpha_news.csv"
OUTPUT_FILE = DATA_DIR / "alpha_news_assessed.csv"

INPUT_FIELDS = [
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

OUTPUT_FIELDS = INPUT_FIELDS + [
    "risk_state",
    "assessment_reason",
    "processed_at",
    "classifier_version",
]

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


def utc_now():
    return datetime.now(timezone.utc)


def parse_datetime(value):
    if not value:
        raise ValueError("Empty datetime")

    result = datetime.fromisoformat(
        value.strip().replace("Z", "+00:00")
    )

    if result.tzinfo is None:
        raise ValueError("Timezone is required")

    return result.astimezone(timezone.utc)


def classify_event(row, now):
    """
    Independently classifies one event.

    Returns:
        (risk_state, reason)
    """

    scope = row["scope"].strip().upper()
    category = row["category"].strip().upper()

    if scope not in ALLOWED_SCOPES:
        return "UNKNOWN", "INVALID_SCOPE"

    if category not in ALLOWED_CATEGORIES:
        return "UNKNOWN", "INVALID_CATEGORY"

    try:
        severity = int(row["severity"])
        confidence = float(row["confidence"])

        published_at = parse_datetime(row["published_at"])
        received_at = parse_datetime(row["received_at"])
        expires_at = parse_datetime(row["expires_at"])

    except (ValueError, TypeError, KeyError):
        return "UNKNOWN", "INVALID_FIELDS"

    if severity < 1 or severity > 5:
        return "UNKNOWN", "INVALID_SEVERITY"

    if not 0.0 <= confidence <= 1.0:
        return "UNKNOWN", "INVALID_CONFIDENCE"

    if received_at < published_at:
        return "UNKNOWN", "RECEIVED_BEFORE_PUBLICATION"

    if expires_at <= published_at:
        return "UNKNOWN", "INVALID_EXPIRATION"

    if published_at > now:
        return "UNKNOWN", "FUTURE_PUBLICATION"

    if confidence < 0.50:
        return "UNKNOWN", "LOW_CLASSIFICATION_CONFIDENCE"

    if now >= expires_at:
        return "EXPIRED", "EVENT_EXPIRED"

    if severity >= 5:
        return "EMERGENCY", "CRITICAL_SEVERITY"

    if severity >= 3:
        return "CAUTION", "ELEVATED_SEVERITY"

    return "NORMAL", "LOW_SEVERITY"


def validate_input_row(row):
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
        value = row.get(field)

        if value is None or not value.strip():
            raise ValueError(f"Missing field: {field}")


def create_input_template():
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    if INPUT_FILE.exists():
        return False

    with INPUT_FILE.open(
        "w",
        newline="",
        encoding="utf-8-sig",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=INPUT_FIELDS,
            delimiter=";",
        )

        writer.writeheader()

    return True


def process_news():
    print("=" * 68)
    print("PROJECT ALPHA — NEWS CLASSIFIER")
    print("=" * 68)

    if not INPUT_FILE.exists():
        create_input_template()

        print("Input template created:")
        print(INPUT_FILE)
        print()
        print("Add events to alpha_news.csv.")
        print("Then run this program again.")
        print("=" * 68)

        return 0

    if OUTPUT_FILE.exists():
        print("ERROR: Output file already exists.")
        print(OUTPUT_FILE)
        print()
        print(
            "Rename or move the previous output file "
            "before running again."
        )
        print("=" * 68)

        return 1

    now = utc_now()

    results = []
    errors = 0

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

            if reader.fieldnames != INPUT_FIELDS:
                print("ERROR: Incorrect input CSV structure.")
                print("Expected fields:")
                print(INPUT_FIELDS)
                print("Actual fields:")
                print(reader.fieldnames)
                return 1

            for line_number, row in enumerate(
                reader,
                start=2,
            ):
                try:
                    validate_input_row(row)

                    state, reason = classify_event(
                        row,
                        now,
                    )

                    result = dict(row)

                    result["risk_state"] = state
                    result["assessment_reason"] = reason
                    result["processed_at"] = now.isoformat()
                    result["classifier_version"] = VERSION

                    results.append(result)

                except Exception as error:
                    errors += 1

                    print(
                        f"Line {line_number}: {error}"
                    )

    except OSError as error:
        print(f"FILE ERROR: {error}")
        return 1

    temporary_file = OUTPUT_FILE.with_suffix(".tmp")

    try:
        with temporary_file.open(
            "w",
            newline="",
            encoding="utf-8-sig",
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=OUTPUT_FIELDS,
                delimiter=";",
            )

            writer.writeheader()
            writer.writerows(results)

        temporary_file.replace(OUTPUT_FILE)

    except Exception as error:
        if temporary_file.exists():
            temporary_file.unlink()

        print(f"OUTPUT ERROR: {error}")
        return 1

    counts = {
        "NORMAL": 0,
        "CAUTION": 0,
        "EMERGENCY": 0,
        "UNKNOWN": 0,
        "EXPIRED": 0,
    }

    for result in results:
        counts[result["risk_state"]] += 1

    print()
    print(f"Version: {VERSION}")
    print(f"Events processed: {len(results)}")
    print(f"Input errors: {errors}")
    print()
    print("--- RISK STATES ---")

    for state, count in counts.items():
        print(f"{state}: {count}")

    print()
    print(f"Output: {OUTPUT_FILE}")
    print("Execution mode: ANALYSIS ONLY")
    print("No orders were sent.")
    print("=" * 68)

    return 1 if errors else 0


def run_self_test():
    now = utc_now()

    base = {
        "scope": "SYMBOL",
        "category": "CORPORATE",
        "severity": "2",
        "confidence": "0.95",
        "published_at": now.isoformat(),
        "received_at": now.isoformat(),
        "expires_at": (
            now.replace(year=now.year + 1)
        ).isoformat(),
    }

    tests = [
        ("LOW_SEVERITY", "2", "0.95", "NORMAL"),
        ("CAUTION", "3", "0.95", "CAUTION"),
        ("EMERGENCY", "5", "0.95", "EMERGENCY"),
        ("LOW_CONFIDENCE", "2", "0.30", "UNKNOWN"),
    ]

    errors = 0

    print("=" * 68)
    print("PROJECT ALPHA — NEWS SELF-TEST")
    print("=" * 68)

    for name, severity, confidence, expected in tests:
        row = dict(base)

        row["severity"] = severity
        row["confidence"] = confidence

        if name == "LOW_CONFIDENCE":
            row["confidence"] = "0.30"

        actual, reason = classify_event(row, now)

        passed = actual == expected

        print(
            f"{name}: {'PASS' if passed else 'FAIL'} "
            f"(expected={expected}, actual={actual})"
        )

        if not passed:
            errors += 1

    expired = dict(base)

    expired["published_at"] = (
        now.replace(year=now.year - 2)
    ).isoformat()

    expired["received_at"] = expired["published_at"]

    expired["expires_at"] = (
        now.replace(year=now.year - 1)
    ).isoformat()

    actual, reason = classify_event(expired, now)

    passed = actual == "EXPIRED"

    print(
        f"EXPIRED: {'PASS' if passed else 'FAIL'} "
        f"(actual={actual})"
    )

    if not passed:
        errors += 1

    print()
    print(f"Total errors: {errors}")

    if errors == 0:
        print("STATUS: NEWS SELF-TEST PASSED")
    else:
        print("STATUS: NEWS SELF-TEST FAILED")

    print("=" * 68)

    return 1 if errors else 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(run_self_test())

    sys.exit(process_news())