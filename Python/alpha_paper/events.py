"""Article interpretation. No trading permissions or order submission."""

from __future__ import annotations

import html
import re
import unicodedata

from .tone import infer

# Each tuple denotes a set of affected share classes, not a historical code splice.
COMPANIES = {
    "AFKS": r"афк\s+[«\"]?систем",
    "AFLT": "аэрофлот",
    "ALRS": "алрос",
    "CHMF": "северстал",
    "FLOT": "совкомфлот",
    "GAZP": r"газпром(?![ -]*нефт|банк|[ -]банк)",
    "GMKN": r"норникел|норильск\w* никел",
    "HEAD": r"хедхантер|headhunter",
    "IRAO": r"интер\s*рао",
    "LKOH": "лукойл",
    "MAGN": r"ммк\b|магнитогорск\w* металлург",
    "MGNT": r"магнит(?:а|у|ом|е)?\b",
    "MOEX": r"мосбирж|московск\w+ бирж",
    "MTLR": "мечел",
    "MTSS": r"мтс\b(?![ -]банк)",
    "NLMK": r"нлмк|новолипецк\w* металлург",
    "NVTK": "новатэк",
    "OZON": r"(?:ozon|озон)\b(?![ -]+(?:фарм|pharm))",
    "PHOR": "фосагро",
    "PLZL": r"полюс(?:а|у|ом)?\b",
    "POSI": r"positive technologies|групп\w* позитив",
    "ROSN": r"роснефт(?!егаз)",
    "RUAL": "русал",
    "SBER SBERP": r"сбербанк|sberbank|сбер(?:а|у|ом)?\b|сбермаркет|сберлизинг",
    "SIBN": r"газпром[ -]*нефт",
    "SMLT": r"(?:гк|групп\w*)\s+[«\"]?самолет",
    "SNGS SNGSP": "сургутнефтегаз",
    "SPBE": r"спб[ -]бирж",
    "SVCB": "совкомбанк",
    "T": r"тинькофф|т-банк|т-технолог",
    "TATN TATNP": "татнефт",
    "TRNFP": "транснефт",
    "VKCO": r"вконтакте|vk\b",
    "VTBR": r"втб\b",
    "X5": r"пятерочк|перекресток|x5\b",
    "YDEX": r"яндекс|yandex",
}
SECTORS = {
    "BANKS": "SBER SBERP VTBR T SVCB",
    "ENERGY": "GAZP LKOH ROSN SIBN SNGS SNGSP TATN TATNP NVTK TRNFP",
    "METALS": "GMKN MAGN NLMK CHMF RUAL MTLR PLZL",
    "IT": "YDEX VKCO POSI HEAD",
    "RETAIL": "X5 MGNT OZON",
}

# Verified static MOEX descriptions for the 35 matched equity codes only.
ISINS = {
    "RU000A0DQZE3": "AFKS",
    "RU0009062285": "AFLT",
    "RU0007252813": "ALRS",
    "RU0009046510": "CHMF",
    "RU000A0JXNU8": "FLOT",
    "RU0007661625": "GAZP",
    "RU0007288411": "GMKN",
    "RU000A0JPNM1": "IRAO",
    "RU0009024277": "LKOH",
    "RU0009084396": "MAGN",
    "RU000A0JKQU8": "MGNT",
    "RU000A0JR4A1": "MOEX",
    "RU000A0DKXV5": "MTLR",
    "RU0007775219": "MTSS",
    "RU0009046452": "NLMK",
    "RU000A0DKVS5": "NVTK",
    "RU000A10CW95": "OZON",
    "RU000A0JRKT8": "PHOR",
    "RU000A0JNAA8": "PLZL",
    "RU000A103X66": "POSI",
    "RU000A0J2Q06": "ROSN",
    "RU000A1025V3": "RUAL",
    "RU0009029540": "SBER",
    "RU0009029557": "SBERP",
    "RU0009062467": "SIBN",
    "RU000A0ZZG02": "SMLT",
    "RU0008926258": "SNGS",
    "RU0009029524": "SNGSP",
    "RU000A0JQ9P9": "SPBE",
    "RU000A0ZZAC4": "SVCB",
    "RU0009033591": "TATN",
    "RU0006944147": "TATNP",
    "RU0009091573": "TRNFP",
    "RU000A106YF0": "VKCO",
    "RU000A0JP5V6": "VTBR",
}

