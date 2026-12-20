"""Research only. Point-in-time ranks, completed targets and no automatic deployment."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from Research.PROJECT_ALPHA_DAILY_PORTFOLIO_V0134 import portfolio, sources

from .model import SOURCE

RULES = ("equal60", "trend_band", "risk_band", "rolling_ridge")
START = "2014-01-01"


def design(m, t, pool):
    x = np.array([m.ranks[k][t, pool] for k in portfolio.FACTORS]).T - 0.5
    return np.column_stack([x, x[:, 0] * x[:, 3], x[:, 1] * x[:, 5], x[:, 0] * x[:, 5]])


def fit(blocks):
    xx = np.vstack([x for x, y in blocks])
    yy = np.concatenate([y for x, y in blocks])
    return np.linalg.solve(xx.T @ xx + 10 * np.eye(xx.shape[1]), xx.T @ yy)


def targets(m, start=START, *, include_last=False):
    i0 = m.dates.searchsorted(pd.Timestamp(start))
    if i0 < 700:
        raise ValueError("Insufficient warm-up")
    out = {k: {} for k in RULES}
    prior = {k: set() for k in RULES}
    blocks = []
    last = None
    log = []
    for t in range(
        i0 - 1 - 20 * min(60, (i0 - 122) // 20),
        len(m.dates) - 1 + int(include_last),
        20,
    ):
        if last is not None:
            u, universe, x = last
            # One decision lag. Only opens through the current signal date exist.
            if u + 21 > t:
                raise ValueError("Unmatured target")
            entry = m.open[u + 1, universe]
            end = m.open[u + 21, universe]
            ret = np.where(
                np.isfinite(entry),
                np.where(np.isfinite(end), end / entry - 1, -1.0),
                0.0,
            )
            y = np.clip(ret, -0.4, 0.4)
            blocks.append((x, y - np.median(y)))
            blocks = blocks[-60:]
        u = t - 20
        previous = np.flatnonzero(m.eligible[u])
        last = (u, previous, design(m, u, previous)) if len(previous) >= 15 else None
        if t < i0 - 1:
            continue
        pool = np.flatnonzero(m.eligible[t])
        for k in RULES:
            out[k][t] = np.zeros(len(m.symbols))
        if len(pool) < 15:
            prior = {k: set() for k in RULES}
            continue
        out["equal60"][t][pool] = 0.60 / len(pool)
        x = design(m, t, pool)
        trend = x[:, 0] + x[:, 4]
        hist = m.close[t - 20 : t + 1, :][:, pool]
        with np.errstate(divide="ignore", invalid="ignore"):
            market = np.nanmedian(hist[1:] / hist[:-1] - 1, axis=1)
        vol = np.nanstd(market) * np.sqrt(252)
        scale = min(1.0, 0.12 / max(vol, 0.01))
        scores = {"trend_band": trend, "risk_band": trend + x[:, 3]}
        if len(blocks) >= 24:
            coeff = fit(blocks)
            scores["rolling_ridge"] = x @ coeff
            log.append(
                {
                    "asof": str(m.dates[t].date()),
                    "observations": sum(len(y) for _, y in blocks),
                    "coefficients": coeff.tolist(),
                }
            )
        for key, score in scores.items():
            top = pool[np.argsort(-score, kind="stable")]
            keep = [i for i in top[:12] if i in prior[key]]
            picks = (keep + [j for j in top if j not in keep])[:6]
            size = 0.1
            if key != "trend_band":
                size *= scale
                if m.up[t, pool].mean() < 0.5:
                    picks = []
            prior[key] = set(picks)
            out[key][t][picks] = size
    return i0, out, log


def update_challenger(bars, folder):
    """Refresh the research model on completed D1 updates. Never imported as orders."""
    target = folder / "ridge_research.json"
    date = str(bars.market_date.max().date())
    m = portfolio.Market(bars)
    _, plans, log = targets(m, include_last=True)
    latest = max(plans["rolling_ridge"])
    if not log:
        raise ValueError("No matured training blocks")
    current = log[-1]
    result = {
        "role": "RESEARCH_ONLY",
        "deployment_allowed": False,
        "history_end": date,
        "asof": str(m.dates[latest].date()),
        "fit": current,
        "coefficient_order": [
            *portfolio.FACTORS,
            "momentum_x_lowvol",
            "reversal_x_liquidity",
            "momentum_x_liquidity",
        ],
        "previous": log[-2] if len(log) > 1 else None,
        "research_weights": {
            str(m.symbols[j]): float(x)
            for j, x in enumerate(plans["rolling_ridge"][latest])
            if x > 0
        },
    }
    # Never use the editable JSON as input to any account.
    payload = json.dumps(result, indent=2, allow_nan=False).encode("utf-8")
    if not target.exists() or target.read_bytes() != payload:
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(payload)
        tmp.replace(target)
    return result


def run(path, folder, source):
    bars, meta = sources.load(path, source)
    m = portfolio.Market(bars)
    i0, books, log = targets(m)
    result = []
    curves = {}
    for bps in (76, 152):
        for k, weights in books.items():
            a, trades, incidents = portfolio.simulate(m, weights, bps, record=True)
            a = a.iloc[i0:]
            nav = a.equity
            curves[f"{k}_{bps}"] = nav
            years = (nav.index[-1] - nav.index[0]).days / 365.25
            ann = nav.groupby(nav.index.year).last()
            ann = 100 * (ann / ann.shift().fillna(portfolio.CAPITAL) - 1)
            result.append(
                {
                    "rule": k,
                    "bps": bps,
                    "net_pct": float(100 * (nav.iloc[-1] / portfolio.CAPITAL - 1)),
                    "cagr_pct": float(
                        100 * ((nav.iloc[-1] / portfolio.CAPITAL) ** (1 / years) - 1)
                    ),
                    "dd_pct": float(
                        100
                        * (nav / nav.cummax().clip(lower=portfolio.CAPITAL) - 1).min()
                    ),
                    "avg_exposure_pct": float(100 * (a.gross / nav).mean()),
                    "fills": len(trades),
                    "incidents": len(incidents),
                    "calendar_pct": ann.to_dict(),
                }
            )
    folder.mkdir(exist_ok=True, parents=True)
    byday = pd.DataFrame(curves)
    byday.to_csv(folder / "portfolio.csv")
    report = {
        "input": meta,
        "start": str(m.dates[i0].date()),
        "end": str(m.dates[-1].date()),
        "models": len(log),
        "results": result,
    }
    (folder / "summary.json").write_text(json.dumps(report, indent=2, default=str))
    (folder / "coefficients.json").write_text(json.dumps(log, indent=2))
    print(folder, meta["symbols"], "refits", len(log))
    print(
        pd.DataFrame(result)
        .drop(columns="calendar_pct")
        .round(2)
        .to_string(index=False),
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--path", type=Path, default=SOURCE)
    p.add_argument(
        "--source", choices=["project", "history", "candles"], default="project"
    )
    run(**vars(p.parse_args()))
