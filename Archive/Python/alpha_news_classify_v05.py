"""
PROJECT ALPHA
NEWS CLASSIFIER
Version: 0.5.1

Publication-level deduplication.
Inflection-aware Russian phrase matching.
Stricter MARKET_SHOCK and technical-news classification.

Input:
  TradingRobotData/alpha_news.csv

Output:
  TradingRobotData/alpha_news_classified_v05.csv

Safety:
  Original input is read-only.
  v0.4 output is not read or modified.
  Risk state is always UNKNOWN.
  No QUIK connection.
  No orders.
"""

import csv
import hashlib
import html
import os
import re
import sys

from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


VERSION = "0.5.1"
DELIMITER = ";"

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "TradingRobotData"

INPUT_FILE = DATA_DIR / "alpha_news.csv"
OUTPUT_FILE = DATA_DIR / "alpha_news_classified_v05.csv"
TEMP_FILE = DATA_DIR / "alpha_news_classified_v05.tmp"

REQUIRED_FIELDS = {
    "event_id", "published_at", "received_at", "source", "title",
    "url", "scope", "category", "affected_symbols",
    "affected_sectors", "severity", "confidence", "expires_at",
}

OUTPUT_FIELDS = [
    "event_id", "published_at", "received_at", "source", "title",
    "url", "original_event_ids", "original_sources",
    "duplicate_count", "dedup_method", "title_variants",
    "classified_category", "classified_scope",
    "classified_symbols", "classified_sectors",
    "operational_relevance", "classification_status",
    "classification_confidence", "preliminary_severity",
    "risk_state", "classification_reason", "classifier_version",
]

COMPANIES = {
    "SBER": {
        "aliases": ["сбербанк", "сбер", "sberbank"],
        "sector": "BANKING",
    },
    "GAZP": {
        "aliases": ["газпром", "gazprom"],
        "sector": "OIL_GAS",
    },
    "LKOH": {
        "aliases": ["лукойл", "lukoil"],
        "sector": "OIL_GAS",
    },
    "ROSN": {
        "aliases": ["роснефть", "rosneft"],
        "sector": "OIL_GAS",
    },
    "YDEX": {
        "aliases": ["яндекс", "yandex"],
        "sector": "TECHNOLOGY",
    },
}

HALT_PHRASES = [
    "приостановк торгов",
    "приостановлен торгов",
    "приостановлены торгов",
    "приостановить торгов",
    "возобновлен торгов",
    "возобновлены торгов",
    "возобновлении торгов",
]

MARKET_WIDE_PHRASES = [
    "приостановка торгов на фондовом рынке",
    "приостановка торгов на всех рынках",
    "приостановлены торги на всех рынках",
    "приостановка торгов на срочном и фондовом рынках",
    "приостановка торгов на всех секциях",
]

TEST_INFRASTRUCTURE_TERMS = [
    "тестов контур",
    "тестов полигон",
    "тестов сред",
    "тестов режим",
    "тестирован торгов",
    "тестирован систем",
    "демонстрационн контур",
    "учебн контур",
]

EXTERNAL_TECHNICAL_TERMS = [
    "сайт банка россии",
    "сайт cbr",
    "сайт московской биржи",
    "сайт moex",
    "интернет-портал",
    "официальном сайте",
]

TECHNICAL_ACTION_TERMS = [
    "техническ работ",
    "технологическ работ",
    "техническ обслуживан",
    "обновлен программн",
    "обновлен программного обеспечен",
    "модернизац систем",
    "сетев оборудован",
    "сетев инфраструктур",
    "канал связ",
    "сетев подключен",
    "аварийн работ",
    "сбой систем",
    "недоступност систем",
]

PRODUCTION_TERMS = [
    "промышленн контур",
    "продуктивн контур",
    "боев контур",
    "производствен сред",
    "промышленн сред",
    "основн торгов систем",
    "торговая система фондового рынка",
    "торговой системы фондового рынка",
    "торговой системы московской биржи",
    "торговой инфраструктур",
    "основная торговая система",
]


