"""
PROJECT ALPHA
NEWS DUPLICATE AUDIT
Version: 0.1

Purpose:
- Find repeated news publications across RSS feeds.
- Group records by canonical article URL.
- Use exact normalized title + publication timestamp as fallback.
- Optionally attach classifier v0.4 fields.
- Preserve every source record.

Input:
  TradingRobotData/alpha_news.csv
  TradingRobotData/alpha_news_classified_v04.csv (optional)

Output:
  TradingRobotData/alpha_news_duplicate_groups_v01.csv
  TradingRobotData/alpha_news_duplicate_rows_v01.csv

Safety:
  Read-only audit.
  No source files modified.
  No news records deleted.
  No QUIK connection.
  No order execution.
"""

import csv
import hashlib
import html
import re
import sys

from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import (
    parse_qsl,
    urlencode,
    urlsplit,
    urlunsplit,
)


VERSION = "0.1"
DELIMITER = ";"

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "TradingRobotData"

INPUT_FILE = DATA_DIR / "alpha_news.csv"
CLASSIFIED_FILE = DATA_DIR / "alpha_news_classified_v04.csv"

GROUPS_OUTPUT = DATA_DIR / "alpha_news_duplicate_groups_v01.csv"
ROWS_OUTPUT = DATA_DIR / "alpha_news_duplicate_rows_v01.csv"

GROUPS_TEMP = GROUPS_OUTPUT.with_suffix(".tmp")
ROWS_TEMP = ROWS_OUTPUT.with_suffix(".tmp")

REQUIRED_FIELDS = {
    "event_id",
    "published_at",
    "source",
    "title",
    "url",
}

GROUP_FIELDS = [
    "group_id",
    "match_method",
    "record_count",
    "source_count",
    "sources",
    "event_ids",
    "titles",
    "urls",
    "classified_categories",
    "classified_scopes",
    "risk_states",
]

ROW_FIELDS = [
    "group_id",
    "match_method",
    "group_record_count",
    "event_id",
    "published_at",
    "source",
    "title",
    "url",
    "classified_category",
    "classified_scope",
    "classification_confidence",
    "preliminary_severity",
    "risk_state",
]


def normalize_title(value):
    text = html.unescape(str(value or ""))
    text = text.replace("\u00a0", " ")
    text = text.replace("ё", "е").replace("Ё", "Е")
    text = text.lower()
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def canonicalize_url(value):
    """
    Normalize URL without changing the original stored URL.

    Removes fragments and common tracking parameters.
    Preserves meaningful query parameters.
    """

    raw = (value or "").strip()

    if not raw:
        return ""

    try:
        parsed = urlsplit(raw)

        scheme = parsed.scheme.lower()
        netloc = parsed.netloc.lower()

        if not scheme or not netloc:
            return ""

        if netloc.startswith("www."):
            netloc = netloc[4:]

        path = re.sub(r"/+", "/", parsed.path)

        if path != "/":
            path = path.rstrip("/")

        tracking_prefixes = (
            "utm_",
            "yclid",
            "gclid",
            "fbclid",
            "from",
        )

        query_items = []

        for key, val in parse_qsl(
            parsed.query,
            keep_blank_values=True,
        ):
            key_lower = key.lower()

            if key_lower.startswith(tracking_prefixes):
                continue

            query_items.append((key, val))

        query_items.sort()

        query = urlencode(query_items, doseq=True)

        return urlunsplit((
            scheme,
            netloc,
            path,
            query,
            "",
        ))

    except (ValueError, TypeError):
        return ""


def normalize_timestamp(value):
    """
    Convert timezone-aware ISO timestamp to UTC.
    Invalid timestamps return an empty string.
    """

    raw = (value or "").strip()

    if not raw:
        return ""

    try:
        parsed = datetime.fromisoformat(
            raw.replace("Z", "+00:00")
        )

        if parsed.tzinfo is None:
            return ""

        parsed = parsed.astimezone(timezone.utc)

        return parsed.isoformat(timespec="seconds")

    except ValueError:
        return ""


def make_group_key(row):
    """
    URL matching has priority.

    Fallback requires exact normalized title and exact
    timezone-aware publication timestamp.
    """

    canonical_url = canonicalize_url(row.get("url", ""))

    if canonical_url:
        return ("URL", canonical_url)

    title = normalize_title(row.get("title", ""))
    timestamp = normalize_timestamp(
        row.get("published_at", "")
    )

    if title and timestamp:
        return ("TITLE_TIME", title + "|" + timestamp)

    return None


