from __future__ import annotations

import argparse
import datetime as dt
import importlib
import io
import json
import logging
import math
import os
import re
import sys
import time
import traceback
from pathlib import Path
from typing import Any

import pandas as pd
import requests

VERSION = "0.1.0"
CORE39 = [
    "AFKS", "AFLT", "ALRS", "CHMF", "FLOT", "GAZP", "GMKN", "HEAD", "IRAO",
    "LKOH", "MAGN", "MGNT", "MOEX", "MTLR", "MTSS", "NLMK", "NVTK", "OZON",
    "PHOR", "PLZL", "POSI", "ROSN", "RUAL", "SBER", "SBERP", "SIBN", "SMLT",
    "SNGS", "SNGSP", "SPBE", "SVCB", "T", "TATN", "TATNP", "TRNFP", "VKCO",
    "VTBR", "X5", "YDEX",
]

LOG = logging.getLogger("alpha_multi_source_history")


def setup_tls() -> None:
    """Use Windows native trust store while preserving certificate verification."""
    try:
        import truststore
        truststore.inject_into_ssl()
        LOG.info("TLS: truststore injected; certificate verification remains enabled")
    except ImportError:
        LOG.warning(
            "truststore is not installed. Install with: python -m pip install truststore. "
            "Requests will otherwise use its certifi bundle."
        )


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": "PROJECT-ALPHA-Research-Data-Collector/0.1 (+read-only)",
        "Accept": "application/json,text/csv,text/plain,*/*",
    })
    return s


def http_get(session: requests.Session, url: str, params: dict | None = None,
             timeout: int = 45, tries: int = 3) -> requests.Response:
    last_exc: Exception | None = None
    for attempt in range(1, tries + 1):
        try:
            r = session.get(url, params=params, timeout=timeout)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < tries:
                wait = min(20, 2 ** attempt)
                LOG.warning("HTTP %s for %s; retrying in %ss", r.status_code, url, wait)
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r
        except Exception as exc:
            last_exc = exc
            if attempt < tries:
                wait = min(15, 2 ** attempt)
                LOG.warning("Request attempt %s/%s failed: %s; retry in %ss", attempt, tries, exc, wait)
                time.sleep(wait)
    assert last_exc is not None
    raise last_exc