def normalize_text(value):
    text = html.unescape(str(value or ""))
    text = text.replace("\u00a0", " ")
    text = text.replace("ё", "е").replace("Ё", "Е")
    text = text.lower()
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def contains_phrase(text, phrase):
    """
    Strict whole-word phrase matching.
    Used for company aliases to avoid matching
    Газпромбанк as Газпром.
    """
    text = normalize_text(text)
    phrase = normalize_text(phrase)
    pattern = r"(?<!\w)" + re.escape(phrase) + r"(?!\w)"
    return re.search(pattern, text, flags=re.UNICODE) is not None


def phrase_tokens(value):
    """
    Split text into words.
    Hyphenated expressions are split into separate words.
    """
    return re.findall(
        r"[a-zа-я0-9]+",
        normalize_text(value),
        flags=re.UNICODE,
    )


def contains_stem_phrase(text, phrase, max_gap=2):
    """
    Inflection-aware phrase matching.

    Each phrase token is treated as a word stem.
    For example:
      финансов результат
    matches:
      финансовых результатах

    Also permits up to max_gap intervening words.
    Matching is performed on word beginnings, not arbitrary
    character substrings.
    """
    text_words = phrase_tokens(text)
    phrase_words = phrase_tokens(phrase)

    if not text_words or not phrase_words:
        return False

    first_stem = phrase_words[0]

    for start_index, word in enumerate(text_words):
        if not word.startswith(first_stem):
            continue

        current_index = start_index
        matched = True

        for stem in phrase_words[1:]:
            found_index = None

            search_end = min(
                len(text_words),
                current_index + max_gap + 2,
            )

            for candidate_index in range(
                current_index + 1,
                search_end,
            ):
                if text_words[candidate_index].startswith(stem):
                    found_index = candidate_index
                    break

            if found_index is None:
                matched = False
                break

            current_index = found_index

        if matched:
            return True

    return False


def contains_stem(text, stem):
    return contains_stem_phrase(text, stem)


def contains_any(text, terms):
    return [
        term for term in terms
        if contains_stem_phrase(text, term)
    ]


def parse_timestamp(value):
    raw = (value or "").strip()

    if not raw:
        return None

    try:
        parsed = datetime.fromisoformat(
            raw.replace("Z", "+00:00")
        )

        if parsed.tzinfo is None:
            return None

        return parsed.astimezone(timezone.utc)

    except ValueError:
        return None


def canonical_url(value):
    """
    Preserve URL fragments.
    Different CBR fragments can identify different publications
    on the same base page.
    """
    raw = (value or "").strip()

    if not raw:
        return ""

    try:
        parsed = urlsplit(raw)

        if parsed.scheme.lower() not in {"http", "https"}:
            return ""

        if not parsed.netloc:
            return ""

        scheme = parsed.scheme.lower()
        host = parsed.netloc.lower()

        if host.startswith("www."):
            host = host[4:]

        path = re.sub(r"/+", "/", parsed.path)

        if path != "/":
            path = path.rstrip("/")

        tracking_prefixes = (
            "utm_",
            "yclid",
            "gclid",
            "fbclid",
        )

        query_items = []

        for key, val in parse_qsl(
            parsed.query,
            keep_blank_values=True,
        ):
            if key.lower().startswith(tracking_prefixes):
                continue

            query_items.append((key, val))

        query_items.sort()
        query = urlencode(query_items, doseq=True)

        return urlunsplit((
            scheme,
            host,
            path,
            query,
            parsed.fragment,
        ))

    except (ValueError, TypeError):
        return ""


def dedup_key(row):
    url = canonical_url(row.get("url", ""))

    if url:
        return "URL", url

    title = normalize_text(row.get("title", ""))
    published = parse_timestamp(row.get("published_at", ""))

    if title and published:
        return (
            "TITLE_TIME",
            title + "|" + published.isoformat(),
        )

    return None


