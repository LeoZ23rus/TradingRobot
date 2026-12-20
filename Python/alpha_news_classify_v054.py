import csv
import html
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode


# ============================================================
# PROJECT ALPHA — NEWS CLASSIFIER v0.5.4
# ANALYSIS ONLY — NO ORDERS
# ============================================================

VERSION = "0.5.4"
DELIMITER = ";"

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "TradingRobotData"

INPUT_FILE = DATA_DIR / "alpha_news.csv"
OUTPUT_FILE = DATA_DIR / "alpha_news_classified_v054.csv"
TEMP_FILE = DATA_DIR / "alpha_news_classified_v054.tmp"

REQUIRED_FIELDS = [
    "event_id", "published_at", "received_at", "source",
    "title", "url", "scope", "category", "affected_symbols",
    "affected_sectors", "severity", "confidence", "expires_at",
]

OUTPUT_FIELDS = [
    "original_event_ids", "original_sources", "duplicate_count",
    "dedup_method", "title_variants", "classified_category",
    "classified_scope", "classified_symbols", "classified_sectors",
    "operational_relevance", "classification_status",
    "classification_confidence", "preliminary_severity",
    "risk_state", "classification_reason", "classifier_version",
]

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term",
    "utm_content", "yclid", "gclid", "fbclid",
}


# ------------------------------------------------------------
# TEXT
# ------------------------------------------------------------

def normalize_text(value):
    text = html.unescape(str(value or ""))
    text = text.replace("\u00a0", " ")
    text = text.replace("ё", "е").replace("Ё", "Е")
    text = text.lower()
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def words(value):
    return re.findall(r"[a-zа-я0-9]+", normalize_text(value))


def contains_any(text, phrases):
    normalized = normalize_text(text)
    return any(
        normalize_text(p) in normalized
        for p in phrases if normalize_text(p)
    )


def contains_word(text, word):
    return re.search(
        r"(?<![a-zа-я0-9])"
        + re.escape(normalize_text(word))
        + r"(?![a-zа-я0-9])",
        normalize_text(text),
    ) is not None


def contains_stem_phrase(text, phrase, max_gap=2):
    """
    Ищет последовательность основ слов с допустимым
    количеством промежуточных слов.

    Например:
    финансовые результаты -> финансов результат
    международных резервов -> международн резерв
    """

    text_words = words(text)
    phrase_words = words(phrase)

    if not text_words or not phrase_words:
        return False

    position = 0

    for stem in phrase_words:
        found = False
        limit = min(len(text_words), position + max_gap + 2)

        while position < limit:
            candidate = text_words[position]

            if candidate.startswith(stem):
                found = True
                position += 1
                break

            position += 1

        if not found:
            return False

    return True


# ------------------------------------------------------------
# URL AND DEDUPLICATION
# ------------------------------------------------------------

def canonical_url(value):
    value = (value or "").strip()

    if not value:
        return ""

    try:
        parts = urlsplit(value)
        query_items = []

        for key, val in parse_qsl(
            parts.query,
            keep_blank_values=True,
        ):
            if key.lower() not in TRACKING_PARAMS:
                query_items.append((key, val))

        return urlunsplit((
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path.rstrip("/"),
            urlencode(query_items, doseq=True),
            parts.fragment,
        ))

    except Exception:
        return value


def make_groups(rows):
    groups = {}
    order = []

    for row in rows:
        url_key = canonical_url(row.get("url", ""))

        if url_key:
            key = ("URL", url_key)
            method = "URL"
        else:
            title = normalize_text(row.get("title", ""))
            published = (row.get("published_at") or "").strip()

            if title and published:
                key = ("TITLE_TIME", title + "|" + published)
                method = "TITLE_TIME"
            else:
                key = (
                    "UNIQUE",
                    row.get("event_id", "") or str(len(order)),
                )
                method = "UNIQUE"

        if key not in groups:
            groups[key] = {"rows": [], "method": method}
            order.append(key)

        groups[key]["rows"].append(row)

    result = []

    for key in order:
        group = groups[key]
        members = group["rows"]
        primary = dict(members[0])

        event_ids = []
        sources = []
        titles = []

        for member in members:
            event_id = (member.get("event_id") or "").strip()
            source = (member.get("source") or "").strip()
            title = (member.get("title") or "").strip()

            if event_id and event_id not in event_ids:
                event_ids.append(event_id)
            if source and source not in sources:
                sources.append(source)
            if title and title not in titles:
                titles.append(title)

        primary["_original_event_ids"] = "|".join(event_ids)
        primary["_original_sources"] = "|".join(sources)
        primary["_duplicate_count"] = len(members)
        primary["_dedup_method"] = group["method"]
        primary["_title_variants"] = " || ".join(titles)

        result.append(primary)

    return result


