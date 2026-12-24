"""Public ISS / RSS input. Classification supplies flags, never a trading permit."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import ssl
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from Python import alpha_news_collect as rss

from . import transport
from .events import SYSTEM_HALT, TICKERS, classify, clean

__all__ = [
    "MSK",
    "TICKERS",
    "archive",
    "classify",
    "effects",
    "fetch",
    "parse_iss",
    "refresh",
]

MSK = timezone(timedelta(hours=3))
ISS = "https://iss.moex.com/iss/sitenews.json?iss.meta=off"

REQUIRED = {
    "ISS": ISS,
    "CBR": "https://www.cbr.ru/rss/RssNews",
    "CBR_PRESS": "https://www.cbr.ru/rss/RssPress",
}
MEDIA = {
    "INTERFAX": "https://www.interfax.ru/rss.asp",
    "RBC": "https://rssexport.rbc.ru/rbcnews/news/30/full.rss",
    "PRIME": "https://1prime.ru/export/rss2/index.xml",
    "FINAM": "https://www.finam.ru/analysis/conews/rsspoint/",
}
MAX_AGE = {"CBR_PRESS": 336, "CBR": 168, "ISS": 168}
DETAIL = re.compile(
    "приостанов|прекращен|возобнов|делистинг|дискретн|ограничен.*торг|изменени.*режим|исключен.*списк|недоступн.*торг|сбой",
    re.IGNORECASE,
)
FAILURES = (
    OSError,
    ValueError,
    TypeError,
    IndexError,
    KeyError,
    HTTPException,
    ET.ParseError,
    OverflowError,
    AttributeError,
    LookupError,
)


def iss_items(doc):
    block = doc["sitenews"]
    cols = [c.lower() for c in block["columns"]]
    if (
        not {"id", "title", "published_at"}.issubset(cols)
        or len(cols) != len(set(cols))
        or not block["data"]
    ):
        raise ValueError("Invalid ISS columns or empty feed")
    for values in block["data"]:
        row = dict(zip(cols, values, strict=True))
        stamp = str(row["published_at"])
        if len(stamp) < 16:
            raise ValueError("Missing ISS time")
        at = datetime.fromisoformat(stamp.replace("Z", "+00:00"))  # noqa: FURB162
        if not at.tzinfo:
            at = at.replace(tzinfo=MSK)
        key = str(row["id"])
        title = clean(row["title"])
        if not re.fullmatch("[0-9]{1,14}", key) or not title:
            raise ValueError("Invalid ISS item")
        yield key, title, at, clean(row.get("body") or row.get("text") or "")


def parse_iss(doc):
    for key, title, at, _ in iss_items(doc):
        yield key, title, at


def windows_context():
    """Optional native certificate-chain building on Windows. Never disable validation."""
    if sys.platform != "win32":
        return None
    try:
        import truststore
    except ImportError:
        return None
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def retry_delay(header, now):
    """Respect both HTTP-date and delta-seconds from the origin server."""
    try:
        seconds = (
            float(header)
            if header.isdecimal()
            else parsedate_to_datetime(header).timestamp() - now
        )
        return min(86400, max(0, math.ceil(seconds)))
    except (ValueError, TypeError, AttributeError, OverflowError, OSError):
        return 0


def download(url):
    return transport.read(url, python_download)


def python_download(url):
    if not url.startswith("https://"):
        raise ValueError("Require HTTPS")
    context = None
    for attempt in range(2):
        try:
            with urlopen(
                Request(
                    url,
                    headers={
                        "User-Agent": transport.AGENT,
                        "Cache-Control": "no-cache",
                    },
                ),
                timeout=8 if url == ISS else 10 if "/candles.json?" in url else 5,
                context=context,
            ) as response:
                if not response.geturl().startswith("https://"):
                    raise ValueError("Insecure redirect")
                if getattr(response, "status", 200) != 200:
                    raise ValueError("Incomplete HTTP response")
                data = response.read(transport.LIMIT + 1)
            if len(data) > transport.LIMIT:
                raise ValueError("Feed too large")
            return data
        except (OSError, HTTPException) as exc:
            cause = getattr(exc, "reason", exc)
            if isinstance(cause, ssl.SSLCertVerificationError):
                if not attempt and getattr(cause, "verify_code", None) in (2, 20, 21):
                    context = windows_context()
                    if context is not None:
                        continue
                raise ValueError(
                    "TLS_CERTIFICATE · сертификат не подтверждён, источник пропущен"
                ) from exc
            # Network retries belong to the per-source scheduler. Retrying
            # immediately would also ignore an HTTP 429/503 Retry-After.
            raise
    raise OSError("Unavailable")


def rss_items(data):
    if (
        b"<!DOCTYPE" in data.replace(b"\0", b"").upper()
        or b"<!ENTITY" in data.replace(b"\0", b"").upper()
    ):
        raise ValueError("Unsafe XML declaration")
    root = ET.fromstring(data)
    for node in root.iter():
        if rss.local_name(node.tag) not in ("item", "entry"):
            continue
        title = clean(rss.child_text(node, ["title"]))
        stamp = rss.parse_publication_date(
            rss.child_text(node, ["pubDate", "published", "updated", "date"])
        )
        key = (
            rss.child_text(node, ["guid", "id"])
            or rss.extract_link(node)
            or title + stamp.isoformat()
        )
        body = clean(
            rss.child_text(
                node, ["description", "summary", "content", "encoded", "full-text"]
            )
        )
        if not title:
            raise ValueError("Missing headline")
        yield key, title, stamp, body


# Only these instrument headers lack any assertion of a market-wide halt.
# A failed download still freezes PAPER until a matching full card arrives.
GENERIC_NOTICES = {
    "о приостановке торгов ценными бумагами",
    "об исключении ценных бумаг из списка ценных бумаг, допущенных к торгам, и о прекращении торгов ценными бумагами",
}


class DetailError(ValueError):
    """Safe code for the local connectivity report."""


def detail_text(doc, key, title):
    """Accept exactly one matching ISS document, never a list or another article."""
    if not isinstance(doc, dict):
        raise DetailError("FORMAT")
    candidates = []
    for block_name in ("sitenews", "content", "news"):
        if block_name not in doc:
            continue
        block = doc[block_name]
        columns = [x.lower() for x in block["columns"]]
        if len(columns) != len(set(columns)) or len(block["data"]) != 1:
            raise DetailError("ROWS")
        row = dict(zip(columns, block["data"][0], strict=True))
        if not any(field in row for field in ("id", "news_id")):
            raise DetailError("NO_ID")
        if any(str(row[k]) != key for k in ("id", "news_id") if k in row):
            raise DetailError("ID_MISMATCH")
        if row.get("title") and clean(row["title"]).casefold() != title.casefold():
            raise DetailError("TITLE_MISMATCH")
        for field in ("body", "text", "content"):
            if row.get(field):
                if len(row[field]) > 30000:
                    raise DetailError("TRUNCATED")
                text = clean(row[field])
                if text and text.casefold() != title.casefold():
                    candidates.append(text)
    if not candidates:
        raise DetailError(
            "EMPTY_BODY"
            if any(k in doc for k in ("sitenews", "content", "news"))
            else "BLOCK"
        )
    if len(set(candidates)) != 1:
        raise DetailError("AMBIGUOUS")
    return candidates[0]


def fetch_detail(key, title):
    if not re.fullmatch("[0-9]{1,14}", key):
        raise DetailError("ID")
    base = f"https://iss.moex.com/iss/sitenews/{key}.json"
    try:
        return detail_text(json.loads(download(base + "?iss.meta=off")), key, title)
    except DetailError as exc:
        if str(exc) not in {"EMPTY_BODY", "BLOCK", "NO_ID", "ROWS"}:
            raise
    # A schema-only retry at the canonical endpoint. Do not repeat network
    # failures, rate limits, identity conflicts, or TLS errors here.
    return detail_text(json.loads(download(base)), key, title)


def fetch(item, *, backoff=None):
    source, url = item
    rows = []
    try:
        data = download(url)
        if source == "ISS":
            limit = 8
            failures = []
            for key, title, at, body in iss_items(json.loads(data.decode("utf-8-sig"))):
                if (
                    not body
                    and DETAIL.search(title)
                    and 0 <= (datetime.now(MSK) - at).total_seconds() < 86400
                ):
                    try:
                        if limit <= 0:
                            raise DetailError("LIMIT")
                        limit -= 1
                        body = fetch_detail(key, title)
                    except HTTPError as exc:
                        # Keep the still-useful heading, but stop ordering details
                        # if the origin is throttling or unavailable.
                        if exc.code in (429, 503) or (exc.headers or {}).get(
                            "Retry-After"
                        ):
                            rows.append((key, title, at, body))
                            raise
                        exc.close()
                        failures.append(f"{key}=HTTP_{exc.code}")
                    except FAILURES as exc:
                        code = (
                            str(exc)
                            if isinstance(exc, DetailError)
                            else transport.failure(exc)
                        )
                        if code == "ERROR":
                            code = (
                                "FORMAT"
                                if isinstance(
                                    exc,
                                    (
                                        ValueError,
                                        TypeError,
                                        KeyError,
                                        AttributeError,
                                        IndexError,
                                    ),
                                )
                                else "READ"
                            )
                        failures.append(f"{key}={code}")
                rows.append((key, title, at, body))
            if failures:
                return (
                    source,
                    rows,
                    f"ISS details unavailable ({len(failures)}) "
                    + " ".join(failures[:8]),
                )
        else:
            rows.extend(rss_items(data))
        if not rows:
            raise ValueError("Empty feed")
        return source, rows, None
    except HTTPError as exc:
        if backoff is not None:
            backoff["seconds"] = max(
                90 if exc.code == 429 else 0,
                retry_delay((exc.headers or {}).get("Retry-After", ""), time.time()),
            )
        exc.close()
        return source, rows, f"HTTP {exc.code}"
    except FAILURES as exc:
        return source, rows, str(exc)[:200] or type(exc).__name__


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def read_cache(path):
    if not path.exists():
        return None
    try:
        feed = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(feed["events"], list):
            raise TypeError("Invalid events")
        for r in feed["events"]:
            if (
                not all(
                    math.isfinite(r[k]) for k in ("received", "published", "expires")
                )
                or not isinstance(r["uid"], str)
                or not isinstance(r["system"], bool)
                or not isinstance(r["review"], bool)
                or not isinstance(r["symbols"], list)
                or not isinstance(r.get("risk_symbols", []), list)
                or not isinstance(r.get("flags"), list)
                or (
                    "story" in r
                    and not all(
                        isinstance(r[k], str)
                        for k in ("story", "source", "tone", "action")
                    )
                )
            ):
                raise ValueError("Invalid cache")
        return feed
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        AttributeError,
    ) as exc:
        # Keep the error visible until a successful full poll has replaced the cache.
        print("Unreadable news cache", str(exc), flush=True)
        return {"events": [], "invalid_cache": True}


def expiration(dt, result):
    expiry = dt + timedelta(days=1)
    if result.get("halt_symbols") or result["market_halt"]:
        # Do not let a resume headline or a weekend clear a suspension.
        # Release requires verification of resumption by an operator.
        return datetime(2099, 1, 1, tzinfo=MSK).timestamp()
    return expiry.timestamp()


def combine(answers, previous, now):
    stamp = now.timestamp()
    cache = {
        r["uid"]: r for r in (previous or {}).get("events", []) if r["expires"] > stamp
    }
    errors, warnings, count, health = {}, {}, {}, {}
    completed = {}
    for name, rows, err in answers:
        count[name] = len(rows)
        age = None
        good = []
        for key, title, dt, body in rows:
            if dt > now:
                err = "Future news"
                continue
            lag = (now - dt).total_seconds()
            age = lag if age is None else min(age, lag)
            if lag >= 86400:
                continue
            # A correction with a changed body is separate evidence. Exact repeats
            # preserve the first observed timestamp even after a process restart.
            keytext = (
                dt.astimezone(MSK).date().isoformat()
                + "|"
                + title.casefold().replace("ё", "е")
            )
            story = digest(keytext)
            uid = digest(name + "|" + key + "|" + story + "|" + body)
            if uid not in cache:
                result = classify(title, body, name)
                if name == "ISS" and re.fullmatch("[0-9]{1,14}", key):
                    result["iss_id"] = key
                    if (
                        body
                        and title.lower().rstrip(".") in GENERIC_NOTICES
                        and (
                            len(body) > 10000
                            or SYSTEM_HALT.search(body.lower())
                            or (
                                result["instrument"] == "DEBT"
                                and re.search(
                                    r"\b(?:sbmm|паи|па[яе]ми|паев|расписк\w*|акции|акциями|etf|бпиф\w*)\b",
                                    body.lower().replace("ё", "е"),
                                )
                            )
                        )
                    ):
                        # A bond mention cannot settle a mixed or truncated notice.
                        result.update(
                            market_halt=True,
                            system=True,
                            review=True,
                            action="MARKET_CAUTION",
                            instrument="UNKNOWN",
                        )
                        result["review_reasons"].append("ISS_SCOPE_UNCLEAR")
                    if not body and title.lower().rstrip(".") in GENERIC_NOTICES:
                        result["pending_detail"] = True
                        result["review_reasons"].append("ISS_DETAIL_PENDING")
                cache[uid] = {
                    "uid": uid,
                    "story": story,
                    "source": name,
                    "published": dt.timestamp(),
                    "received": stamp,
                    "expires": expiration(dt, result),
                    "title": title[:400],
                    "has_body": bool(body),
                    **result,
                }
            if (
                name == "ISS"
                and not err
                and body
                and title.lower().rstrip(".") in GENERIC_NOTICES
            ):
                pending = digest("ISS|" + key + "|" + story + "|")
                completed[pending] = uid
            good.append(uid)
        if not err and (age is None or age > MAX_AGE.get(name, 36) * 3600):
            err = "Stale feed"
        if err:
            (warnings if name in MEDIA else errors)[name] = err
        health[name] = {
            "age_hours": round(age / 3600, 2) if age is not None else None,
            "active": len(set(good)),
            "error": err,
        }
    if (previous or {}).get("invalid_cache"):
        errors["CACHE"] = "Invalid cache. Wait for a fresh poll"
    for name in REQUIRED.keys() - count.keys():
        errors[name] = "Missing source"
    if not any(k in health and not health[k]["error"] for k in MEDIA):
        errors["MEDIA"] = "No fresh independent source"
    return {
        "version": 137,
        "completed_details": completed,
        "asof": stamp,
        "errors": errors,
        "warnings": warnings,
        "counts": count,
        "health": health,
        "events": list(cache.values()),
        "stories": len({r.get("story", r["uid"]) for r in cache.values()}),
    }


def endpoints(c):
    return {
        **REQUIRED,
        **MEDIA,
        **{f"ISSUER_{i}": url for i, url in enumerate(c["optional_issuer_rss"])},
    }


def refresh(c, previous=None):
    """One diagnostic sample. Does not modify the background scheduler."""
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(fetch, endpoints(c).items()))
    return combine(answers, previous, datetime.now(MSK))


def effects(news, now):
    blocked, halted = set(), set()
    market = global_halt = False
    for item in (news or {}).get("events", []):
        if max(item["received"], item["published"]) > now or item["expires"] <= now:
            continue
        market |= item["system"] or ("action" not in item and item["review"])
        global_halt |= item.get("market_halt", False)
        targets = item.get(
            "risk_symbols", item.get("symbols", []) if item.get("flags") else []
        )
        blocked.update(targets)
        halted.update(item.get("halt_symbols", []))
        if item.get("action") == "BLOCK_INSTRUMENT":
            halted.update(targets)
    return {
        "blocked": sorted(blocked),
        "halted": sorted(halted),
        "market": market,
        "market_halt": global_halt,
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