def classify_category(text):
    """
    Category classification from title text only.
    Does not inspect article bodies.
    """

    if contains_any(text, [
        "облигац",
        "еврооблигац",
        "bond issue",
        "bond placement",
    ]):
        return "BONDS", 0.95, "BOND_CONTEXT"

    if contains_any(text, [
        "санкц",
        "санкцион",
        "санкционн ограничен",
        "sanction",
    ]):
        return "SANCTIONS", 0.90, "SANCTIONS_TERM"

    if contains_any(text, [
        "геополит",
        "военн действ",
        "вооруженн конфликт",
        "эскалац конфликт",
    ]):
        return "GEOPOLITICS", 0.85, "GEOPOLITICAL_TERM"

    if contains_any(text, [
        "дивиденд",
        "дивидендн политик",
    ]):
        return "DIVIDEND", 0.90, "DIVIDEND_TERM"

    if contains_any(text, [
        "финансов результат",
        "финансов отчет",
        "бухгалтерск отчет",
        "мсфо",
        "рсбу",
        "выручк",
        "чистая прибыл",
        "чистый убыт",
    ]):
        return "FINANCIAL_REPORT", 0.85, "FINANCIAL_REPORT_TERM"

    if contains_any(text, [
        "ключев ставк",
        "банк россии",
        "денежно-кредитн",
        "совет директоров банка россии",
    ]):
        return "CENTRAL_BANK", 0.85, "CENTRAL_BANK_TERM"

    if contains_any(text, [
        "инфляц",
        "ввп",
        "безработиц",
        "индекс потребительск цен",
        "макроэконом",
        "платежн баланс",
        "денежн масс",
    ]):
        return "MACROECONOMIC", 0.80, "MACRO_TERM"

    if contains_any(text, HALT_PHRASES):
        return "MARKET_SHOCK", 0.90, "TRADING_HALT_PHRASE"

    if contains_any(text, [
        "резкое падение индекса",
        "обвал индекса",
        "приостановка торгов на фондовом рынке",
        "приостановка торгов на всех рынках",
        "приостановлены торги на всех рынках",
    ]):
        return "MARKET_SHOCK", 0.90, "MARKET_WIDE_SHOCK_TERM"

    if contains_any(text, [
        "лицензи",
        "предписан",
        "регуляторн",
        "законодательств",
        "нормативн акт",
        "раскрыти информац",
    ]):
        return "REGULATORY", 0.75, "REGULATORY_TERM"

    if contains_any(text, TECHNICAL_ACTION_TERMS):
        return (
            "TECHNICAL_REVIEW",
            0.65,
            "TECHNICAL_TERM_REQUIRES_CONTEXT",
        )

    if contains_any(text, [
        "слияни компаний",
        "поглощени компании",
        "реорганизац компании",
        "обратный выкуп акций",
        "buyback",
        "смена генерального директора",
        "смена генеральн директор",
    ]):
        return "CORPORATE", 0.80, "CORPORATE_EVENT_TERM"

    return "OTHER", 0.30, "NO_CATEGORY_RULE_MATCH"


def identify_companies(text, category):
    """
    Identify known share issuers.
    Bond headlines are not automatically mapped to shares.
    """
    if category == "BONDS":
        return [], [], "BOND_SYMBOL_MAPPING_DISABLED"

    found_symbols = []
    found_sectors = []
    reasons = []

    for symbol, info in COMPANIES.items():
        for alias in info["aliases"]:
            if contains_phrase(text, alias):
                found_symbols.append(symbol)
                found_sectors.append(info["sector"])
                reasons.append(f"{symbol}:{alias}")
                break

    return (
        sorted(set(found_symbols)),
        sorted(set(found_sectors)),
        ",".join(reasons) if reasons else "NO_RELIABLE_COMPANY_MATCH",
    )


def classify_market_shock(text, symbols):
    """
    A generic halt notice does not imply a global market halt.
    """
    if not contains_any(text, HALT_PHRASES):
        return None

    if symbols:
        return (
            "SYMBOL",
            5,
            "HALT_NOTICE_WITH_IDENTIFIED_SYMBOL",
        )

    if any(
        contains_stem_phrase(text, phrase)
        for phrase in MARKET_WIDE_PHRASES
    ):
        return (
            "MARKET",
            5,
            "EXPLICIT_MARKET_WIDE_HALT",
        )

    return (
        "UNRESOLVED",
        5,
        "HALT_NOTICE_SCOPE_NOT_ESTABLISHED",
    )