def load_classification():
    """
    Optional enrichment from classifier v0.4.
    The classified file is never modified.
    """

    result = {}

    if not CLASSIFIED_FILE.exists():
        print("Classifier v0.4 file not found.")
        print("Duplicate audit will continue without classifier fields.")
        return result

    with CLASSIFIED_FILE.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as file:

        reader = csv.DictReader(
            file,
            delimiter=DELIMITER,
        )

        if not reader.fieldnames or "event_id" not in reader.fieldnames:
            raise ValueError(
                "Classifier file has no event_id column."
            )

        for row in reader:
            event_id = (row.get("event_id") or "").strip()

            if not event_id:
                continue

            result[event_id] = {
                "classified_category": row.get(
                    "classified_category", ""
                ),
                "classified_scope": row.get(
                    "classified_scope", ""
                ),
                "classification_confidence": row.get(
                    "classification_confidence", ""
                ),
                "preliminary_severity": row.get(
                    "preliminary_severity", ""
                ),
                "risk_state": row.get("risk_state", ""),
            }

    return result


def read_news():
    records = []

    with INPUT_FILE.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as file:

        reader = csv.DictReader(
            file,
            delimiter=DELIMITER,
        )

        fields = set(reader.fieldnames or [])

        missing = REQUIRED_FIELDS - fields

        if missing:
            raise ValueError(
                "Missing required columns: "
                + ", ".join(sorted(missing))
            )

        for line_number, row in enumerate(reader, start=2):
            event_id = (row.get("event_id") or "").strip()

            if not event_id:
                raise ValueError(
                    f"Empty event_id at CSV line {line_number}"
                )

            row["_line_number"] = line_number
            row["_group_key"] = make_group_key(row)

            records.append(row)

    return records


def make_group_id(key):
    raw = key[0] + "|" + key[1]

    return hashlib.sha256(
        raw.encode("utf-8")
    ).hexdigest()[:16]


def unique_values(values):
    result = []

    for value in values:
        value = str(value or "").strip()

        if value and value not in result:
            result.append(value)

    return result


def write_csv(path, fields, rows):
    with path.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fields,
            delimiter=DELIMITER,
            extrasaction="ignore",
        )

        writer.writeheader()
        writer.writerows(rows)

        file.flush()


