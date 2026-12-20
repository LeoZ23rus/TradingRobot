"""Illustration using CBR top-ten maximum deposit rates, never an investable quote."""

from __future__ import annotations

import argparse
import csv
from datetime import date
from pathlib import Path


def shift(d, n):
    m = d.year * 12 + d.month - 1 + n
    return date(m // 12, m % 12 + 1, d.day)


def calculate(html, output):
    from lxml import html as doc

    table = doc.fromstring(html.read_bytes().decode("utf8"))
    rows = [
        [x.text_content().strip() for x in tr.xpath("td")] for tr in table.xpath("//tr")
    ]
    rates = {
        row[0]: float(row[1].replace(",", "."))
        for row in rows
        if len(row) == 2 and row[0].startswith("III.")
    }
    first, end = date(2022, 1, 3), date(2026, 7, 7)
    output.mkdir(exist_ok=True, parents=True)
    with (output / "deposit.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "prior_months",
                "start",
                "end",
                "cbr_period",
                "annual_rate_pct",
                "days",
                "assumed_balance",
            ]
        )
        for lag in (2, 1):
            t = first
            balance = 1_000_000.0
            while t < end:
                p = shift(t, -lag).strftime("III.%m.%Y")
                nxt = min(shift(t, 3), end)
                days = (nxt - t).days
                balance *= 1 + days / 365 * rates[p] / 100
                w.writerow([lag, t, nxt, p, rates[p], days, round(balance, 2)])
                t = nxt
            print(
                "lag",
                lag,
                "net%",
                round((balance / 1e6 - 1) * 100, 4),
                "CAGR%",
                round(((balance / 1e6) ** (365.25 / (end - first).days) - 1) * 100, 4),
            )
    print("CAGR SBMM", 100 * (1.844020297402 ** (365.25 / (end - first).days) - 1))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("html", type=Path)
    p.add_argument("output", type=Path)
    calculate(**vars(p.parse_args()))