def classify_technical(text, source):
    """
    Operational relevance is independent from category.

    PRODUCTION: explicit live infrastructure evidence.
    TEST: test contours, polygons, test environments.
    EXTERNAL: external website or non-trading service.
    UNRESOLVED: live impact is unclear.
    """

    if contains_any(text, TEST_INFRASTRUCTURE_TERMS):
        return (
            "TECHNICAL_TEST",
            "TEST",
            "UNRESOLVED",
            1,
            "TEST_INFRASTRUCTURE",
        )

    if contains_any(text, EXTERNAL_TECHNICAL_TERMS):
        return (
            "TECHNICAL_EXTERNAL",
            "EXTERNAL",
            "UNRESOLVED",
            1,
            "EXTERNAL_SERVICE",
        )

    action_matches = contains_any(text, TECHNICAL_ACTION_TERMS)

    if not action_matches:
        return None

    production_matches = contains_any(text, PRODUCTION_TERMS)

    if production_matches:
        return (
            "TECHNICAL_MARKET",
            "PRODUCTION",
            "MARKET",
            3,
            "PRODUCTION_INFRASTRUCTURE_MATCH",
        )

    return (
        "TECHNICAL_REVIEW",
        "UNRESOLVED",
        "UNRESOLVED",
        1,
        "TECHNICAL_IMPACT_NOT_ESTABLISHED",
    )


def classify_event(title, source):
    text = normalize_text(title)

    category, confidence, reason = classify_category(text)

    symbols, sectors, symbol_reason = identify_companies(
        text,
        category,
    )

    scope = "UNRESOLVED"
    severity = 1
    relevance = "NOT_OPERATIONAL"
    reasons = [reason, symbol_reason]
    status = "CLASSIFIED"

    if category == "MARKET_SHOCK":
        shock = classify_market_shock(text, symbols)

        if shock:
            scope, severity, shock_reason = shock
            reasons.append(shock_reason)

            if scope == "UNRESOLVED":
                status = "REVIEW"

            relevance = "PRODUCTION"

    technical = classify_technical(text, source)

    if technical:
        (
            technical_category,
            relevance,
            technical_scope,
            technical_severity,
            technical_reason,
        ) = technical

        category = technical_category
        scope = technical_scope
        severity = technical_severity
        confidence = 0.75 if relevance == "PRODUCTION" else 0.65
        reasons.append(technical_reason)

        if relevance != "PRODUCTION":
            status = "REVIEW"

    elif category != "MARKET_SHOCK":
        if symbols:
            scope = "SYMBOL"
        elif category in {
            "SANCTIONS",
            "GEOPOLITICS",
            "CENTRAL_BANK",
            "MACROECONOMIC",
        }:
            scope = "UNRESOLVED"

    return {
        "classified_category": category,
        "classified_scope": scope,
        "classified_symbols": ",".join(symbols),
        "classified_sectors": ",".join(sectors),
        "operational_relevance": relevance,
        "classification_status": status,
        "classification_confidence": f"{confidence:.2f}",
        "preliminary_severity": str(severity),
        "risk_state": "UNKNOWN",
        "classification_reason": "|".join(reasons),
        "classifier_version": VERSION,
    }


def read_input():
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

        missing = REQUIRED_FIELDS - set(reader.fieldnames or [])

        if missing:
            raise ValueError(
                "Missing input columns: "
                + ", ".join(sorted(missing))
            )

        for line_number, row in enumerate(reader, start=2):
            event_id = (row.get("event_id") or "").strip()

            if not event_id:
                raise ValueError(
                    f"Empty event_id at input line {line_number}"
                )

            row["_line_number"] = line_number
            records.append(row)

    if not records:
        raise ValueError("Input file contains no news records.")

    return records


