"""Read-only adapters for PROJECT ALPHA D1, two public archives and MOEX ISS."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np
import pandas as pd

KEY = ["market_date", "symbol"]
BAR = ["open", "high", "low", "close", "volume", "value"]
SOURCES = {
    "candles": "rinapetuhova/moex-2010-2026",
    "history": "alexanderkobzar/moex-shares-prices-since-2004",
    "news": "kkhubiev/russian-financial-news",
}
PROJECT_HASH = "8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0"


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def candles(path):
    with ZipFile(path) as z:
        meta = pd.read_csv(z.open("moex_dataset/security_descriptions.csv"))
        equity = meta[meta.TYPE.isin(["common_share", "preferred_share"])]
        rows = []
        for symbol in sorted(equity.SECID.unique()):
            member = f"moex_dataset/market_candles/1day/{symbol}_1day.csv"
            if member not in z.namelist():
                continue
            frame = pd.read_csv(z.open(member))
            if not frame.ticker.eq(symbol).all() or not frame.interval.eq(24).all():
                raise ValueError(f"Unexpected candle identity in {member}")
            rows.append(frame.rename(columns={"ticker": "symbol", "begin": "market_date"}))
    return pd.concat(rows, ignore_index=True)[KEY + BAR]


def history(path):
    # No board or security type in this source. Keep historical codes separate.
    # A deliberately broad sensitivity universe, potentially including funds.
    d = pd.read_csv(path, low_memory=False).rename(columns={"isin": "isin_id"})
    d = d[
        d.is_russian.eq(True)
        & d.isin_id.str.startswith("RU", na=False)
        & d.secid.str.fullmatch("[A-Z][A-Z0-9]{2,5}", na=False)
        & d.volume.gt(0)
        & d.open.gt(0)
        & d.close.gt(0)
    ].copy()
    d["symbol"] = d.secid + "@" + d.isin_id
    d["value"] = d.close * d.volume
    return d.rename(columns={"tradedate": "market_date"})[KEY + BAR]


def load(path, source="project"):
    reader = {"project": pd.read_csv, "candles": candles, "history": history}[source]
    data = reader(path)
    info = {
        "source": SOURCES.get(source, "local CSV"),
        "sha256": digest(path),
        "turnover": "close x volume proxy" if source == "history" else "reported",
        "input_rows": len(data),
    }
    info["matches_v0131"] = info["sha256"] == PROJECT_HASH
    d = data[KEY + BAR].copy()
    if d.symbol.isna().any():
        raise ValueError("Missing symbol")
    d["symbol"] = d.symbol.astype(str).str.strip().str.upper()
    d["market_date"] = pd.to_datetime(d.market_date, errors="raise").dt.normalize()
    weekdays = d.market_date.dt.dayofweek < 5
    if d.market_date.isna().any() or d.symbol.eq("").any() or d[weekdays].duplicated(KEY).any():
        raise ValueError("Invalid key or duplicate symbol/date")
    for c in BAR:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    valid = (
        np.isfinite(d[BAR]).all(axis=1)
        & d[BAR].gt(0).all(axis=1)
        & d.high.ge(d[["open", "close", "low"]].max(axis=1))
        & d.low.le(d[["open", "close"]].min(axis=1))
    )
    info["invalid_bars"] = int((~valid).sum())
    d = d[valid & weekdays & (d.market_date >= "2007-01-01")]
    if d.empty:
        raise ValueError("No valid weekday bars from 2007")
    info.update(
        rows=len(d),
        symbols=d.symbol.nunique(),
        first=str(d.market_date.min().date()),
        last=str(d.market_date.max().date()),
    )
    return d.sort_values(KEY).reset_index(drop=True), info


def board_day(day, fetch=urlopen):
    """Historical board snapshot, including zero-trade records. No current roster."""
    url = (
        "https://iss.moex.com/iss/history/engines/stock/markets/shares/boards/TQBR/securities.json?"
    )
    frames, start = [], 0
    while True:
        params = {"date": str(day), "start": start, "iss.meta": "off"}
        with fetch(url + urlencode(params), timeout=30) as response:
            doc = json.load(response)
        cur = doc["history.cursor"]
        cursor = dict(zip(cur["columns"], cur["data"][0]))
        block = doc["history"]
        page = pd.DataFrame(block["data"], columns=block["columns"])
        if (
            cursor["INDEX"] != start
            or (start < cursor["TOTAL"] and page.empty)
            or start + len(page) > cursor["TOTAL"]
        ):
            raise ValueError(f"Incomplete ISS page for {day}")
        if not page.TRADEDATE.eq(str(day)).all() or not page.BOARDID.eq("TQBR").all():
            raise ValueError(f"Invalid board/date for {day}")
        frames.append(page)
        start += len(page)
        if start == cursor["TOTAL"]:
            break
        time.sleep(0.25)
    df = pd.concat(frames, ignore_index=True)
    if df.SECID.duplicated().any():
        raise ValueError("Ambiguous history, multiple rows per security")
    df.columns = df.columns.str.lower()
    return df.rename(columns={"secid": "symbol", "tradedate": "market_date"})


def collect(start: date, end: date, folder: Path):
    if end < start or end >= date.today():
        raise ValueError("Require completed dates, start <= end < today")
    folder.mkdir(exist_ok=True, parents=True)
    files = []
    while start <= end:
        path = folder / f"TQBR-{start}.csv"
        if not path.exists():
            page = board_day(start)
            tmp = path.with_suffix(".tmp")
            page.to_csv(tmp, index=False)
            tmp.replace(path)
            time.sleep(0.3)
        files.append(path)
        start += timedelta(days=1)
    result = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    if result.empty or result.duplicated(KEY).any():
        raise ValueError("Empty history or ambiguous bars")
    result["observed_trades"] = result.numtrades.gt(0) & result.volume.gt(0)
    result.to_csv(folder / f"{files[0].stem}_{end}.csv", index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Cache historical TQBR board snapshots")
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--folder", type=Path, required=True)
    collect(**vars(parser.parse_args()))
