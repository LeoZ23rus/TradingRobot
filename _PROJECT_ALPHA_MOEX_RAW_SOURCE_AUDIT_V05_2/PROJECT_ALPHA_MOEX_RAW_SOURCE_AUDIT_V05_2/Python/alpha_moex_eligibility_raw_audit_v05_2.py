#!/usr/bin/env python3
"""Independent raw-source audit for MOEX historical session eligibility v0.5.2.
Uses only Python standard library. Reads original MOEX monthly snapshots and the
v0.5.1 derived output; writes new audit files without modifying any inputs.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, sys
from collections import defaultdict, Counter
from datetime import datetime
from pathlib import Path

VERSION = "0.5.2"
REQUIRED = {
    "tradedate", "trade_session_date", "secid", "isin",
    "allow_morning_session", "allow_evening_session", "allow_weekend_session"
}
FLAG_FIELDS = {
    "allow_morning_session": "UDS",
    "allow_evening_session": "VDS",
    "allow_weekend_session": "DSVS",
}


def parse_date(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    value = value.split("T", 1)[0].split(" ", 1)[0]
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%Y%m%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return ""


def norm_flag(value: str) -> str:
    v = (value or "").strip().upper()
    if v in ("Y", "N"):
        return v
    if not v:
        return "BLANK"
    return "INVALID:" + v


def read_semicolon(path: Path):
    raw = path.read_bytes()
    if not raw.strip().lstrip(b"\xef\xbb\xbf"):
        return []
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1251")
    return list(csv.DictReader(text.splitlines(), delimiter=";"))


def read_output_csv(path: Path):
    rows = read_semicolon(path)
    return rows


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical_header(header):
    return [(h or "").strip().lower() for h in (header or [])]


def parse_source_file(path: Path):
    """Returns (row_count, rows iterator materialized, encoding, preamble_ok)."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
        encoding = "utf-8-sig"
    except UnicodeDecodeError:
        text = raw.decode("cp1251")
        encoding = "cp1251"
    lines = text.splitlines()
    if len(lines) < 3:
        raise ValueError("less than three physical lines")
    preamble_ok = lines[0].strip().lower() == "dra_trade_params" and not lines[1].strip()
    # The MOEX monthly export has: table name, blank line, then the actual CSV header.
    header = canonical_header(next(csv.reader([lines[2]], delimiter=";")))
    missing = sorted(REQUIRED - set(header))
    if missing:
        raise ValueError("required columns missing: " + ", ".join(missing))
    reader = csv.DictReader(lines[3:], fieldnames=header, delimiter=";")
    rows = []
    for row in reader:
        # Keep only the fields needed for independent comparison.
        clean = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if k is not None}
        if not any(clean.values()):
            continue
        clean["tradedate_norm"] = parse_date(clean.get("tradedate", ""))
        clean["trade_session_date_norm"] = parse_date(clean.get("trade_session_date", ""))
        clean["secid_norm"] = clean.get("secid", "").strip().upper()
        clean["isin_norm"] = clean.get("isin", "").strip().upper()
        for flag in FLAG_FIELDS:
            clean[flag + "_norm"] = norm_flag(clean.get(flag, ""))
        rows.append(clean)
    return len(rows), rows, encoding, preamble_ok


def load_master_inputs(eligibility_dir: Path):
    expected_rows = read_output_csv(eligibility_dir / "expected_calendar_days_v05.csv")
    symbols_rows = read_output_csv(eligibility_dir / "core39_symbols_v05.csv")
    daily_rows = read_output_csv(eligibility_dir / "eligibility_daily_v05.csv")
    manifest_rows = read_output_csv(eligibility_dir / "moex_source_file_manifest_v05.csv")
    if not expected_rows or not symbols_rows or not daily_rows or not manifest_rows:
        raise ValueError("required v0.5.1 output input is empty or missing")
    expected = {}
    for r in expected_rows:
        d = parse_date(r.get("calendar_date", ""))
        td = parse_date(r.get("exchange_trading_date", ""))
        if not d or not td or d in expected:
            raise ValueError("invalid or duplicate expected calendar date")
        expected[d] = {"exchange_trading_date": td, "calendar_type": r.get("calendar_type", "")}
    symbols = {r.get("symbol", "").strip().upper() for r in symbols_rows if r.get("symbol", "").strip()}
    daily = {}
    for r in daily_rows:
        key = (parse_date(r.get("calendar_date", "")), r.get("symbol", "").strip().upper())
        if not key[0] or not key[1] or key in daily:
            raise ValueError("invalid or duplicate eligibility_daily key")
        daily[key] = r
    return expected, symbols, daily, manifest_rows


