"""Public ISS / RSS input. Classification supplies flags, never a trading permit."""

from __future__ import annotations

import csv
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from Python import alpha_news_collect as rss

MSK = timezone(timedelta(hours=3))
ISS = "https://iss.moex.com/iss/sitenews.json?iss.meta=off"
# Each tuple denotes a set of affected share classes, not a historical code splice.
COMPANIES = {
    "AFKS": r"афк\s+[«\"]?систем",
    "AFLT": "аэрофлот",
    "ALRS": "алрос",
    "CHMF": "северстал",
    "FLOT": "совкомфлот",
    "GAZP": r"газпром(?!\s+нефт|банк)",
    "GMKN": r"норникел|норильск\w* никел",
    "HEAD": r"хедхантер|headhunter",
    "IRAO": r"интер\s*рао",
    "LKOH": "лукойл",
    "MAGN": r"ммк\b|магнитогорск\w* металлург",
    "MGNT": r"магнит(?:а|у|ом|е)?\b",
    "MOEX": r"мосбирж|московск\w+ бирж",
    "MTLR": "мечел",
    "MTSS": r"мтс\b",
    "NLMK": r"нлмк|новолипецк\w* металлург",
    "NVTK": "новатэк",
    "OZON": r"ozon\b|озон\b(?! фарм)",
    "PHOR": "фосагро",
    "PLZL": r"полюс(?:а|у|ом)?\b",
    "POSI": r"positive technologies|групп\w* позитив",
    "ROSN": "роснефт",
    "RUAL": "русал",
    "SBER SBERP": r"сбербанк|сбер(?:а|у|ом)?\b|сбермаркет|сберлизинг",
    "SIBN": r"газпром\s+нефт",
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
RULES = {
    "SANCTIONS": r"санкци|эмбарго|sdn\b|блокировк\w* актив",
    "GEOPOLITICS": r"военн\w* (?:действ|конфликт|положен)|геополит|мобилизац|боев\w* действ",
    "HALT": r"приостанов\w* (?:торг|операц)|прекращени\w* торг|делистинг|дефолт|банкротств",
    "REPORT": r"отчетност|мсфо|рсбу|чист\w+ прибыл|финансов\w+ результат",
    "CORPORATE": r"дивиденд|допэмисс|дроблени|консолидаци\w* акци|реорганизац|поглощени|выкуп\w* акци",
    "MACRO": r"ключев\w+ ставк|инфляци|изменени\w+ норматива|денежно-кредит|валютн\w+ ограничен",
    "REGULATOR": r"\bцб\b|\bбанк(?:а|ом|у)? россии|центробанк",
}
PATTERNS = {
    s: re.compile(r"\b(?:" + v + ")", re.IGNORECASE) for s, v in COMPANIES.items()
}
TICKERS = set(" ".join(COMPANIES).split())
TAG = re.compile(r"(?<!\w)\$?([A-Z][A-Z0-9]{1,7})(?!\w)|(?<!\w)\$(T)\b")
RULE_PATTERNS = {k: re.compile(v) for k, v in RULES.items()}


def classify(title):
    text = " ".join(title.lower().replace("ё", "е").split())
    symbols = {
        s
        for names, pattern in PATTERNS.items()
        if pattern.search(text)
        for s in names.split()
    }
    symbols.update((x or y) for x, y in TAG.findall(title) if (x or y) in TICKERS)
    flags = [k for k, p in RULE_PATTERNS.items() if p.search(text)]
    system = bool({"SANCTIONS", "GEOPOLITICS", "MACRO"} & set(flags))
    review = (
        bool(set(flags) & {"REPORT", "CORPORATE", "HALT"}) and not symbols
    ) or len(symbols) > 2
    if "облигац" in text and symbols:
        review = True
    return {
        "symbols": sorted(symbols),
        "sectors": [k for k, v in SECTORS.items() if symbols.intersection(v.split())],
        "flags": flags,
        "review": review,
        "system": system,
    }


def parse_iss(doc):
    """ISS column order is not stable. A missing block is a feed failure."""
    block = doc["sitenews"]
    cols = [c.lower() for c in block["columns"]]
    if not {"id", "title", "published_at"}.issubset(cols) or not block["data"]:
        raise ValueError("Missing ISS columns or empty feed")
    for values in block["data"]:
        row = dict(zip(cols, values, strict=True))
        at = datetime.fromisoformat(str(row["published_at"]).replace("Z", "+00:00"))  # noqa: FURB162
        if not at.tzinfo:
            at = at.replace(tzinfo=MSK)
        if row["id"] is None or not str(row["title"] or "").strip():
            raise ValueError("Invalid ISS item")
        yield str(row["id"]), row["title"], at


def fetch(item):
    source, url = item
    try:
        if not url.startswith("https://"):
            raise ValueError("Require HTTPS")
        with urlopen(url, timeout=8) as response:
            data = response.read(4_000_001)
        if len(data) > 4_000_000:
            raise ValueError("Feed too large")
        if source == "ISS":
            rows = list(parse_iss(json.loads(data.decode("utf-8-sig"))))
        else:
            root = ET.fromstring(data)
            rows = []
            for node in root.iter():
                if rss.local_name(node.tag) not in ("item", "entry"):
                    continue
                title = rss.child_text(node, ["title"])
                stamp = rss.parse_publication_date(
                    rss.child_text(node, ["pubDate", "published", "updated", "date"])
                )
                key = (
                    rss.child_text(node, ["guid", "id"])
                    or rss.extract_link(node)
                    or title + stamp.isoformat()
                )
                if not title:
                    raise ValueError("Missing headline")
                rows.append((key, title, stamp))
            if not rows:
                raise ValueError("Empty RSS")
        return source, rows, None
    except (
        OSError,
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        HTTPException,
        ET.ParseError,
        OverflowError,
    ) as e:
        return source, [], str(e)


def refresh(c, previous=None):
    feeds = {
        "ISS": ISS,
        "CBR": "https://www.cbr.ru/rss/RssNews",
        "CBR_PRESS": "https://www.cbr.ru/rss/RssPress",
    }
    feeds.update({f"ISSUER_{i}": url for i, url in enumerate(c["optional_issuer_rss"])})
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(fetch, feeds.items()))
    now = datetime.now(timezone.utc)  # noqa: UP017
    cache = {
        r["uid"]: r
        for r in (previous or {}).get("events", [])
        if r["expires"] > now.timestamp()
    }
    errors = {}
    count = {}
    for name, rows, err in answers:
        count[name] = len(rows)
        if err:
            errors[name] = err
        for key, title, dt in rows:
            if dt > now + timedelta(minutes=1):
                errors[name] = "Future news"
                continue
            expiry = (dt + timedelta(hours=24)).timestamp()
            if expiry <= now.timestamp():
                continue
            uid = hashlib.sha256(f"{name}|{key}|{title}".encode()).hexdigest()
            if uid not in cache:
                cache[uid] = {
                    "uid": uid,
                    "source": name,
                    "published": dt.timestamp(),
                    "received": now.timestamp(),
                    "expires": expiry,
                    "title": title,
                    **classify(title),
                }
    return {
        "asof": now.timestamp(),
        "errors": errors,
        "counts": count,
        "events": list(cache.values()),
    }


