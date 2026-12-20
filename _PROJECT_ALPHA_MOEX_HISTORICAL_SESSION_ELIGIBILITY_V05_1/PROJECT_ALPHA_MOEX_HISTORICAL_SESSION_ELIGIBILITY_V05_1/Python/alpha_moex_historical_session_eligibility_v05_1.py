#!/usr/bin/env python3
"""PROJECT ALPHA — MOEX historical per-instrument session eligibility intake v0.5.1 (CSV header compatibility hotfix).

Read-only processor for official MOEX daily Appendix to Additional Terms files.
No HTTP requests, no credentials, no changes to source market data, no orders.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, re, sys, zipfile, posixpath
from collections import defaultdict, Counter
from datetime import datetime
from pathlib import Path
from typing import Iterable
import xml.etree.ElementTree as ET

VERSION = "0.5.1"
CALENDAR_FILE = "moex_session_calendar_20260825_20261122_v03.csv"
SYMBOL_FILE = "symbol_data_quality_triage_v04.csv"
SUPPORTED = {".csv", ".txt", ".xml", ".xlsx", ".xlsm", ".zip"}

ALIASES = {
    "calendar_day": {
        "calendarday", "calendar_date", "calendardate", "calendardaydate",
        "tradedate", "trade_date", "календарныйдень", "календарнаядата", "дата"
    },
    "trading_day": {
        "tradingday", "trading_date", "tradingdate", "trade_session_date",
        "exchange_trading_date", "торговыйдень", "дата торговой сессии"
    },
    "symbol": {
        "tradingcode", "securitycode", "security_code", "seccode", "secid", "ticker", "symbol", "tradingsymbol",
        "торговыйкодценнойбумаги", "торговыйкод", "кодценнойбумаги"
    },
    "isin": {"isin", "isincode", "isinкод", "международныйидентификационныйкод"},
    "allow_morning_session": {
        "allowmorningsession", "morningsessionallowed", "allowmorning", "uds",
        "допускдоутреннейдополнительнойторговойсессииудс", 
        "допускдоутреннейдополнительнойторговойсессииудсyn"
    },
    "allow_evening_session": {
        "alloweveningsession", "eveningsessionallowed", "allowevening", "vds",
        "допускдо вечернейдополнительнойторговойсессиивдс".replace(" ", ""),
        "допускдовечернейдополнительнойторговойсессиивдс",
        "допускдовечернейдополнительнойторговойсессиивдсyn"
    },
    "allow_weekend_session": {
        "allowweekendsession", "weekendsessionallowed", "allowweekend", "dsvs",
        "допускдодополнительнойторговойсессиивыходногоднядсвд",
        "допускдодополнительнойторговойсессиивыходногоднядсвдyn"
    },
}
REQUIRED_FIELDS = tuple(ALIASES)


def norm_key(value: object) -> str:
    s = str(value or "").strip().lower().replace("ё", "е")
    return re.sub(r"[^0-9a-zа-я]+", "", s)


def parse_date(value: object) -> str:
    s = str(value or "").strip()
    if not s:
        return ""
    s = s.split(" ")[0]
    if re.fullmatch(r"\d{8}", s):
        try:
            return datetime.strptime(s, "%Y%m%d").date().isoformat()
        except ValueError:
            pass
    if re.fullmatch(r"\d+(?:\.0+)?", s):
        try:
            serial = float(s)
            if 20000 <= serial <= 80000:
                from datetime import timedelta
                return (datetime(1899, 12, 30).date() + timedelta(days=int(serial))).isoformat()
        except (ValueError, OverflowError):
            pass
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    # Excel-style date text is intentionally not guessed.
    return ""


def parse_flag(value: object) -> str:
    s = str(value or "").strip().upper().replace("Ё", "Е")
    if s in {"Y", "YES", "TRUE", "1", "ДА", "Д"}:
        return "Y"
    if s in {"N", "NO", "FALSE", "0", "НЕТ", "Н"}:
        return "N"
    return ""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_header_map(headers: Iterable[str]) -> dict[str, str]:
    lookup = {norm_key(h): h for h in headers}
    result = {}
    for field, aliases in ALIASES.items():
        for alias in aliases:
            key = norm_key(alias)
            if key in lookup:
                result[field] = lookup[key]
                break
    return result


def decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1251", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def find_csv_header(lines: list[str]) -> int:
    """Find the real CSV header, allowing MOEX exports to start with a table-name row and blank line."""
    required = set(REQUIRED_FIELDS)
    for idx, line in enumerate(lines[:50]):
        if not line.strip():
            continue
        for delim in (";", "\t", ",", "|"):
            cells = next(csv.reader([line], delimiter=delim), [])
            hmap = resolve_header_map(cells)
            if required.issubset(hmap):
                return idx
    return -1


def parse_csv_bytes(data: bytes, source_name: str) -> tuple[list[dict], str]:
    text = decode_text(data)
    lines = text.splitlines()
    if not lines:
        return [], "EMPTY_FILE"
    header_idx = find_csv_header(lines)
    if header_idx < 0:
        return [], "HEADER_NOT_FOUND"
    sample = "\n".join(lines[header_idx:header_idx + 10])
    counts = {d: sample.splitlines()[0].count(d) for d in (";", "\t", ",", "|")}
    delim = max(counts, key=counts.get)
    reader = csv.DictReader(lines[header_idx:], delimiter=delim)
    if not reader.fieldnames:
        return [], "HEADER_NOT_FOUND"
    hmap = resolve_header_map(reader.fieldnames)
    missing = [f for f in REQUIRED_FIELDS if f not in hmap]
    if missing:
        return [], "SCHEMA_MISSING:" + ",".join(missing)
    rows = []
    for raw in reader:
        row = {}
        row["calendar_day"] = parse_date(raw.get(hmap["calendar_day"]))
        row["trading_day"] = parse_date(raw.get(hmap["trading_day"]))
        row["symbol"] = str(raw.get(hmap["symbol"]) or "").strip().upper()
        row["isin"] = str(raw.get(hmap["isin"]) or "").strip().upper()
        for flag in ("allow_morning_session", "allow_evening_session", "allow_weekend_session"):
            row[flag] = parse_flag(raw.get(hmap[flag]))
            row[flag + "_raw"] = str(raw.get(hmap[flag]) or "").strip()
        row["source_file"] = source_name
        row["raw_row_valid"] = bool(row["calendar_day"] and row["trading_day"] and row["symbol"] and row["isin"])
        rows.append(row)
    return rows, "OK"


def parse_xlsx_bytes(data: bytes, source_name: str) -> tuple[list[dict], str]:
    """Minimal XLSX reader using only zipfile + ElementTree (no openpyxl dependency)."""
    try:
        with zipfile.ZipFile(__import__('io').BytesIO(data)) as book:
            shared = []
            if "xl/sharedStrings.xml" in book.namelist():
                root = ET.fromstring(book.read("xl/sharedStrings.xml"))
                ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                for si in root.findall("m:si", ns):
                    shared.append("".join((t.text or "") for t in si.findall(".//m:t", ns)))
            sheet_path = "xl/worksheets/sheet1.xml"
            if "xl/workbook.xml" in book.namelist() and "xl/_rels/workbook.xml.rels" in book.namelist():
                wb = ET.fromstring(book.read("xl/workbook.xml"))
                rels = ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))
                rel_map = {r.attrib.get("Id"): r.attrib.get("Target") for r in rels}
                ns_wb = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
                         "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
                sheet = wb.find("m:sheets/m:sheet", ns_wb)
                if sheet is not None:
                    target = rel_map.get(sheet.attrib.get("{" + ns_wb["r"] + "}id"))
                    if target:
                        sheet_path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
            root = ET.fromstring(book.read(sheet_path))
    except Exception as exc:
        return [], "XLSX_PARSE_ERROR:" + type(exc).__name__
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    matrix = []
    for row_el in root.findall(".//m:sheetData/m:row", ns):
        cells = {}
        for cell in row_el.findall("m:c", ns):
            ref = cell.attrib.get("r", "")
            letters = "".join(ch for ch in ref if ch.isalpha()).upper()
            col = 0
            for ch in letters:
                col = col * 26 + (ord(ch) - 64)
            col -= 1
            typ = cell.attrib.get("t", "")
            if typ == "inlineStr":
                value = "".join((t.text or "") for t in cell.findall(".//m:t", ns))
            else:
                v = cell.find("m:v", ns)
                value = "" if v is None else (v.text or "")
                if typ == "s" and value:
                    try: value = shared[int(value)]
                    except (ValueError, IndexError): value = ""
            cells[col] = value
        if cells:
            width = max(cells) + 1
            matrix.append([cells.get(i, "") for i in range(width)])
    header_idx = None
    hmap = None
    for idx, row in enumerate(matrix[:30]):
        candidate = resolve_header_map(row)
        if {"calendar_day", "trading_day", "symbol", "isin"}.issubset(candidate):
            header_idx, hmap = idx, candidate
            break
    if header_idx is None or hmap is None:
        return [], "XLSX_HEADER_NOT_FOUND"
    missing = [f for f in REQUIRED_FIELDS if f not in hmap]
    if missing:
        return [], "SCHEMA_MISSING:" + ",".join(missing)
    headers = matrix[header_idx]
    rows = []
    for values in matrix[header_idx + 1:]:
        raw = {headers[i]: values[i] if i < len(values) else "" for i in range(len(headers))}
        row = {"calendar_day": parse_date(raw.get(hmap["calendar_day"])),
               "trading_day": parse_date(raw.get(hmap["trading_day"])),
               "symbol": str(raw.get(hmap["symbol"]) or "").strip().upper(),
               "isin": str(raw.get(hmap["isin"]) or "").strip().upper(),
               "source_file": source_name}
        for flag in ("allow_morning_session", "allow_evening_session", "allow_weekend_session"):
            row[flag] = parse_flag(raw.get(hmap[flag]))
            row[flag + "_raw"] = str(raw.get(hmap[flag]) or "").strip()
        row["raw_row_valid"] = bool(row["calendar_day"] and row["trading_day"] and row["symbol"] and row["isin"])
        rows.append(row)
    return rows, "OK"


def parse_xml_bytes(data: bytes, source_name: str) -> tuple[list[dict], str]:
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return [], "XML_PARSE_ERROR"
    raw_rows = []
    for elem in root.iter():
        if not elem.attrib:
            continue
        # MOEX tabular XML commonly represents each data row as an element with attributes.
        if any(norm_key(k) in {norm_key(a) for aliases in ALIASES.values() for a in aliases} for k in elem.attrib):
            raw_rows.append(elem.attrib)
    if not raw_rows:
        return [], "XML_ROWS_NOT_FOUND"
    hmap = resolve_header_map(raw_rows[0].keys())
    missing = [f for f in REQUIRED_FIELDS if f not in hmap]
    if missing:
        return [], "SCHEMA_MISSING:" + ",".join(missing)
    rows = []
    for raw in raw_rows:
        row = {
            "calendar_day": parse_date(raw.get(hmap["calendar_day"])),
            "trading_day": parse_date(raw.get(hmap["trading_day"])),
            "symbol": str(raw.get(hmap["symbol"]) or "").strip().upper(),
            "isin": str(raw.get(hmap["isin"]) or "").strip().upper(),
            "source_file": source_name,
        }
        for flag in ("allow_morning_session", "allow_evening_session", "allow_weekend_session"):
            row[flag] = parse_flag(raw.get(hmap[flag]))
            row[flag + "_raw"] = str(raw.get(hmap[flag]) or "").strip()
        row["raw_row_valid"] = bool(row["calendar_day"] and row["trading_day"] and row["symbol"] and row["isin"])
        rows.append(row)
    return rows, "OK"


def parse_source_path(path: Path) -> tuple[list[dict], list[dict]]:
    """Return normalized rows and file/entry manifest rows."""
    out_rows, manifest = [], []
    def parse_member(name: str, data: bytes, ext: str):
        if ext.lower() in (".csv", ".txt"):
            rows, status = parse_csv_bytes(data, name)
        elif ext.lower() == ".xml":
            rows, status = parse_xml_bytes(data, name)
        elif ext.lower() in (".xlsx", ".xlsm"):
            rows, status = parse_xlsx_bytes(data, name)
        else:
            rows, status = [], "UNSUPPORTED_FORMAT"
        manifest.append({"source_file": name, "parsed_rows": len(rows), "parse_status": status,
                         "sha256": sha256_bytes(data)})
        if status == "OK":
            out_rows.extend(rows)
    if path.suffix.lower() == ".zip":
        try:
            with zipfile.ZipFile(path) as zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    ext = Path(info.filename).suffix.lower()
                    if ext in (".csv", ".txt", ".xml", ".xlsx", ".xlsm"):
                        parse_member(f"{path.name}::{info.filename}", zf.read(info), ext)
        except zipfile.BadZipFile:
            manifest.append({"source_file": str(path), "parsed_rows": 0, "parse_status": "BAD_ZIP", "sha256": sha256_file(path)})
    else:
        data = path.read_bytes()
        parse_member(path.name, data, path.suffix.lower())
    return out_rows, manifest


def write_csv(path: Path, rows: list[dict], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0].keys()) if rows else []
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        if not fieldnames:
            f.write("\n")
            return
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


def read_semicolon_csv(path: Path) -> list[dict]:
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=";"))


def ensure_mapping_template(path: Path, symbols: list[str]) -> list[dict]:
    if path.exists():
        rows = read_semicolon_csv(path)
        found = {r.get("symbol", "").strip().upper() for r in rows}
        if set(symbols).issubset(found):
            return rows
    rows = [{"symbol": s, "expected_isin": "", "expected_trading_code": s,
             "verification_status": "OPTIONAL_MAPPING_NOT_FILLED",
             "notes": "Fill expected_isin only if official snapshot shows ambiguous ticker identity."} for s in symbols]
    write_csv(path, rows)
    return rows


def unique_or_blank(values: list[str]) -> str:
    vals = sorted({v for v in values if v})
    return vals[0] if len(vals) == 1 else ""


def build(history: Path, outdir: Path) -> dict:
    v03dir = history / "coverage_session_aware_v03"
    v04dir = history / "core39_data_quality_gate_v04"
    calendar_path = v03dir / CALENDAR_FILE
    symbols_path = v04dir / SYMBOL_FILE
    if not calendar_path.exists():
        raise FileNotFoundError(f"Required v0.3 calendar not found: {calendar_path}")
    if not symbols_path.exists():
        raise FileNotFoundError(f"Required v0.4 symbol summary not found: {symbols_path}")
    calendar_all = read_semicolon_csv(calendar_path)
    calendar = [r for r in calendar_all if r.get("calendar_type", "") != "CLOSED_NO_SESSION"]
    symbols_rows = read_semicolon_csv(symbols_path)
    symbols = sorted({r.get("symbol", "").strip().upper() for r in symbols_rows if r.get("symbol")})
    if len(symbols) != 39:
        raise ValueError(f"Expected 39 symbols from v0.4 summary; got {len(symbols)}")
    if len(calendar) != 86:
        raise ValueError(f"Expected 86 active calendar dates; got {len(calendar)}")

    outdir.mkdir(parents=True, exist_ok=True)
    source_dir = outdir / "source_snapshots"
    source_dir.mkdir(parents=True, exist_ok=True)
    mapping_path = outdir / "core39_identity_mapping_v05.csv"
    mapping_rows = ensure_mapping_template(mapping_path, symbols)
    mapping = {r.get("symbol", "").strip().upper(): r for r in mapping_rows}

    date_rows = [{"calendar_date": r["calendar_date"], "exchange_trading_date": r["exchange_trading_date"],
                  "calendar_type": r["calendar_type"], "weekday": r.get("weekday", ""),
                  "snapshot_expected": "YES"} for r in calendar]
    write_csv(outdir / "expected_calendar_days_v05.csv", date_rows)
    write_csv(outdir / "core39_symbols_v05.csv", [{"symbol": s} for s in symbols])

    files = sorted(p for p in source_dir.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED)
    all_rows, manifest = [], []
    for p in files:
        rows, m = parse_source_path(p)
        all_rows.extend(rows)
        manifest.extend(m)
    write_csv(outdir / "moex_source_file_manifest_v05.csv", manifest,
              ["source_file", "parsed_rows", "parse_status", "sha256"])

    expected_by_date = {r["calendar_date"]: r for r in calendar}
    grouped = defaultdict(list)
    schema_valid_rows, outside_period_rows = 0, 0
    by_symbol_isins = defaultdict(set)
    for r in all_rows:
        if not r.get("raw_row_valid"):
            continue
        if r["calendar_day"] not in expected_by_date:
            outside_period_rows += 1
            continue
        if r["symbol"] in symbols:
            grouped[(r["calendar_day"], r["symbol"])].append(r)
            schema_valid_rows += 1
            if r.get("isin"):
                by_symbol_isins[r["symbol"]].add(r["isin"])

    daily = []
    for cal in calendar:
        cdate = cal["calendar_date"]
        expected_tday = cal["exchange_trading_date"]
        for symbol in symbols:
            candidates = grouped.get((cdate, symbol), [])
            base = {"calendar_date": cdate, "exchange_trading_date": expected_tday,
                    "calendar_type": cal["calendar_type"], "symbol": symbol,
                    "official_trading_code": "", "isin": "", "source_trading_day": "",
                    "identity_continuity_status": "UNIQUE_ISIN_IN_EXPECTED_PERIOD" if len(by_symbol_isins.get(symbol, set())) == 1 else ("MULTIPLE_ISIN_FOR_TICKER_REVIEW_REQUIRED" if len(by_symbol_isins.get(symbol, set())) > 1 else "NO_SOURCE_ISIN"),
                    "allow_morning_session": "", "allow_evening_session": "", "allow_weekend_session": "",
                    "source_record_count": len(candidates), "source_files": ""}
            if not candidates:
                base.update({"verification_status": "SOURCE_SNAPSHOT_NOT_PROVIDED" if not files else "NO_OFFICIAL_RECORD_FOR_SYMBOL_DATE",
                             "verification_note": "No official record found; flags remain blank, never inferred as N."})
                daily.append(base)
                continue
            m = mapping.get(symbol, {})
            expected_isin = str(m.get("expected_isin", "")).strip().upper()
            if expected_isin:
                candidates = [r for r in candidates if r["isin"] == expected_isin]
                if not candidates:
                    base.update({"verification_status": "EXPECTED_ISIN_NOT_FOUND",
                                 "verification_note": "Source record did not match the supplied expected ISIN."})
                    daily.append(base)
                    continue
            isins = sorted({r["isin"] for r in candidates if r["isin"]})
            if len(isins) != 1:
                base.update({"verification_status": "AMBIGUOUS_SYMBOL_IDENTITY",
                             "verification_note": "Multiple or missing ISIN values for this ticker/date; resolve identity before use."})
                daily.append(base)
                continue
            tdays = sorted({r["trading_day"] for r in candidates if r["trading_day"]})
            if tdays != [expected_tday]:
                base.update({"isin": isins[0], "source_trading_day": " | ".join(tdays), "verification_status": "TRADING_DAY_MISMATCH_OR_CONFLICT",
                             "verification_note": f"Expected {expected_tday}; source trading-day values: {tdays}."})
                daily.append(base)
                continue
            flag_fields = ("allow_morning_session", "allow_evening_session", "allow_weekend_session")
            flag_sets = {tuple(r[f] for f in flag_fields) for r in candidates}
            if len(flag_sets) != 1:
                base.update({"isin": isins[0], "verification_status": "CONFLICTING_SESSION_FLAGS",
                             "verification_note": "Multiple rows for the symbol/ISIN/date disagree on one or more session flags."})
                daily.append(base)
                continue
            flags = next(iter(flag_sets))
            if any(v not in ("Y", "N") for v in flags):
                base.update({"isin": isins[0], "verification_status": "SESSION_FLAG_UNKNOWN_OR_INVALID",
                             "verification_note": "At least one official Y/N flag is blank or unrecognized; no inference applied."})
                daily.append(base)
                continue
            files_for = sorted({r["source_file"] for r in candidates})
            base.update({"official_trading_code": symbol, "isin": isins[0], "source_trading_day": tdays[0],
                         "allow_morning_session": flags[0], "allow_evening_session": flags[1],
                         "allow_weekend_session": flags[2], "source_files": " | ".join(files_for),
                         "verification_status": "VERIFIED_OFFICIAL_SNAPSHOT",
                         "verification_note": "Unique ticker/ISIN, expected trading date, and all official Y/N flags reconciled."})
            daily.append(base)

    # Identity review is explicit: a ticker with multiple ISINs across the period needs effective-dated mapping.
    by_symbol_isins = defaultdict(set)
    for r in all_rows:
        if r.get("raw_row_valid") and r.get("symbol") in symbols and r.get("isin"):
            by_symbol_isins[r["symbol"]].add(r["isin"])
    identity_rows = []
    for symbol in symbols:
        vals = sorted(by_symbol_isins.get(symbol, set()))
        identity_rows.append({"symbol": symbol, "official_isin_values_seen": " | ".join(vals),
                              "distinct_isin_count": len(vals),
                              "identity_status": "UNIQUE_ISIN_IN_EXPECTED_PERIOD" if len(vals) == 1 else ("NO_SOURCE_ISIN" if len(vals) == 0 else "MULTIPLE_ISIN_REVIEW_REQUIRED")})
    write_csv(outdir / "core39_identity_observed_v05.csv", identity_rows)

    write_csv(outdir / "eligibility_daily_v05.csv", daily)
    unresolved = [r for r in daily if r["verification_status"] != "VERIFIED_OFFICIAL_SNAPSHOT"]
    write_csv(outdir / "eligibility_unresolved_rows_v05.csv", unresolved)

    by_symbol = []
    for symbol in symbols:
        rows = [r for r in daily if r["symbol"] == symbol]
        verified = [r for r in rows if r["verification_status"] == "VERIFIED_OFFICIAL_SNAPSHOT"]
        row = {"symbol": symbol, "expected_calendar_days": len(rows),
               "verified_calendar_days": len(verified), "unresolved_calendar_days": len(rows)-len(verified),
               "eligible_uds_days": sum(r["allow_morning_session"] == "Y" for r in verified),
               "not_admitted_uds_days": sum(r["allow_morning_session"] == "N" for r in verified),
               "eligible_vds_days": sum(r["allow_evening_session"] == "Y" for r in verified),
               "not_admitted_vds_days": sum(r["allow_evening_session"] == "N" for r in verified),
               "eligible_dsvs_days": sum(r["allow_weekend_session"] == "Y" for r in verified),
               "not_admitted_dsvs_days": sum(r["allow_weekend_session"] == "N" for r in verified),
               "distinct_isin_count": len(by_symbol_isins.get(symbol, set())),
               "identity_status": "UNIQUE_ISIN_IN_EXPECTED_PERIOD" if len(by_symbol_isins.get(symbol, set())) == 1 else ("NO_SOURCE_ISIN" if len(by_symbol_isins.get(symbol, set())) == 0 else "MULTIPLE_ISIN_REVIEW_REQUIRED"),
               "eligibility_status": ("HISTORICAL_FLAGS_VERIFIED" if len(verified) == len(rows) and len(by_symbol_isins.get(symbol, set())) == 1 else ("FLAGS_VERIFIED_BUT_IDENTITY_REVIEW_REQUIRED" if len(verified) == len(rows) else "PARTIAL_OR_UNVERIFIED"))}
        by_symbol.append(row)
    write_csv(outdir / "eligibility_by_symbol_v05.csv", by_symbol)

    by_date = []
    for cal in calendar:
        rows = [r for r in daily if r["calendar_date"] == cal["calendar_date"]]
        ver = [r for r in rows if r["verification_status"] == "VERIFIED_OFFICIAL_SNAPSHOT"]
        by_date.append({"calendar_date": cal["calendar_date"], "exchange_trading_date": cal["exchange_trading_date"],
                        "calendar_type": cal["calendar_type"], "expected_symbols": len(rows),
                        "verified_symbols": len(ver), "unresolved_symbols": len(rows)-len(ver),
                        "date_status": "FULL_39_SYMBOL_COVERAGE" if len(ver) == len(rows) else "INCOMPLETE_SOURCE_COVERAGE"})
    write_csv(outdir / "eligibility_coverage_by_date_v05.csv", by_date)

    source_hashes = {}
    for p in files:
        source_hashes[str(p.relative_to(source_dir))] = sha256_file(p)
    verified_count = sum(r["verification_status"] == "VERIFIED_OFFICIAL_SNAPSHOT" for r in daily)
    meta = {
        "version": VERSION, "source_name": "MOEX Appendix to Additional Conditions for Stock Market Trading",
        "official_current_page": "https://www.moex.com/ru/iratraderesults",
        "official_archive_page": "https://www.moex.com/ru/iratraderesultsarchive",
        "official_iss_listing_notice": "https://www.moex.com/n32225",
        "calendar_days_expected": 86, "symbols_expected": 39, "daily_symbol_rows_expected": 3354,
        "source_files_found": len(files), "source_rows_parsed": len(all_rows),
        "source_files_parsed_ok": sum(1 for x in manifest if x.get("parse_status") == "OK"),
        "source_files_parse_issue": sum(1 for x in manifest if x.get("parse_status") != "OK"),
        "source_rows_in_expected_universe_period": schema_valid_rows,
        "source_rows_outside_expected_calendar_or_universe": outside_period_rows,
        "verified_symbol_date_rows": verified_count, "unresolved_symbol_date_rows": len(daily)-verified_count,
        "source_hashes": source_hashes, "source_data_files": [str(p.relative_to(source_dir)) for p in files],
        "network_access": False, "credentials_used": False, "raw_market_data_modified": False,
        "candles_created": False, "orders_sent": False, "trading_eligibility_approved": False,
        "status": ("WAITING_FOR_OFFICIAL_SOURCE_SNAPSHOTS" if not files else
                   "OFFICIAL_SOURCE_FILES_UNPARSEABLE" if not all_rows else
                   "OFFICIAL_SNAPSHOT_INGEST_PARTIAL" if verified_count < len(daily) else
                   "OFFICIAL_SNAPSHOT_INGEST_COMPLETE"),
        "limitations": [
            "Rows absent from official snapshots remain unresolved; absence is never converted to N.",
            "Every verified record requires an exact calendar date, expected exchange trading date, unique ticker/ISIN and all three Y/N flags.",
            "If multiple boards/rows disagree on flags, the symbol/date is unresolved.",
            "This package does not download the official source or use MOEX credentials.",
            "Historical eligibility flags are not a liquidity assessment or a trading approval."
        ]
    }
    (outdir / "moex_historical_session_eligibility_meta_v05.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    verified_by_calendar = Counter(r["calendar_type"] for r in daily if r["verification_status"] == "VERIFIED_OFFICIAL_SNAPSHOT")
    report = [
        "# MOEX Historical Session Eligibility v0.5.1 — intake report", "",
        f"- Expected symbols: {len(symbols)}", f"- Active calendar dates: {len(calendar)}",
        f"- Expected symbol/date pairs: {len(daily)}", f"- Official source files found: {len(files)}",
        f"- Source files parsed successfully: {sum(1 for x in manifest if x.get('parse_status') == 'OK')}",
        f"- Source files with parse/schema issue: {sum(1 for x in manifest if x.get('parse_status') != 'OK')}",
        f"- Parsed official records: {len(all_rows)}", f"- Verified symbol/date pairs: {verified_count}",
        f"- Unresolved symbol/date pairs: {len(daily)-verified_count}", f"- Status: `{meta['status']}`", "",
        "## Safety rules", "- No source row = unresolved, never `N`.",
        "- All three session flags must be valid Y/N values before a row is verified.",
        "- Trading date must match the official calendar mapping.",
        "- Multiple ISINs or conflicting rows require identity review.",
        "- No trading approval is created.", "",
        "## Next action", "Place official MOEX CSV/XML/ZIP snapshots in `source_snapshots` and rerun. "
        "Use `core39_identity_mapping_v05.csv` only to disambiguate a ticker when the source contains multiple ISINs.", ""
    ]
    (outdir / "MOEX_HISTORICAL_SESSION_ELIGIBILITY_FINDINGS_V05.md").write_text("\n".join(report), encoding="utf-8")
    return meta


def self_test() -> None:
    assert parse_date("2026-11-27") == "2026-11-27"
    assert parse_date("27.11.2026") == "2026-11-27"
    assert parse_flag("Y") == "Y" and parse_flag("Нет") == "N" and parse_flag("") == ""
    # Exact MOEX monthly export shape observed in user-provided diagnostics:
    # table name, blank line, then English semicolon-delimited header.
    header = ["tradedate", "trade_session_date", "trading_mode_name", "currency",
              "issuer", "issuer_country_code", "secid", "isin", "registry_number",
              "instrument_type", "lot_size", "tick_size", "price_decimals",
              "calculated_price_rub", "calculated_price_date", "min_disclose_amount_iceberg",
              "allow_morning_session", "allow_evening_session", "allow_weekend_session",
              "is_foreign", "additional_info", "systime"]
    hm = resolve_header_map(header)
    assert set(REQUIRED_FIELDS).issubset(hm), hm
    values = ["2026-08-29", "2026-08-31", "TQBR", "RUB", "Sberbank", "RU",
              "SBER", "RU0009029540", "", "SHARE", "10", "0.01", "2", "", "",
              "", "Y", "Y", "N", "N", "", "2026-08-29 09:00:00"]
    csvdata = ("dra_trade_params\n\n" + ";".join(header) + "\n" + ";".join(values) + "\n").encode("utf-8")
    rows, status = parse_csv_bytes(csvdata, "synthetic_moex_monthly.csv")
    assert status == "OK" and len(rows) == 1, (status, rows[:1])
    assert rows[0]["calendar_day"] == "2026-08-29" and rows[0]["trading_day"] == "2026-08-31"
    assert rows[0]["symbol"] == "SBER" and rows[0]["isin"] == "RU0009029540"
    assert rows[0]["allow_morning_session"] == "Y" and rows[0]["allow_evening_session"] == "Y"
    assert rows[0]["allow_weekend_session"] == "N"
    # Missing flag must remain blank, never be inferred to N.
    missing_flag_header = header.copy()
    missing_flag_header.remove("allow_weekend_session")
    missing_flag_values = values.copy()
    missing_flag_values.pop(header.index("allow_weekend_session"))
    bad = ("dra_trade_params\n\n" + ";".join(missing_flag_header) + "\n" + ";".join(missing_flag_values) + "\n").encode("utf-8")
    _, bad_status = parse_csv_bytes(bad, "bad.csv")
    assert bad_status in {"HEADER_NOT_FOUND"} or bad_status.startswith("SCHEMA_MISSING")
    print("SELF-TEST: PASSED")
    print("Exact MOEX monthly CSV preamble/header, field aliases, date parsing, Y/N parsing, and missing-schema rejection validated.")
    print("No project files read or written.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--history-dir", default=r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122")
    parser.add_argument("--output-dir", default="")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    history = Path(args.history_dir)
    outdir = Path(args.output_dir) if args.output_dir else history / "moex_historical_session_eligibility_v05"
    meta = build(history, outdir)
    print("\n========== MOEX HISTORICAL SESSION ELIGIBILITY V0.5.1 ==========")
    print(f"Expected symbol/date rows: {meta['daily_symbol_rows_expected']:,}")
    print(f"Official source files: {meta['source_files_found']}")
    print(f"Source files parsed successfully: {meta['source_files_parsed_ok']}")
    print(f"Source files with parse/schema issues: {meta['source_files_parse_issue']}")
    print(f"Parsed source rows: {meta['source_rows_parsed']:,}")
    print(f"Verified pairs: {meta['verified_symbol_date_rows']:,}")
    print(f"Unresolved pairs: {meta['unresolved_symbol_date_rows']:,}")
    print(f"STATUS: {meta['status']}")
    print(f"Output: {outdir}")
    print("No network/credentials. No raw market data modified. No candles created. No orders sent.")
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