def write_csv(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8-sig")


def empty_bars() -> pd.DataFrame:
    return pd.DataFrame(columns=[
        "symbol", "timestamp", "market_date", "timeframe", "open", "high", "low", "close",
        "volume", "value", "source", "session", "volume_unit_status",
        "price_adjustment_status", "raw_symbol",
    ])


def numeric(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    for c in cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def normalize_frame(df: pd.DataFrame, symbol: str, timeframe: str, source: str,
                    volume_unit_status: str = "UNVERIFIED",
                    price_adjustment_status: str = "UNKNOWN",
                    raw_symbol: str | None = None) -> pd.DataFrame:
    if df is None or len(df) == 0:
        return empty_bars()
    x = df.copy()
    x.columns = [str(c).strip().lower().replace("<", "").replace(">", "") for c in x.columns]

    # Prefer an explicit UTC timestamp where supplied (GitHub/MarketHistory).
    # Keep the Moscow-local trading date separately for cross-provider matching.
    if "datetime_utc" in x.columns:
        x["datetime"] = x["datetime_utc"]
    elif "datetime_msk" in x.columns:
        x["datetime"] = x["datetime_msk"]

    if "datetime" not in x.columns and "timestamp" not in x.columns:
        if isinstance(x.index, pd.DatetimeIndex):
            x = x.reset_index()
            first = x.columns[0]
            x = x.rename(columns={first: "datetime"})
        elif "begin" in x.columns:
            x = x.rename(columns={"begin": "datetime"})
        elif "date" in x.columns:
            if "time" in x.columns:
                x["datetime"] = x["date"].astype(str) + " " + x["time"].astype(str)
            else:
                x = x.rename(columns={"date": "datetime"})

    if "timestamp" in x.columns and "datetime" not in x.columns:
        x = x.rename(columns={"timestamp": "datetime"})

    rename = {
        "vol": "volume", "value": "value",
    }
    x = x.rename(columns={k: v for k, v in rename.items() if k in x.columns and k != v})

    # Finam legacy exporter uses <DATE>=YYYYMMDD and <TIME>=HH:MM:SS.
    if "datetime" not in x.columns and "date" in x.columns:
        if "time" in x.columns:
            x["datetime"] = x["date"].astype(str) + " " + x["time"].astype(str)
        else:
            x["datetime"] = x["date"]

    if "datetime" not in x.columns:
        return empty_bars()

    parsed = pd.to_datetime(x["datetime"], errors="coerce")
    # Naive MOEX/Finam timestamps are exchange-local (Europe/Moscow).
    # Explicitly zoned timestamps remain in their supplied timezone, then convert to UTC.
    if getattr(parsed.dt, "tz", None) is None:
        parsed = parsed.dt.tz_localize("Europe/Moscow", ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
    else:
        parsed = parsed.dt.tz_convert("UTC")
    x["timestamp"] = parsed
    x["market_date"] = x["timestamp"].dt.tz_convert("Europe/Moscow").dt.strftime("%Y-%m-%d")

    for c in ["open", "high", "low", "close", "volume", "value"]:
        if c not in x.columns:
            x[c] = pd.NA
    x = numeric(x, ["open", "high", "low", "close", "volume", "value"])
    x["symbol"] = symbol.upper()
    x["timeframe"] = timeframe
    x["source"] = source
    x["session"] = x["session"] if "session" in x.columns else "UNKNOWN"
    x["volume_unit_status"] = volume_unit_status
    x["price_adjustment_status"] = price_adjustment_status
    x["raw_symbol"] = raw_symbol or symbol
    x = x[[
        "symbol", "timestamp", "market_date", "timeframe", "open", "high", "low", "close", "volume",
        "value", "source", "session", "volume_unit_status", "price_adjustment_status", "raw_symbol"
    ]]
    x = x.dropna(subset=["timestamp", "open", "high", "low", "close"])
    x = x.sort_values("timestamp").drop_duplicates(["symbol", "timestamp", "timeframe", "source"])
    return x.reset_index(drop=True)


def get_iss_table(payload: dict, block: str) -> tuple[list[str], list]:
    obj = payload.get(block, {}) if isinstance(payload, dict) else {}
    return obj.get("columns", []), obj.get("data", [])


def fetch_moex_symbol(session: requests.Session, symbol: str, start_date: str, end_date: str,
                      max_pages: int, delay: float) -> tuple[pd.DataFrame, dict]:
    base = f"https://iss.moex.com/iss/engines/stock/markets/shares/securities/{symbol}"
    audit: dict[str, Any] = {"symbol": symbol, "source": "MOEX_ISS", "status": "STARTED"}
    try:
        br = http_get(session, base + "/candleborders.json", timeout=30)
        cols, rows = get_iss_table(br.json(), "borders")
        border_rows = [dict(zip(cols, r)) for r in rows]
        daily = [r for r in border_rows if int(r.get("interval", -1)) == 24]
        if not daily:
            audit.update(status="NO_DAILY_CANDLE_BORDER", detail="No interval=24 border row")
            return empty_bars(), audit
        min_date = str(daily[0].get("begin", ""))[:10]
        max_date = str(daily[0].get("end", ""))[:10]
        effective_start = max(start_date, min_date) if min_date else start_date
        effective_end = min(end_date, max_date) if max_date else end_date
        audit.update({"first_available": min_date, "last_available": max_date,
                      "requested_from": start_date, "requested_to": end_date,
                      "effective_from": effective_start, "effective_to": effective_end})
        if effective_start > effective_end:
            audit.update(status="NO_OVERLAP")
            return empty_bars(), audit

        all_rows: list[dict] = []
        offset = 0
        pages = 0
        while pages < max_pages:
            params = {"from": effective_start, "till": effective_end, "interval": 24, "start": offset}
            r = http_get(session, base + "/candles.json", params=params, timeout=45)
            payload = r.json()
            ccols, crows = get_iss_table(payload, "candles")
            pages += 1
            page_rows = [dict(zip(ccols, row)) for row in crows]
            LOG.info("MOEX %s: page %s, rows %s (start=%s)", symbol, pages, len(page_rows), offset)
            if not page_rows:
                break
            all_rows.extend(page_rows)
            offset += len(page_rows)
            if len(page_rows) < 500:
                break
            time.sleep(delay)
        frame = pd.DataFrame(all_rows)
        if len(frame):
            frame = frame.rename(columns={"begin": "datetime"})
            frame = normalize_frame(frame, symbol, "1d", "MOEX_ISS",
                                    volume_unit_status="MOEX_ISS_NATIVE_UNIT_KEEP_RAW",
                                    price_adjustment_status="UNKNOWN_RAW_EXCHANGE_CANDLES")
        else:
            frame = empty_bars()
        audit.update({"status": "ROWS_RETURNED" if len(frame) else "NO_ROWS",
                      "rows": int(len(frame)), "pages": pages,
                      "first_returned": str(frame.timestamp.min()) if len(frame) else None,
                      "last_returned": str(frame.timestamp.max()) if len(frame) else None})
        return frame, audit
    except Exception as exc:
        audit.update(status="ERROR", error=repr(exc))
        return empty_bars(), audit


def finam_imports():
    try:
        from finam import Exporter, Market, Timeframe  # type: ignore
    except Exception:
        from finam import Exporter, Market  # type: ignore
        try:
            from finam.const import Timeframe  # type: ignore
        except Exception as exc:
            raise ImportError("finam-export installed, but Timeframe enum could not be imported") from exc
    return Exporter, Market, Timeframe


def normalize_finam_df(df: pd.DataFrame, symbol: str) -> pd.DataFrame:
    x = df.copy()
    if isinstance(x.index, pd.DatetimeIndex):
        x.index.name = "datetime"
    x = x.reset_index()
    x.columns = [str(c).strip().lower().replace("<", "").replace(">", "") for c in x.columns]
    if "datetime" not in x.columns:
        if "index" in x.columns:
            x = x.rename(columns={"index": "datetime"})
        elif "date" in x.columns:
            if "time" in x.columns:
                x["datetime"] = x["date"].astype(str) + " " + x["time"].astype(str)
            else:
                x = x.rename(columns={"date": "datetime"})
    if "vol" in x.columns and "volume" not in x.columns:
        x = x.rename(columns={"vol": "volume"})
    return normalize_frame(x, symbol, "1d", "FINAM_EXPORT",
                           volume_unit_status="FINAM_NATIVE_UNIT_KEEP_RAW",
                           price_adjustment_status="UNKNOWN_RAW_FINAM_EXPORT")


def fetch_finam(symbols: list[str], start_date: str, end_date: str,
                delay: float) -> tuple[pd.DataFrame, list[dict]]:
    records: list[pd.DataFrame] = []
    audits: list[dict] = []
    try:
        Exporter, Market, Timeframe = finam_imports()
        exporter = Exporter()
    except Exception as exc:
        return empty_bars(), [{"symbol": "*", "source": "FINAM_EXPORT", "status": "SKIPPED_NOT_INSTALLED_OR_IMPORT_ERROR",
                               "error": repr(exc), "install": "python -m pip install finam-export"}]

    tf = getattr(Timeframe, "DAILY", None)
    if tf is None:
        tf = getattr(Timeframe, "D1", None)
    if tf is None:
        return empty_bars(), [{"symbol": "*", "source": "FINAM_EXPORT", "status": "UNSUPPORTED_TIMEFRAME_ENUM",
                               "detail": str(Timeframe)}]

    dfrom = dt.date.fromisoformat(start_date)
    dto = dt.date.fromisoformat(end_date)
    for i, symbol in enumerate(symbols, 1):
        a = {"symbol": symbol, "source": "FINAM_EXPORT", "status": "STARTED"}
        try:
            match = None
            for key in ("code", "name"):
                try:
                    candidate = exporter.lookup(**{key: symbol, "market": Market.SHARES})
                    if candidate is not None and len(candidate):
                        match = candidate
                        break
                except Exception:
                    continue
            if match is None or not len(match):
                a.update(status="NOT_FOUND")
                audits.append(a)
                continue

            # Exact-code preference when the lookup result exposes a code column.
            if "code" in getattr(match, "columns", []):
                exact = match[match["code"].astype(str).str.upper() == symbol.upper()]
                if len(exact):
                    match = exact
            asset_id = match.index[0]
            a["asset_id"] = str(asset_id)
            try:
                raw = exporter.download(asset_id, market=Market.SHARES,
                                        start_date=dfrom, end_date=dto,
                                        timeframe=tf, delay=delay)
            except TypeError:
                # Compatibility path for library releases that don't expose delay.
                raw = exporter.download(asset_id, market=Market.SHARES,
                                        start_date=dfrom, end_date=dto, timeframe=tf)
            frame = normalize_finam_df(raw, symbol) if isinstance(raw, pd.DataFrame) and len(raw) else empty_bars()
            if len(frame):
                records.append(frame)
            a.update(status="ROWS_RETURNED" if len(frame) else "NO_ROWS", rows=int(len(frame)),
                     first_returned=str(frame.timestamp.min()) if len(frame) else None,
                     last_returned=str(frame.timestamp.max()) if len(frame) else None)
        except Exception as exc:
            a.update(status="ERROR", error=repr(exc))
        audits.append(a)
        LOG.info("Finam %s/%s %s: %s (%s rows)", i, len(symbols), symbol, a["status"], a.get("rows", 0))
        time.sleep(delay)
    return (pd.concat(records, ignore_index=True) if records else empty_bars()), audits


def parse_ndjson_or_json(text: str) -> pd.DataFrame:
    text = text.strip()
    if not text:
        return pd.DataFrame()
    try:
        return pd.read_json(io.StringIO(text), lines=True)
    except Exception:
        obj = json.loads(text)
        if isinstance(obj, list):
            return pd.DataFrame(obj)
        if isinstance(obj, dict):
            for k in ("data", "bars", "results", "items"):
                if isinstance(obj.get(k), list):
                    return pd.DataFrame(obj[k])
            return pd.DataFrame([obj])
        return pd.DataFrame()


def fetch_markethistory(symbols: list[str], delay: float) -> tuple[pd.DataFrame, list[dict]]:
    session = make_session()
    out: list[pd.DataFrame] = []
    audits: list[dict] = []
    for i, symbol in enumerate(symbols, 1):
        url = f"https://getmarkethistory.com/api/v1/bars/stocks/ru/{symbol}/1d"
        a = {"symbol": symbol, "source": "MARKETHISTORY_FREE_PREVIEW", "status": "STARTED"}
        try:
            r = http_get(session, url, timeout=30, tries=2)
            frame_raw = parse_ndjson_or_json(r.text)
            frame = normalize_frame(frame_raw, symbol, "1d", "MARKETHISTORY_FREE_PREVIEW",
                                    volume_unit_status="SHARES_PER_PROVIDER_SCHEMA",
                                    price_adjustment_status="RAW_UNADJUSTED_PER_PROVIDER_SCHEMA")
            if len(frame):
                out.append(frame)
            a.update(status="ROWS_RETURNED" if len(frame) else "NO_ROWS", rows=int(len(frame)),
                     http_status=r.status_code,
                     first_returned=str(frame.timestamp.min()) if len(frame) else None,
                     last_returned=str(frame.timestamp.max()) if len(frame) else None)
        except requests.HTTPError as exc:
            code = getattr(exc.response, "status_code", None)
            a.update(status="NOT_AVAILABLE_OR_HTTP_ERROR", http_status=code, error=repr(exc))
        except Exception as exc:
            a.update(status="ERROR", error=repr(exc))
        audits.append(a)
        LOG.info("MarketHistory %s/%s %s: %s (%s rows)", i, len(symbols), symbol, a["status"], a.get("rows", 0))
        time.sleep(delay)
    return (pd.concat(out, ignore_index=True) if out else empty_bars()), audits


def fetch_github_dataset(symbols: list[str]) -> tuple[pd.DataFrame, list[dict]]:
    session = make_session()
    urls = {
        "1w": "https://raw.githubusercontent.com/vitalio1895/moex-candles/main/combined/1w_weekly_all_tickers.csv",
        "1d": "https://raw.githubusercontent.com/vitalio1895/moex-candles/main/combined/1d_daily_all_tickers.csv",
    }
    frames: list[pd.DataFrame] = []
    audits: list[dict] = []
    wanted = {s.upper() for s in symbols}
    for tf, url in urls.items():
        try:
            r = http_get(session, url, timeout=60, tries=3)
            raw = pd.read_csv(io.StringIO(r.text))
            raw.columns = [str(c).strip().lower() for c in raw.columns]
            if "ticker" not in raw.columns:
                raise ValueError(f"Expected ticker column; got {list(raw.columns)}")
            raw["ticker"] = raw["ticker"].astype(str).str.upper()
            raw = raw[raw["ticker"].isin(wanted)].copy()
            for sym, group in raw.groupby("ticker"):
                norm = normalize_frame(group, sym, tf, "GITHUB_VITALIO_MOEX_CANDLES",
                                       volume_unit_status="UNVERIFIED_PER_DATASET_README",
                                       price_adjustment_status="UNADJUSTED_PER_DATASET_README",
                                       raw_symbol=sym)
                if len(norm):
                    frames.append(norm)
            for sym in symbols:
                g = raw[raw["ticker"] == sym]
                audits.append({"symbol": sym, "source": "GITHUB_VITALIO_MOEX_CANDLES", "timeframe": tf,
                               "status": "ROWS_RETURNED" if len(g) else "NOT_IN_DATASET",
                               "rows": int(len(g)),
                               "first_returned": str(g["datetime_utc"].min()) if len(g) and "datetime_utc" in g else None,
                               "last_returned": str(g["datetime_utc"].max()) if len(g) and "datetime_utc" in g else None,
                               "http_status": r.status_code})
        except Exception as exc:
            audits.append({"symbol": "*", "source": "GITHUB_VITALIO_MOEX_CANDLES", "timeframe": tf,
                           "status": "ERROR", "error": repr(exc)})
    return (pd.concat(frames, ignore_index=True) if frames else empty_bars()), audits


def quality_summary(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["source", "timeframe", "symbols", "rows", "first", "last", "duplicates", "bad_ohlc"])
    x = df.copy()
    max_oc = x[["open", "close"]].max(axis=1)
    min_oc = x[["open", "close"]].min(axis=1)
    x["bad_ohlc"] = (x["high"] < max_oc) | (x["low"] > min_oc) | (x["high"] < x["low"])
    rows = []
    for (source, tf), g in x.groupby(["source", "timeframe"]):
        dup = int(g.duplicated(["symbol", "timestamp"]).sum())
        rows.append({"source": source, "timeframe": tf, "symbols": int(g.symbol.nunique()),
                     "rows": int(len(g)), "first": str(g.timestamp.min()), "last": str(g.timestamp.max()),
                     "duplicates": dup, "bad_ohlc": int(g.bad_ohlc.sum())})
    return pd.DataFrame(rows)


def cross_source_daily_compare(df: pd.DataFrame) -> pd.DataFrame:
    x = df[df["timeframe"] == "1d"].copy()
    if x.empty:
        return pd.DataFrame()
    # market_date is derived after converting each provider's bar-open timestamp to Moscow time.
    w = x.pivot_table(index=["symbol", "market_date"], columns="source", values="close", aggfunc="last").reset_index()
    src_cols = [c for c in w.columns if c not in ("symbol", "market_date")]
    for i, a in enumerate(src_cols):
        for b in src_cols[i + 1:]:
            w[f"diff_{a}_vs_{b}_rub"] = w[a] - w[b]
            w[f"diff_{a}_vs_{b}_pct"] = (w[a] / w[b] - 1.0) * 100.0
    return w


def load_symbols(args) -> list[str]:
    if args.symbols:
        return list(dict.fromkeys([x.strip().upper() for x in args.symbols.split(",") if x.strip()]))
    if args.symbols_file:
        p = Path(args.symbols_file)
        if not p.exists():
            raise FileNotFoundError(f"Symbols file not found: {p}")
        if p.suffix.lower() == ".csv":
            df = pd.read_csv(p, sep=None, engine="python", encoding_errors="replace")
            col = next((c for c in df.columns if str(c).strip().lower() in ("secid", "symbol", "ticker")), None)
            if not col:
                raise ValueError(f"No SECID/symbol/ticker column in {p}; columns={list(df.columns)}")
            syms = df[col].dropna().astype(str).str.strip().str.upper().tolist()
        else:
            syms = [x.strip().upper() for x in p.read_text(encoding="utf-8-sig").splitlines() if x.strip() and not x.startswith("#")]
        return list(dict.fromkeys(syms))
    return CORE39.copy()


def write_report(outdir: Path, summary: pd.DataFrame, audits: list[dict], symbols: list[str],
                 start: str, end: str, sources: list[str]) -> None:
    lines = [
        "# PROJECT ALPHA — Multi-Source Historical Data v0.1",
        "",
        f"- Generated UTC: {dt.datetime.now(dt.timezone.utc).isoformat()}",
        f"- Requested symbols: {len(symbols)}",
        f"- Requested range: {start} to {end}",
        f"- Sources requested: {', '.join(sources)}",
        "- This run is read-only. It does not connect to QUIK, change source files, or submit orders.",
        "- Source files are retained separately; no cross-source blending or price replacement is performed.",
        "",
        "## Download summary",
        "",
    ]
    if summary.empty:
        lines.append("No rows returned.")
    else:
        lines.append("```text")
        lines.append(summary.to_string(index=False))
        lines.append("```")
    lines += ["", "## Provider audit", ""]
    for a in audits:
        lines.append(f"- {a.get('source')} / {a.get('symbol')} / {a.get('timeframe', '')}: {a.get('status')} — rows={a.get('rows', 0)}; {a.get('error', a.get('detail', ''))}")
    lines += [
        "", "## Critical interpretation rules", "",
        "1. MOEX ISS is the primary exchange reference. The public candle endpoint only returns bars within the security's advertised candle borders.",
        "2. Finam is retained as an independent export source. Exporter availability, ticker mapping, and export terms may change; raw units must be checked.",
        "3. The GitHub vitalio1895 dataset is a community dataset: weekly bars start in 2015 and daily bars in 2022 for 30 liquid names. Its README reports 25/25 close matches against MOEX for 1–7 Sep 2026, but warns that volume units are unresolved and corporate actions are not adjusted.",
        "4. MarketHistory documents Russian main-board shares (including delisted securities) as 1-minute bars since December 2011. Without a key, the free preview returns only the latest 100 daily bars per ticker. This script uses only that free preview and does not download full history.",
        "5. Never combine these files for a backtest until timezone, price adjustment, volume units, session definitions, duplicates, missing bars, ticker changes and corporate actions are reconciled.",
        "6. All data are for research. No source in this package grants trading approval or confirms SberInvest/QUIK tradability.",
        "",
        "## Files",
        "",
        "- `moex_iss_d1.csv`",
        "- `finam_export_d1.csv`",
        "- `github_moex_candles.csv`",
        "- `markethistory_free_preview_d1.csv`",
        "- `all_sources_normalized_separate.csv` (source-tagged union; not deduplicated across providers)",
        "- `cross_source_daily_close_compare.csv`",
        "- `provider_audit.json`",
        "- `data_quality_summary.csv`",
    ]
    (outdir / "PROJECT_ALPHA_MULTI_SOURCE_HISTORY_V01.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only multi-source MOEX historical market data collector")
    parser.add_argument("--symbols", default="", help="Comma-separated SECID list")
    parser.add_argument("--symbols-file", default="", help="TXT or CSV with SECID/symbol/ticker column")
    parser.add_argument("--from-date", default="2007-01-01")
    parser.add_argument("--till-date", default=dt.date.today().isoformat())
    parser.add_argument("--sources", default="moex,finam,github,markethistory",
                        help="Comma-separated: moex,finam,github,markethistory")
    parser.add_argument("--output", default="", help="Output directory")
    parser.add_argument("--moex-max-pages", type=int, default=100)
    parser.add_argument("--delay", type=float, default=0.35, help="Delay between requests")
    parser.add_argument("--finam-delay", type=float, default=2.5, help="Finam throttle delay (seconds)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    setup_tls()
    symbols = load_symbols(args)
    sources = [s.strip().lower() for s in args.sources.split(",") if s.strip()]
    allowed = {"moex", "finam", "github", "markethistory"}
    unknown = set(sources) - allowed
    if unknown:
        raise ValueError(f"Unknown sources: {sorted(unknown)}; allowed: {sorted(allowed)}")
    if dt.date.fromisoformat(args.from_date) > dt.date.fromisoformat(args.till_date):
        raise ValueError("from-date must be <= till-date")

    outdir = Path(args.output) if args.output else Path(__file__).resolve().parent / f"output_{dt.date.today().strftime('%Y%m%d')}"
    outdir.mkdir(parents=True, exist_ok=True)
    session = make_session()
    frames: list[pd.DataFrame] = []
    audits: list[dict] = []

    if "moex" in sources:
        moex_frames = []
        for i, symbol in enumerate(symbols, 1):
            LOG.info("MOEX ISS %s/%s: %s", i, len(symbols), symbol)
            f, a = fetch_moex_symbol(session, symbol, args.from_date, args.till_date,
                                     args.moex_max_pages, args.delay)
            if len(f): moex_frames.append(f)
            audits.append(a)
            time.sleep(args.delay)
        moex = pd.concat(moex_frames, ignore_index=True) if moex_frames else empty_bars()
        write_csv(moex, outdir / "moex_iss_d1.csv")
        if len(moex): frames.append(moex)

    if "finam" in sources:
        finam, a = fetch_finam(symbols, args.from_date, args.till_date, args.finam_delay)
        write_csv(finam, outdir / "finam_export_d1.csv")
        audits.extend(a)
        if len(finam): frames.append(finam)

    if "github" in sources:
        github, a = fetch_github_dataset(symbols)
        write_csv(github, outdir / "github_moex_candles.csv")
        audits.extend(a)
        if len(github): frames.append(github)

    if "markethistory" in sources:
        mh, a = fetch_markethistory(symbols, args.delay)
        write_csv(mh, outdir / "markethistory_free_preview_d1.csv")
        audits.extend(a)
        if len(mh): frames.append(mh)

    union = pd.concat(frames, ignore_index=True) if frames else empty_bars()
    if len(union):
        union = union.sort_values(["source", "symbol", "timeframe", "timestamp"]).reset_index(drop=True)
    write_csv(union, outdir / "all_sources_normalized_separate.csv")
    compare = cross_source_daily_compare(union) if len(union) else pd.DataFrame()
    write_csv(compare, outdir / "cross_source_daily_close_compare.csv")
    q = quality_summary(union)
    write_csv(q, outdir / "data_quality_summary.csv")

    (outdir / "provider_audit.json").write_text(json.dumps({
        "version": VERSION,
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "symbols_requested": symbols,
        "from_date": args.from_date,
        "till_date": args.till_date,
        "sources_requested": sources,
        "rows_total": int(len(union)),
        "audits": audits,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(outdir, q, audits, symbols, args.from_date, args.till_date, sources)

    LOG.info("MULTI-SOURCE COLLECTION COMPLETE")
    LOG.info("Symbols=%s; rows=%s; output=%s", len(symbols), len(union), outdir)
    LOG.info("Report: %s", outdir / "PROJECT_ALPHA_MULTI_SOURCE_HISTORY_V01.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
