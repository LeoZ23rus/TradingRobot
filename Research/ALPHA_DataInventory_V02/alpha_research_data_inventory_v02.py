from __future__ import annotations
import argparse, csv, json, re, sys
from datetime import datetime
from pathlib import Path

import pandas as pd

DATE_ALIASES = [
    "datetime", "timestamp", "begin", "candle_date", "local_timestamp",
    "published_at", "received_at", "event_datetime", "signal_datetime",
    "entry_datetime", "exit_datetime", "exchange_trading_date",
    "session_date", "date", "server_date", "first_m1", "last_m1"
]
SYMBOL_ALIASES = ["symbol", "secid", "ticker", "security", "securityid", "code"]
DATE_PARTS = [("server_date", "server_time"), ("date", "time")]

def norm(x):
    return re.sub(r"[^a-z0-9]+", "", str(x).replace("\ufeff", "").lower())

def detect_encoding(path):
    for enc in ("utf-8-sig", "cp1251", "utf-16"):
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                f.read(8192)
            return enc
        except Exception:
            pass
    raise UnicodeError("Unsupported text encoding")

def detect_delimiter(path, encoding):
    with open(path, "r", encoding=encoding, newline="") as f:
        sample = f.read(16384)
    try:
        return csv.Sniffer().sniff(sample, delimiters=";,\t|").delimiter
    except Exception:
        first = sample.splitlines()[0] if sample else ""
        counts = {d: first.count(d) for d in (";", ",", "\t", "|")}
        return max(counts, key=counts.get)

def find_col(columns, aliases):
    idx = {norm(c): c for c in columns}
    for a in aliases:
        if norm(a) in idx:
            return idx[norm(a)]
    return None

def is_primary_data(path):
    s = str(path).lower().replace("\\", "/")
    n = path.name.lower()
    return (
        "/raw_m1/" in s or "/m5/" in s or
        n in {"alpha_multistock_m5_v01.csv", "alpha_multistock_m5_indicators_v01.csv",
              "alpha_multistock_session_indicators_v02.csv",
              "alpha_multistock_history_v01_summary.csv",
              "core39_m5_indicators_observed_and_strict_v08.csv",
              "alpha_moex_liquidity_candles_v01.csv"} or
        "/session_indicators_v02/" in s or
        n.startswith("alpha_orderbook_") or n in {"alpha_news.csv", "alpha_news_classified_v054.csv"}
    )

def infer_symbol(path):
    n = path.stem
    for suffix in ("_m1", "_m5", "_m5_indicators"):
        if n.lower().endswith(suffix):
            return n[:-len(suffix)].upper()
    return ""

def scan_file(path, chunksize):
    enc = detect_encoding(path)
    sep = detect_delimiter(path, enc)
    header = pd.read_csv(path, nrows=0, encoding=enc, sep=sep, engine="python").columns.tolist()
    date_col = find_col(header, DATE_ALIASES)
    symbol_col = find_col(header, SYMBOL_ALIASES)
    date_pair = None
    for a, b in DATE_PARTS:
        ca, cb = find_col(header, [a]), find_col(header, [b])
        if ca and cb:
            date_pair = (ca, cb)
            break
    if date_col is None and date_pair is None:
        return {
            "status": "HEADER_ONLY_NO_DATE", "delimiter": repr(sep), "encoding": enc,
            "columns_count": len(header), "columns": "|".join(map(str, header)),
            "symbols_count": 1 if infer_symbol(path) else None,
            "symbols_sample": infer_symbol(path)
        }

    usecols = [date_col] if date_col else list(date_pair)
    if symbol_col and symbol_col not in usecols:
        usecols.append(symbol_col)

    rows = valid = invalid = 0
    min_dt = max_dt = None
    symbols = set()
    for chunk in pd.read_csv(path, usecols=usecols, encoding=enc, sep=sep,
                             engine="python", chunksize=chunksize, dtype=str,
                             on_bad_lines="skip"):
        rows += len(chunk)
        if symbol_col and symbol_col in chunk.columns:
            symbols.update(x for x in chunk[symbol_col].dropna().astype(str).str.strip().unique()
                           if x and x.lower() not in {"nan", "none"})
        if date_col:
            raw = chunk[date_col]
        else:
            raw = chunk[date_pair[0]].fillna("").astype(str) + " " + chunk[date_pair[1]].fillna("").astype(str)
        dt = pd.to_datetime(raw, errors="coerce", dayfirst=False)
        good = dt.dropna()
        valid += len(good)
        invalid += len(dt) - len(good)
        if len(good):
            lo, hi = good.min(), good.max()
            min_dt = lo if min_dt is None or lo < min_dt else min_dt
            max_dt = hi if max_dt is None or hi > max_dt else max_dt

    if not symbol_col and infer_symbol(path):
        symbols.add(infer_symbol(path))
    return {
        "status": "DEEP_SCANNED", "delimiter": repr(sep), "encoding": enc,
        "columns_count": len(header), "rows": rows,
        "valid_datetime_rows": valid, "invalid_datetime_rows": invalid,
        "min_datetime": str(min_dt) if min_dt is not None else "",
        "max_datetime": str(max_dt) if max_dt is not None else "",
        "symbols_count": len(symbols) if symbols else None,
        "symbols_sample": ";".join(sorted(symbols)[:100]),
        "date_column": date_col or "+".join(date_pair),
        "symbol_column": symbol_col or ("inferred_from_filename" if symbols else ""),
        "columns": "|".join(map(str, header))
    }