TICKERS = set(" ".join(COMPANIES).split())
PATTERNS = {s: re.compile(r"\b(?:" + v + ")") for s, v in COMPANIES.items()}
TAG = re.compile(r"(?<!\w)\$?([A-Z][A-Z0-9]{1,7})(?!\w)|(?<!\w)\$(T)\b")
ISIN = re.compile(r"(?<!\w)[A-Z]{2}[A-Z0-9]{9}[0-9](?!\w)")
RULES = {
    "SANCTIONS": r"санкци|эмбарго|\bsdn\b|\bofac\b|замороз\w* актив|блокировк\w* актив|sanctions?|экспортн\w+ запрет",
    "GEOPOLITICS": r"военн\w* (?:действ|конфликт|положен)|геополит|мобилизаци|боев\w* действ|ракетн\w* удар|прекращени\w* огня",
    "HALT": r"(?:приостанов|останов|прекра[тщ]|замороз|отмен)\w*(?: [а-я-]+){0,3} торг(?:и|ов|ами|ах)\b|\bторги\b.{0,45}(?:приостанов|останов|прекращ)|делистинг|trading halt|исключен\w* ценн\w* бумаг из списка",
    "RESUME": r"возобнов\w*(?: [а-я-]+){0,2} торг|торги.{0,30}возобнов|сняти\w* ограничен",
    "DISTRESS": r"дефолт|банкротств|отзыв\w* лиценз|отозвал\w* лицензи|невыплат\w* купон|не исполнил\w* обязательств|угроз\w* неплатеж",
    "REPORT": r"отчетност|мсфо|рсбу|чист\w+ (?:прибыл|убыт)|финансов\w+ результат|выручк|ebitda|квартальн\w+ отчет|net (?:profit|loss)",
    "CORPORATE": r"дивиденд|допэмисс|дополнительн\w+ эмисси|дроблени|консолидаци\w* акци|реорганизац|поглощени|выкуп\w* акци|байбэк|buyback|редомицил|dividend",
    "MACRO": r"ключев\w+ ставк|инфляци|изменени\w+ норматива|денежно-кредит|валютн\w+ ограничен|ставк\w* цб|ставк\w* банк\w* россии|key rate",
    "REGULATOR": r"\bцб(?:р| рф)?\b|\bбанк(?:а|ом|у)? россии|центробанк",
    "OPERATIONS": r"авари[яию]|пожар\w* на|приостанов\w* (?:производств|добыч|работу завод)|кибератак|утечк\w+ данных|атака на нпз|техническ\w+ сбой|взрыв на",
    "PLACEMENT": r"\b(?:ipo|spo)\b|размещени\w+ акци|обмен\w* акци",
    "MARGIN": r"риск-параметр|ставок риска|дискретн\w+ аукцион|лимит\w* концентраци",
}
RULE_PATTERNS = {k: re.compile(v) for k, v in RULES.items()}
BOND = re.compile(r"облигац|евробонд|\bофз\b|купонн\w+ доход|биржев\w+ бонд")
SHARE = re.compile(r"\bакци(?:и|й|ями|я|ям|ях|ю)\b|обыкновенн\w* бездокументарн")
HEDGE = re.compile(
    r"\bесли\b|возможност\w* (?:снятия|отмены|введения)|допустил|намерен|могут|по слухам|возможно\b|\bможет\b|обсужда\w*|предложил|вероятно|источник\w*[: ]|не исключа|планирует|ожида\w*|прогноз|рассмотрит|рекомендовал"
)
DENIAL = re.compile(
    r"отказал\w* (?:снять|отмен|смягч|ослаб)|опроверг|отрица\w*|не подтвердил|не планирует|не (?:введ|буд(?:ет|ут) ввод|собирается|ввод|намерен)|не будут (?:приостанов|останов)|не приостан|не останов|не прекрат|санкци\w* не (?:действуют|введены)"
)
EASING = re.compile(
    r"(?:сня|сним|отмен|смягч|ослаб)\w*(?: [а-я]+){0,3} санкци|санкци\w* (?:сня|отмен)|исключ\w* из санкцион"
)
DIRECTION_DOWN = re.compile(
    r"(?:не (?:платить|выплачивать|выплатит|будет платить)|отказ\w* от|отмен\w*)[^.]{0,40}дивиденд|дивиденд\w* (?:не |отмен)|(?:прибыл|выручк)\w*.{0,35}(?:снизил|сократил|упал)|(?:снижени|падени)\w* (?:чист\w+ )?(?:прибыл|выручк)|убыток (?:увелич|вырос)"
)
DIRECTION_UP = re.compile(
    r"(?:прибыл|выручк)\w*.{0,35}(?:вырос|увелич|подня)|рост\w* (?:чист\w+ )?(?:прибыл|выручк)|убыток (?:сократ|сниз)"
)
POLICY = re.compile(
    r"повыс\w*|подня\w*|сниз\w*|пониз\w*|сохран\w*|установил|изменил\w*|оставил\w*|решени\w* по"
)
# Keep the earlier risk envelope during forward validation. A legacy match
# alone is evidence for review only, never a claim that measures took effect.
_V141_SANCTION_RISK = re.compile(
    r"(?:нов\w+|вве[лсд]\w*|принял\w*|расшир\w*|ввод\w*|утверд\w*|налож\w*|подпал\w*|попал\w*|включ\w*|продл\w*|объявил\w*)(?: [а-яa-z0-9-]+){0,4} (?:санкци|эмбарго|sdn)|(?:санкци|эмбарго)\w* (?:введен|вступил|распростран)|заблокир\w* актив|замороз\w* актив"
)
SANCTION_ACTION = re.compile(
    r"\b(?:нов(?:ые|ая|ый|ое|ых|ым|ыми|ого|ую|ой)|ввел[аио]?|ввод(?:ит|ят|им|ятся|ится)|"
    r"введен(?:ы|а|о)?|принял\w*|расшир\w*|утверд\w*|налож\w*|подпал\w*|попал\w*|"
    r"включ\w*|продл\w*|объявил\w*|возобновил\w*)\b(?: [а-яa-z0-9-]+){0,4} (?:санкци|эмбарго|sdn)|"
    r"\b(?:санкции|эмбарго) (?:против|в отношении) (?:[а-яa-z0-9-]+ ){1,4}(?:введены|введено|вступили в силу)\b|"
    r"\b(?:санкци|эмбарго)\w* (?:введен|вступил|распростран)|\b(?:заблокир|замороз)\w* актив"
)
UNCHANGED_SCHEDULE = re.compile(
    r"\b(?:сохранил[аои]?|подтвердил[аои]?|оставил[аои]? без изменени[яй]) "
    r"(?:(?:планов|прежн|первоначальн|объявленн|намеченн)\w* ){0,2}"
    r"(?:срок\w*|дат[ыу]|график) (?:введения|вступления в силу|начала действия) "
    r"(?:новых )?(?:санкци\w*|эмбарго)\b"
)
GEO_ACTION = re.compile(
    r"ракетн\w* удар|объяв\w* (?:частичн\w+ )?мобилизац|введ\w* военн\w+ положен|начал\w* военн\w+ действ|наруш\w* режим\w* прекращения огня"
)
KEY_RATE = re.compile(
    r"(?:цб(?: рф)?|банк россии|центробанк).{0,55}(?:повысил|повышает|поднял|снизил|снижает|понизил|сохранил|сохраняет|установил|изменил|оставил|принял решение).{0,38}ключев\w+ ставк|ключев\w+ ставк\w*.{0,22}(?:повышен|снижен|сохранен|оставлен)"
)
SYSTEM_HALT = re.compile(
    r"(?:мосбиржа|московская биржа) (?:останов|приостанов)\w* (?:все )?торги(?:[.!]|$| на всех рынках)|на (?:всех рынках|фондовом рынке|всех площадках)|всеми (?:бумагами|акциями)|сбой (?:на )?(?:мосбирж|московск\w+ бирж)|торги на (?:мосбирж|московск\w+ бирж) (?:останов|приостанов)"
)
RISK_HINT = re.compile(
    r"огранич\w* торг|недоступ\w* торг|(?:разрыв|срыв)\w* расчет|замороз\w* счет|аннулиров\w* лицензи|ликвидаци\w* компан|форс-мажор|внепланов\w+ заседан"
)
HTML_TAG = re.compile(r"<[^>]{1,2048}>")
DASH = str.maketrans({k: "-" for k in "‐‑‒–—−"})