# ------------------------------------------------------------
# COMPANY DETECTION
# ------------------------------------------------------------

COMPANY_STEMS = {
    "SBER": ["сбербанк", "сбер"],
    "GAZP": ["газпром"],
    "LKOH": ["лукойл"],
    # Soft sign disappears in forms such as "Роснефти".
    "ROSN": ["роснефть", "роснефт"],
    "YDEX": ["яндекс"],
}

TICKER_ALIASES = {
    "SBER": ["sber"],
    "GAZP": ["gazp"],
    "LKOH": ["lkoh"],
    "ROSN": ["rosn"],
    "YDEX": ["ydex"],
}

RUSSIAN_ENDINGS = (
    "", "а", "у", "ом", "е", "ы", "и", "ов",
    "ам", "ами", "ах", "ой", "ою", "ью",
)


def matches_company_stem(text, stem):
    normalized = normalize_text(text)

    endings = "|".join(
        re.escape(item)
        for item in sorted(RUSSIAN_ENDINGS, key=len, reverse=True)
    )

    pattern = (
        r"(?<![a-zа-я0-9])"
        + re.escape(stem)
        + r"(?:"
        + endings
        + r")"
        + r"(?![a-zа-я0-9])"
    )

    return re.search(pattern, normalized) is not None


def detect_symbols(text):
    found = []
    normalized = normalize_text(text)

    for symbol, stems in COMPANY_STEMS.items():
        if any(matches_company_stem(normalized, stem) for stem in stems):
            found.append(symbol)

    for symbol, aliases in TICKER_ALIASES.items():
        if any(contains_word(normalized, alias) for alias in aliases):
            found.append(symbol)

    return sorted(set(found))


def detect_sectors(symbols):
    sector_map = {
        "SBER": "BANKING",
        "GAZP": "OIL_GAS",
        "LKOH": "OIL_GAS",
        "ROSN": "OIL_GAS",
        "YDEX": "TECHNOLOGY",
    }

    return sorted({
        sector_map[symbol]
        for symbol in symbols
        if symbol in sector_map
    })


# ------------------------------------------------------------
# CLASSIFICATION DICTIONARIES
# ------------------------------------------------------------

BOND_TERMS = [
    "облигац", "офз", "еврооблигац", "купон",
    "погашение облигаций", "выпуск облигаций",
    "размещение облигаций", "биржевых облигаций",
    "программа биржевых облигаций",
    "дополнительный выпуск облигаций",
]

SANCTIONS_TERMS = [
    "санкц", "ограничительные меры",
    "санкционный список", "запрет на операции",
    "блокирующие санкции",
]

GEOPOLITICS_TERMS = [
    "военн", "боевые действия", "вооруженный конфликт",
    "вооружённый конфликт", "эскалац", "геополит",
    "военная операция",
]

# Morphology-aware phrases. Each phrase is matched as adjacent word stems,
# so Russian case/number endings are handled without matching generic
# mentions of a conflict that have no geopolitical or military marker.
GEOPOLITICS_STEM_PHRASES = [
    ("вооружен конфликт", 0),
    ("боев действ", 2),
]

DIVIDEND_TERMS = [
    "дивиденд", "рекомендации по выплате дивидендов",
    "объявил дивиденды", "выплата дивидендов",
]

FINANCIAL_REPORT_TERMS = [
    "финансов результат",
    "финансовая отчетность",
    "финансовая отчётность",
    "мсфо", "рсбу",
    "выручка компании", "чистая прибыль",
    "операционная прибыль",
    "консолидированная отчетность",
    "консолидированная отчётность",
]

FINANCIAL_REPORT_STEM_PHRASES = [
    "финансов результат",
    "финансов отчетност",
    "финансов отчётност",
    "консолидирован отчетност",
]