def build_publication_groups(records):
    grouped = defaultdict(list)
    unique_without_key = []

    for row in records:
        key = dedup_key(row)

        if key is None:
            unique_without_key.append(row)
        else:
            grouped[key].append(row)

    groups = [
        (key, items)
        for key, items in grouped.items()
    ]

    for row in unique_without_key:
        unique_key = ("UNMATCHED", row["event_id"])
        groups.append((unique_key, [row]))

    return groups


def choose_representative(items):
    return sorted(
        items,
        key=lambda row: (
            -len((row.get("title") or "").strip()),
            row.get("published_at", ""),
            row.get("event_id", ""),
        ),
    )[0]


def unique_list(values):
    result = []

    for value in values:
        value = str(value or "").strip()

        if value and value not in result:
            result.append(value)

    return result


def build_output_row(key, items):
    representative = choose_representative(items)

    all_titles = unique_list(
        row.get("title", "")
        for row in items
    )

    all_sources = unique_list(
        row.get("source", "")
        for row in items
    )

    all_ids = unique_list(
        row.get("event_id", "")
        for row in items
    )

    classification_text = " ".join(all_titles)

    result = classify_event(
        classification_text,
        representative.get("source", ""),
    )

    individual_categories = set()

    for title in all_titles:
        item_result = classify_event(
            title,
            representative.get("source", ""),
        )
        individual_categories.add(
            item_result["classified_category"]
        )

    if len(individual_categories) > 1:
        result["classification_status"] = "REVIEW"
        result["classification_reason"] += (
            "|TITLE_VARIANT_CATEGORY_CONFLICT"
        )

    return {
        "event_id": representative.get("event_id", ""),
        "published_at": representative.get("published_at", ""),
        "received_at": representative.get("received_at", ""),
        "source": representative.get("source", ""),
        "title": representative.get("title", ""),
        "url": representative.get("url", ""),
        "original_event_ids": "|".join(all_ids),
        "original_sources": "|".join(all_sources),
        "duplicate_count": str(len(items)),
        "dedup_method": key[0],
        "title_variants": " || ".join(all_titles),
        **result,
    }


def write_output(rows):
    with TEMP_FILE.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=OUTPUT_FIELDS,
            delimiter=DELIMITER,
            extrasaction="ignore",
        )

        writer.writeheader()
        writer.writerows(rows)

        file.flush()
        os.fsync(file.fileno())

    if OUTPUT_FILE.exists():
        raise FileExistsError(
            "Output file already exists. It will not be overwritten."
        )

    os.replace(TEMP_FILE, OUTPUT_FILE)


def run_self_tests():
    tests = [
        (
            "SBER_ALIAS",
            "Сбербанк сообщил о финансовых результатах",
            "FINANCIAL_REPORT",
            "SBER",
        ),
        (
            "GAZPROMBANK_NOT_GAZPROM",
            "Газпромбанк сообщил о результатах",
            "OTHER",
            "",
        ),
        (
            "HALT_UNKNOWN_SCOPE",
            "О приостановке торгов ценными бумагами",
            "MARKET_SHOCK",
            "",
        ),
        (
            "TECHNICAL_REGISTRY_FALSE_POSITIVE",
            "Реестр лицензий бирж и торговых систем",
            "REGULATORY",
            "",
        ),
        (
            "TEST_CONTOUR",
            "Плановые работы в тестовом контуре торговой системы",
            "TECHNICAL_TEST",
            "",
        ),
        (
            "EXTERNAL_CBR_SITE",
            "На сайте Банка России пройдут технические работы",
            "TECHNICAL_EXTERNAL",
            "",
        ),
    ]

    errors = 0

    print("=" * 68)
    print("PROJECT ALPHA — CLASSIFIER v0.5.1 SELF-TEST")
    print("=" * 68)

    for name, title, expected_category, expected_symbol in tests:
        result = classify_event(title, "MOEX_MAIN_NEWS")

        actual_symbols = [
            value
            for value in result["classified_symbols"].split(",")
            if value
        ]

        passed = (
            result["classified_category"] == expected_category
            and (
                expected_symbol in actual_symbols
                if expected_symbol
                else not actual_symbols
            )
        )

        print(
            f"{name}: {'PASS' if passed else 'FAIL'} "
            f"(category={result['classified_category']}, "
            f"scope={result['classified_scope']}, "
            f"symbols={actual_symbols})"
        )

        if not passed:
            errors += 1

    url_a = canonical_url(
        "https://www.cbr.ru/statistics/page/#a_112227"
    )
    url_b = canonical_url(
        "https://www.cbr.ru/statistics/page/#a_131105"
    )

    fragment_test = bool(url_a and url_b and url_a != url_b)

    print(
        "URL_FRAGMENT_PRESERVED:",
        "PASS" if fragment_test else "FAIL",
    )

    if not fragment_test:
        errors += 1

    print()
    print("Risk state remains UNKNOWN by design.")
    print("Total test errors:", errors)

    if errors == 0:
        print("STATUS: CLASSIFIER SELF-TEST PASSED")
        return 0

    print("STATUS: CLASSIFIER SELF-TEST FAILED")
    return 1