def summarize_pair(group, expected_date, calendar_type, output_row):
    isins = sorted({r.get("isin_norm", "") for r in group if r.get("isin_norm", "")})
    trading_dates = sorted({r.get("trade_session_date_norm", "") for r in group if r.get("trade_session_date_norm", "")})
    flags = {f: sorted({r.get(f + "_norm", "") for r in group}) for f in FLAG_FIELDS}
    files = sorted({r.get("_source_file", "") for r in group if r.get("_source_file", "")})
    modes = sorted({r.get("trading_mode_name", "").strip() for r in group if r.get("trading_mode_name", "").strip()})
    problems = []
    if len(isins) != 1: problems.append("MULTI_OR_MISSING_ISIN")
    if trading_dates != [expected_date]: problems.append("TRADE_DATE_MISMATCH")
    for f, vals in flags.items():
        if len(vals) != 1: problems.append("FLAG_CONFLICT_" + FLAG_FIELDS[f])
        elif vals[0] not in ("Y", "N"): problems.append("FLAG_NOT_EXPLICIT_" + FLAG_FIELDS[f])
    out_isin = (output_row or {}).get("isin", "").strip().upper()
    if len(isins) == 1 and isins[0] != out_isin: problems.append("OUTPUT_ISIN_MISMATCH")
    if output_row:
        for f in FLAG_FIELDS:
            raw_value = flags[f][0] if len(flags[f]) == 1 else "CONFLICT"
            out_value = norm_flag(output_row.get(f, ""))
            if raw_value != out_value:
                problems.append("OUTPUT_FLAG_MISMATCH_" + FLAG_FIELDS[f])
        try:
            out_count = int(output_row.get("source_record_count", "0"))
        except ValueError:
            out_count = -1
        if out_count != len(group): problems.append("OUTPUT_SOURCE_COUNT_MISMATCH")
        out_files = sorted(x.strip() for x in (output_row.get("source_files", "") or "").split(";") if x.strip())
        if out_files and out_files != files: problems.append("OUTPUT_SOURCE_FILE_MISMATCH")
    else:
        problems.append("OUTPUT_PAIR_MISSING")
    return {
        "raw_source_rows": len(group),
        "raw_isin_count": len(isins),
        "raw_isin_values": "|".join(isins),
        "raw_trade_session_dates": "|".join(trading_dates),
        "raw_uds_values": "|".join(flags["allow_morning_session"]),
        "raw_vds_values": "|".join(flags["allow_evening_session"]),
        "raw_dsvs_values": "|".join(flags["allow_weekend_session"]),
        "raw_source_files": "|".join(files),
        "distinct_trading_modes": len(modes),
        "status": "PASS" if not problems else "REVIEW_REQUIRED",
        "issues": "|".join(sorted(set(problems))),
        "calendar_type": calendar_type,
    }