MACRO_STATISTICS_TERMS = [
    "денежная база", "денежная масса",
    "платежного баланса", "платёжного баланса",
    "внешнего долга", "внешней торговли",
    "обменного курса рубля", "динамики обменного курса",
    "инфляц", "индекс потребительских цен",
    "мониторинг предприятий",
    "основные показатели рынка акций",
    "статистика финансового рынка",
    "показатели финансового рынка",
    "макроэкономические показатели",
    "статистические данные",
    "обзор рисков финансовых рынков",
]

MACRO_STEM_PHRASES = [
    "международн резерв",
]

CENTRAL_BANK_DECISION_TERMS = [
    "ключевую ставку", "ключевая ставка",
    "сохранить ключевую ставку",
    "изменить ключевую ставку",
    "повысить ключевую ставку",
    "снизить ключевую ставку",
    "денежно-кредитной политике",
    "денежно кредитной политике",
    "макропруденциальной политике",
    "макропруденциальные лимиты",
    "решение по ключевой ставке",
]

CENTRAL_BANK_OPERATION_TERMS = [
    "отозвана лицензия", "аннулирована лицензия",
    "меры воздействия к кредитным организациям",
    "решения в отношении участников финансового рынка",
]

MARKET_PARAMETERS_TERMS = [
    "изменены значения верхней границы ценового коридора",
    "изменены значения нижней границы ценового коридора",
    "изменены значения границ ценового коридора",
    "диапазона оценки рыночных рисков",
    "диапазон оценки рыночных рисков",
    "ставки переноса", "ценового коридора",
    "риск-параметров", "риск параметров",
    "параметров рыночных рисков",
]

EXCHANGE_RESTRICTION_TERMS = [
    "дополнительных мер по противодействию дестабилизации цен",
    "ограничении кодов расчетов",
    "ограничения кодов расчетов",
    "ограничение кодов расчетов",
]


def extract_exchange_security_codes(raw_title):
    """
    Extract MOEX security codes only when the title explicitly identifies
    the code as a security identifier. This deliberately avoids generic
    uppercase-token extraction from arbitrary news headlines.
    """
    raw = html.unescape(str(raw_title or "")).replace("\u00a0", " ")
    patterns = [
        # MOEX risk-parameter notice: "для ценной бумаги MGKL".
        r"для\s+ценной\s+бумаги\s+([A-Z][A-Z0-9]{0,5})(?![A-Z0-9])",
        # Issuer name followed by a ticker in parentheses.
        r"по\s+акциям(?:\s+обыкновенным)?\s+ПАО\s+[^()]{1,140}\(([A-Z][A-Z0-9]{2,5})\)",
    ]
    found = set()
    for pattern in patterns:
        for match in re.finditer(pattern, raw):
            code = match.group(1).upper()
            if re.fullmatch(r"[A-Z][A-Z0-9]{0,5}", code):
                found.add(code)
    return sorted(found)


MARKET_WIDE_TERMS = [
    "на всем рынке", "на всем фондовом рынке",
    "на фондовом рынке в целом",
    "все торги на фондовом рынке",
    "торги на рынке акций приостановлены",
    "приостановлены торги на рынке акций",
    "приостановка торгов на всех рынках",
]

TRADING_HALT_TERMS = [
    "приостановке торгов", "приостановлены торги",
    "приостановка торгов", "возобновлении торгов",
    "торги приостановлены", "торги будут приостановлены",
    "дискретный аукцион",
]

REGULATORY_TERMS = [
    "реестр лицензий", "лицензии на осуществление",
    "приостановлена лицензия", "отозвана лицензия",
    "аннулирование лицензии", "предписание",
    "нарушение законодательства",
    "инсайдерской информации",
    "неправомерного использования инсайдерской",
    "регулятор",
]

TECHNICAL_TEST_TERMS = [
    "тестовом контуре", "тестовых контурах",
    "тестовых полигонах", "тестовый полигон",
    "тестовой среде", "тестовая среда",
    "тестирование торговой системы", "тестовый режим",
]

TECHNICAL_EXTERNAL_TERMS = [
    "на сайте банка россии", "сайте банка россии",
    "сайт банка россии", "внешний сайт",
    "сервис внешнего ресурса",
]

