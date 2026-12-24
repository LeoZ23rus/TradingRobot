"""Read back missing MOEX cards. Changes require a per-document operator check."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime

from . import news
from .events import ISIN, ISINS, SHARE, SYSTEM_HALT, TICKERS
from .model import LAB

TITLE = "наименование ценной бумаги"
OTHER = re.compile(
    r"\b(?:па[ийяею]|паев|паями|фонд\w*|бпиф\w*|пиф\w*|расписк\w*|"
    r"фьючерс\w*|опцион\w*|индекс\w*|всех|всеми|все|рынк\w*|etf|stock|shares?)\b"
)
JOURNALS = {
    "halts": (
        "verified",
        "UPDATE halts SET verified=?, evidence=? WHERE uid=? AND payload=? AND verified IS NULL",
    ),
    "pending_iss": (
        "resolved_by",
        "UPDATE pending_iss SET resolved_by=? WHERE uid=? AND payload=? AND resolved_by IS NULL",
    ),
}


def bond_codes(title, body):
    """Offer review only for a complete set of explicit MOEX bond table rows."""
    low = body.lower().replace("ё", "е")
    if (
        len(body) > 10000
        or len(body) < 120
        or "..." in body
        or "…" in body
        or SHARE.search(low)
        or OTHER.search(
            low.removesuffix("торговый календарь - московская биржа | рынки).")
        )
        or SYSTEM_HALT.search(low)
        or re.search(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", body)
        or set(re.findall(r"\b[A-Z0-9]+\b", body.upper())) & (TICKERS | {"SBMM"})
    ):
        return []
    result = news.classify(title, body, "ISS", use_model=False)
    if (
        result["instrument"] != "DEBT"
        or result["system"]
        or result["halt_symbols"]
        or result["risk_symbols"]
        or result["claim"] != "REPORTED"
    ):
        return []
    pieces = low.split(TITLE)[1:]
    if (
        not pieces
        or low.count("торговый код") != len(pieces)
        or low.count("isin") != len(pieces)
    ):
        return []
    codes = []
    for row in pieces:
        if not re.match(r"\s*[:–-]?\s*(?:биржевые |государственные )?облигации\b", row):
            return []
        match = re.search(
            r"торговый код\s*:?\s*(ru[a-z0-9]{9}\d)\s+isin(?: код)?\s*:?\s*\1\b", row
        )
        if not match or "основание принятия решения" not in row[match.end() :]:
            return []
        codes.append(match[1].upper())
    if (
        len(set(codes)) != len(codes)
        or set(codes) & ISINS.keys()
        or sorted(ISIN.findall(body.upper())) != sorted(codes * 2)
    ):
        return []
    return codes


def read_rows(path):
    rows = {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for table, (field, _) in JOURNALS.items():
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone():
                continue
            for uid, raw in db.execute(
                f"SELECT uid, payload FROM {table} WHERE {field} IS NULL"
            ):
                obj = json.loads(raw)
                if (
                    obj.get("uid") == uid
                    and obj.get("source") == "ISS"
                    and obj.get("market_halt") is True
                    and obj.get("has_body") is False
                    and obj.get("action") == "MARKET_CAUTION"
                    and not obj.get("symbols")
                    and not obj.get("risk_symbols")
                    and not obj.get("halt_symbols")
                    and obj.get("title", "").lower().rstrip(".") in news.GENERIC_NOTICES
                ):
                    if uid in rows:
                        raise ValueError("Duplicate journal identity")
                    rows[uid] = (table, raw, obj)
    return rows


def locate(rows):
    """Use public list IDs, date, time, title and the original event identity together."""
    found = {}
    start = 0
    for _ in range(20):
        if len(found) == len(rows):
            break
        url = news.ISS + (f"&start={start}" if start else "")
        doc = json.loads(news.download(url))
        page = list(news.iss_items(doc))
        cursor = doc["sitenews.cursor"]
        meta = dict(zip(cursor["columns"], cursor["data"][0], strict=True))
        if meta["INDEX"] != start or len(page) != min(
            meta["PAGESIZE"], meta["TOTAL"] - start
        ):
            raise ValueError("Incomplete ISS page")
        for key, title, dt, _ in page:
            if title.lower().rstrip(".") not in news.GENERIC_NOTICES:
                continue
            story = news.digest(
                dt.astimezone(news.MSK).date().isoformat()
                + "|"
                + title.casefold().replace("ё", "е")
            )
            uid = news.digest("ISS|" + key + "|" + story + "|")
            if uid in rows:
                obj = rows[uid][2]
                if (
                    obj.get("story") == story
                    and obj.get("iss_id", key) == key
                    and obj["title"] == title
                    and obj["published"] == dt.timestamp()
                ):
                    found[uid] = key
        start += len(page)
        if (
            start >= meta["TOTAL"]
            or min(d.timestamp() for _, _, d, _ in page)
            < min(r[2]["published"] for r in rows.values()) - 86400
        ):
            break
        time.sleep(0.25)
    return found


def commit_reviews(path, confirmed):
    stamp = datetime.now(news.MSK)
    backup = path.with_name(
        "news_backup_" + stamp.strftime("%Y%m%d_%H%M%S_%f") + ".sqlite"
    )
    with (
        closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db,
        db,
    ):
        # Reserve the writer and back up the last committed version via a second reader.
        db.execute("BEGIN IMMEDIATE")
        with (
            closing(sqlite3.connect(path)) as reader,
            closing(sqlite3.connect(backup)) as dest,
        ):
            reader.backup(dest)
            if dest.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Backup verification failed")
        for uid, table, raw, record in confirmed:
            evidence = json.dumps(
                {"reviewed": stamp.isoformat(), "operator": "BONDS_ONLY", **record},
                ensure_ascii=False,
            )
            params = ([stamp.isoformat()] if table == "halts" else []) + [
                evidence,
                uid,
                raw,
            ]
            if db.execute(JOURNALS[table][1], params).rowcount != 1:
                raise ValueError("Journal changed. Recheck all documents")
    return backup


def run(folder, *, confirm=None):
    path = folder / "news_study.sqlite"
    if not path.is_file():
        raise ValueError(
            "Нет журнала PAPER. Распакуйте обновление рядом с рабочим START_RESERVE.cmd."
        )
    rows = read_rows(path)
    print("Заголовков ISS для поиска", len(rows), flush=True)
    found = locate(rows)
    report = []
    confirmed = []
    for uid, (table, raw, obj) in rows.items():
        title = obj["title"]
        when = datetime.fromtimestamp(obj["published"], news.MSK).isoformat()
        record = {"uid": uid, "title": title, "published": when, "status": "NOT_FOUND"}
        report.append(record)
        print("\n", when, title)
        if uid not in found:
            print("Точное совпадение в архиве не найдено. Ограничение сохранено.")
            continue
        key = found[uid]
        url = f"https://iss.moex.com/iss/sitenews/{key}.json?iss.meta=off"
        print(url, flush=True)
        record.update(id=key, url=url)
        try:
            body = news.fetch_detail(key, title)
        except news.DetailError as exc:
            print("Карточка не подтверждена", str(exc))
            record.update(status="INVALID_CARD", error=str(exc))
            continue
        codes = bond_codes(title, body)
        print(re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", " ", body))
        record.update(body_sha256=news.digest(body), codes=codes, status="MANUAL_CHECK")
        if not codes:
            print("Охват требует отдельной сверки. Ограничение сохранено.")
            continue
        print("Проверьте первоисточник и все коды", ", ".join(codes))
        record["status"] = "AWAITING_REVIEW"
        if (
            confirm
            and confirm(
                f"Если решение касается только этих облигаций вне портфеля PAPER, введите {key}. Enter оставит запрет. "
            ).strip()
            == key
        ):
            record["status"] = "OPERATOR_CONFIRMED"
            confirmed.append((uid, table, raw, record))
    if confirmed:
        print("Резервная копия", commit_reviews(path, confirmed))
    target = folder / "ISS_REVIEW.json"
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(target)
    print("Подтверждено", len(confirmed), "из", len(rows), "·", target)
    print(
        "Проверьте CHECK_HALTS.cmd и дождитесь свежего опроса PAPER. Остальные ограничения действуют."
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--interactive", action="store_true")
    try:
        run(
            LAB / "reserve_v0136",
            confirm=input if parser.parse_args().interactive else None,
        )
    except (*news.FAILURES, sqlite3.Error, EOFError) as exc:
        raise SystemExit(
            f"Сверка не завершена. Проверьте CHECK_HALTS.cmd. {exc}"
        ) from exc