def main():
    print("=" * 68)
    print("PROJECT ALPHA — NEWS CLASSIFIER")
    print("Version:", VERSION)
    print("=" * 68)

    if not INPUT_FILE.exists():
        print("ERROR: alpha_news.csv not found.")
        print(INPUT_FILE)
        return 1

    if OUTPUT_FILE.exists():
        print("ERROR: v0.5 output already exists.")
        print("Existing output will not be overwritten.")
        print(OUTPUT_FILE)
        return 1

    if TEMP_FILE.exists():
        print("ERROR: temporary output already exists.")
        print(TEMP_FILE)
        print("Inspect it before running again.")
        return 1

    try:
        records = read_input()
        groups = build_publication_groups(records)

        output_rows = [
            build_output_row(key, items)
            for key, items in groups
        ]

        write_output(output_rows)

    except Exception as error:
        print()
        print("CLASSIFICATION ERROR:")
        print(type(error).__name__, str(error))

        if TEMP_FILE.exists():
            try:
                TEMP_FILE.unlink()
            except OSError:
                pass

        print("Output was not finalized.")
        return 1

    category_counts = Counter(
        row["classified_category"]
        for row in output_rows
    )

    scope_counts = Counter(
        row["classified_scope"]
        for row in output_rows
    )

    status_counts = Counter(
        row["classification_status"]
        for row in output_rows
    )

    relevance_counts = Counter(
        row["operational_relevance"]
        for row in output_rows
    )

    dedup_counts = Counter(
        row["dedup_method"]
        for row in output_rows
    )

    duplicate_groups = sum(
        1 for _, items in groups if len(items) > 1
    )

    duplicate_rows_removed = len(records) - len(output_rows)

    print()
    print("--- INPUT AND DEDUPLICATION ---")
    print("Input records:", len(records))
    print("Unique publication groups:", len(output_rows))
    print("Groups containing duplicates:", duplicate_groups)
    print("Repeated feed records consolidated:", duplicate_rows_removed)

    print()
    print("--- DEDUPLICATION METHODS ---")
    for name, count in sorted(dedup_counts.items()):
        print(f"{name}: {count}")

    print()
    print("--- CATEGORY COUNTS ---")
    for name, count in sorted(category_counts.items()):
        print(f"{name}: {count}")

    print()
    print("--- SCOPE COUNTS ---")
    for name, count in sorted(scope_counts.items()):
        print(f"{name}: {count}")

    print()
    print("--- OPERATIONAL RELEVANCE ---")
    for name, count in sorted(relevance_counts.items()):
        print(f"{name}: {count}")

    print()
    print("--- CLASSIFICATION STATUS ---")
    for name, count in sorted(status_counts.items()):
        print(f"{name}: {count}")

    print()
    print("Risk states: UNKNOWN for all records")
    print("Output:", OUTPUT_FILE)
    print("Execution mode: ANALYSIS ONLY")
    print("Input file was not modified.")
    print("v0.4 output was not modified.")
    print("No orders were sent.")
    print()
    print("STATUS: NEWS CLASSIFICATION v0.5.1 COMPLETED")

    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(run_self_tests())

    sys.exit(main())