def run_audit(history_dir: Path, eligibility_dir: Path, output_dir: Path):
    source_dir = eligibility_dir / "source_snapshots"
    if not source_dir.is_dir(): raise ValueError(f"source_snapshots folder not found: {source_dir}")
    expected, symbols, daily, expected_manifest = load_master_inputs(eligibility_dir)
    source_files = sorted(source_dir.glob("stock_dra_trade_params_*.csv"))
    if not source_files: raise ValueError("no stock_dra_trade_params_*.csv snapshots found")

    groups = defaultdict(list)
    file_results = []
    total_rows = 0
    total_invalid_dates = 0
    preamble_failures = []
    outside_universe = 0
    universe_outside_calendar = 0
    expected_date_wrong_trade_day = 0
    exact_scope_rows = 0
    for path in source_files:
        count, rows, encoding, preamble_ok = parse_source_file(path)
        total_rows += count
        file_results.append({"source_file": path.name, "raw_rows": count, "encoding": encoding,
                             "preamble_ok": preamble_ok, "sha256": sha256(path)})
        if not preamble_ok: preamble_failures.append(path.name)
        for r in rows:
            sym = r["secid_norm"]
            cal = r["tradedate_norm"]
            if not cal:
                total_invalid_dates += 1
                continue
            if sym not in symbols:
                outside_universe += 1
                continue
            if cal not in expected:
                universe_outside_calendar += 1
                continue
            expected_trade = expected[cal]["exchange_trading_date"]
            if r["trade_session_date_norm"] != expected_trade:
                expected_date_wrong_trade_day += 1
                # Keep mismatches in a separate synthetic key so they cannot satisfy an expected pair.
                continue
            exact_scope_rows += 1
            r["_source_file"] = path.name
            groups[(cal, sym)].append(r)

    pair_rows = []
    for cal, calinfo in expected.items():
        for sym in sorted(symbols):
            key = (cal, sym)
            grp = groups.get(key, [])
            out = daily.get(key)
            summary = summarize_pair(grp, calinfo["exchange_trading_date"], calinfo["calendar_type"], out) if grp else {
                "raw_source_rows": 0, "raw_isin_count": 0, "raw_isin_values": "",
                "raw_trade_session_dates": "", "raw_uds_values": "", "raw_vds_values": "",
                "raw_dsvs_values": "", "raw_source_files": "", "distinct_trading_modes": 0,
                "status": "REVIEW_REQUIRED", "issues": "RAW_SOURCE_PAIR_MISSING", "calendar_type": calinfo["calendar_type"]}
            pair_rows.append({"calendar_date": cal, "exchange_trading_date": calinfo["exchange_trading_date"],
                              "symbol": sym, **summary})

    pair_df_rows = pair_rows
    symbol_summary = []
    for sym in sorted(symbols):
        rows = [r for r in pair_rows if r["symbol"] == sym]
        item = {"symbol": sym, "expected_dates": len(rows),
                "raw_pairs_present": sum(r["raw_source_rows"] > 0 for r in rows),
                "raw_pairs_pass": sum(r["status"] == "PASS" for r in rows),
                "raw_pairs_review": sum(r["status"] != "PASS" for r in rows),
                "raw_source_rows": sum(r["raw_source_rows"] for r in rows),
                "distinct_isin_count": len({v for r in rows for v in r["raw_isin_values"].split("|") if v})}
        for label, key in (("uds", "raw_uds_values"), ("vds", "raw_vds_values"), ("dsvs", "raw_dsvs_values")):
            vals = [v for r in rows for v in r[key].split("|") if v]
            item[label + "_Y_pairs"] = sum(v == "Y" for v in vals)  # raw pair flag occurrences
            item[label + "_N_pairs"] = sum(v == "N" for v in vals)
            item[label + "_blank_or_invalid_pairs"] = sum(v not in ("Y", "N") for v in vals)
            item[label + "_distinct_values"] = "|".join(sorted(set(vals)))
        symbol_summary.append(item)

    flag_distribution = []
    for field, label in FLAG_FIELDS.items():
        counts = Counter()
        conflicts = 0
        for r in pair_rows:
            values = r[{"allow_morning_session":"raw_uds_values", "allow_evening_session":"raw_vds_values", "allow_weekend_session":"raw_dsvs_values"}[field]].split("|")
            values = [v for v in values if v]
            if len(values) != 1: conflicts += 1
            elif values[0] in ("Y", "N"): counts[values[0]] += 1
            else: counts["BLANK_OR_INVALID"] += 1
        for value in ("Y", "N", "BLANK_OR_INVALID"):
            flag_distribution.append({"session": label, "flag_value": value, "pair_count": counts.get(value, 0),
                                      "conflict_or_multivalue_pairs": conflicts})

    # Reconcile raw file hashes and row totals against the v0.5.1 manifest.
    expected_manifest_by_name = {r.get("source_file", ""): r for r in expected_manifest}
    manifest_issues = []
    for fr in file_results:
        old = expected_manifest_by_name.get(fr["source_file"])
        if not old: manifest_issues.append(fr["source_file"] + ":MISSING_FROM_V051_MANIFEST")
        else:
            if old.get("sha256", "").strip().lower() != fr["sha256"].lower(): manifest_issues.append(fr["source_file"] + ":SHA256_MISMATCH")
            if old.get("parse_status", "") != "OK": manifest_issues.append(fr["source_file"] + ":V051_PARSE_STATUS_NOT_OK")
            try:
                if int(old.get("parsed_rows", "-1")) != fr["raw_rows"]: manifest_issues.append(fr["source_file"] + ":ROW_COUNT_MISMATCH")
            except ValueError:
                manifest_issues.append(fr["source_file"] + ":INVALID_MANIFEST_ROW_COUNT")
    missing_manifest_files = sorted(set(expected_manifest_by_name) - {r["source_file"] for r in file_results})
    manifest_issues += [n + ":FILE_MISSING_FROM_RAW_FOLDER" for n in missing_manifest_files]

    pair_pass = sum(r["status"] == "PASS" for r in pair_rows)
    pair_review = len(pair_rows) - pair_pass
    all_pairs = len(pair_rows)
    meta = {
        "version": VERSION,
        "eligibility_version": "0.5.1",
        "expected_symbols": len(symbols), "expected_calendar_dates": len(expected),
        "expected_symbol_date_pairs": all_pairs,
        "raw_source_files_found": len(source_files),
        "raw_source_files_parsed": len(file_results),
        "raw_source_rows_parsed": total_rows,
        "raw_source_rows_exact_scope": exact_scope_rows,
        "raw_source_rows_outside_core39_universe": outside_universe,
        "raw_source_rows_core39_outside_expected_calendar": universe_outside_calendar,
        "raw_source_rows_core39_expected_date_wrong_trade_date": expected_date_wrong_trade_day,
        "raw_source_rows_invalid_calendar_date": total_invalid_dates,
        "raw_source_rows_partition_sum": outside_universe + universe_outside_calendar + expected_date_wrong_trade_day + exact_scope_rows + total_invalid_dates,
        "source_pair_pass": pair_pass, "source_pair_review_required": pair_review,
        "raw_source_preamble_failures": preamble_failures,
        "manifest_issues": manifest_issues,
        "source_hashes": {r["source_file"]: r["sha256"] for r in file_results},
        "all_raw_pairs_match_v051_output": pair_review == 0 and pair_pass == all_pairs,
        "all_raw_flags_same_and_explicit": all(
            all(len(r[k].split("|")) == 1 and r[k] in ("Y", "N") for k in ("raw_uds_values", "raw_vds_values", "raw_dsvs_values"))
            for r in pair_rows if r["raw_source_rows"] > 0
        ),
        "no_source_or_project_mutation": True,
        "no_network_or_credentials": True,
        "no_candles_or_orders": True,
        "status": "PASS" if pair_review == 0 and not manifest_issues and not preamble_failures and total_rows == (outside_universe + universe_outside_calendar + expected_date_wrong_trade_day + exact_scope_rows + total_invalid_dates) else "REVIEW_REQUIRED",
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    def write_csv(name, rows):
        if not rows:
            (output_dir / name).write_text("", encoding="utf-8-sig")
            return
        with (output_dir / name).open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), delimiter=";", extrasaction="ignore")
            w.writeheader(); w.writerows(rows)
    write_csv("moex_raw_pair_audit_v05_2.csv", pair_df_rows)
    write_csv("moex_raw_symbol_flag_summary_v05_2.csv", symbol_summary)
    write_csv("moex_raw_flag_distribution_v05_2.csv", flag_distribution)
    write_csv("moex_raw_file_manifest_v05_2.csv", file_results)
    (output_dir / "moex_raw_source_audit_meta_v05_2.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    report = [
        "# MOEX Raw Source Independent Audit v0.5.2", "",
        f"- Status: **{meta['status']}**", f"- Expected symbol/date pairs: {all_pairs}",
        f"- Raw pairs reconciled: {pair_pass}", f"- Pairs requiring review: {pair_review}",
        f"- Raw source files: {len(source_files)}", f"- Raw source rows: {total_rows}",
        f"- Exact-scope raw rows: {exact_scope_rows}", f"- Core39 rows outside expected calendar: {universe_outside_calendar}",
        f"- Core39 expected-date rows with trading-date mismatch: {expected_date_wrong_trade_day}",
        f"- Rows outside CORE39 universe: {outside_universe}", f"- Invalid calendar-date rows: {total_invalid_dates}",
        f"- Manifest/hash issues: {len(manifest_issues)}", "",
        "## Session flag distribution (unique pair-level values)", "",
        "| Session | Y | N | Blank/invalid |", "|---|---:|---:|---:|"
    ]
    for label, field in (("UDS", "raw_uds_values"), ("VDS", "raw_vds_values"), ("DSVS", "raw_dsvs_values")):
        counts = Counter()
        for r in pair_rows:
            vals = [v for v in r[field].split("|") if v]
            if len(vals) == 1: counts[vals[0]] += 1
            else: counts["CONFLICT"] += 1
        report.append(f"| {label} | {counts.get('Y',0)} | {counts.get('N',0)} | {counts.get('BLANK',0)+counts.get('CONFLICT',0)+sum(v for k,v in counts.items() if k.startswith('INVALID:'))} |")
    report += ["", "## Safety and interpretation", "",
        "This audit re-reads the original MOEX monthly CSV snapshots independently and compares every CORE39 calendar-date pair to the v0.5.1 output.",
        "A Y/N flag is a historical admission flag, not proof of liquidity, continuous trading, an actual trade, broker-level permission or strategy readiness.",
        "No missing flag is converted to N. Conflicts, blank flags, missing rows, ISIN changes, date mismatches and source hash mismatches require review.",
        "Raw snapshots and v0.5.1 outputs are read-only inputs; only this v0.5.2 audit folder is written.", ""]
    (output_dir / "MOEX_RAW_SOURCE_AUDIT_FINDINGS_V05_2.md").write_text("\n".join(report), encoding="utf-8")
    return meta


