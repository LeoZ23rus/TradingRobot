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


# Only remove the exact MOEX navigation label and press mailbox for scope checks.
# Never discard arbitrary text after a calendar reference or a contact heading.
CALENDAR = re.compile(
    r"\(\s*см\.\s*торговый календарь\s*-\s*московская биржа\s*\|\s*рынки\s*\)"
)
PRESS = re.compile(r"(?<![\w.@-])pr@moex\.com(?![\w.-])")
REGISTRATION = re.compile(
    r"(?<=номер выпуска )\d[a-z0-9]{0,4}-\d{2,5}-\d{4,6}-t(?:-\d{3}p)?(?= от \d\d\.\d\d\.\d{4}\b)"
)
BOND_ROW = re.compile(
    r"\s*[:–-]?\s*(?:(?:биржевые|государственные|неконвертируемые|документарные|бездокументарные|процентные|жилищные|ипотечные|дисконтные) ){0,8}облигации\b"
)
UNSAFE = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
REASONS = {
    "FORMAT": "Неполный или слишком длинный текст",
    "SCOPE": "Есть признаки других инструментов или общего решения",
    "TICKER": "Обнаружен тикер из списка PAPER",
    "EVENT": "Не подтверждён однозначный контекст выпуска облигаций",
    "TABLE": "Число строк, кодов и ISIN не совпадает",
    "NAME": "В таблице есть инструмент без явного наименования облигации",
    "IDENTITY": "Торговый код и ISIN не подтверждены или нет основания решения",
    "ISIN": "Нарушена контрольная цифра ISIN",
    "EXTRA": "Есть лишние, повторные или относящиеся к акциям коды",
}


def valid_isin(value):
    """ISO 6166 check digit. This only checks transcription, not security type."""
    if not ISIN.fullmatch(value):
        return False
    digits = "".join(str(int(ch, 36)) for ch in value)
    total = 0
    for i, d in enumerate(reversed(digits)):
        product = int(d) * (2 if i % 2 else 1)
        total += product // 10 + product % 10
    return total % 10 == 0


def review_scope(title, body):
    """A complete MOEX bond table can be shown for individual manual review."""
    if (
        not 120 <= len(body) <= 10000
        or "..." in body
        or "…" in body
        or UNSAFE.search(body)
    ):
        return [], "FORMAT"
    low = body.lower().replace("ё", "е")
    context = PRESS.sub(" ", CALENDAR.sub(" ", low))
    if SHARE.search(context) or OTHER.search(context) or SYSTEM_HALT.search(context):
        return [], "SCOPE"
    tokens = set(re.findall(r"\b[A-Z0-9]+\b", REGISTRATION.sub(" ", context).upper()))
    if tokens & (TICKERS | {"SBMM"}):
        return [], "TICKER"
    result = news.classify(title, body, "ISS", use_model=False)
    if (
        result["instrument"] != "DEBT"
        or result["system"]
        or result["halt_symbols"]
        or result["risk_symbols"]
        or result["claim"] != "REPORTED"
    ):
        return [], "EVENT"
    pieces = low.split(TITLE)[1:]
    if (
        not pieces
        or low.count("торговый код") != len(pieces)
        or low.count("isin") != len(pieces)
    ):
        return [], "TABLE"
    codes = []
    for row in pieces:
        if not BOND_ROW.match(row):
            return [], "NAME"
        match = re.search(
            r"торговый код\s*:?\s*(ru[a-z0-9]{9}\d)\s+isin(?: код)?\s*:?\s*\1\b", row
        )
        if not match or not re.search(
            r"основание принятия решения\s*:?\s*[а-я]{2,}", row[match.end() :]
        ):
            return [], "IDENTITY"
        code = match[1].upper()
        if not valid_isin(code):
            return [], "ISIN"
        codes.append(code)
    if (
        len(set(codes)) != len(codes)
        or set(codes) & ISINS.keys()
        or sorted(ISIN.findall(body.upper())) != sorted(codes * 2)
    ):
        return [], "EXTRA"
    return codes, None


def bond_codes(title, body):
    return review_scope(title, body)[0]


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


