"""Offline integration scenario, entirely separate from the prospective account."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime, time
from pathlib import Path

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import portfolio, sources

from .adaptive_lab import RULES, targets
from .engine import ACTIVE, advance, initial
from .model import LAB, SETTINGS, SOURCE, Signals, config
from .news import MSK
from .reserve import MODES, ReserveSignals, combined, reserve_config


def replay(
    path,
    output,
    settings=SETTINGS,
    fund=None,
    strategy="relative",
    scaled_fund=False,
    experiment=None,
):
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose an empty output folder")
    c = config(settings)
    if (scaled_fund or experiment) and fund is None:
        raise ValueError("A reserve dataset is required")
    if fund is None:
        bars, meta = sources.load(path)
        model = Signals(bars, c)
    else:
        bars, meta = combined(path, fund)
        c = reserve_config(c)
        if scaled_fund:
            c["_size_fund_only"] = True
        model = ReserveSignals(bars, c, strategy)
    m = model.market
    plans = model.plan()
    if experiment:
        if experiment not in RULES or strategy != "relative":
            raise ValueError("Select exactly one experiment")
        stock_market = portfolio.Market(bars[bars.symbol != "SBMM"])
        if not stock_market.symbols.equals(
            m.symbols[:-1]
        ) or not stock_market.dates.equals(m.dates):
            raise ValueError("Mismatched panels")
        _, research, _ = targets(stock_market)
        plans = {t: np.r_[w, 0.93 - w.sum()] for t, w in research[experiment].items()}
    state = initial(c["capital"])
    weights = np.zeros(len(m.symbols))
    fills = []
    log = []
    issues = Counter()
    extended = 0
    # Avoid the appearance of observed depth, news or index data.
    # The use of a synthetic healthy feed is restricted to this offline scenario.
    atr = model.features["atr14"].to_numpy()
    for i, d in enumerate(m.dates):
        if i - 1 in plans:
            weights = plans[i - 1]
        if i < 1 or d.year < 2022:
            continue
        now = int(datetime.combine(d.date(), time(10, 5), tzinfo=MSK).timestamp())
        news = {
            "asof": now,
            "counts": {"ISS": 1, "CBR": 1, "CBR_PRESS": 1},
            "events": [],
            "errors": {},
        }
        signal = {
            "asof": str(m.dates[i - 1].date()),
            "defensive": bool(model.defensive[i - 1]),
            "rows": {},
        }
        moves = []
        books = {}
        for j, sym in enumerate(m.symbols):
            prev = m.mark[i - 1, j]
            price = m.open[i, j]
            signal["rows"][sym] = {
                "close": prev,
                "weight": float(weights[j]),
                "atr14": atr[i - 1, j],
                "median_turnover": m.adv[i - 1, j],
            }
            if prev <= 0 or not np.isfinite(price):
                continue
            if sym != "SBMM":
                moves.append(price / prev - 1)
            depth = max(1, int(200000 / price))
            books[sym] = {
                "bid": price * (1 - c["sell"]["half_spread_bps"] / 1e4),
                "ask": price * (1 + c["buy"]["half_spread_bps"] / 1e4),
                "lot": 1,
                "bid_lots": depth,
                "ask_lots": depth,
            }
        tick = {
            "connected": True,
            "index": float(np.median(moves)) if moves else None,
            "books": books,
        }
        # Late partials must reach a terminal status before the overnight gap.
        for sec in (0, 2, 4, 6, 8, 10, 12, 14, 16, 26, 36, 38, *range(40, 241, 2)):
            if sec > 38:
                if not any(o["status"] in ACTIVE for o in state["orders"].values()):
                    break
                if sec == 40:
                    extended += 1
            tick["at"] = now + sec
            for b in books.values():
                b["at"] = now + sec
            fills.extend(
                advance(
                    state,
                    tick,
                    signal if fund is None or model.ref_valid[i - 1] else None,
                    news,
                    c,
                    now + sec,
                )
            )
        if state["halt"] or any(
            o["status"] in ACTIVE for o in state["orders"].values()
        ):
            raise ValueError(f"Unresolved replay order on {d.date()}")
        issues[state["reason"]] += 1
        nav = state["cash"] + sum(
            m.mark[i, m.symbols.get_loc(s)] * q * (1 - sum(c["sell"].values()) / 1e4)
            for s, q in state["positions"].items()
        )
        # Next session starts from the preceding closing mark, never a later close.
        state["equity"] = state["cash"] + sum(
            m.mark[i, m.symbols.get_loc(s)]
            * q
            * (1 - c["sell"]["half_spread_bps"] / 1e4)
            for s, q in state["positions"].items()
        )
        state["peak"] = max(state["peak"], state["equity"])
        log.append(
            {
                "date": str(d.date()),
                "mode": state["mode"],
                "reason": state["reason"],
                "closing_equity": nav,
                "positions": len(state["positions"]),
            }
        )
    if not log:
        raise ValueError("No sessions since 2022")
    curve = np.r_[c["capital"], [row["closing_equity"] for row in log]]
    check = c["capital"] - sum(f["price"] * f["units"] + f["cost"] for f in fills)
    if abs(state["cash"] - check) > 0.005:
        raise ValueError("Unreconciled simulated cash")
    results = {
        "mode": "OFFLINE_SYNTHETIC_BOOK",
        "capital": c["capital"],
        "rebalance_band": c["rebalance_band"],
        "real_orders": 0,
        "source_sha256": meta["sha256"],
        "start": log[0]["date"],
        "end": log[-1]["date"],
        "sessions": len(log),
        "net_pct": 100 * (curve[-1] / curve[0] - 1),
        "max_dd_pct": 100 * (curve / np.maximum.accumulate(curve) - 1).min(),
        "virtual_orders": len(state["orders"]),
        "fill_events": len(fills),
        "partial_events": sum(f["status"] == "PARTIAL" for f in fills),
        "final_positions": state["positions"],
        "session_end_reasons": issues,
        "extended_sessions": extended,
        "assumptions": "Repeated opening mid, simulated one-share lot and 200k RUB depth, median opening gap as index, no news shocks. Not prospective performance.",
    }
    if fund is not None:
        results.update(
            scaled_fund=scaled_fund,
            strategy=experiment or strategy,
            fund_sha256=meta["fund_sha256"],
            target_cap=0.93,
            gross_limit=0.95,
            drift_band=0.02,
        )
    output.mkdir(exist_ok=True, parents=True)
    pd.DataFrame(log).to_csv(output / "replay_days.csv", index=False)
    pd.DataFrame(
        fills,
        columns=[
            "id",
            "time",
            "symbol",
            "side",
            "units",
            "price",
            "cost",
            "spread_in_price",
            "net_realized",
            "status",
            "atr_fraction",
        ],
    ).to_csv(output / "replay_fills.csv", index=False)
    (output / "replay.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--input", type=Path, default=SOURCE, dest="path")
    p.add_argument("--settings", type=Path, default=SETTINGS)
    p.add_argument("--output", type=Path, default=LAB / "replay")
    p.add_argument("--fund", type=Path)
    p.add_argument("--experiment", choices=RULES, help="Research only, requires --fund")
    p.add_argument("--strategy", choices=MODES, default="relative")
    p.add_argument(
        "--scaled-fund",
        action="store_true",
        help="Offline sensitivity to the SBMM turnover floor",
    )
    replay(**vars(p.parse_args()))