def self_test():
    assert parse_date("2026-08-25") == "2026-08-25"
    assert parse_date("25.08.2026") == "2026-08-25"
    assert norm_flag(" y ") == "Y"
    assert norm_flag("n") == "N"
    assert norm_flag("") == "BLANK"
    sample = "dra_trade_params\n\ntradedate;trade_session_date;secid;isin;allow_morning_session;allow_evening_session;allow_weekend_session\n2026-08-25;2026-08-25;SBER;RU0009029540;Y;Y;Y\n"
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "sample.csv"
        p.write_text(sample, encoding="utf-8")
        count, rows, enc, preamble = parse_source_file(p)
        assert count == 1 and preamble and rows[0]["secid_norm"] == "SBER"
        assert rows[0]["allow_weekend_session_norm"] == "Y"
        cp1251_sample = sample.replace("SBER", "СБЕР").replace("MODE", "РЕЖИМ")
        cp = Path(td) / "cp1251.csv"
        cp.write_bytes(cp1251_sample.encode("cp1251"))
        count2, rows2, enc2, preamble2 = parse_source_file(cp)
        assert count2 == 1 and preamble2 and enc2 == "cp1251"
    print("SELF-TEST: PASSED")
    print("MOEX preamble/header, exact date aliases, Y/N/blank semantics, and UTF-8/CP1251 decoding validated.")
    print("No project files read or written.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--history-dir", required=False, default=r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122")
    ap.add_argument("--eligibility-dir", required=False, default="")
    ap.add_argument("--output-dir", required=False, default="")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        self_test(); return 0
    history = Path(args.history_dir)
    eligibility = Path(args.eligibility_dir) if args.eligibility_dir else history / "moex_historical_session_eligibility_v05"
    output = Path(args.output_dir) if args.output_dir else history / "moex_historical_session_eligibility_raw_audit_v05_2"
    print("========== MOEX RAW SOURCE AUDIT V0.5.2 ==========")
    print(f"Eligibility input: {eligibility}")
    print(f"Source snapshots: {eligibility / 'source_snapshots'}")
    meta = run_audit(history, eligibility, output)
    print(f"Raw source files: {meta['raw_source_files_found']}")
    print(f"Raw source rows: {meta['raw_source_rows_parsed']:,}")
    print(f"Exact-scope rows: {meta['raw_source_rows_exact_scope']:,}")
    print(f"Verified source pairs: {meta['source_pair_pass']:,} / {meta['expected_symbol_date_pairs']:,}")
    print(f"Pairs requiring review: {meta['source_pair_review_required']:,}")
    print(f"Manifest/hash issues: {len(meta['manifest_issues'])}")
    print(f"Status: {meta['status']}")
    print(f"Output: {output}")
    print("No network/credentials. Raw snapshots and prior outputs not modified. No candles or orders sent.")
    return 0 if meta["status"] == "PASS" else 2

if __name__ == "__main__":
    try: sys.exit(main())
    except Exception as exc:
        print(f"FATAL ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