TECHNICAL_PRODUCTION_TERMS = [
    "торговой системе", "торговой инфраструктуре",
    "сетевом оборудовании", "сетевой инфраструктуре",
    "резервном цод", "основном цод", "колокации",
    "каналах связи", "канале связи", "шлюзах",
    "доступности торгов",
    "подключении к торговой системе",
]


# ------------------------------------------------------------
# RESULT
# ------------------------------------------------------------

def make_result(
    category, scope, symbols, sectors, operational,
    status, confidence, severity, reasons,
):
    return {
        "classified_category": category,
        "classified_scope": scope,
        "classified_symbols": "|".join(sorted(set(symbols))),
        "classified_sectors": "|".join(sorted(set(sectors))),
        "operational_relevance": operational,
        "classification_status": status,
        "classification_confidence": f"{confidence:.2f}",
        "preliminary_severity": severity,
        "risk_state": "UNKNOWN",
        "classification_reason": "|".join(reasons),
        "classifier_version": VERSION,
    }


# ------------------------------------------------------------
# CLASSIFIER
# ------------------------------------------------------------

def classify_title(row):
    title = normalize_text(row.get("title", ""))
    symbols = detect_symbols(title)
    exchange_restriction_match = contains_any(
        title, EXCHANGE_RESTRICTION_TERMS
    )
    if exchange_restriction_match:
        symbols = sorted(set(symbols) | set(
            extract_exchange_security_codes(row.get("title", ""))
        ))
    sectors = detect_sectors(symbols)

    reasons = []
    category = "OTHER"
    scope = "UNRESOLVED"
    operational = "NOT_OPERATIONAL"
    status = "UNCLASSIFIED"
    confidence = 0.30
    severity = 1

    financial_report_match = (
        contains_any(title, FINANCIAL_REPORT_TERMS)
        or any(
            contains_stem_phrase(title, phrase)
            for phrase in FINANCIAL_REPORT_STEM_PHRASES
        )
    )

    macro_match = (
        contains_any(title, MACRO_STATISTICS_TERMS)
        or any(
            contains_stem_phrase(title, phrase)
            for phrase in MACRO_STEM_PHRASES
        )
    )

    geopolitics_match = (
        contains_any(title, GEOPOLITICS_TERMS)
        or any(
            contains_stem_phrase(title, phrase, max_gap=max_gap)
            for phrase, max_gap in GEOPOLITICS_STEM_PHRASES
        )
    )

    # Explicit MOEX trading restrictions and price-stabilization measures.
    # They remain REVIEW events; this classifier does not set a risk state.
    if exchange_restriction_match:
        category = "EXCHANGE_RESTRICTION"
        severity = 3
        confidence = 0.90 if symbols else 0.80
        status = "REVIEW"
        operational = "UNRESOLVED"
        reasons.append("MOEX_EXCHANGE_RESTRICTION")
        if symbols:
            scope = "SYMBOL"
            reasons.append("EXPLICIT_MOEX_SECURITY_CODE")
        else:
            scope = "UNRESOLVED"
            reasons.append("SECURITY_CODE_NOT_EXTRACTED")

    # Bonds: issuer-to-equity mapping disabled.
    elif contains_any(title, BOND_TERMS):
        return make_result(
            "BONDS", "UNRESOLVED", [], [],
            "NOT_OPERATIONAL", "CLASSIFIED",
            0.95, 1,
            ["BOND_CONTEXT", "BOND_SYMBOL_MAPPING_DISABLED"],
        )

    elif contains_any(title, SANCTIONS_TERMS):
        category = "SANCTIONS"
        severity = 5
        confidence = 0.85
        status = "REVIEW"
        reasons.append("SANCTIONS_TERM")

    elif geopolitics_match:
        category = "GEOPOLITICS"
        severity = 4
        confidence = 0.75
        status = "REVIEW"
        reasons.append("GEOPOLITICAL_TERM")

    elif contains_any(title, DIVIDEND_TERMS):
        category = "DIVIDEND"
        confidence = 0.85
        status = "CLASSIFIED"
        reasons.append("DIVIDEND_TERM")

    elif financial_report_match:
        category = "FINANCIAL_REPORT"
        confidence = 0.85
        status = "CLASSIFIED"
        reasons.append("FINANCIAL_REPORT_TERM_OR_STEM")

    elif contains_any(title, [
        "изменены значения верхней границы ценового коридора",
        "изменены значения нижней границы ценового коридора",
        "изменены значения границ ценового коридора",
        "диапазона оценки рыночных рисков",
        "диапазон оценки рыночных рисков",
        "ставки переноса", "ценового коридора",
        "риск-параметров", "риск параметров",
        "параметров рыночных рисков",
    ]):
        category = "MARKET_PARAMETERS"
        confidence = 0.90
        severity = 2
        status = "REVIEW"
        operational = "PRODUCTION"
        reasons.append("MOEX_INSTRUMENT_PARAMETER_CHANGE")

        if symbols:
            scope = "SYMBOL"
            reasons.append("SYMBOL_IDENTIFIED")
        else:
            reasons.append("INSTRUMENT_IDENTITY_NOT_RESOLVED")

    elif contains_any(title, TRADING_HALT_TERMS):
        category = "MARKET_SHOCK"
        confidence = 0.90
        severity = 5
        status = "REVIEW"
        operational = "PRODUCTION"
        reasons.append("TRADING_HALT_PHRASE")

        if symbols:
            scope = "SYMBOL"
            reasons.append("SYMBOL_IDENTIFIED")
        elif contains_any(title, MARKET_WIDE_TERMS):
            scope = "MARKET"
            reasons.append("EXPLICIT_MARKET_WIDE_PHRASE")
        else:
            reasons.append("HALT_NOTICE_SCOPE_NOT_ESTABLISHED")

    elif contains_any(title, CENTRAL_BANK_DECISION_TERMS):
        category = "CENTRAL_BANK"
        confidence = 0.90
        severity = 3
        status = "REVIEW"
        reasons.append("CENTRAL_BANK_POLICY_DECISION")

    elif contains_any(title, CENTRAL_BANK_OPERATION_TERMS):
        category = "REGULATORY"
        confidence = 0.80
        severity = 2
        status = "REVIEW"
        reasons.append("CENTRAL_BANK_FINANCIAL_SECTOR_ACTION")

    elif macro_match:
        category = "MACROECONOMIC_STATISTICS"
        confidence = 0.80
        severity = 1
        status = "CLASSIFIED"
        reasons.append("MACRO_STATISTICS_TERM_OR_STEM")

    elif contains_any(title, REGULATORY_TERMS):
        category = "REGULATORY"
        confidence = 0.80
        severity = 1
        status = "CLASSIFIED"
        reasons.append("REGULATORY_TERM")

    elif contains_any(title, TECHNICAL_TEST_TERMS):
        category = "TECHNICAL_TEST"
        operational = "TEST"
        confidence = 0.90
        status = "REVIEW"
        reasons.append("TEST_INFRASTRUCTURE")

    elif contains_any(title, TECHNICAL_EXTERNAL_TERMS):
        category = "TECHNICAL_EXTERNAL"
        operational = "EXTERNAL"
        confidence = 0.85
        status = "REVIEW"
        reasons.append("EXTERNAL_SERVICE")

    elif contains_any(title, TECHNICAL_PRODUCTION_TERMS):
        category = "TECHNICAL_REVIEW"
        operational = "UNRESOLVED"
        confidence = 0.75
        status = "REVIEW"
        reasons.extend([
            "PRODUCTION_INFRASTRUCTURE_POSSIBLE",
            "TECHNICAL_IMPACT_NOT_ESTABLISHED",
        ])

    elif symbols:
        category = "CORPORATE"
        scope = "SYMBOL"
        confidence = 0.55
        status = "REVIEW"
        reasons.append("SYMBOL_IDENTIFIED_WITHOUT_EVENT_CATEGORY")

    else:
        reasons.append("NO_CATEGORY_RULE_MATCH")

    if category not in {
        "BONDS", "MARKET_SHOCK", "MARKET_PARAMETERS",
        "EXCHANGE_RESTRICTION",
    }:
        if symbols:
            scope = "SYMBOL"
            reasons.append("SYMBOL_IDENTIFIED")
        else:
            scope = "UNRESOLVED"
            reasons.append("NO_RELIABLE_COMPANY_MATCH")

    if category in {
        "SANCTIONS", "GEOPOLITICS", "CENTRAL_BANK",
        "REGULATORY", "MACROECONOMIC_STATISTICS",
    } and scope == "UNRESOLVED":
        reasons.append("IMPACT_SCOPE_REQUIRES_REVIEW")

    return make_result(
        category, scope, symbols, sectors, operational,
        status, confidence, severity, reasons,
    )


