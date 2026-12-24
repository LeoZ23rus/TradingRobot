"""Explain the saved PAPER decision using the existing risk predicate. Never unlock it."""

import argparse
import json
import math
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

# The portable reader must also work outside the project, without site-packages.
MSK = timezone(timedelta(hours=3))
LAB_REL = Path("TradingRobotData") / "paper_v0135"
RESERVE_REL = LAB_REL / "reserve_v0136"
LABELS = {
    "SANCTIONS": "санкции",
    "SANCTION_SCHEDULE": "подтверждён прежний срок, факт вступления в силу требует проверки",
    "VERIFY_SANCTIONS": "проверьте, объявлены ли новые меры",
    "CORPORATE": "корпоративное событие",
    "REPORT": "отчётность",
    "PLACEMENT": "размещение акций",
    "MARGIN": "параметры риска",
    "DISTRESS": "финансовые затруднения",
    "GEOPOLITICS": "геополитика",
    "HALT": "приостановка торгов",
    "ISS_SCOPE_UNCLEAR": "смешанное или слишком длинное решение ISS, требуется сверка",
    "ISS_DETAIL_PENDING": "ожидается полная карточка ISS",
    "VERIFY_ISS_SCOPE": "старая запись ISS без текста, проверьте решение через REVIEW_ISS.cmd",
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


def feed_summary(status, stamp):
    """Read only saved source flags. A healthy ISS alone is insufficient."""
    health = status.get("news_health") or {}
    if not health:
        return None
    counts = status.get("news_counts", {})
    required = ("ISS", "CBR", "CBR_PRESS")
    outlets = ("INTERFAX", "RBC", "PRIME", "FINAM")
    confirmed = [
        name
        for name in (*required, *outlets)
        if name in health
        and health[name].get("error", "WAITING") is None
        and counts.get(name, 0) > 0
    ]
    expiry = status.get("news_valid_until")
    current = (
        isinstance(expiry, (float, int))
        and math.isfinite(expiry)
        and expiry >= stamp
        and status.get("news_errors") == {}
        and all(name in confirmed for name in required)
        and any(name in confirmed for name in outlets)
    )
    return {
        "confirmed": current,
        "mandatory": {name: name in confirmed for name in required},
        "media": [name for name in outlets if name in confirmed],
    }


def feed_line(summary):
    sources = " | ".join(
        key + (" OK" if ok else " —") for key, ok in summary["mandatory"].items()
    )
    media = ", ".join(summary["media"]) or "—"
    mark = "проверка пройдена" if summary["confirmed"] else "свежесть не подтверждена"
    return f"Ленты на момент снимка · {mark} | {sources} | СМИ {media}"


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
    issuer_drivers = []
    blocked = _codes(limits.get("blocked", []))
    for item in status["news_review"] + status.get("news_entries", []):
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
        # Same market flags as news.effects. A modern REVIEW alone is advisory.
        system = item["system"] or ("action" not in item and item["review"])
        market_driver = (market and system) or (halt and item.get("market_halt"))
        risk = item.get(
            "risk_symbols", item.get("symbols", []) if item.get("flags") else []
        )
        tickers = sorted(set(blocked).intersection(_codes(risk)))
        if not (market_driver or tickers):
            continue
        labels = _codes(item.get("flags", [])) + _codes(item.get("review_reasons", []))
        if "action" not in item:
            labels.append("LEGACY_REVIEW")
        manual = bool(
            item.get("market_halt")
            or item.get("halt_symbols")
            or item.get("action") == "BLOCK_INSTRUMENT"
        )
        if (
            manual
            and item.get("source") == "ISS"
            and not item.get("has_body")
            and not item.get("pending_detail")
        ):
            labels.append("VERIFY_ISS_SCOPE")
        target = drivers if market_driver else issuer_drivers
        target.append(
            {
                "tickers": tickers,
                "iss_id": _text(item.get("iss_id", ""), 14),
                "pending_detail": bool(item.get("pending_detail")),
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
        "blocked_entries": blocked,
        "drivers": drivers,
        "issuer_drivers": issuer_drivers,
        "feeds": feed_summary(status, at),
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
    if drivers:
        yield (
            "Дополнительное ограничение по рынку"
            if report["reason"] not in {"MARKET_NEWS_OR_REVIEW", "TRADING_HALT"}
            else "Основания ограничения по рынку"
        )
    drivers = sorted(drivers, key=lambda row: not row["verification_required"])
    rows = drivers[:limit]
    if limit is None:
        rows += report["issuer_drivers"]
    for i, row in enumerate(rows):
        if i == len(drivers):
            yield "Запреты по отдельным инструментам"
        tickers = (", ".join(row["tickers"]) + " · ") if row["tickers"] else ""
        yield f"{tickers}{row['source']} · {row['published_msk']} МСК · {row['title']}"
        if row["iss_id"]:
            yield f"  ISS № {row['iss_id']}"
        labels = ", ".join(LABELS.get(k, k) for k in row["flags"]) or row["action"]
        expiry = (
            "статус торгов требует проверки"
            if row["verification_required"]
            else "срок до " + row["expires_msk"] + " МСК"
        )
        yield f"  {labels} | Получено {row['received_msk']} | {expiry}"
    if limit is None:
        explained = {sym for row in rows for sym in row["tickers"]}
        missing = sorted(set(report["blocked_entries"]) - explained)
        if missing:
            yield "Нет подтверждённой расшифровки по " + ", ".join(missing)
    if limit and len(drivers) > limit:
        yield f"Ещё событий {len(drivers) - limit}. Полный список в WHY_PAUSED.cmd."


def read_report(folder):
    data = json.loads((folder / "status.json").read_text(encoding="utf-8-sig"))
    report = explain(data)
    # V0141 omitted ordinary single-name blocks from news_review. Only
    # supplement these from the corresponding poll, never from CHECK_NEWS.
    if (
        "news_entries" in data
        or not report["blocked_entries"]
        or not data.get("news_health")
    ):
        return report
    try:
        cache = json.loads((folder / "news.json").read_text(encoding="utf-8-sig"))
        if (
            cache["health"] != data["news_health"]
            or cache["counts"] != data["news_counts"]
            or cache["valid_until"] != data["news_valid_until"]
            or not cache["asof"] < datetime.fromisoformat(data["clock"]).timestamp() + 1
        ):
            return report
        extra = [
            row
            for row in cache["events"]
            if not (row["review"] or row["system"]) and row.get("risk_symbols")
        ]
        return explain({**data, "news_entries": extra})
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return report


def show(folder, write=False):
    try:
        report = read_report(folder)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        print("Не удалось прочитать status.json. Проверьте папку и работу PAPER.")
        return 1
    print(f"Снимок PAPER {report['snapshot_msk']} МСК | Решение {report['reason']}")
    if report["reason"] == "OUTSIDE_MAIN_SESSION":
        print("Вне окна PAPER. Робот работает по будням с 10:05 до 18:35 МСК.")
    if report["feeds"]:
        print(feed_line(report["feeds"]))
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
            print("Отчёт", path)
        except OSError:
            print("Не удалось записать отчёт. Результат показан выше.")
            return 1
    return 0


def _installed(folder):
    return (folder / "START_RESERVE.cmd").is_file() or (folder / LAB_REL).is_dir()


def _project_name(folder):
    return folder.name.lower().replace("_", "").startswith("projectalpha")


def candidates(home, target="", stocks=False):
    """Use an explicit selection exclusively. Never pick the newest of several accounts."""
    relative = LAB_REL if stocks else RESERVE_REL
    if target:
        selected = Path(target).resolve()
        if selected.name.lower() == "status.json":
            return [selected.parent] if selected.is_file() else []
        if selected.name.lower() == "start_reserve.cmd" and selected.is_file():
            selected = selected.parent
        if selected.name.lower() == relative.name:
            return [selected] if (selected / "status.json").is_file() else []
        roots = [selected]
    elif _installed(home):
        roots = [home]
    else:
        # Explorer can put the add-on beside the installed folder, or one level
        # inside it. Limit discovery to nearby Project Alpha directories.
        roots = [home]
        if _project_name(home) or _project_name(home.parent):
            for base in (home, home.parent):
                roots.append(base)
                if base != base.parent:
                    roots.extend(p for p in base.glob("Project*Alpha*") if p.is_dir())
    return sorted(
        {
            (root / relative).resolve()
            for root in roots
            if (root / relative / "status.json").is_file()
        }
    )


def choose_start():
    """Optional Windows picker. The selected file is never executed."""
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError:
        return ""
    try:
        root = tk.Tk()
        root.withdraw()
        try:
            return filedialog.askopenfilename(
                parent=root,
                title="Выберите START_RESERVE.cmd из папки работающего PAPER",
                filetypes=[
                    ("Запуск PAPER", "START_RESERVE.cmd"),
                    ("Снимок PAPER", "status.json"),
                ],
            )
        finally:
            root.destroy()
    except tk.TclError:
        return ""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stocks", action="store_true")
    parser.add_argument("path", nargs="?", default="")
    args = parser.parse_args()
    script = Path(__file__).resolve()
    home = script.parent
    if home.name == "alpha_paper" and home.parent.name == "Python":
        home = home.parent.parent
    try:
        folders = candidates(home, args.path, args.stocks)
        if len(folders) != 1:
            if folders:
                print("Найдено несколько снимков PAPER. Выберите рабочую папку.")
            else:
                print("Выберите расположение снимка PAPER.")
            print("Перетащите START_RESERVE.cmd из рабочей папки на файл диагностики.")
            if (
                args.path
                or args.stocks
                or sys.platform != "win32"
                or not sys.stdin.isatty()
            ):
                return 1
            selected = choose_start()
            if not selected:
                return 1
            folders = candidates(home, selected)
            if len(folders) != 1:
                print(
                    "В выбранной папке пока нет снимка PAPER. Проверьте запуск робота."
                )
                return 1
    except (OSError, RuntimeError, ValueError):
        print("Не удалось проверить путь к снимку PAPER. Проверьте доступ к папке.")
        return 1
    print("Файл снимка", folders[0] / "status.json")
    return show(folders[0], write=True)


if __name__ == "__main__":
    raise SystemExit(main())
