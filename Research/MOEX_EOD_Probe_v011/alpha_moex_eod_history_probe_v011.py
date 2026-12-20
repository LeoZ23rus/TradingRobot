#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PROJECT ALPHA — MOEX Daily EOD History Feasibility Probe v0.1

Purpose:
- Test whether MOEX ISS's public candles endpoint returns multi-year daily candles
  for a small, representative sample of Russian equities.
- Determine actual first/last available dates, response volume, pagination behavior,
  and any access/endpoint restrictions BEFORE designing a broad historical download.

Safety:
- Read-only HTTP requests to MOEX ISS only.
- No QUIK connection, no broker connection, no order placement.
- Does not modify existing TradingRobotData files.
- This is a feasibility probe, not a trading strategy.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import quote

# Use the Windows native certificate store (CryptoAPI), matching curl.exe/Schannel.
# This keeps certificate verification ENABLED; never use verify=False here.
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError as exc:
    raise SystemExit(
        "Missing dependency 'truststore'. Install with: "
        "python -m pip install truststore"
    ) from exc

import requests

DEFAULT_SYMBOLS = [
    "SBER", "GAZP", "LKOH", "ROSN", "NVTK",
    "VTBR", "MOEX", "YDEX", "OZON", "TATN",
]

BASE_URL = "https://iss.moex.com/iss/engines/stock/markets/shares/securities/{secid}/candles.json"

def valid_symbol(s: str) -> str:
    v = str(s).strip().upper()
    if not re.fullmatch(r"[A-Z0-9._-]{1,20}", v):
        raise ValueError(f"Invalid security code: {s!r}")
    return v

def parse_response_payload(payload: dict[str, Any]) -> tuple[list[str], list[list[Any]], dict[str, Any]]:
    block = payload.get("candles")
    if not isinstance(block, dict):
        raise ValueError(f"Response has no 'candles' block; keys={list(payload)[:20]}")
    columns = block.get("columns") or []
    rows = block.get("data") or []
    metadata = block.get("metadata") or {}
    if not isinstance(columns, list) or not isinstance(rows, list):
        raise ValueError("Unexpected candles block schema")
    return [str(c) for c in columns], rows, metadata

def request_json(session: requests.Session, url: str, params: dict[str, Any], timeout: int) -> tuple[int, dict[str, Any] | None, str, str, str]:
    try:
        response = session.get(url, params=params, timeout=timeout)
        content_type = response.headers.get("Content-Type", "")
        passport_marker = response.headers.get("X-MicexPassport-Marker", "not_returned")
        if response.status_code != 200:
            snippet = response.text[:1000].replace("\n", " ")
            return response.status_code, None, f"HTTP_{response.status_code}: {snippet}", passport_marker, content_type
        try:
            return response.status_code, response.json(), "", passport_marker, content_type
        except Exception:
            return response.status_code, None, f"NON_JSON_RESPONSE ({content_type}): {response.text[:500]}", passport_marker, content_type
    except requests.RequestException as exc:
        return 0, None, repr(exc), "not_available", ""

