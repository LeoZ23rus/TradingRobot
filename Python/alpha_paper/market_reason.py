"""Explain the saved PAPER decision using the existing risk predicate. Never unlock it."""

from __future__ import annotations

import argparse
import json
import math
import time
from datetime import datetime

from .model import LAB
from .news import MSK, effects

RESERVE = LAB / "reserve_v0136"
LABELS = {
    "SANCTIONS": "санкции",
    "GEOPOLITICS": "геополитика",
    "HALT": "приостановка торгов",
    "OPERATIONS": "операционный риск",
    "MACRO": "макроэкономика",
    "UNRESOLVED_RISK": "неоднозначное сообщение о риске",
    "UNKNOWN_SCOPE": "не определён масштаб события",
    "NO_ISSUER": "не определён эмитент",
    "VERIFY_CLAIM": "требуется подтверждение сообщения",
    "VERIFY_RESUMPTION": "требуется проверка возобновления торгов",
    "LEGACY_REVIEW": "проверка события из старого журнала",
}


def local_time(stamp):
    return datetime.fromtimestamp(stamp, MSK).strftime("%d.%m.%Y %H:%M:%S")


def _text(value, limit=400):
    if not isinstance(value, str):
        raise TypeError("Invalid news metadata")
    return " ".join(
        "".join(ch if ch.isprintable() else " " for ch in value[:limit]).split()
    )


def _codes(values):
    if not isinstance(values, list):
        raise TypeError("Invalid news flags")
    return [_text(value, 48) for value in values]


def explain(status, now=None):
    """Only the saved review list can explain an earlier decision, not a new RSS poll."""
    now = time.time() if now is None else now
    stamp = datetime.fromisoformat(status["clock"])
    if not stamp.tzinfo:
        raise ValueError("Missing time zone")
    at = stamp.timestamp()
    limits = status["news_limits"]
    market = limits["market"]
    halt = limits["market_halt"]
    if not isinstance(market, bool) or not isinstance(halt, bool):
        raise TypeError("Invalid market state")
    drivers = []
    for item in status["news_review"]:
        published, received, expires = (
            item[k] for k in ("published", "received", "expires")
        )
        if not all(math.isfinite(v) for v in (published, received, expires)):
            raise ValueError("Invalid news clock")
        # V0141 stores snapshot time to whole seconds. Within that second a
        # recorded receipt may be fractional. Never include a subsequent second.
        observed = max(at, received, published)
        if observed >= at + 1 or expires <= observed:
            continue
        result = effects({"events": [item]}, observed)
        if not ((market and result["market"]) or (halt and result["market_halt"])):
            continue
        labels = _codes(item.get("flags", [])) + _codes(item.get("review_reasons", []))
        if "action" not in item:
            labels.append("LEGACY_REVIEW")
        manual = bool(
            item.get("market_halt")
            or item.get("halt_symbols")
            or item.get("action") == "BLOCK_INSTRUMENT"
        )
        drivers.append(
            {
                "source": _text(item.get("source", "UNKNOWN"), 36),
                "title": _text(item.get("title") or "Заголовок отсутствует"),
                "action": _text(item.get("action", "LEGACY_REVIEW"), 40),
                "flags": labels,
                "published_msk": local_time(published),
                "received_msk": local_time(received),
                "expires_msk": None if manual else local_time(expires),
                "verification_required": manual,
                "used_body": bool(item.get("has_body")),
            }
        )
    return {
        "snapshot_msk": local_time(at),
        "stale": not 0 <= now - at <= 15,
        "reason": _text(status["reason"], 48),
        "market": market,
        "market_halt": halt,
        "blocked_entries": _codes(limits.get("blocked", [])),
        "drivers": drivers,
    }


def lines(report, limit=None):
    if report["stale"]:
        yield "Снимок устарел или время отличается. Показано сохранённое решение."
    drivers = report["drivers"]
    if not drivers and (
        report["market"]
        or report["market_halt"]
        or report["reason"] in {"MARKET_NEWS_OR_REVIEW", "TRADING_HALT"}
    ):
        yield "Причина не подтверждена в этом снимке. Дождитесь нового снимка и повторите проверку."
    for row in drivers[:limit]:
        yield f"{row['source']} · {row['published_msk']} МСК · {row['title']}"
        labels = ", ".join(LABELS.get(k, k) for k in row["flags"]) or row["action"]
        expiry = (
            "требуется подтверждение возобновления"
            if row["verification_required"]
            else "срок до " + row["expires_msk"] + " МСК"
        )
        yield f"  {labels} | Получено {row['received_msk']} | {expiry}"
    if limit and len(drivers) > limit:
        yield f"Ещё событий {len(drivers) - limit}. Полный список в WHY_PAUSED.cmd."


def read_report(folder):
    data = json.loads((folder / "status.json").read_text(encoding="utf-8-sig"))
    return explain(data)


def show(folder, write=False):
    try:
        report = read_report(folder)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        print("Не удалось прочитать status.json. Проверьте папку и работу PAPER.")
        return 1
    print(f"Снимок PAPER {report['snapshot_msk']} МСК | Решение {report['reason']}")
    print(
        "Ограничение по рынку",
        "ДА" if report["market"] or report["market_halt"] else "НЕТ",
        "| Отдельный запрет входа",
        ", ".join(report["blocked_entries"]) or "—",
    )
    for message in lines(report):
        print(message)
    if write:
        path = folder / "MARKET_REASON.json"
        try:
            path.write_text(
                json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
                + "\n",
                encoding="utf-8",
            )
            print("Отчёт", path.name)
        except OSError:
            print("Не удалось записать отчёт. Результат показан выше.")
            return 1
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stocks", action="store_true")
    args = parser.parse_args()
    raise SystemExit(show(LAB if args.stocks else RESERVE, write=True))