def main():
    ap = argparse.ArgumentParser(description="PROJECT ALPHA robust data inventory v0.2")
    ap.add_argument("--root", default=r"C:\New\TradingRobot\TradingRobotData")
    ap.add_argument("--output", default=r"C:\New\TradingRobot\Research\ALPHA_DataInventory_v02")
    ap.add_argument("--chunksize", type=int, default=200000)
    ap.add_argument("--deep-all", action="store_true", help="Deep-scan all CSV files; default scans source/market data layers only.")
    args = ap.parse_args()
    root, out = Path(args.root), Path(args.output)
    if not root.exists():
        print(f"ERROR: directory not found: {root}")
        sys.exit(2)
    out.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in root.rglob("*.csv") if p.is_file())
    results = []
    print(f"CSV files discovered: {len(files)}")
    for i, path in enumerate(files, 1):
        try:
            st = path.stat()
            rec = {
                "path": str(path), "name": path.name, "relative_path": str(path.relative_to(root)),
                "size_bytes": st.st_size, "modified": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
                "layer": ("MARKET_SOURCE_OR_RAW" if is_primary_data(path) else "DERIVED_OR_REFERENCE")
            }
            if args.deep_all or is_primary_data(path):
                rec.update(scan_file(path, args.chunksize))
            else:
                rec["status"] = "METADATA_ONLY"
            results.append(rec)
            print(f"[{i}/{len(files)}] {path.name}: {rec.get('status')}")
        except Exception as e:
            results.append({"path": str(path), "name": path.name, "status": "ERROR", "error": repr(e)})
            print(f"[{i}/{len(files)}] ERROR {path}: {e}")

    df = pd.DataFrame(results)
    csv_out = out / "alpha_research_data_inventory_v02.csv"
    df.to_csv(csv_out, index=False, encoding="utf-8-sig")

    deep = df[df.get("status", pd.Series(dtype=str)).eq("DEEP_SCANNED")].copy() if not df.empty else pd.DataFrame()
    if not deep.empty:
        deep["family"] = deep["relative_path"].astype(str).str.lower().map(
            lambda x: "M1 raw" if "/raw_m1/" in x.replace("\\", "/") else
                      "M5 raw" if "/m5/" in x.replace("\\", "/") else
                      "M5 session indicators" if "session_indicators_v02" in x else
                      "CORE39 indicators" if "core39_m5_indicators" in x else
                      "M5 combined" if "multistock_m5" in x else
                      "MOEX daily/intraday candles" if "liquidity_candles" in x else
                      "Order book" if "orderbook" in x else
                      "News" if "alpha_news" in x else "Other source"
        )
        coverage = deep.groupby("family", dropna=False).agg(
            files=("path", "count"),
            rows=("rows", "sum"),
            symbols_total=("symbols_count", "max"),
            first_seen=("min_datetime", "min"),
            last_seen=("max_datetime", "max")
        ).reset_index()
        coverage.to_csv(out / "alpha_research_data_coverage_v02.csv", index=False, encoding="utf-8-sig")
    else:
        coverage = pd.DataFrame()

    md = [
        "# PROJECT ALPHA — Data Inventory v0.2", "",
        f"- Root: `{root}`", f"- CSV files: {len(files)}",
        f"- Deep-scanned market/source files: {len(deep)}",
        f"- Errors: {int((df.get('status', pd.Series(dtype=str)) == 'ERROR').sum())}",
        "- Delimiters are detected (`;`, `,`, tab, `|`); date ranges are scanned only for source/market-data layers unless `--deep-all` is specified.", "",
        "## Source coverage by data family", ""
    ]
    if not coverage.empty:
        md += ["| Family | Files | Rows | Max symbols/file | Earliest | Latest |",
               "|---|---:|---:|---:|---|---|"]
        for _, r in coverage.iterrows():
            md.append(f"| {r['family']} | {int(r['files'])} | {int(r['rows']) if pd.notna(r['rows']) else ''} | {r['symbols_total']} | {r['first_seen']} | {r['last_seen']} |")
    md += ["", "## Files needing manual review", ""]
    issues = df[df.get("status", pd.Series(dtype=str)).isin(["HEADER_ONLY_NO_DATE", "ERROR"])] if not df.empty else pd.DataFrame()
    for _, r in issues.head(100).iterrows():
        md.append(f"- `{r.get('relative_path', r.get('path',''))}` — {r.get('status')} {r.get('error','')}")
    md += ["", "## Interpretation limits", "",
           "- Inventory is not a data-quality certification.",
           "- A date range is only trustworthy after confirming timestamp timezone, session semantics, corporate actions and chronological ordering.",
           "- Individual M1 files may have no symbol column; symbol is inferred from filename.",
           "- Derived research outputs are not counted as independent raw history.",
           "- This script makes no network calls and does not connect to QUIK or place orders."]
    (out / "PROJECT_ALPHA_DATA_INVENTORY_V02.md").write_text("\n".join(md), encoding="utf-8")
    summary = {
        "status": "COMPLETED", "root": str(root), "csv_files": len(files),
        "deep_scanned": len(deep), "errors": int((df.get("status", pd.Series(dtype=str)) == "ERROR").sum()),
        "metadata_only": int((df.get("status", pd.Series(dtype=str)) == "METADATA_ONLY").sum()),
        "output_csv": str(csv_out), "output_report": str(out / "PROJECT_ALPHA_DATA_INVENTORY_V02.md")
    }
    (out / "alpha_research_data_inventory_v02.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nINVENTORY V0.2 COMPLETE")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
