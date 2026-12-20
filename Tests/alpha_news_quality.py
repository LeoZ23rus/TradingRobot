"""
PROJECT ALPHA
News Classifier Quality Check
Version: 0.2

Independent tests.
No file modifications.
No trading operations.
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# This test lives in PROJECT_ROOT / Tests.
# alpha_news.py remains in PROJECT_ROOT / Python.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
PYTHON_DIR = PROJECT_ROOT / "Python"

if not PYTHON_DIR.is_dir():
    raise FileNotFoundError(
        f"Python module directory was not found: {PYTHON_DIR}"
    )

python_dir_text = str(PYTHON_DIR)
if python_dir_text not in sys.path:
    sys.path.insert(0, python_dir_text)

from alpha_news import (  # noqa: E402
    classify_event,
    ALLOWED_SCOPES,
    ALLOWED_CATEGORIES,
)


def make_event(now):
    return {
        "event_id": "TEST-001",
        "published_at": (
            now - timedelta(minutes=5)
        ).isoformat(),
        "received_at": (
            now - timedelta(minutes=4)
        ).isoformat(),
        "source": "TEST",
        "title": "Test event",
        "url": "",
        "scope": "SYMBOL",
        "category": "CORPORATE",
        "affected_symbols": "SBER",
        "affected_sectors": "",
        "severity": "2",
        "confidence": "0.95",
        "expires_at": (
            now + timedelta(hours=2)
        ).isoformat(),
    }


def check(name, row, now, expected):
    actual, reason = classify_event(row, now)
    passed = actual == expected

    print(
        f"{name}: {'PASS' if passed else 'FAIL'} "
        f"(expected={expected}, actual={actual}, reason={reason})"
    )

    return 0 if passed else 1


def main():
    now = datetime.now(timezone.utc)
    errors = 0

    print("=" * 68)
    print("PROJECT ALPHA — NEWS QUALITY CHECK")
    print("=" * 68)
    print("Project root:", PROJECT_ROOT)
    print("Classifier module:", PYTHON_DIR / "alpha_news.py")

    print("\n--- ALLOWED SCOPES ---")
    for scope in sorted(ALLOWED_SCOPES):
        print(scope)

    print("\n--- ALLOWED CATEGORIES ---")
    for category in sorted(ALLOWED_CATEGORIES):
        print(category)

    print("\n--- SEVERITY TESTS ---")
    severity_tests = [
        ("SEVERITY_1", "1", "NORMAL"),
        ("SEVERITY_2", "2", "NORMAL"),
        ("SEVERITY_3", "3", "CAUTION"),
        ("SEVERITY_4", "4", "CAUTION"),
        ("SEVERITY_5", "5", "EMERGENCY"),
    ]

    for name, severity, expected in severity_tests:
        row = make_event(now)
        row["severity"] = severity
        errors += check(name, row, now, expected)

    print("\n--- CONFIDENCE TESTS ---")
    confidence_tests = [
        ("CONFIDENCE_0.49", "0.49", "UNKNOWN"),
        ("CONFIDENCE_0.50", "0.50", "NORMAL"),
        ("CONFIDENCE_0.95", "0.95", "NORMAL"),
        ("CONFIDENCE_1.00", "1.00", "NORMAL"),
        ("CONFIDENCE_1.50", "1.50", "UNKNOWN"),
    ]

    for name, confidence, expected in confidence_tests:
        row = make_event(now)
        row["confidence"] = confidence
        errors += check(name, row, now, expected)

    print("\n--- SCOPE TESTS ---")
    for scope in sorted(ALLOWED_SCOPES):
        row = make_event(now)
        row["scope"] = scope
        errors += check(f"SCOPE_{scope}", row, now, "NORMAL")

    print("\n--- CATEGORY TESTS ---")
    for category in sorted(ALLOWED_CATEGORIES):
        row = make_event(now)
        row["category"] = category
        errors += check(f"CATEGORY_{category}", row, now, "NORMAL")

    print("\n--- INVALID DATA TESTS ---")

    row = make_event(now)
    row["scope"] = "INVALID"
    errors += check("INVALID_SCOPE", row, now, "UNKNOWN")

    row = make_event(now)
    row["category"] = "INVALID"
    errors += check("INVALID_CATEGORY", row, now, "UNKNOWN")

    row = make_event(now)
    row["severity"] = "6"
    errors += check("INVALID_SEVERITY", row, now, "UNKNOWN")

    row = make_event(now)
    row["confidence"] = "-0.1"
    errors += check("NEGATIVE_CONFIDENCE", row, now, "UNKNOWN")

    row = make_event(now)
    row["received_at"] = (
        now - timedelta(minutes=10)
    ).isoformat()
    errors += check(
        "RECEIVED_BEFORE_PUBLICATION",
        row,
        now,
        "UNKNOWN",
    )

    # Isolate the future-publication condition:
    # received_at is set equal to the future published_at timestamp.
    row = make_event(now)
    future_publication = now + timedelta(hours=1)
    row["published_at"] = future_publication.isoformat()
    row["received_at"] = future_publication.isoformat()
    errors += check(
        "FUTURE_PUBLICATION",
        row,
        now,
        "UNKNOWN",
    )

    row = make_event(now)
    row["expires_at"] = (
        now - timedelta(minutes=10)
    ).isoformat()
    errors += check("INVALID_EXPIRATION", row, now, "UNKNOWN")

    print("\n--- EXPIRATION TEST ---")
    row = make_event(now)
    row["published_at"] = (
        now - timedelta(days=2)
    ).isoformat()
    row["received_at"] = row["published_at"]
    row["expires_at"] = (
        now - timedelta(days=1)
    ).isoformat()
    errors += check("EXPIRED_EVENT", row, now, "EXPIRED")

    print("\n--- FINAL RESULT ---")
    print(f"Total errors: {errors}")

    if errors == 0:
        print("STATUS: NEWS QUALITY VALIDATION PASSED")
    else:
        print("STATUS: NEWS QUALITY VALIDATION FAILED")

    print("=" * 68)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
