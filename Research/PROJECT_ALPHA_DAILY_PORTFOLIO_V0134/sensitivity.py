"""Companion diagnostics for unresolved halts and the return on a money market fund."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from lab import BASE, CUT, TRACK, stats
from portfolio import ADAPTIVE, CAPITAL, Market, simulate
from sources import digest, load


def fund_curve(path, dates):
    """SBMM, first observed open to final close with both costs, no interest proxy."""
    fund = pd.read_csv(path, usecols=["datetime", "ticker", "open", "close", "volume"])
    fund = fund[(fund.ticker == "SBMM") & (fund.volume > 0)]
    fund = fund.set_index(pd.to_datetime(fund.datetime)).reindex(dates)
    if not (fund.open.iloc[0] > 0 and fund.close.iloc[-1] > 0):
        raise ValueError("No matched SBMM endpoints")
    fee = BASE / 20000
    price = fund.open.iloc[0] * (1 + fee)
    qty = np.floor(CAPITAL / price)
    equity = CAPITAL - qty * price + qty * fund.close.ffill() * (1 - fee)
    return dict(
        strategy="SBMM",
        first=dates[0],
        last=dates[-1],
        entry=fund.open.iloc[0],
        exit=fund.close.iloc[-1],
        missing=int(fund.close.isna().sum()),
        **stats(equity),
        sha256=digest(path),
    )


def run(path, fund, output):
    bars, _ = load(path, "candles")
    m = Market(bars)
    dates = m.dates[m.dates >= CUT]
    ref = fund_curve(fund, dates)
    print(ref, flush=True)
    output.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([ref]).to_csv(output / "money_market.csv", index=False)
    results = []
    # Compare the same fixed strategies. A dynamic rule would also change its
    # model choices when the treatment of halts changes.
    for offset in (0, 5, 10, 15):
        weights = m.targets(offset)
        for name in TRACK:
            if name == ADAPTIVE:
                continue
            daily, _, errors = simulate(m, weights[name], BASE, stale_limit=None)
            before = daily.equity[daily.index < CUT].iloc[-1]
            results.append(
                dict(
                    strategy=name,
                    offset=offset,
                    **stats(daily.loc[dates, "equity"], before),
                    final_stale=daily.stale.iloc[-1],
                    scale_breaks=len(errors),
                )
            )
    out = pd.DataFrame(results)
    out.to_csv(output / "carry_halts.csv", index=False)
    print(out.round(4).to_string(index=False))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--path", type=Path, required=True)
    p.add_argument("--fund", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    run(**vars(p.parse_args()))
