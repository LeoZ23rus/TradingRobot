"""Companion checks for V0136. Diagnostics do not change portfolio signals or balances."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

from .news import MSK


def world(path):
    rows = []
    for key, name in [("ff", "US"), ("ffdev", "Developed ex-US"), ("ffem", "Emerging")]:
        with ZipFile(path / (key + ".zip")) as z:
            body = z.read(z.namelist()[0]).decode("latin1")
        entries = re.findall(r"^\s*(\d{6})\s*,\s*(-?[0-9.]+)", body, re.MULTILINE)
        v = pd.Series(
            {d: float(r) for d, r in entries if float(r) != -99.99}
        ).sort_index()
        x = v.loc["199101":"202512"]
        if len(x) != 420 or not np.isfinite(v).all():
            raise ValueError("French monthly factor coverage")
        rows.append(
            {
                "factor_market": name,
                "first": v.index[0],
                "last": v.index[-1],
                "months": len(v),
                "mean_month_1991_2025_pct": x.mean(),
                "worst_month_1991_2025_pct": x.min(),
                "worst_date": x.idxmin(),
                "losing_months_1991_2025": int(x.lt(0).sum()),
            }
        )
    return rows


def comparison(frame, ref, trial="relative"):
    """Paired circular bootstrap. Values are total return differences in points."""
    returns = np.log(frame / frame.shift(1, fill_value=1e6)).to_numpy()
    n = len(frame)
    rng = np.random.default_rng(136)
    starts = rng.integers(n, size=(4000, (n + 19) // 20))
    index = ((starts[:, :, None] + np.arange(20)) % n).reshape(len(starts), -1)[:, :n]
    a = returns[:, frame.columns.get_loc(trial)]
    b = returns[:, frame.columns.get_loc(ref)]
    diffs = 100 * (np.exp(a[index].sum(axis=1)) - np.exp(b[index].sum(axis=1)))
    return {
        "difference_pp": 100 * (frame[trial].iloc[-1] - frame[ref].iloc[-1]) / 1e6,
        "paired_20_session_p025_p50_p975_pp": np.quantile(
            diffs, [0.025, 0.5, 0.975]
        ).tolist(),
        "difference_excluding_2023_pp": 100
        * (
            np.exp(a[frame.index.year != 2023].sum())
            - np.exp(b[frame.index.year != 2023].sum())
        ),
    }


def timing(ticks, quotes, time):
    """Reprice fixed quantities. Neither a fill guarantee nor an alternative account."""
    q = quotes[quotes.begin.str.endswith(time)]
    r = ticks.merge(
        q,
        how="left",
        left_on=["day", "symbol"],
        right_on=["day", "ticker"],
        validate="many_to_one",
    )
    r = r[r.open > 0].copy()
    sign = np.sign(r.units)
    base_mid = r.price / (1 + sign * 0.0003)
    if ((r.open / base_mid - 1).abs() > 0.50).any():
        raise ValueError("Scale mismatch in intraday data")
    adjusted = r.open * (1 + sign * 0.0003)
    delta = (r.price - adjusted) * r.units + (
        r.cost - adjusted * r.units.abs() * 0.0035
    )
    return {
        "time": time,
        "matches": len(r),
        "stock_receipts": len(ticks),
        "matched_ids": r.id.nunique(),
        "net_change_rub": float(delta.sum()),
        "median_abs_change_bps": float((r.open / base_mid - 1).abs().median() * 10000),
        "missing": sorted(set(ticks.id) - set(r.id)),
    }


def study(path, inputs, output):
    names = [
        "relative",
        "relative_cash",
        "scaled_relative",
        "scaled_passive",
        "scaled_lower",
        "scaled_double",
        "passive",
        "legacy_reserve",
        "double",
        "lower",
    ]
    frame = pd.concat(
        [
            pd.read_csv(
                path / name / "replay_days.csv", index_col=0, parse_dates=[0]
            ).closing_equity.rename(name)
            for name in names
        ],
        axis=1,
    )
    if frame.isna().any().any() or not frame.index.is_unique:
        raise ValueError("Misaligned results")
    fund = pd.read_csv(inputs / "sbmm.csv", index_col=0, parse_dates=[0]).reindex(
        frame.index
    )
    first = fund.open.iloc[0] * 1.0038
    qty = np.floor(1e6 / first)
    frame["hold"] = 1e6 - qty * first + qty * fund.close.ffill() * 0.9962
    result = {
        "hold_units": int(qty),
        "missing_fund_days": int(fund.close.isna().sum()),
        "vs_same_constraints": comparison(frame, "passive"),
        "vs_immediate_entry": comparison(frame, "hold"),
        "scaled_vs_entry": comparison(frame, "hold", "scaled_relative"),
        "scaled_vs_control": comparison(frame, "scaled_passive", "scaled_relative"),
    }
    result["totals_pct"] = ((frame.iloc[-1] / 1e6 - 1) * 100).to_dict()
    result["dd_pct"] = (
        (frame / frame.cummax().clip(lower=1e6) - 1).min() * 100
    ).to_dict()
    result["common_Jan_2026_pct"] = (
        (frame.loc["2026-01-30"] / 1e6 - 1) * 100
    ).to_dict()
    annual = (
        (1 + frame.pct_change(fill_method=None).fillna(frame.iloc[0] / 1e6 - 1))
        .groupby(frame.index.year)
        .prod()
        - 1
    ) * 100
    output.mkdir(parents=True, exist_ok=True)
    annual.to_csv(output / "annual.csv")
    frame.to_csv(output / "curves.csv")
    tick = pd.read_csv(path / "relative" / "replay_fills.csv")
    tick["day"] = (
        pd.to_datetime(tick.time, unit="s", utc=True)
        .dt.tz_convert(MSK)
        .dt.tz_localize(None)
        .dt.normalize()
    )
    stocks = tick[tick.symbol != "SBMM"].copy()
    stock_net = stocks.net_realized.sum()
    if (stocks.groupby("symbol").units.sum() != 0).any():
        raise ValueError("Expected closed stock sleeve for the attribution")
    result.update(
        stock_net_rub=stock_net,
        fund_net_including_exit_rub=frame.relative.iloc[-1] - 1e6 - stock_net,
        last_stock_fill=str(stocks.day.max().date()),
        first_fund_fill=str(tick.loc[tick.symbol == "SBMM", "day"].min().date()),
    )
    if (inputs / "intraday.csv").exists():
        quotes = pd.read_csv(inputs / "intraday.csv")
        quotes["day"] = pd.to_datetime(quotes.begin).dt.normalize()
        result["timing"] = [
            timing(stocks, quotes, t) for t in ("10:10:00", "10:20:00", "10:30:00")
        ]
    other = pd.read_csv(path / "scaled_relative" / "replay_fills.csv")
    sleeve = other[other.symbol != "SBMM"].copy()
    if (sleeve.groupby("symbol").units.sum() != 0).any():
        raise ValueError("Open equity in scaled attribution")
    result["scaled_stock_net_rub"] = sleeve.net_realized.sum()
    result["scaled_fund_net_including_exit_rub"] = (
        frame.scaled_relative.iloc[-1] - 1e6 - sleeve.net_realized.sum()
    )
    if (inputs / "intraday.csv").exists():
        sleeve["day"] = (
            pd.to_datetime(sleeve.time, unit="s", utc=True)
            .dt.tz_convert(MSK)
            .dt.tz_localize(None)
            .dt.normalize()
        )
        result["scaled_timing"] = [
            timing(sleeve, quotes, t) for t in ("10:10:00", "10:20:00", "10:30:00")
        ]
    if (inputs / "ff.zip").exists():
        pd.DataFrame(world(inputs)).to_csv(output / "global.csv", index=False)
    if (inputs / "cbr.csv").exists():
        k = pd.read_csv(
            inputs / "cbr.csv", index_col=0, parse_dates=[0]
        ).key_rate.sort_index()
        lag = k.reindex(frame.index - pd.Timedelta(days=1), method="ffill")
        changes = frame.div(frame.shift(1, fill_value=1e6))
        groups = pd.cut(
            lag.to_numpy(), [-1, 10, 15, 100], labels=["<=10", "10-15", ">15"]
        )
        if groups.isna().any():
            raise ValueError("Missing CBR observation")
        table = (changes.groupby(groups, observed=True).prod() - 1) * 100
        table["sessions"] = changes.groupby(groups, observed=True).size()
        table.to_csv(output / "cbr_regimes.csv")
    (output / "evidence.json").write_text(
        json.dumps(result, indent=2, allow_nan=False), encoding="utf-8"
    )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("path", "inputs", "output"):
        p.add_argument(key, type=Path)
    print(json.dumps(study(**vars(p.parse_args())), indent=2))