def main() -> None:
    ap = argparse.ArgumentParser(description="Probe MOEX ISS multi-year daily candle access for selected equities.")
    ap.add_argument("--symbols", default=",".join(DEFAULT_SYMBOLS), help="Comma-separated SECIDs; default is 10 representative equities.")
    ap.add_argument("--from-date", default="1997-03-01", help="Requested historical start date.")
    ap.add_argument("--till-date", default=date.today().isoformat(), help="Requested end date.")
    ap.add_argument("--interval", type=int, default=24, help="MOEX ISS candle interval code; 24 is daily.")
    ap.add_argument("--max-pages", type=int, default=30, help="Maximum pages requested per instrument.")
    ap.add_argument("--delay", type=float, default=0.25, help="Pause between requests in seconds.")
    ap.add_argument("--timeout", type=int, default=30)
    ap.add_argument("--output", default=r"C:\New\TradingRobot\Research\MOEX_EOD_Probe_v011")
    args = ap.parse_args()

    try:
        date.fromisoformat(args.from_date)
        date.fromisoformat(args.till_date)
        if date.fromisoformat(args.from_date) > date.fromisoformat(args.till_date):
            raise ValueError("--from-date must not be later than --till-date")
    except ValueError as exc:
        print("DATE ERROR:", exc)
        sys.exit(2)

    symbols = []
    for item in args.symbols.split(","):
        if item.strip():
            symbol = valid_symbol(item)
            if symbol not in symbols:
                symbols.append(symbol)
    if not symbols:
        print("ERROR: no symbols specified")
        sys.exit(2)

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    rows_out: list[dict[str, Any]] = []
    audit: list[dict[str, Any]] = []
    session = requests.Session()
    session.headers.update({
        "User-Agent": "PROJECT-ALPHA-MOEX-EOD-Probe/0.1 (research; read-only)",
        "Accept": "application/json",
    })

    total_requests = 0
    for ix, secid in enumerate(symbols, 1):
        url = BASE_URL.format(secid=quote(secid, safe=""))
        start = 0
        symbol_rows = 0
        errors = []
        pages = 0
        first_seen = None
        last_seen = None
        page_sizes = []
        passport_markers = []
        http_statuses = []
        print(f"[{ix}/{len(symbols)}] {secid}: probing daily candles {args.from_date} -> {args.till_date}")

        for page in range(args.max_pages):
            params = {
                "from": args.from_date,
                "till": args.till_date,
                "interval": args.interval,
                "start": start,
                "iss.meta": "off",
            }
            status, payload, error, passport_marker, content_type = request_json(session, url, params, args.timeout)
            total_requests += 1
            pages += 1
            http_statuses.append(status)
            if passport_marker not in passport_markers:
                passport_markers.append(passport_marker)
            if page == 0:
                print(f"  HTTP status: {status}; X-MicexPassport-Marker: {passport_marker}; content-type: {content_type or 'n/a'}")
            if error:
                errors.append(error)
                print(f"  page {page + 1}: {error[:180]}")
                break

            try:
                columns, data, metadata = parse_response_payload(payload or {})
            except Exception as exc:
                errors.append(repr(exc))
                break

            if not data:
                if page == 0:
                    print("  no candle rows returned")
                break

            index = {name: i for i, name in enumerate(columns)}
            required = {"begin", "open", "high", "low", "close"}
            if not required.issubset(index):
                errors.append(f"Missing expected candle columns: {columns}")
                break

            page_sizes.append(len(data))
            for raw in data:
                try:
                    rec = {col: raw[pos] if pos < len(raw) else None for col, pos in index.items()}
                    begin = str(rec.get("begin") or "")
                    if not begin:
                        continue
                    if first_seen is None or begin < first_seen:
                        first_seen = begin
                    if last_seen is None or begin > last_seen:
                        last_seen = begin
                    rows_out.append({
                        "symbol": secid,
                        "begin": begin,
                        "end": rec.get("end"),
                        "open": rec.get("open"),
                        "high": rec.get("high"),
                        "low": rec.get("low"),
                        "close": rec.get("close"),
                        "volume": rec.get("volume"),
                        "value": rec.get("value"),
                        "numtrades": rec.get("numtrades"),
                        "source_interval": args.interval,
                    })
                    symbol_rows += 1
                except Exception as exc:
                    errors.append(f"Row parse error: {exc!r}")

            print(f"  page {page + 1}: {len(data)} rows (start={start})")
            start += len(data)
            if len(data) == 0:
                break
            time.sleep(max(0.0, args.delay))

        audit.append({
            "symbol": secid,
            "requested_from": args.from_date,
            "requested_till": args.till_date,
            "interval": args.interval,
            "pages_requested": pages,
            "page_sizes": ";".join(map(str, page_sizes)),
            "rows_returned": symbol_rows,
            "first_returned_begin": first_seen,
            "last_returned_begin": last_seen,
            "http_statuses": ";".join(map(str, http_statuses)),
            "passport_marker": ";".join(passport_markers),
            "error_count": len(errors),
            "errors": " || ".join(errors)[:3000],
            "status": "ROWS_RETURNED" if symbol_rows else ("ERROR" if errors else "NO_DATA"),
        })

    import pandas as pd
    candles = pd.DataFrame(rows_out)
    if not candles.empty:
        candles.drop_duplicates(["symbol", "begin"], inplace=True)
        candles.sort_values(["symbol", "begin"], inplace=True)
    candles_path = out / "moex_eod_probe_candles_v011.csv"
    candles.to_csv(candles_path, index=False, encoding="utf-8-sig")

    audit_df = pd.DataFrame(audit)
    audit_path = out / "moex_eod_probe_symbol_audit_v011.csv"
    audit_df.to_csv(audit_path, index=False, encoding="utf-8-sig")

    summary = {
        "status": "COMPLETED",
        "symbols_requested": len(symbols),
        "symbols_with_rows": int((audit_df["rows_returned"] > 0).sum()) if not audit_df.empty else 0,
        "symbols_with_errors": int((audit_df["error_count"] > 0).sum()) if not audit_df.empty else 0,
        "total_candle_rows": int(len(candles)),
        "requests": total_requests,
        "from_date_requested": args.from_date,
        "till_date_requested": args.till_date,
        "interval": args.interval,
        "note": "Returned dates must be checked against access restrictions and actual date range; no strategy analysis is performed.",
        "candles_csv": str(candles_path),
        "symbol_audit_csv": str(audit_path),
    }
    (out / "moex_eod_probe_summary_v011.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    report = [
        "# PROJECT ALPHA — MOEX EOD History Probe v0.1.1", "",
        f"- Requested range: {args.from_date} to {args.till_date}",
        f"- Interval code: {args.interval} (daily)",
        f"- Symbols requested: {len(symbols)}",
        f"- Symbols with rows: {summary['symbols_with_rows']}",
        f"- Symbols with HTTP/schema errors: {summary['symbols_with_errors']}",
        f"- Candle rows returned: {len(candles)}",
        f"- HTTP requests: {total_requests}", "",
        "| SECID | Rows | First returned | Last returned | HTTP | Passport marker | Status |",
        "|---|---:|---|---|---|---|---|",
    ]
    for r in audit:
        report.append(f"| {r['symbol']} | {r['rows_returned']} | {r['first_returned_begin'] or ''} | {r['last_returned_begin'] or ''} | {r.get('http_statuses', '')} | {r.get('passport_marker', '')} | {r['status']} |")
    report += [
        "", "## Interpretation", "",
        "- HTTPS certificate verification remains enabled and uses the Windows native trust store via truststore.",
        "- X-MicexPassport-Marker=denied with HTTP 200 can mean that the endpoint returned delayed/free data; it is not by itself an access failure.",
        "- This probe tests only what the MOEX ISS candles endpoint returns for the supplied sample.",
        "- A short returned range does not prove older exchange data does not exist; the official historical archive may require a separate subscription.",
        "- It does not guarantee point-in-time universe completeness, delisted-instrument coverage, dividend/split adjustments, or survivorship-bias control.",
        "- It makes read-only requests to MOEX ISS. It does not use QUIK or submit orders.",
    ]
    (out / "PROJECT_ALPHA_MOEX_EOD_PROBE_V011.md").write_text("\n".join(report), encoding="utf-8")
    print("\nPROBE COMPLETE")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("Output:", out)

if __name__ == "__main__":
    main()
