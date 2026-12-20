"""
PROJECT ALPHA
Official News Collector
Version: 0.2

Sources:
- Bank of Russia official RSS
- Moscow Exchange official RSS

Analysis only.
No trading operations.
"""

import csv
import hashlib
import sys
import urllib.request
import xml.etree.ElementTree as ET

from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path


VERSION = "0.2"
TIMEOUT_SECONDS = 45

# MOEX RSS accepts this browser-style User-Agent.
USER_AGENT = "Mozilla/5.0"

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "TradingRobotData"
OUTPUT_FILE = DATA_DIR / "alpha_news.csv"

FIELDS = [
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

# Official Bank of Russia and MOEX RSS feeds.
FEEDS = [
    {
        "name": "BANK_OF_RUSSIA_NEWS",
        "url": "https://www.cbr.ru/rss/RssNews",
        "scope": "MARKET",
    },
    {
        "name": "BANK_OF_RUSSIA_PRESS",
        "url": "https://www.cbr.ru/rss/RssPress",
        "scope": "MARKET",
    },
    {
        "name": "MOEX_ALL_NEWS",
        "url": "https://www.moex.com/export/news.aspx?cat=100",
        "scope": "MARKET",
    },
    {
        "name": "MOEX_MAIN_NEWS",
        "url": "https://www.moex.com/export/news.aspx?cat=101",
        "scope": "MARKET",
    },
    {
        "name": "MOEX_LISTING_NEWS",
        "url": "https://www.moex.com/export/news.aspx?cat=104",
        "scope": "MARKET",
    },
    {
        "name": "MOEX_RISK_NEWS",
        "url": "https://www.moex.com/export/news.aspx?cat=122",
        "scope": "MARKET",
    },
]


def utc_now():
    return datetime.now(timezone.utc)


def iso_utc(value):
    return value.astimezone(timezone.utc).isoformat()


def local_name(tag):
    """Remove an XML namespace from a tag."""
    return tag.rsplit("}", 1)[-1].lower()


def child_text(element, names):
    """Find a direct child by local tag name."""
    wanted = {name.lower() for name in names}

    for child in element:
        if local_name(child.tag) in wanted:
            value = "".join(child.itertext()).strip()

            if value:
                return value

    return ""


def parse_publication_date(value):
    if not value:
        raise ValueError("Publication date is missing")

    value = value.strip()

    try:
        parsed = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )
    except ValueError:
        parsed = parsedate_to_datetime(value)

    if parsed.tzinfo is None:
        raise ValueError("Publication timezone is missing")

    return parsed.astimezone(timezone.utc)


def classify_category(title):
    """
    Preliminary keyword classification only.
    This does NOT determine severity or trading direction.
    """

    text = title.casefold()

    rules = [
        (
            "SANCTIONS",
            [
                "санкц",
                "санкцион",
                "ограничительн мер",
                "sanction",
            ],
        ),
        (
            "GEOPOLITICS",
            [
                "геополит",
                "военн",
                "конфликт",
                "geopolit",
            ],
        ),
        (
            "CENTRAL_BANK",
            [
                "ключевую ставку",
                "ключевая ставка",
                "совет директоров банка россии",
                "денежно-кредит",
                "ставк рефинанс",
            ],
        ),
        (
            "FINANCIAL_REPORT",
            [
                "финансовая отчетность",
                "финансовые результаты",
                "отчетность",
                "financial results",
            ],
        ),
        (
            "DIVIDEND",
            [
                "дивиденд",
                "dividend",
            ],
        ),
        (
            "REGULATORY",
            [
                "регулятор",
                "законопроект",
                "регулирован",
                "regulation",
            ],
        ),
        (
            "MARKET_SHOCK",
            [
                "приостановлены торги",
                "приостановка торгов",
                "торги приостанов",
                "торги возобнов",
                "торгов приостанов",
            ],
        ),
        (
            "MACROECONOMIC",
            [
                "инфляц",
                "ввп",
                "безработиц",
                "макроэконом",
                "промышленное производство",
            ],
        ),
    ]

    for category, keywords in rules:
        if any(keyword in text for keyword in keywords):
            return category

    return "OTHER"


def make_event_id(source, external_id, link, title, published_at):
    identity = (
        external_id.strip()
        or link.strip()
        or f"{title.strip()}|{published_at}"
    )

    raw = f"{source}|{identity}".encode("utf-8")

    return hashlib.sha256(raw).hexdigest()[:24]


def fetch_feed(feed):
    request = urllib.request.Request(
        feed["url"],
        headers={
            "User-Agent": USER_AGENT,
            "Accept": (
                "application/rss+xml, "
                "application/atom+xml, "
                "application/xml, "
                "text/xml, */*"
            ),
            "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
        },
    )

    with urllib.request.urlopen(
        request,
        timeout=TIMEOUT_SECONDS,
    ) as response:

        status = response.status

        if status != 200:
            raise RuntimeError(f"HTTP status {status}")

        content = response.read()

    if not content:
        raise ValueError("Empty response")

    root = ET.fromstring(content)

    items = []

    for element in root.iter():
        if local_name(element.tag) in {"item", "entry"}:
            items.append(element)

    return items