def inspect_cards(rows):
    found = locate(rows)
    report = []
    bodies = {}
    for uid, (_, _, obj) in sorted(rows.items(), key=lambda r: r[1][2]["published"]):
        title = obj["title"]
        when = datetime.fromtimestamp(obj["published"], news.MSK).isoformat()
        record = {
            "uid": uid,
            "published": when,
            "title": title,
            "status": "NOT_FOUND",
            "checked": datetime.now(news.MSK).isoformat(),
        }
        report.append(record)
        if uid not in found:
            continue
        key = found[uid]
        record.update(
            id=key, url=f"https://iss.moex.com/iss/sitenews/{key}.json?iss.meta=off"
        )
        try:
            body = news.fetch_detail(key, title)
        except news.DetailError as exc:
            record.update(status="INVALID_CARD", error=str(exc))
            continue
        except news.FAILURES as exc:
            # No more requests to a potentially overloaded server this run.
            record.update(status="UNAVAILABLE", error=type(exc).__name__)
            break
        codes, reason = review_scope(title, body)
        record.update(
            body_sha256=news.digest(body),
            codes=codes,
            status="AWAITING_REVIEW" if codes else "MANUAL_CHECK",
        )
        if reason:
            record["reason"] = reason
        bodies[uid] = body
    done = {r["uid"] for r in report}
    for uid, (_, _, obj) in rows.items():
        if uid not in done:
            report.append(
                {
                    "uid": uid,
                    "published": datetime.fromtimestamp(
                        obj["published"], news.MSK
                    ).isoformat(),
                    "title": obj["title"],
                    "status": "NOT_CHECKED",
                }
            )
    return report, bodies


def show_summary(report):
    print("Сводка ISS · каждое решение проверяется отдельно")
    for i, r in enumerate(report, 1):
        print(
            f"{i}/{len(report)}",
            r["published"],
            "№",
            r.get("id", "—"),
            r["status"],
            ", ".join(r.get("codes", [])) or "—",
        )
        if "reason" in r:
            print(REASONS[r["reason"]] + ". Ограничение сохранено.")
    print("Приостановка и прекращение торгов одного выпуска могут иметь разные номера.")
    print(
        "Сводка не снимает ограничений. Учитывайте другие события в CHECK_HALTS.cmd.",
        flush=True,
    )


def save_scan(path, report):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def run(folder, *, confirm=None):
    path = folder / "news_study.sqlite"
    if not path.is_file():
        raise ValueError(
            "Нет журнала PAPER. Распакуйте обновление рядом с рабочим START_RESERVE.cmd."
        )
    rows = read_rows(path)
    print(
        "V0147 · Сверка ISS · PAPER",
        "· только чтение журнала" if confirm is None else "",
    )
    print("Заголовков ISS для поиска", len(rows), flush=True)
    report, bodies = inspect_cards(rows)
    target = folder / ("ISS_REVIEW.json" if confirm is not None else "ISS_SCAN.json")
    save_scan(target, report)
    show_summary(report)
    count = 0
    if any(r["status"] == "UNAVAILABLE" for r in report):
        print(
            "ISS недоступен. Проверка прервана до ввода номеров. Повторите позже. Все запреты сохранены."
        )
        return report
    for i, r in enumerate(report, 1):
        uid = r["uid"]
        if uid not in bodies:
            continue
        print(f"\nДокумент {i}/{len(report)}", r["published"], r["title"])
        print(r["url"], flush=True)
        print(UNSAFE.sub(" ", bodies[uid]))
        if not r["codes"] or confirm is None:
            continue
        key = r["id"]
        print("Проверьте первоисточник и все коды", ", ".join(r["codes"]))
        answer = confirm(
            f"Если в решении только эти облигации вне портфеля PAPER, введите {key} и нажмите Enter. Пустой Enter оставит запрет. "
        ).strip()
        if answer != key:
            print(
                "Запрет сохранён."
                if not answer
                else "Номер не совпал. Запрет сохранён.",
                flush=True,
            )
            continue
        # Re-read from ISS after the operator has inspected the page. Never trust
        # a stale report on disk and never reuse approval for a different decision.
        try:
            fresh = news.fetch_detail(key, r["title"])
        except news.FAILURES as exc:
            r.update(status="RECHECK_FAILED", error=type(exc).__name__)
            save_scan(target, report)
            print(
                "Нет повторного подтверждения ISS. Запрет сохранён. Повторите сверку позже."
            )
            break
        if fresh != bodies[uid] or bond_codes(r["title"], fresh) != r["codes"]:
            r.update(status="CARD_CHANGED")
            save_scan(target, report)
            print("Текст изменился. Запрет сохранён. Проверьте последнюю редакцию.")
            continue
        table, raw, _ = rows[uid]
        confirmed = {
            **r,
            "status": "OPERATOR_CONFIRMED",
            "rechecked": datetime.now(news.MSK).isoformat(),
        }
        backup = commit_reviews(path, [(uid, table, raw, confirmed)])
        r.update(confirmed)
        count += 1
        save_scan(target, report)
        print(
            "Подтверждение сохранено для №",
            key,
            "· в этой серии",
            count,
            "· резервная копия",
            backup,
            flush=True,
        )
        print("Осталось заголовков ISS для сверки", len(read_rows(path)), flush=True)
    print("Подтверждено за этот запуск", count, "из", len(rows), "·", target)
    print(
        "Повторно запустите CHECK_HALTS.cmd и дождитесь свежего опроса PAPER. Остальные ограничения действуют."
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
