"""Standalone feed and classifier checks, with an optional health report. Does not touch paper accounts."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from .diagnose import attempt_line
from .market_reason import local_time, show
from .model import config
from .news import classify, effects
from .news_stream import NewsStream
from .transport import system_curl


def report_data(feed):
    """Whitelist fields and coarse failure types. No URLs or account files."""
    report = {
        "version": 141,
        "curl_available": bool(system_curl()),
        "asof": feed["asof"],
        "blocked_by": sorted(feed["errors"]),
        "sources": {},
    }
    for name, row in feed["health"].items():
        reason = row["error"] or "OK"
        if "timed out" in reason.lower() or "timeout" in reason.lower():
            reason = "TIMEOUT"
        elif reason.startswith("TLS_CERTIFICATE"):
            reason = "TLS_CERTIFICATE"
        elif reason.startswith("ISS details"):
            reason = "MISSING_DETAIL"
        elif reason not in {
            "OK",
            "Future news",
            "Stale feed",
            "STALE_CHECK",
            "Empty feed",
        } and not (reason.startswith("HTTP ") and reason[5:].isdigit()):
            reason = "SOURCE_ERROR"
        report["sources"][name] = {
            "attempts": row.get("attempts", []),
            "status": reason,
            "rows": feed["counts"][name],
            "duration_s": round(row["finished_at"] - row["checked_at"], 2),
            "age_hours": row["age_hours"],
        }
        if name == "ISS" and reason == "MISSING_DETAIL":
            report["sources"][name]["details"] = dict(
                re.findall(
                    r"\b(\d{1,14})=(HTTP_\d{3}|EMPTY_BODY|NO_ID|BLOCK|FORMAT|ID_MISMATCH|TITLE_MISMATCH|ROWS|AMBIGUOUS|LIMIT|READ|TIMEOUT|TLS_CERTIFICATE|DNS|CONNECT|RESET|TLS)\b",
                    row["error"],
                )
            )
    return report


def paper_source_summary(folder):
    """Read only timestamps and health flags from the latest reserve snapshot."""
    try:
        data = json.loads(
            (folder / "reserve_v0136" / "status.json").read_text(encoding="utf-8")
        )
        stamp = datetime.fromisoformat(data["clock"])
        if not stamp.tzinfo:
            return None
        rows = {}
        for name in ("ISS", "CBR", "CBR_PRESS", "RBC", "PRIME", "INTERFAX", "FINAM"):
            row = data["news_health"].get(name)
            if row:
                checked = row.get("finished_at")
                rows[name] = {
                    "checked": checked
                    if isinstance(checked, (int, float)) and math.isfinite(checked)
                    else None,
                    "error": bool(row.get("error")),
                    "fallback": any(
                        a.get("method") == "curl4" for a in row.get("attempts", [])
                    ),
                }
        return {"clock": stamp.isoformat(timespec="seconds"), "sources": rows}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return None


def run(text=None, report=None):
    if text is not None:
        print(json.dumps(classify(text), ensure_ascii=False, indent=2))
        return 0
    stream = NewsStream(config())
    with ThreadPoolExecutor(8) as pool:
        feed = stream.collect(stream.schedule(pool, time.time(), wait=True), None)
    print("PROJECT ALPHA V0143 · Разовая проверка новостей · PAPER")
    if report:
        try:
            report.parent.mkdir(exist_ok=True, parents=True)
            details = report_data(feed)
            details["last_reserve_snapshot"] = paper_source_summary(report.parent)
            report.write_text(
                json.dumps(details, ensure_ascii=False, indent=2, allow_nan=False)
                + "\n",
                encoding="utf-8",
            )
        except OSError as exc:
            print("Не удалось сохранить диагностику", exc)
        else:
            print("Сводка источников", report)
            saved = details["last_reserve_snapshot"]
            if saved and saved["sources"]:
                print(
                    "Снимок робота",
                    saved["clock"],
                    " | ".join(
                        k + (" СБОЙ" if v["error"] else " OK")
                        for k, v in saved["sources"].items()
                    ),
                )
    print("Разовый опрос завершён", local_time(feed["asof"]), "МСК")
    for name, row in feed["health"].items():
        print(
            f"{name:<12} {feed['counts'][name]:>3} записей  |  возраст последней, ч  {row['age_hours'] if row['age_hours'] is not None else '—'}  |  {row['error'] or 'OK'}"
        )
        if row.get("attempts"):
            print("  " + attempt_line(row["attempts"]))
    print("Уникальных заголовков за сутки", feed["stories"])
    if feed["errors"]:
        print("Разовая выборка неполна. По ней нельзя исключить ограничения.")
        if not any(feed["counts"].values()):
            print(
                "Ни одна лента не вернула записей. Проверьте доступ к ISS и ЦБ через текущее соединение и VPN."
            )
    else:
        print(
            "Только в разовой выборке",
            json.dumps(effects(feed, feed["asof"]), ensure_ascii=False),
        )
    for row in sorted(feed["events"], key=lambda r: r["published"], reverse=True):
        if row["action"] in ("MARKET_CAUTION", "BLOCK_ENTRY", "BLOCK_INSTRUMENT"):
            print(
                row["source"],
                row["action"],
                " ".join(row["risk_symbols"]),
                row["title"][:125],
            )
    if report and (report.parent / "reserve_v0136" / "status.json").is_file():
        print("Решение работающего робота учитывает ранее полученные события.")
        show(report.parent / "reserve_v0136")
    if feed["errors"]:
        print(
            "NEWS_UNAVAILABLE · Не пройдена разовая проверка источников", feed["errors"]
        )
        if "ISS" in feed["errors"]:
            print(
                "В запущенном роботе повтор ISS автоматический. Не перезапускайте QUIK из-за сбоя новостей."
            )
        return 2
    print("Ленты отвечают. Решение о допуске принимает Risk Manager.")
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--text")
    p.add_argument("--report", type=Path)
    p.add_argument("--interactive", action="store_true")
    args = p.parse_args()
    if args.interactive:
        while True:
            text = input(
                "Вставьте новость одной строкой. Пустая строка завершает проверку\n"
            ).strip()
            if not text:
                break
            run(text)
    else:
        sys.exit(run(args.text, args.report))
