"""Read-only status check. No trading logic, writes or network access."""

from __future__ import annotations

import argparse
import json
import math
import time
from datetime import datetime
from pathlib import Path

from .clock import in_window, link_error
from .engine import valid_book
from .feeds import snapshot
from .model import LAB, config
from .news import MSK

HINTS = {
    "OUTSIDE_MAIN_SESSION": "Ожидание. Окно робота по будням с 10:05 до 18:35 МСК. Торговая дата вне окна может отличаться.",
    "DISCONNECTED": "QUIK сообщает об отсутствии соединения. Проверьте вход в терминал.",
    "NO_SNAPSHOT": "Нет файла снимка. Проверьте, что Lua запущен из той же папки проекта.",
    "INVALID_SNAPSHOT": "Снимок повреждён. Проверьте версию и журнал Lua.",
    "STALE_FEED": "Снимок старше 15 секунд или из будущего. Проверьте Lua и системное время.",
    "TRADE_DATE_MISMATCH": "Торговая дата отличается от московской даты. Проверьте сессию и дату сервера.",
    "SERVER_TIME_MISMATCH": "Разница с сервером больше 10 секунд. Проверьте синхронизацию часов Windows и соединение.",
    "QUIK_TIME_UNAVAILABLE": "QUIK не передал корректные дату и время. Проверьте подключение.",
    "NO_FRESH_BOOKS": "Нет обновлений стакана. Проверьте права на TQBR Level II и подписку Lua.",
    "NO_SBMM_BOOK": "Нет свежего стакана SBMM. Проверьте подписку на TQTF и новую версию Lua.",
    "NO_IMOEX": "Не получено изменение IMOEX. Проверьте доступ к INDX, LAST и PREVPRICE.",
    "NEWS_UNAVAILABLE": "Есть ошибка или устарели новости. Новые входы заблокированы.",
    "TRADING_HALT": "Сообщение об остановке торгов на рынке. Проверьте первоисточник и фактический статус торгов.",
    "MARKET_NEWS_OR_REVIEW": "Событие по рынку. Новые покупки приостановлены. Смотрите news_review в status.json.",
    "NO_D1": "Ожидание дневных свечей. Проверьте d1_refresh_error в status.json.",
    "STALE_OR_INCOMPLETE_D1": "Нет подтверждённого закрытия за предыдущий будний день.",
    "RECONCILE_REQUIRED": "После восстановления связи требуется сверка виртуального журнала.",
    "D1_DEFENSIVE": "Рыночный фильтр обнулил цели по акциям.",
    "REDUCE_ONLY": "Лимит потерь. Разрешены только защитные выходы.",
}


def read_tick(folder, now):
    try:
        return snapshot(folder / "snapshot.txt", now), None
    except (OSError, ValueError, OverflowError) as e:
        return {"connected": False, "at": now, "error": "INVALID_SNAPSHOT"}, str(e)


def describe(tick, now, c):
    books = tick.get("books", {})
    result = {
        k: tick.get(k)
        for k in (
            "connected",
            "trade_date",
            "server_time",
            "heartbeat_msk",
            "skew_seconds",
            "clock_error",
        )
    }
    issue = link_error(tick, now, c)
    fresh = sum(valid_book(b, now, c) for b in books.values())
    if not issue:
        if not in_window(now) or not in_window(tick["at"]):
            issue = "OUTSIDE_MAIN_SESSION"
        elif not fresh:
            issue = "NO_FRESH_BOOKS"
        elif tick.get("index") is None or not math.isfinite(tick["index"]):
            issue = "NO_IMOEX"
    result.update(
        age_seconds=None if tick.get("error") else now - tick["at"],
        books=fresh,
        sber=valid_book(books.get("SBER"), now, c),
        sbmm=valid_book(books.get("SBMM"), now, c),
        link_status=issue or "FEED_OK",
    )
    return result


def line(telemetry):
    x = telemetry
    return (
        f"QUIK {'ON' if x['connected'] else 'OFF'} | Дата торгов {x['trade_date'] or '—'} | "
        f"Сервер {x['server_time'] or '—'} | Разница {x['skew_seconds'] if x['skew_seconds'] is not None else '—'} с | "
        f"Стаканы {x['books']} | SBER {'OK' if x['sber'] else '—'} | SBMM {'OK' if x['sbmm'] else '—'}"
    )


def display(status):
    code = status["reason"]
    print(
        f"\n{status['clock']}   PAPER  {status['mode']} / {code}   Капитал {status['equity']:,.2f} ₽"
    )
    print(line(status["quik"]))
    print(
        f"D1 {status['d1'] or '—'} | ISS {status['news_counts'].get('ISS', 0)} | Позиций {len(status['positions'])} | Активных заявок {len(status['open_orders'])}"
    )
    if status.get("news_limits"):
        limits = status["news_limits"]
        print(
            "Новости V0137 | Запрет входа",
            ", ".join(limits["blocked"]) or "—",
            "| Остановка",
            ", ".join(limits["halted"]) or "—",
        )
    if status.get("news_warnings"):
        print("Резервные ленты", status["news_warnings"])
    if status.get("comparison"):
        for name, row in status["comparison"].items():
            print(f"  {name}   {row['equity']:,.2f} ₽   {row['reason']}")
    if code in HINTS:
        print(HINTS[code])
    if status["d1_refresh_error"]:
        print("D1", status["d1_refresh_error"])
    if status["news_errors"]:
        print("Ленты", status["news_errors"])
    if status["feed_error"]:
        print(status["feed_error"])
    print(flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", nargs="?", type=Path, default=LAB)
    folder = p.parse_args().folder
    now = int(time.time())
    tick, problem = read_tick(folder, now)
    info = describe(tick, now, config())
    print("Московское время", datetime.fromtimestamp(now, MSK).isoformat())
    print(line(info))
    print(
        info["link_status"],
        HINTS.get(info["link_status"], "Проверена только подача данных."),
    )
    print(json.dumps(info, ensure_ascii=False, indent=2))
    if problem:
        print(problem)
