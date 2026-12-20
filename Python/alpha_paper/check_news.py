"""Standalone, read-only feed and classifier checks. Does not touch paper accounts."""

from __future__ import annotations

import argparse
import json
import sys
import time

from .model import config
from .news import classify, effects, refresh


def run(text=None):
    if text is not None:
        print(json.dumps(classify(text), ensure_ascii=False, indent=2))
        return 0
    feed = refresh(config())
    print("PROJECT ALPHA V0137 · Диагностика новостей · PAPER")
    for name, row in feed["health"].items():
        print(
            f"{name:<12} {feed['counts'][name]:>3} записей  |  возраст последней, ч  {row['age_hours']}  |  {row['error'] or 'OK'}"
        )
    print("Уникальных заголовков за сутки", feed["stories"])
    print("Ограничения", json.dumps(effects(feed, time.time()), ensure_ascii=False))
    for row in sorted(feed["events"], key=lambda r: r["published"], reverse=True):
        if row["action"] in ("MARKET_CAUTION", "BLOCK_ENTRY", "BLOCK_INSTRUMENT"):
            print(
                row["source"],
                row["action"],
                " ".join(row["risk_symbols"]),
                row["title"][:125],
            )
    if feed["errors"]:
        print("NEWS_UNAVAILABLE · Виртуальная торговля заблокирована", feed["errors"])
        return 2
    print("Ленты отвечают. Решение о допуске принимает Risk Manager.")
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--text")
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
        sys.exit(run(args.text))