# ------------------------------------------------------------
# SELF TESTS
# ------------------------------------------------------------

def run_self_tests():
    tests = [
        ("CENTRAL_BANK_KEY_RATE",
         "Банк России принял решение сохранить ключевую ставку",
         "CENTRAL_BANK", "UNRESOLVED", ""),

        ("MACRO_RESERVES_GENITIVE",
         "Динамика международных резервов Российской Федерации",
         "MACROECONOMIC_STATISTICS", "UNRESOLVED", ""),

        ("MACRO_RESERVES_NOMINATIVE",
         "Международные резервы Российской Федерации",
         "MACROECONOMIC_STATISTICS", "UNRESOLVED", ""),

        ("MACRO_ENTERPRISE_MONITORING",
         "Мониторинг предприятий за ноябрь 2026 года",
         "MACROECONOMIC_STATISTICS", "UNRESOLVED", ""),

        ("BOND_ISSUE",
         "О регистрации программы биржевых облигаций ПАО Сбербанк",
         "BONDS", "UNRESOLVED", ""),

        ("HALT_UNKNOWN_SCOPE",
         "О приостановке торгов ценными бумагами",
         "MARKET_SHOCK", "UNRESOLVED", ""),

        ("HALT_SYMBOL_SCOPE",
         "О приостановке торгов акциями ПАО Сбербанк",
         "MARKET_SHOCK", "SYMBOL", "SBER"),

        ("MARKET_PARAMETER_SBER",
         "Изменены значения верхней границы ценового коридора "
         "и диапазона оценки рыночных рисков ценной бумаги Сбер",
         "MARKET_PARAMETERS", "SYMBOL", "SBER"),

        ("TECHNICAL_TEST",
         "Обновлено расписание торгов на тестовых полигонах",
         "TECHNICAL_TEST", "UNRESOLVED", ""),

        ("TECHNICAL_EXTERNAL",
         "На сайте Банка России пройдут технические работы",
         "TECHNICAL_EXTERNAL", "UNRESOLVED", ""),

        ("TECHNICAL_PRODUCTION_REVIEW",
         "Технические работы на сетевом оборудовании в зоне колокации",
         "TECHNICAL_REVIEW", "UNRESOLVED", ""),

        ("GAZPROMBANK_NOT_GAZPROM",
         "Изменение условий обслуживания Газпромбанка",
         "OTHER", "UNRESOLVED", ""),

        ("GAZPROM_GENITIVE",
         "Финансовые результаты Газпрома",
         "FINANCIAL_REPORT", "SYMBOL", "GAZP"),

        ("SBER_FINANCIAL_REPORT",
         "Финансовые результаты Сбербанка по МСФО",
         "FINANCIAL_REPORT", "SYMBOL", "SBER"),

        ("SBER_DATIVE",
         "Сбербанку присвоен новый рейтинг",
         "CORPORATE", "SYMBOL", "SBER"),

        ("LKOH_GENITIVE",
         "Лукойла опубликовал финансовые результаты",
         "FINANCIAL_REPORT", "SYMBOL", "LKOH"),

        ("ROSN_GENITIVE",
         "Роснефти опубликована финансовая отчетность",
         "FINANCIAL_REPORT", "SYMBOL", "ROSN"),

        ("YDEX_GENITIVE",
         "Яндекса опубликовал финансовые результаты",
         "FINANCIAL_REPORT", "SYMBOL", "YDEX"),

        ("GEOPOLITICS_ARMED_CONFLICT_GENITIVE",
         "Обострение вооруженного конфликта",
         "GEOPOLITICS", "UNRESOLVED", ""),

        ("GEOPOLITICS_ARMED_CONFLICT_YO_VARIANT",
         "Обострение вооружённого конфликта",
         "GEOPOLITICS", "UNRESOLVED", ""),

        ("GEOPOLITICS_ARMED_CONFLICT_PLURAL",
         "Последствия вооруженных конфликтов",
         "GEOPOLITICS", "UNRESOLVED", ""),

        ("GEOPOLITICS_COMBAT_ACTIONS_INFLECTION",
         "Сведения о ходе боевых действий в регионе",
         "GEOPOLITICS", "UNRESOLVED", ""),

        ("NON_GEOPOLITICAL_GENERIC_CONFLICT",
         "Обострение конфликта между участниками закупки",
         "OTHER", "UNRESOLVED", ""),

        ("NON_GEOPOLITICAL_INTEREST_CONFLICT",
         "Урегулирование конфликта интересов в организации",
         "OTHER", "UNRESOLVED", ""),

        ("EXCHANGE_PRICE_MEASURE_MGKL",
         "Об изменении дополнительных мер по противодействию дестабилизации цен для ценной бумаги MGKL с торгового дня 17.11.2026",
         "EXCHANGE_RESTRICTION", "SYMBOL", "MGKL"),

        ("EXCHANGE_PRICE_MEASURE_SINGLE_LETTER_TICKER",
         "Об изменении дополнительных мер по противодействию дестабилизации цен для ценной бумаги T с торгового дня 12.10.2026",
         "EXCHANGE_RESTRICTION", "SYMBOL", "T"),

        ("EXCHANGE_SETTLEMENT_CODE_EUTR",
         "Об ограничении кодов расчетов по акциям обыкновенным ПАО \"ЕвроТранс\" (EUTR) с 17 ноября 2026 года",
         "EXCHANGE_RESTRICTION", "SYMBOL", "EUTR"),

        ("EXCHANGE_RESTRICTION_FUND_ISIN_NOT_TICKER",
         "Об ограничении кодов расчетов по инвестиционным паям фонда (RU000A109G79)",
         "EXCHANGE_RESTRICTION", "UNRESOLVED", ""),

        ("GENERIC_UPPERCASE_TOKEN_NOT_TICKER",
         "Документ содержит номер ПАО ABCD и параметры рынка",
         "OTHER", "UNRESOLVED", ""),

        ("GAZPROMBANK_GENITIVE_NOT_GAZP",
         "Финансовые результаты Газпромбанка",
         "FINANCIAL_REPORT", "UNRESOLVED", ""),

        ("TICKER_SBER",
         "SBER опубликовал финансовые результаты",
         "FINANCIAL_REPORT", "SYMBOL", "SBER"),

        ("TICKER_GAZP",
         "GAZP опубликовал финансовые результаты",
         "FINANCIAL_REPORT", "SYMBOL", "GAZP"),
    ]

    errors = 0

    print("=" * 72)
    print("PROJECT ALPHA — CLASSIFIER v0.5.4 SELF-TEST")
    print("=" * 72)

    for name, title, expected_category, expected_scope, expected_symbol in tests:
        result = classify_title({"title": title})
        actual_symbol = result["classified_symbols"]

        passed = (
            result["classified_category"] == expected_category
            and result["classified_scope"] == expected_scope
            and actual_symbol == expected_symbol
            and result["risk_state"] == "UNKNOWN"
        )

        if passed:
            print(f"{name}: PASS")
        else:
            errors += 1
            print(
                f"{name}: FAIL "
                f"(category={result['classified_category']}, "
                f"scope={result['classified_scope']}, "
                f"symbol={actual_symbol}; "
                f"expected={expected_category}/{expected_scope}/"
                f"{expected_symbol})"
            )

    url = "https://www.cbr.ru/press/PR/?file=test.htm#section"
    if canonical_url(url).endswith("#section"):
        print("URL_FRAGMENT_PRESERVED: PASS")
    else:
        print("URL_FRAGMENT_PRESERVED: FAIL")
        errors += 1

    tracking_url = "https://example.com/news?id=10&utm_source=test"
    clean_url = canonical_url(tracking_url)

    if "utm_source" not in clean_url and "id=10" in clean_url:
        print("TRACKING_PARAMETER_REMOVAL: PASS")
    else:
        print("TRACKING_PARAMETER_REMOVAL: FAIL")
        errors += 1

    print()
    print("Risk state remains UNKNOWN by design.")
    print("Total tests:", len(tests) + 2)
    print("Total test errors:", errors)

    if errors:
        print("STATUS: SELF-TEST FAILED")
        return 1

    print("STATUS: CLASSIFIER SELF-TEST PASSED")
    return 0


