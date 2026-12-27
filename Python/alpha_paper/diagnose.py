"""Local feed diagnostics. Only --report writes a file. No network access."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from itertools import pairwise
from pathlib import Path

from .clock import in_window, link_error
from .engine import fill_rate, valid_book, valid_index
from .feeds import snapshot
from .market_reason import explain, feed_line, feed_summary, lines
from .model import LAB, config
from .news import MSK

HINTS = {
    "OUTSIDE_MAIN_SESSION": "Ожидание. Окно робота по будням с 10:05 до 18:35 МСК. Торговая дата вне окна может отличаться.",
    "DISCONNECTED": "Нет соединения с сервером брокера. В QUIK выберите «Система → Установить соединение». Дождитесь зелёного индикатора.",
    "CONNECTION_QUERY_FAILED": "Lua не смог получить однозначный ответ isConnected(). Проверьте журнал скрипта и версию QUIK.",
    "RECONNECTING": "Соединение меняется. Ожидаем подтверждения QUIK и новых котировок.",
    "FEED_OK": "Подача котировок работает. Решение о виртуальных сделках принимает Risk Manager.",
    "NO_SNAPSHOT": "Нет файла снимка. Проверьте, что Lua запущен из той же папки проекта.",
    "INVALID_SNAPSHOT": "Снимок повреждён. Проверьте версию и журнал Lua.",
    "STALE_FEED": "Снимок старше 15 секунд или из будущего. Проверьте Lua и системное время.",
    "TRADE_DATE_MISMATCH": "Торговая дата отличается от московской даты. Проверьте сессию и дату сервера.",
    "SERVER_TIME_MISMATCH": "Разница с сервером больше 10 секунд. Проверьте синхронизацию часов Windows и соединение.",
    "QUIK_TIME_UNAVAILABLE": "QUIK не передал корректные дату и время. Проверьте подключение.",
    "NO_FRESH_BOOKS": "Нет обновлений стакана. Проверьте права на TQBR Level II и подписку Lua.",
    "NO_SBMM_BOOK": "Резервным портфелям нужен свежий стакан SBMM. Откройте его в QUIK и проверьте подписку Level II.",
    "NO_IMOEX": "Добавьте IMOEX в текущие торги. Проверьте текущее значение и закрытие предыдущего дня в QUIK.",
    "NEWS_UNAVAILABLE": "Нет подтверждения свежести новостей. Виртуальные сделки приостановлены. Открытые позиции сохраняются.",
    "TRADING_HALT": "Сообщение об остановке торгов на рынке. Проверьте первоисточник и фактический статус торгов.",
    "MARKET_NEWS_OR_REVIEW": "Новые покупки приостановлены по рынку. Полный список причин в WHY_PAUSED.cmd.",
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
            "bridge",
            "snapshot_file",
            "connection_result",
            "subscribed",
            "requested",
            "book_status",
            "fund_class",
            "index_class",
            "matched_classes",
            "index_pair",
            "index_current",
            "index_close",
            "index_status",
            "index_at",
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
    sbmm = valid_book(books.get("SBMM"), now, c)
    imoex = valid_index(tick, now, c)
    blockers = []
    if not issue:
        if not in_window(now) or not in_window(tick["at"]):
            issue = "OUTSIDE_MAIN_SESSION"
        else:
            if not fresh:
                blockers.append("NO_FRESH_BOOKS")
            if c.get("_reserve") and not sbmm:
                blockers.append("NO_SBMM_BOOK")
            if not imoex:
                blockers.append("NO_IMOEX")
    if result["index_status"] == "OK" and not imoex:
        result["index_status"] = "STALE"
    result.update(
        age_seconds=None
        if tick.get("error") in ("NO_SNAPSHOT", "INVALID_SNAPSHOT")
        else now - tick["at"],
        session_open=in_window(now),
        imoex=imoex,
        index_move=tick["index"] if imoex else None,
        blockers=[issue] if issue else blockers,
        books=fresh,
        sber=valid_book(books.get("SBER"), now, c),
        sbmm=sbmm,
        link_status=issue or (blockers[0] if blockers else "FEED_OK"),
    )
    return result


def line(telemetry):
    x = telemetry
    label = "ON" if x["connected"] else "OFF"
    if x["link_status"] in (
        "NO_SNAPSHOT",
        "INVALID_SNAPSHOT",
        "STALE_FEED",
        "CONNECTION_QUERY_FAILED",
        "RECONNECTING",
    ):
        label = "?"
    return (
        f"QUIK {label} | Дата торгов {x['trade_date'] or '—'} | "
        f"Сервер {x['server_time'] or '—'} | Разница {x['skew_seconds'] if x['skew_seconds'] is not None else '—'} с | "
        f"Стаканы {x['books']} | SBER {'OK' if x['sber'] else '—'} | SBMM {'OK' if x['sbmm'] else '—'} | IMOEX {'OK' if x['imoex'] else '—'}"
    )


BOOK_HINTS = {
    "NO_SUB": "нет подтверждения подписки Level II",
    "WAIT_QUOTE": "ожидаем первое обновление после подключения",
    "NO_DEPTH": "нет двух сторон стакана",
    "NO_LOT": "не получен размер лота",
    "STALE": "котировка устарела",
}


INDEX_HINTS = {
    "NO_VALUES": "нет значений обеих пар полей",
    "NO_CURRENT": "нет текущего значения",
    "NO_CLOSE": "нет предыдущего закрытия",
    "WAIT_PARAM": "ожидание первого обновления IMOEX",
    "STALE": "нет свежего обновления IMOEX",
}


def details(info):
    parts = []
    if info.get("bridge"):
        version = info["bridge"].removeprefix("ALPHA_")
        if version == "V0135":
            version = "старый формат V0135–V0137"
        msg = f"Lua {version} | Снимок {info['age_seconds']:.1f} с"
        if info.get("snapshot_file"):
            msg += f" | {info['snapshot_file']}"
        if info.get("connection_result"):
            msg += f" | isConnected() {info['connection_result']}"
        if info.get("requested"):
            msg += f" | Подписки {info['subscribed']}/{info['requested']}"
        parts.append(msg)
    if not info.get("session_open"):
        parts.append(
            "Сейчас вне окна робота 10:05–18:35 МСК. Соединение проверяется и до открытия."
        )
    if info["connected"] and info["link_status"] != "STALE_FEED":
        for s, reason in (info.get("book_status") or {}).items():
            if reason in BOOK_HINTS:
                parts.append(s + " — " + BOOK_HINTS[reason])
        if info.get("index_class"):
            matches = info["matched_classes"]
            parts.append(
                f"SBMM {info['fund_class']} | IMOEX {info['index_class']} | {info['index_pair']} | "
                f"{info['index_current'] or '—'} / {info['index_close'] or '—'}"
            )
            if info["imoex"]:
                parts.append(f"Изменение IMOEX {info['index_move']:+.2%}")
            else:
                parts.append(
                    "IMOEX — "
                    + INDEX_HINTS.get(info["index_status"], "нет подтверждения")
                )
            for name, selected in (
                ("SBMM", info["fund_class"]),
                ("IMOEX", info["index_class"]),
            ):
                if selected not in matches[name]:
                    parts.append(
                        f"{name} — найденные классы в QUIK — {', '.join(matches[name]) or 'нет совпадений'}"
                    )
        elif not info["imoex"]:
            parts.append(
                "IMOEX — для проверки полей запустите Lua V0147 из этой же папки."
            )
        if len(info.get("blockers", [])) > 1:
            parts.append(
                "Одновременно отсутствуют данные — " + ", ".join(info["blockers"])
            )
    return parts


def check(folder, samples=1, *, reserve=False, report=False):
    c = {**config(), "_reserve": reserve}
    stamps = []
    for i in range(samples):
        if i:
            time.sleep(2.2)
        now = int(time.time())
        tick, problem = read_tick(folder, now)
        info = describe(tick, now, c)
        if info["age_seconds"] is not None:
            stamps.append(tick["at"])
        print(
            datetime.fromtimestamp(now, MSK).strftime("%H:%M:%S МСК"),
            line(info),
            flush=True,
        )
    if samples > 1:
        info["heartbeat_advanced"] = any(b > a for a, b in pairwise(stamps))
        if info["heartbeat_advanced"]:
            print("Lua обновляет файл снимка.")
        elif stamps:
            print(
                "За время проверки обновления не замечены. Проверьте запущенный скрипт и папку."
            )
    body = json.dumps(info, ensure_ascii=False, indent=2, allow_nan=False)
    print(body)
    if report:
        path = folder / "QUIK_REPORT.json"
        try:
            path.write_text(body + "\n", encoding="utf-8")
        except OSError as exc:
            print("Не удалось сохранить диагностику", exc)
        else:
            print("Отчёт записан в", path)
    print(line(info))
    for msg in details(info):
        print(msg)
    for code in info["blockers"] or [info["link_status"]]:
        print(code, HINTS.get(code, ""))
    if problem:
        print(problem)
    return info


def paper_result(s, tick, c, now, paid):
    """Keep the hypothetical liquidation cost separate from booked charges."""
    net = s["equity"] - s["capital"]
    marked = (
        not link_error(tick, now, c)
        and in_window(tick["at"])
        and in_window(now)
        and s["last"] == tick["at"]
        and all(
            valid_book(tick.get("books", {}).get(k), now, c)
            and qty % tick["books"][k]["lot"] == 0
            for k, qty in s["positions"].items()
        )
    )
    thresholds = {}
    for symbol, qty in s["positions"].items():
        # Basis contains booked acquisition costs on the remaining units.
        threshold = s["basis"][symbol] / (qty * (1 - fill_rate(c, "sell")))
        bid = tick["books"][symbol]["bid"] if marked else None
        thresholds[symbol] = {
            "break_even_bid": threshold,
            "bid": bid,
            "gap": threshold / bid - 1 if bid else None,
        }
    return {
        "net_if_exit": net - (s["equity"] - s["cash"]) * fill_rate(c, "sell")
        if marked
        else None,
        "thresholds": thresholds,
        "tariff": c.get("tariff_status", "UNKNOWN"),
        "net": net,
        "gross": net + paid,
        "cost": paid,
        "realized": s["net_realized"],
        "open": net - s["net_realized"],
        "current": marked or not s["positions"],
    }


def attempt_line(trace):
    return " → ".join(
        f"{x['method']} {x['status']} ({x['seconds']:.1f} с)" for x in trace[:4]
    ) + (f" … ещё {len(trace) - 4}" if len(trace) > 4 else "")


def news_details(status):
    issued = status.get("news_health", {}).get("ISS", {})
    if not issued:
        return []
    now = datetime.fromisoformat(status["clock"]).timestamp()
    last = issued.get("last_ok")
    last_time = datetime.fromtimestamp(last, MSK).strftime("%H:%M:%S") if last else "—"
    check = issued.get("next_check")
    next_time = (
        datetime.fromtimestamp(check, MSK).strftime("%H:%M:%S")
        if check and check > now
        else "в процессе"
    )
    state = issued.get("error") or "OK"
    summary = feed_summary(status, now)
    lines = [
        feed_line(summary),
        f"ISS {state} | Последний успех {last_time} | Сбоев подряд {issued.get('failures', 0)} | Проверка {next_time}",
    ]
    for name, row in status["news_health"].items():
        trace = row.get("attempts", [])
        if trace and (
            name == "ISS" or row["error"] or any(x["method"] == "curl4" for x in trace)
        ):
            lines.append(name + " | " + attempt_line(trace))
    if status["reason"] == "NEWS_UNAVAILABLE" and not status["news_errors"]:
        lines.append("Срок действия проверки новостей истёк. Ожидание свежих данных.")
    return lines


def display(status):
    code = status["reason"]
    print(
        f"\n{status['clock']}   PAPER  {status['mode']} / {code}   Капитал {status['equity']:,.2f} ₽"
    )
    print(line(status["quik"]))
    for message in details(status["quik"]):
        print(message)
    print(
        f"D1 {status['d1'] or '—'} | ISS {status['news_counts'].get('ISS', 0)} | Позиций {len(status['positions'])} | Активных заявок {len(status['open_orders'])}"
    )
    if status.get("result"):
        result = status["result"]
        label = "Итог PAPER" if result["current"] else "Последняя оценка PAPER"
        print(
            f"{label} {result['net']:+,.2f} ₽ | До расходов {result['gross']:+,.2f} ₽ | Учтённые расходы {result['cost']:,.2f} ₽"
        )
        if status["positions"]:
            holdings = ", ".join(
                f"{sym} × {qty:g}" for sym, qty in sorted(status["positions"].items())
            )
            print(
                f"{holdings} | Открытые {result['open']:+,.2f} ₽ | Реализовано {result['realized']:+,.2f} ₽"
            )
            if result.get("net_if_exit") is not None:
                print(
                    f"При продаже по лучшему спросу с расходами {result['net_if_exit']:+,.2f} ₽ | оценка без гарантии объёма"
                )
            if result.get("thresholds"):
                print("Цена выхода в ноль по модели PAPER | Тариф", result["tariff"])
                for sym, row in result["thresholds"].items():
                    gap = (
                        f"до порога {row['gap']:+.3%}"
                        if row["gap"] is not None
                        else "нет свежей оценки"
                    )
                    print(f"  {sym}  {row['break_even_bid']:.6g} ₽ за единицу | {gap}")
    for message in news_details(status):
        print(message)
    limits = status.get("news_limits") or {}
    if limits:
        print(
            "Новости V0146 | Запрет входа",
            ", ".join(limits["blocked"]) or "—",
            "| Остановка",
            ", ".join(limits["halted"]) or "—",
        )
    if (
        code in {"MARKET_NEWS_OR_REVIEW", "TRADING_HALT"}
        or limits.get("market")
        or limits.get("market_halt")
    ):
        try:
            for message in lines(explain(status), limit=3):
                print(message)
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OverflowError,
        ):
            print("Подробности события недоступны. Проверьте WHY_PAUSED.cmd.")
    if status.get("news_warnings"):
        print("Резервные ленты", status["news_warnings"])
        if not status["news_errors"]:
            print("Предупреждение резервной ленты не блокирует связь с QUIK.")
    lab = status.get("strategy_lab")
    if lab:
        if lab.get("running"):
            print("D1 LAB · пересчёт на", lab["asof"])
        elif lab.get("error"):
            print("D1 LAB · расчёт недоступен", lab["error"])
        else:
            print(
                f"D1 LAB · {lab['rules']} модели · {lab['evaluation_from']} — {lab['asof']} · разница с 93% SBMM {lab['edge_pp']:+.2f} п.п. | двойные издержки {lab['stress_edge_pp']:+.2f} п.п. | только исследование"
            )
        experiment = lab.get("events")
        if experiment and experiment.get("error"):
            print("NEWS LAB V0145 · расчёт недоступен", experiment["error"])
        elif experiment:
            print(
                f"NEWS LAB V0145 · проверено прогнозов {experiment['n']} | сообщений из PAPER {experiment['live_stories']} | прогнозов после архива {experiment['local_n']} | {experiment['state']} | разница с 93% SBMM {experiment['edge_pp']:+.2f} п.п. | только исследование"
            )
        forward = lab.get("forward_v146")
        if forward and forward.get("error"):
            print("V0146 · журнал прогнозов недоступен", forward["error"])
        elif forward:
            print(
                f"V0146 · записано дней {forward['days']} | ожидают оценки блоков {forward['pending']} | проверено новых прогнозов {forward['verified']} | {forward['state']} | модель восстановления {forward['recovery']} · только исследование"
            )
    if status.get("comparison"):
        for name, row in status["comparison"].items():
            extra = ""
            if row.get("after_exit") is not None:
                extra = f" | при выходе {row['after_exit']:,.2f} ₽ | заявок {row['working']} | {row['buy_veto'] or '—'}"
            print(f"  {name}   {row['equity']:,.2f} ₽   {row['reason']}" + extra)
    experiment = (status.get("comparison") or {}).get("grid_1603")
    if experiment:
        if not experiment["matched"]:
            print("V0148 · история пары не совпадает. Сравнение отключено.")
        elif not experiment["targets_available"]:
            print("V0148 · ожидание исходных данных для сравнения.")
        elif "delta_rub" in experiment:
            print(
                f"V0148 · №1603 минус контроль SBMM с учётом выхода {experiment['delta_rub']:+,.2f} ₽ · только PAPER"
            )
        else:
            print("V0148 · нет синхронной оценки двух виртуальных портфелей.")
    watch = status.get("execution_watch")
    if watch and watch.get("current"):
        print(
            f"SBMM · поэтапно минус одна заявка в день, с расходами выхода {watch['delta_rub']:+,.2f} ₽ | дней {watch['days']} | {watch['state']}"
        )
    elif watch:
        print("Сравнение SBMM", watch["state"])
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
    p.add_argument("--samples", type=int, choices=range(1, 31), default=1)
    p.add_argument("--reserve", action="store_true")
    p.add_argument("--report", action="store_true")
    check(**vars(p.parse_args()))