def archive(path: Path, folder: Path):
    """Diagnostics only. Do not infer time of receipt from publication in backtests."""
    import pandas as pd

    with ZipFile(path) as z:
        frame = pd.read_parquet(z.open("RussianFinancialNews/news_collection.parquet"))
    folder.mkdir(exist_ok=True, parents=True)
    counts = {"input": len(frame), "mapped": 0, "review": 0, "system": 0}
    examples = []
    rows = set()
    for day, title, body in frame[["date", "title", "body"]].itertuples(
        index=False, name=None
    ):
        if not isinstance(title, str) or title.strip().lower() in ("", "no title"):
            title = str(body)[:180]
        result = classify(title)
        counts["mapped"] += int(bool(result["symbols"]))
        for key in ("system", "review"):
            counts[key] += int(result[key])
        if result["review"] and len(examples) < 100:
            examples.append({"date": str(day), "headline": title[:180], **result})
        if not result["review"]:
            for symbol in result["symbols"]:
                for flag in set(result["flags"]) - {"REGULATOR"}:
                    rows.add((str(day), symbol, flag))
    with (folder / "events.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "symbol", "category"])
        w.writerows(sorted(rows))
    counts["symbol_days_categories"] = len(rows)
    counts["symbols"] = len({r[1] for r in rows})
    (folder / "counts.json").write_text(json.dumps(counts, indent=2))
    (folder / "review.json").write_text(
        json.dumps(examples, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return counts
