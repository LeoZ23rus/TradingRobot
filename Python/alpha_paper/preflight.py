"""Exercise PAPER in isolation, then inspect the user's running bridge and journal."""

from __future__ import annotations

import json
import math
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

from . import diagnose, iss_review
from .engine import Account
from .feeds import SLOTS
from .model import LAB, config
from .news import MSK
from .reserve import reserve_config


def require(ok, message):
    if not ok:
        raise ValueError(message)


def round_trip():
    """Fixed artificial book across two consecutive sessions. No broker or live DB."""
    c = reserve_config(config())
    with TemporaryDirectory(prefix="alpha-check-") as tmp:
        folder = Path(tmp)
        account = Account(folder / "demo.sqlite", c)
        receipts = []
        with closing(account.db):
            for day, weight in ((8, 0.05), (9, 0)):
                start = int(datetime(2026, 12, day, 12, tzinfo=MSK).timestamp())
                signals = {
                    "asof": f"2026-12-{day - 1:02}",
                    "defensive": False,
                    "rows": {
                        "SBMM": {
                            "close": 100,
                            "median_turnover": 1e10,
                            "weight": weight,
                            "atr14": 1,
                        }
                    },
                }
                for i in range(int(c["recovery_ticks"]) + 2):
                    stamp = start + 2 * i
                    clock = datetime.fromtimestamp(stamp, MSK).strftime("%H:%M:%S")
                    raw = (
                        f"ALPHA_V0147;{stamp};1;{day:02}.12.2026;{clock};0;"
                        f"NUMBER_1;NO_SUB;OK;1;2;TQBR;INDX;TQBR;INDX;CURRENTVALUE/LASTVALUE;3000;3000;OK;{stamp}\n"
                        f"SBMM;{stamp};1;99.99;1000000;100;1000000\nEND\n"
                    )
                    (folder / SLOTS[i % 3]).write_text(raw, encoding="ascii")
                    tick, error = diagnose.read_tick(folder, stamp)
                    require(not error and tick["at"] == stamp, "Ошибка выбора снимка")
                    news = {
                        "asof": stamp,
                        "counts": {"ISS": 1, "CBR": 1, "CBR_PRESS": 1},
                        "events": [],
                    }
                    s, fills = account.process(tick, signals, news, stamp)
                    receipts.extend(fills)
                    repeat, duplicate = account.process(tick, signals, news, stamp)
                    require(not duplicate and repeat == s, "Повторное исполнение")
            paid = account.audit(s)
            require(
                [f["side"] for f in receipts] == ["buy", "sell"] and not s["positions"],
                "Тестовый цикл покупки и продажи не завершён. Проверьте лимиты PAPER.",
            )
            loss = c["capital"] - s["cash"]
            expected = paid + receipts[0]["units"] * 0.01
            require(
                math.isclose(loss, expected, abs_tol=0.005)
                and math.isclose(-s["net_realized"], expected, abs_tol=0.005),
                "Ошибка расчёта издержек",
            )
            return {"receipts": len(receipts), "cost": paid, "loss": loss}


def bridge_check(folder, samples=4):
    c = reserve_config(config())
    seen = []
    print("Проверяю смену файлов Lua в", folder, flush=True)
    for i in range(samples):
        if i:
            time.sleep(2.2)
        now = time.time()
        tick, problem = diagnose.read_tick(folder, now)
        info = diagnose.describe(tick, now, c)
        print(
            info["bridge"] or "—",
            info["snapshot_file"] or "—",
            info["heartbeat_msk"] or "—",
            info["link_status"],
            problem or "",
            flush=True,
        )
        if (
            tick.get("bridge") == "ALPHA_V0147"
            and tick.get("snapshot_file") in SLOTS
            and info["link_status"]
            in {
                "FEED_OK",
                "OUTSIDE_MAIN_SESSION",
                "NO_FRESH_BOOKS",
                "NO_SBMM_BOOK",
                "NO_IMOEX",
            }
        ):
            seen.append((tick["at"], tick["snapshot_file"]))
        else:
            seen.clear()
    print(diagnose.line(info))
    for reason in info["blockers"]:
        print(reason, diagnose.HINTS.get(reason, ""))
    # Require a real transition between connected V0147 samples, even after hours.
    ok = any(b[0] > a[0] and b[1] != a[1] for a, b in pairwise(seen))
    if ok:
        print(
            "BRIDGE_OK · QUIK подключён, Lua V0147 обновляет файлы. Допуск к сделкам проверяется отдельно."
        )
    else:
        print(
            "BRIDGE_NOT_VERIFIED · Проверьте соединение и путь единственного запущенного alpha_paper_feed.lua. Повторите проверку."
        )
    return ok


def journal_check(folder):
    journal = folder / "news_study.sqlite"
    if journal.is_file():
        remaining = len(iss_review.read_rows(journal))
        print("Заголовков ISS для сверки", remaining)
        if remaining:
            print(
                "Запустите REVIEW_ISS.cmd. На каждом запросе программа ждёт решения по одному документу."
            )
    else:
        print(
            "Журнал новостей пока не найден. Для действующего PAPER проверьте папку установки."
        )
    status = folder / "status.json"
    if not status.is_file():
        print("Нет сохранённого состояния резервного PAPER.")
        return
    state = json.loads(status.read_text(encoding="utf-8-sig"))
    print(
        "Последний сохранённый снимок PAPER",
        state["clock"],
        state["mode"],
        state["reason"],
    )
    print(
        "Активных виртуальных заявок",
        len(state["open_orders"]),
        "· требуется сверка",
        bool(state["halt"]),
    )
    if state["halt"] or any(o["status"] == "UNKNOWN" for o in state["open_orders"]):
        print("RECONCILE_REQUIRED · Нужна сверка журнала. Проверка не изменяет заявки.")
    if state.get("news_errors"):
        print("На момент снимка были ошибки лент", state["news_errors"])


def main():
    print("PROJECT ALPHA V0147 · Проверка без отправки заявок")
    demo = round_trip()
    print(
        "PAPER_TEST_OK · Искусственный стакан, покупка и продажа, повторы, сверка журнала. Рабочий счёт не затронут."
    )
    print(
        f"При неизменном стакане потери на тестовом обороте {demo['loss']:.2f} ₽ с учётом спреда и издержек."
    )
    ok = bridge_check(LAB)
    journal_check(LAB / "reserve_v0136")
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        OSError,
        sqlite3.Error,
        ValueError,
        ArithmeticError,
        KeyError,
        TypeError,
    ) as exc:
        raise SystemExit(f"Проверка не завершена. {exc}") from exc