def clean(text):
    if not isinstance(text, str):
        raise TypeError("Text required")
    s = html.unescape(HTML_TAG.sub(" ", text[:30000])).translate(DASH)
    s = unicodedata.normalize("NFKC", s).replace("\u200b", "").replace("\ufeff", "")
    return " ".join(s.split())


def entities(raw, low, official=False):
    found = {
        s
        for names, pattern in PATTERNS.items()
        if pattern.search(low)
        for s in names.split()
    }
    explicit = {(x or y) for x, y in TAG.findall(raw) if (x or y) in TICKERS | {"SBMM"}}
    # MOEX as venue in rulebooks, index updates and opening notices is not the issuer.
    if official or re.search(  # noqa: SIM102
        r"индекс\w* (?:мосбирж|московск)|(?:на|с) (?:мосбирж|московск\w* бирж)|торг|делистинг",
        low,
    ):
        if not re.search(
            r"(?:акци\w*|дивиденд\w*|прибыл\w*) (?:пао )?(?:мосбирж|московск\w* бирж)|мосбирж\w* (?:отчитал|заработал)",
            low,
        ):
            found.discard("MOEX")
            if "MOEX" in explicit and not re.search(
                r"\$MOEX\b|торговый код\s*:?\s*MOEX\b", raw, re.IGNORECASE
            ):
                explicit.discard("MOEX")
    if (
        "SPBE" in found
        and re.search(r"торг|делистинг|(?:на|с) спб[ -]бирж", low)
        and not re.search(r"акци\w* (?:пао )?спб[ -]бирж", low)
    ):
        found.discard("SPBE")
    for sym in ("SBER", "SNGS", "TATN"):
        if explicit & {sym, sym + "P"}:
            found.difference_update((sym, sym + "P"))
    if "OZON" in explicit and re.search(r"ozon[ -](?:pharm|фарм)", low):
        explicit.discard("OZON")
    return found | explicit