def extract_link(element):
    for child in element:
        if local_name(child.tag) == "link":
            href = child.attrib.get("href", "").strip()

            if href:
                return href

            return "".join(child.itertext()).strip()

    return ""


def parse_item(element, feed, received_at):
    title = child_text(element, ["title"])

    if not title:
        raise ValueError("News title is missing")

    publication_raw = child_text(
        element,
        [
            "pubDate",
            "published",
            "updated",
            "date",
        ],
    )

    published_at = parse_publication_date(
        publication_raw
    )

    if published_at > received_at:
        raise ValueError("Publication date is in the future")

    link = extract_link(element)

    external_id = child_text(
        element,
        [
            "guid",
            "id",
        ],
    )

    event_id = make_event_id(
        feed["name"],
        external_id,
        link,
        title,
        iso_utc(published_at),
    )

    expires_at = published_at + timedelta(hours=24)

    return {
        "event_id": event_id,
        "published_at": iso_utc(published_at),
        "received_at": iso_utc(received_at),
        "source": feed["name"],
        "title": title,
        "url": link,
        "scope": feed["scope"],
        "category": classify_category(title),
        "affected_symbols": "",
        "affected_sectors": "",
        "severity": "1",
        "confidence": "0.40",
        "expires_at": iso_utc(expires_at),
    }


def read_existing_events():
    if not OUTPUT_FILE.exists():
        return []

    with OUTPUT_FILE.open(
        "r",
        newline="",
        encoding="utf-8-sig",
    ) as file:

        reader = csv.DictReader(
            file,
            delimiter=";",
        )

        if reader.fieldnames != FIELDS:
            raise ValueError(
                "Existing alpha_news.csv has an incorrect schema"
            )

        return list(reader)


def save_events(existing, new_events):
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    known_ids = {
        row["event_id"]
        for row in existing
        if row.get("event_id")
    }

    added = []

    for event in new_events:
        if event["event_id"] in known_ids:
            continue

        known_ids.add(event["event_id"])
        added.append(event)

    combined = existing + added

    temporary_file = OUTPUT_FILE.with_suffix(".tmp")

    try:
        with temporary_file.open(
            "w",
            newline="",
            encoding="utf-8-sig",
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=FIELDS,
                delimiter=";",
            )

            writer.writeheader()
            writer.writerows(combined)

        temporary_file.replace(OUTPUT_FILE)

    except Exception:
        if temporary_file.exists():
            temporary_file.unlink()

        raise

    return len(added)


def collect():
    print("=" * 68)
    print("PROJECT ALPHA — OFFICIAL NEWS COLLECTOR")
    print(f"Version: {VERSION}")
    print("=" * 68)

    received_at = utc_now()

    try:
        existing = read_existing_events()
    except Exception as error:
        print(f"INPUT FILE ERROR: {error}")
        return 1

    all_events = []

    feed_success = 0
    feed_errors = 0
    item_errors = 0

    for feed in FEEDS:
        print()
        print(f"Source: {feed['name']}")

        try:
            items = fetch_feed(feed)
            feed_success += 1

            print(f"Downloaded entries: {len(items)}")

            for item in items:
                try:
                    event = parse_item(
                        item,
                        feed,
                        received_at,
                    )

                    all_events.append(event)

                except Exception as error:
                    item_errors += 1
                    print(f"Entry skipped: {error}")

        except Exception as error:
            feed_errors += 1
            print(f"SOURCE ERROR: {error}")

    try:
        added = save_events(
            existing,
            all_events,
        )

    except Exception as error:
        print(f"SAVE ERROR: {error}")
        return 1

    print()
    print("--- COLLECTION SUMMARY ---")
    print(f"Feeds configured: {len(FEEDS)}")
    print(f"Feeds successful: {feed_success}")
    print(f"Feeds failed: {feed_errors}")
    print(f"Entries skipped: {item_errors}")
    print(f"Entries received: {len(all_events)}")
    print(f"New unique events: {added}")
    print(f"Existing events: {len(existing)}")
    print(f"Total events stored: {len(existing) + added}")

    print()
    print(f"Output: {OUTPUT_FILE}")
    print("Classification: PRELIMINARY")
    print("Severity: PLACEHOLDER, NOT ASSESSED")
    print("Confidence: PLACEHOLDER, NOT ASSESSED")
    print("Execution mode: ANALYSIS ONLY")
    print("No orders were sent.")
    print("=" * 68)

    if feed_success == 0:
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(collect())