# ------------------------------------------------------------
# PROCESS NEWS
# ------------------------------------------------------------

def read_input():
    rows = []

    with INPUT_FILE.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        reader = csv.DictReader(file, delimiter=DELIMITER)

        if not reader.fieldnames:
            raise ValueError("CSV header is missing.")

        missing = set(REQUIRED_FIELDS) - set(reader.fieldnames)
        if missing:
            raise ValueError(
                "Missing input columns: "
                + ", ".join(sorted(missing))
            )

        for line_number, row in enumerate(reader, start=2):
            if not row.get("event_id", "").strip():
                raise ValueError(
                    f"Empty event_id at CSV line {line_number}"
                )
            rows.append(row)

    if not rows:
        raise ValueError("Input CSV contains no records.")

    return rows


def process_news():
    print("=" * 68)
    print("PROJECT ALPHA — NEWS CLASSIFIER")
    print("Version:", VERSION)
    print("=" * 68)

    if not INPUT_FILE.exists():
        print("ERROR: Input file not found:")
        print(INPUT_FILE)
        return 1

    if OUTPUT_FILE.exists():
        print("ERROR: Output file already exists.")
        print("Existing file was not changed:")
        print(OUTPUT_FILE)
        return 1

    if TEMP_FILE.exists():
        print("ERROR: Temporary file already exists:")
        print(TEMP_FILE)
        return 1

    try:
        rows = read_input()
        grouped_rows = make_groups(rows)

        category_counts = Counter()
        scope_counts = Counter()
        status_counts = Counter()
        operational_counts = Counter()
        risk_counts = Counter()
        total_duplicates = 0

        output_fields = list(dict.fromkeys(
            list(rows[0].keys()) + OUTPUT_FIELDS
        ))

        with TEMP_FILE.open(
            "x",
            encoding="utf-8-sig",
            newline="",
        ) as file:
            writer = csv.DictWriter(
                file,
                fieldnames=output_fields,
                delimiter=DELIMITER,
                extrasaction="ignore",
            )
            writer.writeheader()

            for row in grouped_rows:
                result = classify_title(row)
                output_row = dict(row)

                output_row["original_event_ids"] = row["_original_event_ids"]
                output_row["original_sources"] = row["_original_sources"]
                output_row["duplicate_count"] = row["_duplicate_count"]
                output_row["dedup_method"] = row["_dedup_method"]
                output_row["title_variants"] = row["_title_variants"]

                for key in (
                    "_original_event_ids",
                    "_original_sources",
                    "_duplicate_count",
                    "_dedup_method",
                    "_title_variants",
                ):
                    output_row.pop(key, None)

                output_row.update(result)
                writer.writerow(output_row)

                category_counts[result["classified_category"]] += 1
                scope_counts[result["classified_scope"]] += 1
                status_counts[result["classification_status"]] += 1
                operational_counts[result["operational_relevance"]] += 1
                risk_counts[result["risk_state"]] += 1

                total_duplicates += row["_duplicate_count"] - 1

        TEMP_FILE.replace(OUTPUT_FILE)

    except Exception as error:
        print()
        print("ERROR WHILE PROCESSING NEWS:")
        print(type(error).__name__, str(error))
        print("Output was not finalized.")

        if TEMP_FILE.exists():
            try:
                TEMP_FILE.unlink()
            except OSError:
                print("WARNING: Temporary file could not be removed.")

        return 1

    print()
    print("--- INPUT AND DEDUPLICATION ---")
    print("Input records:", len(rows))
    print("Unique publication groups:", len(grouped_rows))
    print("Repeated feed records consolidated:", total_duplicates)

    for label, counter in (
        ("CATEGORY COUNTS", category_counts),
        ("SCOPE COUNTS", scope_counts),
        ("CLASSIFICATION STATUS", status_counts),
        ("OPERATIONAL RELEVANCE", operational_counts),
        ("RISK STATES", risk_counts),
    ):
        print()
        print("---", label, "---")
        for key, count in sorted(counter.items()):
            print(f"{key}: {count}")

    print()
    print("Output:", OUTPUT_FILE)
    print("Classifier version:", VERSION)
    print("Risk state: UNKNOWN for all records")
    print("Execution mode: ANALYSIS ONLY")
    print("Input file was not modified.")
    print("Previous classifier outputs were not modified.")
    print("No orders were sent.")
    print()
    print("STATUS: NEWS CLASSIFICATION v0.5.4 COMPLETED")

    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(run_self_tests())

    sys.exit(process_news())