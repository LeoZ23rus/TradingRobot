"""
PROJECT ALPHA
NEWS CLASSIFIER
Version: 0.4

Input:
    TradingRobotData/alpha_news.csv

Output:
    TradingRobotData/alpha_news_classified_v04.csv

CSV delimiter:
    Semicolon (;)

Safety:
    Analysis only.
    No QUIK connection.
    No order execution.
    Risk state is always UNKNOWN.
"""

import csv
import html
import os
import re
import sys

from pathlib import Path


VERSION = "0.4"
DELIMITER = ";"

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "TradingRobotData"

INPUT_FILE = DATA_DIR / "alpha_news.csv"
OUTPUT_FILE = DATA_DIR / "alpha_news_classified_v04.csv"
TEMP_FILE = DATA_DIR / "alpha_news_classified_v04.tmp"

REQUIRED_INPUT_FIELDS = [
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

OUTPUT_FIELDS = [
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


# ============================================================
# TEXT NORMALIZATION
# ============================================================

def normalize_text(value):
    text = html.unescape(str(value or ""))

    text = text.replace("\u00a0", " ")
    text = text.replace("ё", "е").replace("Ё", "Е")

    text = text.lower()
    text = re.sub(r"\s+", " ", text)

    return text.strip()


def contains_stem(text, stem):
    """
    Single-word stem matching.

    Examples:
        облигация, облигации, облигаций -> облигац
        дивиденд, дивиденды -> дивиденд
        финансовую, финансовые -> финансов
    """
    return stem in text


def contains_stem_phrase(text, phrase):
    """
    Matches multiple word stems in the correct order.

    Each word may have any ending.
    Up to two additional words may occur between stems.

    Examples:
        техническ работ:
            технические работы
            техническую работу

        ключев ставк:
            ключевую ставку
            ключевой ставки

        финансов результат:
            финансовые результаты

    This is deliberately more restrictive than checking
    whether all stems occur anywhere in the title.
    """

    phrase = normalize_text(phrase)
    stems = phrase.split()

    if not stems:
        return False

    if len(stems) == 1:
        return contains_stem(text, stems[0])

    pattern_parts = []

    for index, stem in enumerate(stems):
        pattern_parts.append(
            re.escape(stem) + r"\w*"
        )

        if index < len(stems) - 1:
            pattern_parts.append(
                r"(?:\s+\w+){0,2}\s+"
            )

    pattern = (
        r"(?<!\w)"
        + "".join(pattern_parts)
        + r"(?!\w)"
    )

    return re.search(
        pattern,
        text,
        flags=re.UNICODE,
    ) is not None


def contains_stem_term(text, term):
    """
    Dispatches single-word and multi-word stem matching.
    """

    normalized_term = normalize_text(term)

    if " " in normalized_term:
        return contains_stem_phrase(text, normalized_term)

    return contains_stem(text, normalized_term)


def contains_phrase(text, phrase):
    """
    Exact phrase matching with word boundaries.

    Prevents:
        'банк россии' matching inside 'сбербанк россии'
        'газпром' matching inside 'газпромбанк'
    """

    phrase = normalize_text(phrase)

    pattern = (
        r"(?<!\w)"
        + re.escape(phrase)
        + r"(?!\w)"
    )

    return re.search(
        pattern,
        text,
        flags=re.UNICODE,
    ) is not None


def contains_any_stem(text, stems):
    return any(
        contains_stem_term(text, stem)
        for stem in stems
    )


def contains_all_stems(text, stems):
    return all(
        contains_stem_term(text, stem)
        for stem in stems
    )


# ============================================================
# CATEGORY CLASSIFICATION
# ============================================================

CATEGORY_RULES = [
    {
        "category": "BONDS",
        "mode": "ANY",
        "terms": [
            "облигац",
            "еврооблигац",
            "бонды",
            "бондам",
            "bond issue",
            "bond placement",
        ],
        "confidence": 0.95,
    },
    {
        "category": "TECHNICAL_MARKET",
        "mode": "ANY",
        "terms": [
            "техническ работ",
            "технологическ работ",
            "тестов контур",
            "тестов полигон",
            "тестирован торгов",
            "торгов систем",
            "клирингов систем",
            "параметр торгов",
            "параметр риск",
            "планов релиз",
            "обновлен программн обеспечен",
            "техническ обслуживан",
        ],
        "confidence": 0.90,
    },
    {
        "category": "SANCTIONS",
        "mode": "ANY",
        "terms": [
            "санкц",
            "ограничительн мер",
            "санкцион спис",
            "sanction",
        ],
        "confidence": 0.90,
    },
    {
        "category": "GEOPOLITICS",
        "mode": "ANY",
        "terms": [
            "вооружен конфликт",
            "воен действ",
            "воен операц",
            "геополитическ",
            "воен эскалац",
            "международн напряжен",
        ],
        "confidence": 0.85,
    },
    {
        "category": "MARKET_SHOCK",
        "mode": "ANY",
        "terms": [
            "обвал рынк",
            "биржев обвал",
            "обвал индекс",
            "резк паден индекс",
            "биржев кризис",
            "приостановк торгов",
            "торги приостановлен",
            "массов паден котиров",
            "резк снижен индекс",
        ],
        "confidence": 0.90,
    },
    {
        "category": "CENTRAL_BANK",
        "mode": "ANY",
        "terms": [
            "центральный банк российской федерации",
            "центральный банк рф",
            "цб рф",
            "ключев ставк",
            "денежно-кредитн политик",
        ],
        "confidence": 0.90,
    },
    {
        "category": "CENTRAL_BANK",
        "mode": "PHRASE",
        "terms": [
            "банк россии",
        ],
        "confidence": 0.90,
    },
    {
        "category": "FINANCIAL_REPORT",
        "mode": "ALL_GROUPS",
        "groups": [
            ["финансов"],
            ["отчет", "отчёт", "результат"],
        ],
        "confidence": 0.85,
    },
    {
        "category": "FINANCIAL_REPORT",
        "mode": "ANY",
        "terms": [
            "мсфо",
            "рсбу",
            "чист прибыл",
            "операцион результат",
            "годов отчет",
            "годов отчёт",
            "квартальн отчет",
            "квартальн отчёт",
            "полугодов отчет",
            "полугодов отчёт",
        ],
        "confidence": 0.85,
    },
    {
        "category": "DIVIDEND",
        "mode": "ANY",
        "terms": [
            "дивиденд",
        ],
        "confidence": 0.90,
    },
    {
        "category": "REGULATORY",
        "mode": "ANY",
        "terms": [
            "предписан регулятор",
            "решен регулятор",
            "изменен законодательств",
            "требован регулятор",
            "регуляторн требован",
            "лиценз отозван",
            "отзыв лиценз",
            "антимонопольн служб",
        ],
        "confidence": 0.80,
    },
    {
        "category": "MACROECONOMIC",
        "mode": "ANY",
        "terms": [
            "инфляц",
            "индекс потребительск цен",
            "валовой внутренний продукт",
            "безработиц",
            "промышленн производств",
            "экономическ рост",
            "экономическ спад",
            "макроэкономическ",
            "потребительск цен",
        ],
        "confidence": 0.80,
    },
    {
        "category": "CORPORATE",
        "mode": "ANY",
        "terms": [
            "совет директоров",
            "общее собрание акционеров",
            "внеочередное собрание акционеров",
            "генерального директора",
            "слияние компаний",
            "поглощение компании",
            "реорганизация компании",
            "обратный выкуп акций",
            "программа buyback",
            "контрольного пакета",
        ],
        "confidence": 0.80,
    },
]


def match_category_rule(text, rule):
    mode = rule["mode"]

    if mode == "ANY":
        matches = [
            term for term in rule["terms"]
            if contains_stem_term(text, term)
        ]

        return matches

    if mode == "PHRASE":
        matches = [
            term for term in rule["terms"]
            if contains_phrase(text, term)
        ]

        return matches

    if mode == "ALL_GROUPS":
        matched_groups = []

        for group in rule["groups"]:
            matched = [
                term for term in group
                if contains_stem_term(text, term)
            ]

            if not matched:
                return []

            matched_groups.extend(matched)

        return matched_groups

    return []


def classify_category(title):
    text = normalize_text(title)

    for rule in CATEGORY_RULES:
        matches = match_category_rule(text, rule)

        if matches:
            return {
                "category": rule["category"],
                "confidence": rule["confidence"],
                "reason": (
                    "CATEGORY_MATCH:"
                    + ",".join(matches)
                ),
            }

    return {
        "category": "OTHER",
        "confidence": 0.30,
        "reason": "NO_CATEGORY_RULE_MATCH",
    }


# ============================================================
# COMPANY AND TICKER IDENTIFICATION
# ============================================================

COMPANIES = {
    "SBER": {
        "aliases": [
            "сбербанк",
            "сбер",
            "sberbank",
        ],
        "sector": "BANKING",
    },
    "GAZP": {
        "aliases": [
            "газпром",
            "gazprom",
        ],
        "sector": "OIL_GAS",
    },
    "LKOH": {
        "aliases": [
            "лукойл",
            "lukoil",
        ],
        "sector": "OIL_GAS",
    },
    "ROSN": {
        "aliases": [
            "роснефть",
            "rosneft",
        ],
        "sector": "OIL_GAS",
    },
    "YDEX": {
        "aliases": [
            "яндекс",
            "yandex",
        ],
        "sector": "TECHNOLOGY",
    },
}

GLOBAL_CATEGORIES = {
    "SANCTIONS",
    "GEOPOLITICS",
    "MARKET_SHOCK",
    "CENTRAL_BANK",
    "MACROECONOMIC",
}


def identify_companies(title, category):
    """
    Bond headlines are not automatically mapped to ordinary shares.

    Company aliases require word boundaries.
    Source names are deliberately excluded.
    """

    if category == "BONDS":
        return [], [], "BOND_CONTEXT_SYMBOL_MAPPING_DISABLED"

    original = html.unescape(str(title or ""))
    normalized = normalize_text(original)

    found_symbols = []
    reasons = []

    for symbol, info in COMPANIES.items():

        matched_alias = None

        for alias in info["aliases"]:
            if contains_phrase(normalized, alias):
                matched_alias = alias
                break

        if matched_alias:
            found_symbols.append(symbol)
            reasons.append(
                f"COMPANY_NAME:{symbol}:{matched_alias}"
            )
            continue

        # Standalone uppercase ticker only.
        # Underscores and adjacent letters/digits block matching.
        ticker_pattern = (
            r"(?<!\w)"
            + re.escape(symbol)
            + r"(?!\w)"
        )

        if re.search(ticker_pattern, original):
            found_symbols.append(symbol)
            reasons.append(
                f"STANDALONE_TICKER:{symbol}"
            )

    found_symbols = sorted(set(found_symbols))

    sectors = sorted({
        COMPANIES[symbol]["sector"]
        for symbol in found_symbols
    })

    if not reasons:
        reason = "NO_RELIABLE_COMPANY_MATCH"
    else:
        reason = ";".join(reasons)

    return found_symbols, sectors, reason


# ============================================================
# FULL CLASSIFICATION
# ============================================================

SEVERITY_MAP = {
    "SANCTIONS": 5,
    "GEOPOLITICS": 5,
    "MARKET_SHOCK": 5,
    "CENTRAL_BANK": 4,
    "REGULATORY": 4,
    "MACROECONOMIC": 3,
    "FINANCIAL_REPORT": 2,
    "DIVIDEND": 2,
    "CORPORATE": 2,
    "BONDS": 1,
    "TECHNICAL_MARKET": 1,
    "OTHER": 1,
}


def classify_title(title):
    category_result = classify_category(title)
    category = category_result["category"]

    symbols, sectors, entity_reason = identify_companies(
        title,
        category,
    )

    if category in GLOBAL_CATEGORIES:
        scope = "GLOBAL"
    elif symbols:
        scope = "SYMBOL"
    else:
        scope = "MARKET"

    if category == "OTHER":
        status = "UNCLASSIFIED"
    else:
        status = "CLASSIFIED"

    # Preliminary category-based marker only.
    # It is not an assessment of actual event impact.
    preliminary_severity = SEVERITY_MAP[category]

    confidence = category_result["confidence"]

    # A headline classifier cannot confirm that trading is safe.
    # The future Risk Manager must assess event impact separately.
    risk_state = "UNKNOWN"

    reason = (
        category_result["reason"]
        + ";"
        + entity_reason
        + ";RISK_NOT_ASSESSED"
    )

    return {
        "classified_category": category,
        "classified_scope": scope,
        "classified_symbols": ",".join(symbols),
        "classified_sectors": ",".join(sectors),
        "classification_status": status,
        "classification_confidence": f"{confidence:.2f}",
        "preliminary_severity": str(preliminary_severity),
        "risk_state": risk_state,
        "classification_reason": reason,
        "classifier_version": VERSION,
    }


# ============================================================
# REGRESSION TESTS
# ============================================================

def run_self_tests():
    tests = [
        {
            "name": "Sberbank financial report",
            "title": "Сбербанк России опубликовал финансовую отчетность",
            "category": "FINANCIAL_REPORT",
            "symbol": "SBER",
        },
        {
            "name": "Gazprombank is not Gazprom",
            "title": "Газпромбанк сообщил об изменении условий обслуживания",
            "category": "OTHER",
            "symbol": "",
        },
        {
            "name": "Gazprom issuer",
            "title": "ПАО Газпром сообщило о результатах деятельности",
            "category": "OTHER",
            "symbol": "GAZP",
        },
        {
            "name": "YDEX in bond code",
            "title": "ИОС-YDEX_BNR: параметры выпуска структурных облигаций",
            "category": "BONDS",
            "symbol": "",
        },
        {
            "name": "Rosneft bond issue",
            "title": "О порядке приобретения облигаций ПАО Роснефть",
            "category": "BONDS",
            "symbol": "",
        },
        {
            "name": "Technical announcement",
            "title": "Плановые технические работы на торговой системе",
            "category": "TECHNICAL_MARKET",
            "symbol": "",
        },
        {
            "name": "Sberbank dividend",
            "title": "ПАО Сбербанк рекомендовал выплатить дивиденды",
            "category": "DIVIDEND",
            "symbol": "SBER",
        },
        {
            "name": "Rosneft sanctions",
            "title": "Введены санкции против ПАО Роснефть",
            "category": "SANCTIONS",
            "symbol": "ROSN",
        },
        {
            "name": "Central Bank key rate",
            "title": "Банк России повысил ключевую ставку",
            "category": "CENTRAL_BANK",
            "symbol": "",
        },
        {
            "name": "Sberbank is not Central Bank",
            "title": "Сбербанк России сообщил о финансовых результатах",
            "category": "FINANCIAL_REPORT",
            "symbol": "SBER",
        },
        {
            "name": "Generic corporate governance",
            "title": "Конференция по вопросам корпоративного управления",
            "category": "OTHER",
            "symbol": "",
        },
        {
            "name": "Yandex financial results",
            "title": "Яндекс сообщил о финансовых результатах",
            "category": "FINANCIAL_REPORT",
            "symbol": "YDEX",
        },
        {
            "name": "Dividend word form",
            "title": "Компания объявила дивиденды акционерам",
            "category": "DIVIDEND",
            "symbol": "",
        },
        {
            "name": "Bond word form",
            "title": "Изменены параметры выпуска облигаций",
            "category": "BONDS",
            "symbol": "",
        },
        {
            "name": "Risk is always UNKNOWN",
            "title": "Банк России повысил ключевую ставку",
            "category": "CENTRAL_BANK",
            "symbol": "",
            "risk": "UNKNOWN",
        },
        {
            "name": "Technical work with adjective ending",
            "title": "Проводятся технологические работы на бирже",
            "category": "TECHNICAL_MARKET",
            "symbol": "",
        },
        {
            "name": "Technical maintenance word forms",
            "title": "Плановое техническое обслуживание торговой системы",
            "category": "TECHNICAL_MARKET",
            "symbol": "",
        },
    ]

    errors = 0

    print()
    print("=" * 65)
    print("PROJECT ALPHA — CLASSIFIER SELF-TEST")
    print("Version:", VERSION)
    print("=" * 65)

    for number, test in enumerate(tests, start=1):
        result = classify_title(test["title"])

        problems = []

        if result["classified_category"] != test["category"]:
            problems.append(
                "category expected="
                + test["category"]
                + " actual="
                + result["classified_category"]
            )

        actual_symbols = [
            item for item in result["classified_symbols"].split(",")
            if item
        ]

        expected_symbol = test["symbol"]

        if expected_symbol:
            if expected_symbol not in actual_symbols:
                problems.append(
                    f"symbol expected={expected_symbol} "
                    f"actual={actual_symbols}"
                )
        elif actual_symbols:
            problems.append(
                f"expected no symbols actual={actual_symbols}"
            )

        expected_risk = test.get("risk")

        if expected_risk:
            if result["risk_state"] != expected_risk:
                problems.append(
                    f"risk expected={expected_risk} "
                    f"actual={result['risk_state']}"
                )

        if problems:
            errors += 1
            print(f"TEST {number:02d}: FAIL — {test['name']}")

            for problem in problems:
                print("   ", problem)
        else:
            print(f"TEST {number:02d}: PASS — {test['name']}")

    print("-" * 65)
    print("Tests:", len(tests))
    print("Errors:", errors)

    if errors == 0:
        print("STATUS: ALL CLASSIFIER SELF-TESTS PASSED")
        return 0

    print("STATUS: CLASSIFIER SELF-TEST FAILED")
    return 1


# ============================================================
# CSV INPUT VALIDATION
# ============================================================

def validate_input_fields(fieldnames):
    if not fieldnames:
        return False, "CSV header is empty"

    missing = [
        field for field in REQUIRED_INPUT_FIELDS
        if field not in fieldnames
    ]

    if missing:
        return False, "Missing columns: " + ", ".join(missing)

    return True, "OK"


# ============================================================
# NEWS PROCESSING
# ============================================================

def process_news():
    print("=" * 65)
    print("PROJECT ALPHA — NEWS CLASSIFIER")
    print("Version:", VERSION)
    print("=" * 65)

    if not INPUT_FILE.exists():
        print("ERROR: Input file does not exist:")
        print(INPUT_FILE)
        return 1

    if OUTPUT_FILE.exists():
        print("ERROR: Output file already exists:")
        print(OUTPUT_FILE)
        print("Existing output will not be overwritten.")
        return 1

    if TEMP_FILE.exists():
        print("ERROR: Temporary file already exists:")
        print(TEMP_FILE)
        print("Inspect it manually before running again.")
        return 1

    total = 0

    category_counts = {}
    scope_counts = {}
    status_counts = {}
    risk_counts = {}

    try:
        with INPUT_FILE.open(
            "r",
            encoding="utf-8-sig",
            newline="",
        ) as input_file:

            reader = csv.DictReader(
                input_file,
                delimiter=DELIMITER,
            )

            valid, message = validate_input_fields(
                reader.fieldnames
            )

            if not valid:
                print("ERROR:", message)
                print("Detected columns:", reader.fieldnames)
                print("Expected delimiter: semicolon (;)")
                return 1

            output_fieldnames = list(reader.fieldnames)

            for field in OUTPUT_FIELDS:
                if field not in output_fieldnames:
                    output_fieldnames.append(field)

            with TEMP_FILE.open(
                "w",
                encoding="utf-8-sig",
                newline="",
            ) as output_file:

                writer = csv.DictWriter(
                    output_file,
                    fieldnames=output_fieldnames,
                    delimiter=DELIMITER,
                    extrasaction="ignore",
                )

                writer.writeheader()

                for row in reader:
                    title = row.get("title", "")

                    if not title.strip():
                        raise ValueError(
                            f"Empty title at input record {total + 1}"
                        )

                    result = classify_title(title)

                    output_row = dict(row)
                    output_row.update(result)

                    writer.writerow(output_row)

                    total += 1

                    category = result["classified_category"]
                    scope = result["classified_scope"]
                    status = result["classification_status"]
                    risk = result["risk_state"]

                    category_counts[category] = (
                        category_counts.get(category, 0) + 1
                    )

                    scope_counts[scope] = (
                        scope_counts.get(scope, 0) + 1
                    )

                    status_counts[status] = (
                        status_counts.get(status, 0) + 1
                    )

                    risk_counts[risk] = (
                        risk_counts.get(risk, 0) + 1
                    )

                output_file.flush()
                os.fsync(output_file.fileno())

        if total == 0:
            raise ValueError("Input file contains no news records")

        os.replace(TEMP_FILE, OUTPUT_FILE)

    except Exception as error:
        print()
        print("ERROR WHILE PROCESSING NEWS:")
        print(type(error).__name__, str(error))
        print("Output was not finalized.")

        if TEMP_FILE.exists():
            try:
                TEMP_FILE.unlink()
            except OSError:
                print("WARNING: temporary file could not be removed.")

        return 1

    print()
    print("--- CLASSIFICATION SUMMARY ---")
    print("Input records:", total)

    print()
    print("Categories:")
    for key in sorted(category_counts):
        print(f"  {key}: {category_counts[key]}")

    print()
    print("Scopes:")
    for key in sorted(scope_counts):
        print(f"  {key}: {scope_counts[key]}")

    print()
    print("Classification status:")
    for key in sorted(status_counts):
        print(f"  {key}: {status_counts[key]}")

    print()
    print("Risk states:")
    for key in sorted(risk_counts):
        print(f"  {key}: {risk_counts[key]}")

    print()
    print("Output:", OUTPUT_FILE)
    print("Output delimiter: ;")
    print("Classifier version:", VERSION)
    print("Execution mode: ANALYSIS ONLY")
    print("Risk assessment: NOT PERFORMED")
    print("No orders were sent.")
    print()
    print("STATUS: NEWS CLASSIFICATION COMPLETED")

    return 0


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(run_self_tests())

    sys.exit(process_news())