def main():
    print("=" * 68)
    print("PROJECT ALPHA — NEWS DUPLICATE AUDIT")
    print("Version:", VERSION)
    print("=" * 68)

    if not INPUT_FILE.exists():
        print("ERROR: alpha_news.csv not found.")
        print(INPUT_FILE)
        return 1

    if GROUPS_OUTPUT.exists() or ROWS_OUTPUT.exists():
        print("ERROR: One or both output files already exist.")
        print("No existing report will be overwritten.")
        print(GROUPS_OUTPUT)
        print(ROWS_OUTPUT)
        return 1

    if GROUPS_TEMP.exists() or ROWS_TEMP.exists():
        print("ERROR: Temporary output file already exists.")
        print("Inspect it before running the audit again.")
        return 1

    try:
        records = read_news()
        classifications = load_classification()

        grouped = defaultdict(list)

        missing_group_key = 0

        for row in records:
            key = row["_group_key"]

            if key is None:
                missing_group_key += 1
                continue

            grouped[key].append(row)

        duplicate_groups = []

        for key, items in grouped.items():
            if len(items) < 2:
                continue

            duplicate_groups.append((key, items))

        duplicate_groups.sort(
            key=lambda item: (
                -len(item[1]),
                item[0][0],
                item[0][1],
            )
        )

        group_rows = []
        detail_rows = []

        source_group_counts = Counter()
        cross_feed_groups = 0
        duplicate_records = 0
        redundant_records = 0

        for key, items in duplicate_groups:
            group_id = make_group_id(key)
            match_method = key[0]

            sources = unique_values(
                row.get("source", "")
                for row in items
            )

            event_ids = unique_values(
                row.get("event_id", "")
                for row in items
            )

            titles = unique_values(
                row.get("title", "")
                for row in items
            )

            urls = unique_values(
                row.get("url", "")
                for row in items
            )

            category_values = []
            scope_values = []
            risk_values = []

            for row in items:
                assessment = classifications.get(
                    row.get("event_id", ""),
                    {},
                )

                category_values.append(
                    assessment.get("classified_category", "")
                )

                scope_values.append(
                    assessment.get("classified_scope", "")
                )

                risk_values.append(
                    assessment.get("risk_state", "")
                )

            group_rows.append({
                "group_id": group_id,
                "match_method": match_method,
                "record_count": len(items),
                "source_count": len(sources),
                "sources": "|".join(sources),
                "event_ids": "|".join(event_ids),
                "titles": " || ".join(titles),
                "urls": " || ".join(urls),
                "classified_categories": "|".join(
                    unique_values(category_values)
                ),
                "classified_scopes": "|".join(
                    unique_values(scope_values)
                ),
                "risk_states": "|".join(
                    unique_values(risk_values)
                ),
            })

            duplicate_records += len(items)
            redundant_records += len(items) - 1

            if len(sources) > 1:
                cross_feed_groups += 1

            for source in sources:
                source_group_counts[source] += 1

            for row in sorted(
                items,
                key=lambda item: (
                    item.get("published_at", ""),
                    item.get("source", ""),
                    item.get("event_id", ""),
                ),
            ):
                assessment = classifications.get(
                    row.get("event_id", ""),
                    {},
                )

                detail_rows.append({
                    "group_id": group_id,
                    "match_method": match_method,
                    "group_record_count": len(items),
                    "event_id": row.get("event_id", ""),
                    "published_at": row.get("published_at", ""),
                    "source": row.get("source", ""),
                    "title": row.get("title", ""),
                    "url": row.get("url", ""),
                    "classified_category": assessment.get(
                        "classified_category", ""
                    ),
                    "classified_scope": assessment.get(
                        "classified_scope", ""
                    ),
                    "classification_confidence": assessment.get(
                        "classification_confidence", ""
                    ),
                    "preliminary_severity": assessment.get(
                        "preliminary_severity", ""
                    ),
                    "risk_state": assessment.get(
                        "risk_state", ""
                    ),
                })

        # Prepare both reports before finalizing either one.
        write_csv(GROUPS_TEMP, GROUP_FIELDS, group_rows)
        write_csv(ROWS_TEMP, ROW_FIELDS, detail_rows)

        GROUPS_TEMP.replace(GROUPS_OUTPUT)
        ROWS_TEMP.replace(ROWS_OUTPUT)

    except Exception as error:
        print()
        print("AUDIT ERROR:")
        print(type(error).__name__, str(error))
        print("Reports were not finalized successfully.")

        for path in (GROUPS_TEMP, ROWS_TEMP):
            if path.exists():
                try:
                    path.unlink()
                except OSError:
                    pass

        return 1

    print()
    print("--- INPUT ---")
    print("News records:", len(records))
    print("Classifier records loaded:", len(classifications))
    print("Records without a safe grouping key:", missing_group_key)

    print()
    print("--- DUPLICATE ANALYSIS ---")
    print("Duplicate groups:", len(duplicate_groups))
    print("Groups appearing in multiple feeds:", cross_feed_groups)
    print("Records belonging to duplicate groups:", duplicate_records)
    print("Redundant records beyond one per group:", redundant_records)

    print()
    print("--- MATCH METHODS ---")
    method_counts = Counter(
        key[0] for key, _ in duplicate_groups
    )

    print("Canonical URL groups:", method_counts.get("URL", 0))
    print("Title + exact timestamp groups:", method_counts.get(
        "TITLE_TIME", 0
    ))

    print()
    print("--- SOURCES IN DUPLICATE GROUPS ---")

    for source, count in sorted(source_group_counts.items()):
        print(f"{source}: {count} groups")

    print()
    print("--- OUTPUT FILES ---")
    print(GROUPS_OUTPUT)
    print(ROWS_OUTPUT)

    print()
    print("=" * 68)
    print("STATUS: DUPLICATE AUDIT COMPLETED")
    print("Original alpha_news.csv was not modified.")
    print("Original classified file was not modified.")
    print("No news records were deleted.")
    print("No trading operations were performed.")
    print("=" * 68)

    return 0


if __name__ == "__main__":
    sys.exit(main())