def classify(title, body="", source="MANUAL", *, use_model=True):
    title = clean(title)
    if not title:
        raise ValueError("Empty headline")
    official = source in ("ISS", "moex")
    body = clean(body)[: 10000 if official else 1200]
    short = title.lower().replace("ё", "е")
    raw = title + " " + body
    low = raw.lower().replace("ё", "е")
    ids = set(ISIN.findall(raw.upper()))
    precise = {ISINS[i] for i in ids if i in ISINS}
    words = entities(title, short, official)
    # Restrict generic bodies to the lead. ISS often puts the instrument only in the table.
    if not words or official:
        words.update(
            entities(
                raw if official else raw[:620], low if official else low[:620], official
            )
        )
    symbols = precise if precise and official else words | precise
    focus = low[:750]
    # In a long exchange notice, the issuer table may appear well after its lead.
    # A passing reference in an interview must not trigger an instrument halt.
    if official and (
        RULE_PATTERNS["HALT"].search(short) or "ценными бумагами" in short
    ):
        focus = low
    flags = [k for k, p in RULE_PATTERNS.items() if p.search(focus)]
    tags = set(flags)
    bond = bool(BOND.search(focus)) and not (SHARE.search(focus) or precise)
    if "SBMM" in symbols and "паи" in focus:
        bond = False
    if BOND.search(short) and not SHARE.search(short) and not precise:
        bond = True
    # Determine the event claim separately from tone and market impact.
    claim = (
        short if any(p.search(short) for p in RULE_PATTERNS.values()) else focus[:380]
    )
    status = (
        "DENIED"
        if DENIAL.search(claim)
        else "EASING"
        if EASING.search(claim) and not HEDGE.search(claim)
        else "POSSIBLE"
        if HEDGE.search(claim)
        else "REPORTED"
    )
    down, up = bool(DIRECTION_DOWN.search(claim)), bool(DIRECTION_UP.search(claim))
    direction = (
        "MIXED"
        if up and down
        else "IMPROVEMENT"
        if up
        else "DETERIORATION"
        if down
        else "UNSPECIFIED"
    )
    if (
        "HALT" in tags
        and not RULE_PATTERNS["HALT"].search(short)
        and not official
        and not RULE_PATTERNS["HALT"].search(focus[:240])
    ):
        tags.discard("HALT")
        flags.remove("HALT")
    hard = bool(tags & {"HALT", "DISTRESS", "SANCTIONS", "GEOPOLITICS", "OPERATIONS"})
    macro = bool(
        "MACRO" in tags
        and KEY_RATE.search(claim)
        and "REGULATOR" in tags
        and status == "REPORTED"
    )
    broad = re.search(r"росси|\bрф\b|москв|украин|нато|российск", claim) or symbols
    # A date in the headline does not establish that sanctions just took effect.
    # Do not reclassify the rest of a mixed headline as a timetable update.
    schedule = "SANCTIONS" in tags and UNCHANGED_SCHEDULE.search(claim)
    direct = "SANCTIONS" in tags and SANCTION_ACTION.search(
        UNCHANGED_SCHEDULE.sub(" ", claim) if schedule else claim
    )
    legacy_risk = "SANCTIONS" in tags and _V141_SANCTION_RISK.search(claim)
    market_event = bool(
        direct
        or schedule
        or legacy_risk
        or ("GEOPOLITICS" in tags and GEO_ACTION.search(claim))
    )
    if re.search(r"против [^.]{0,60}из-за россии", claim) and not symbols:
        market_event = False
    scope_halt = bool(
        SYSTEM_HALT.search(claim)
        and "HALT" in tags
        and status == "REPORTED"
        and not bond
    )
    if (
        "HALT" in tags
        and not symbols
        and not bond
        and status == "REPORTED"
        and official
        and not ids
        and not re.search(r"облигац|паи|депозитарн|фьючерс|опцион", focus)
    ):
        scope_halt = True
    system = bool(
        (market_event and status == "REPORTED" and broad)
        or macro
        or scope_halt
        or ("OPERATIONS" in tags and SYSTEM_HALT.search(claim) and status == "REPORTED")
    )
    if (
        "HALT" in tags
        and not symbols
        and not bond
        and status == "REPORTED"
        and (official or "мосбирж" in claim or "московск" in claim)
    ):
        system = True
    reasons = []
    if status == "REPORTED" and (schedule or legacy_risk) and not direct:
        reasons.append("SANCTION_SCHEDULE" if schedule else "VERIFY_SANCTIONS")
    if not flags and RISK_HINT.search(focus):
        reasons.append("UNRESOLVED_RISK")
    if len(symbols) > 2:
        reasons.append("MULTIPLE_ISSUERS")
    if (
        tags - {"REGULATOR", "MACRO", "GEOPOLITICS", "SANCTIONS", "MARGIN"}
        and not symbols
        and not bond
    ):
        reasons.append("NO_ISSUER")
    if status != "REPORTED" and tags & {
        "HALT",
        "DISTRESS",
        "SANCTIONS",
        "GEOPOLITICS",
        "RESUME",
    }:
        reasons.append("VERIFY_CLAIM")
    if bond and symbols:
        reasons.append("DEBT_CONTEXT")
    if direction == "MIXED":
        reasons.append("CONFLICTING_METRICS")
    if "RESUME" in tags:
        reasons.append("VERIFY_RESUMPTION")
    if "MACRO" in tags and not macro and POLICY.search(claim):
        reasons.append("VERIFY_MACRO")
    if hard and not symbols and not system and not bond:
        reasons.append("UNKNOWN_SCOPE")
    if bond and not (tags & {"DISTRESS", "SANCTIONS", "GEOPOLITICS"}) and not system:
        symbols_for_risk = []
    else:
        symbols_for_risk = (
            sorted(symbols) if (tags - {"REGULATOR", "MACRO"} or reasons) else []
        )
    action = (
        "MARKET_CAUTION"
        if system
        else "BLOCK_INSTRUMENT"
        if (symbols_for_risk and "HALT" in tags and status == "REPORTED")
        else "BLOCK_ENTRY"
        if symbols_for_risk
        else "REVIEW"
        if reasons
        else "MONITOR"
    )
    if not system and not bond and not symbols and ("UNRESOLVED_RISK" in reasons):
        action = "MARKET_CAUTION"
        system = True
    model = infer(title + " " + body[:700]) if use_model else {}
    return {
        "symbols": sorted(symbols),
        "sectors": [k for k, v in SECTORS.items() if symbols.intersection(v.split())],
        "flags": flags,
        "review": bool(reasons),
        "review_reasons": sorted(set(reasons)),
        "system": system,
        "market_halt": scope_halt,
        "halt_symbols": symbols_for_risk
        if "HALT" in tags and status == "REPORTED" and not bond
        else [],
        "claim": status,
        "fundamentals": direction,
        "instrument": "DEBT" if bond else "EQUITY" if symbols else "UNKNOWN",
        "risk_symbols": symbols_for_risk,
        "action": action,
        "identified_isins": sorted(i for i in ids if i in ISINS),
        **model,
    }
