#!/usr/bin/env python3
# PROJECT ALPHA — CORE39 Session-Aware M5 Research Dataset v0.6
# Read-only inputs; no candle synthesis, no interpolation, no QUIK/orders.

from __future__ import annotations
import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, date, time
from pathlib import Path

VERSION = "0.6"
HISTORY_REL = Path("TradingRobotData") / "alpha_multistock_history_v01" / "20260825_20261122"
EXPECTED_M5_ROWS = 595852
EXPECTED_PARTIAL_M5 = 84886
EXPECTED_COMPLETE_M5 = 510966

MOEX_SCHEDULE = {
    "source_weekday": "https://www.moex.com/msn/stocks-morning",
    "source_dsvs": "https://www.moex.com/s3935",
    "weekday": {
        "uds_opening_auction": "06:50:00-06:59:59",
        "uds_continuous": "07:00:00-08:59:59",
        "main_continuous": "09:00:00-18:54:59",
        "closing_auction": "18:55:00-18:59:30",
        "vds_continuous": "19:00:01-23:49:59",
    },
    "dsvs": {
        "opening_auction": "09:50:00-09:59:59",
        "continuous": "10:00:00-18:59:59",
    },
    "timestamp_semantics": "M5 datetime is interval start; verified against partial M5 policy datetime and first_m1/last_m1 offsets."
}

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def norm_header(value: str) -> str:
    return re.sub(r"[^a-z0-9а-яё]+", "", str(value).strip().lower().replace("ё", "е"))

def detect_delimiter(sample: str) -> str:
    lines = [x for x in sample.splitlines() if x.strip()]
    if not lines:
        return ";"
    # prefer delimiter that produces the highest consistent field count
    candidates = [";", ",", "\t", "|"]
    scored = []
    for d in candidates:
        counts = [len(line.split(d)) for line in lines[:5]]
        scored.append((min(counts), sum(counts), d))
    best = max(scored)
    return best[2] if best[0] > 1 else ";"

def read_table(path: Path):
    if not path.exists():
        raise FileNotFoundError(f"Required input not found: {path}")
    errors = []
    for enc in ("utf-8-sig", "cp1251"):
        try:
            with path.open("r", encoding=enc, newline="") as f:
                sample = f.read(32768)
                delim = detect_delimiter(sample)
                f.seek(0)
                reader = csv.DictReader(f, delimiter=delim)
                if not reader.fieldnames:
                    raise ValueError("No CSV header")
                headers = [str(x).replace("\ufeff", "").strip() for x in reader.fieldnames]
                rows = []
                for row in reader:
                    if row is None or not any(str(v or "").strip() for v in row.values()):
                        continue
                    cleaned = {}
                    for k, v in row.items():
                        if k is None:
                            continue
                        cleaned[str(k).replace("\ufeff", "").strip()] = (v or "").strip()
                    rows.append(cleaned)
                return headers, rows, enc, delim
        except Exception as exc:
            errors.append(f"{enc}: {exc}")
    raise ValueError(f"Cannot read {path}: {' | '.join(errors)}")

def find_col(headers, aliases, label, required=True):
    m = {norm_header(h): h for h in headers}
    for alias in aliases:
        key = norm_header(alias)
        if key in m:
            return m[key]
    if required:
        raise ValueError(f"Missing required column '{label}'. Found headers: {headers}")
    return None

def parse_dt(s: str) -> datetime:
    s = str(s or "").strip().replace("T", " ")
    fmts = (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%d.%m.%Y %H:%M:%S",
        "%d.%m.%Y %H:%M",
        "%Y%m%d %H%M%S",
        "%Y%m%d%H%M%S",
    )
    for fmt in fmts:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(s)
    except Exception as exc:
        raise ValueError(f"Unparseable datetime: {s!r}") from exc

def parse_date(s: str) -> str:
    s = str(s or "").strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%Y%m%d"):
        try:
            return datetime.strptime(s[:10] if fmt != "%Y%m%d" else s, fmt).date().isoformat()
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(s.replace("T", " ")[:19]).date().isoformat()
    except Exception as exc:
        raise ValueError(f"Unparseable date: {s!r}") from exc

def normalise_symbol(s: str) -> str:
    return str(s or "").strip().upper()

def classify_session(calendar_type: str, dt: datetime) -> str:
    t = dt.time()
    ct = str(calendar_type or "").upper()
    if ct == "WEEKDAY_NORMAL":
        if time(6, 50) <= t < time(7, 0):
            return "WEEKDAY_UDS_OPENING_AUCTION"
        if time(7, 0) <= t < time(9, 0):
            return "WEEKDAY_UDS_CONTINUOUS"
        if time(9, 0) <= t < time(18, 55):
            return "WEEKDAY_MAIN_CONTINUOUS"
        if time(18, 55) <= t < time(19, 0):
            return "WEEKDAY_CLOSING_AUCTION"
        if time(19, 0) <= t < time(23, 50):
            return "WEEKDAY_VDS_CONTINUOUS"
        return "UNCLASSIFIED_OUTSIDE_WEEKDAY_WINDOWS"
    if ct in ("WEEKEND_DSVS", "HOLIDAY_DSVS"):
        if time(9, 50) <= t < time(10, 0):
            return "DSVS_OPENING_AUCTION"
        if time(10, 0) <= t < time(19, 0):
            return "DSVS_CONTINUOUS"
        return "UNCLASSIFIED_OUTSIDE_DSVS_WINDOW"
    return "UNCLASSIFIED_UNKNOWN_CALENDAR"

def write_csv(path: Path, rows, fieldnames):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";", extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)

def locate_m5(history: Path, explicit: str | None = None) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.is_absolute():
            p = history / p
        if not p.exists():
            raise FileNotFoundError(f"--m5-path not found: {p}")
        return p
    preferred = history / "combined" / "alpha_multistock_m5_v01.csv"
    if preferred.exists():
        return preferred
    excluded_tokens = ("partial", "policy", "indicator", "summary", "coverage", "gap", "audit")
    candidates = []
    for p in history.rglob("*.csv"):
        name = p.name.lower()
        if "m5" not in name or any(tok in name for tok in excluded_tokens):
            continue
        try:
            headers, rows, _, _ = read_table(p)
            find_col(headers, ["datetime", "timestamp", "candle_datetime", "date_time"], "datetime")
            find_col(headers, ["symbol", "secid", "ticker"], "symbol")
            find_col(headers, ["open", "open_price", "o"], "open")
            find_col(headers, ["high", "high_price", "h"], "high")
            find_col(headers, ["low", "low_price", "l"], "low")
            find_col(headers, ["close", "close_price", "c"], "close")
            find_col(headers, ["volume", "vol", "qty"], "volume")
            candidates.append(p)
        except Exception:
            continue
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise FileNotFoundError(
            f"Cannot locate M5 source. Expected {preferred}. "
            "Place/restore combined\\alpha_multistock_m5_v01.csv or pass --m5-path."
        )
    raise ValueError("Ambiguous M5 files: " + "; ".join(str(x) for x in candidates))

def run(history: Path, explicit_m5: str | None = None):
    pair_path = history / "moex_historical_session_eligibility_raw_audit_v05_2" / "moex_raw_pair_audit_v05_2.csv"
    partial_path = history / "core39_data_quality_gate_v04" / "partial_m5_policy_v04.csv"
    m5_path = locate_m5(history, explicit_m5)
    out = history / "core39_session_m5_research_v06"
    out.mkdir(parents=True, exist_ok=True)

    # Record source hashes before reading.
    inputs = [pair_path, partial_path, m5_path]
    hashes_before = {p.name: sha256(p) for p in inputs}

    # Read independent raw-source pair audit.
    ph, prows, penc, pdelim = read_table(pair_path)
    psym = find_col(ph, ["symbol", "secid"], "pair.symbol")
    pdate = find_col(ph, ["calendar_date", "tradedate", "date"], "pair.calendar_date")
    ptradedate = find_col(ph, ["exchange_trading_date", "trade_session_date"], "pair.exchange_trading_date")
    pstatus = find_col(ph, ["status"], "pair.status")
    p_isin = find_col(ph, ["raw_isin_values", "isin"], "pair.isin")
    p_uds = find_col(ph, ["raw_uds_values", "allow_morning_session"], "pair.UDS")
    p_vds = find_col(ph, ["raw_vds_values", "allow_evening_session"], "pair.VDS")
    p_dsvs = find_col(ph, ["raw_dsvs_values", "allow_weekend_session"], "pair.DSVS")
    pcaltype = find_col(ph, ["calendar_type"], "pair.calendar_type")
    pair_map = {}
    for r in prows:
        key = (normalise_symbol(r.get(psym)), parse_date(r.get(pdate)))
        if key in pair_map:
            raise ValueError(f"Duplicate pair audit key: {key}")
        pair_map[key] = {
            "exchange_trading_date": parse_date(r.get(ptradedate)),
            "eligibility_status": str(r.get(pstatus, "")).strip(),
            "isin": str(r.get(p_isin, "")).strip(),
            "allow_morning_session": str(r.get(p_uds, "")).strip().upper(),
            "allow_evening_session": str(r.get(p_vds, "")).strip().upper(),
            "allow_weekend_session": str(r.get(p_dsvs, "")).strip().upper(),
            "calendar_type": str(r.get(pcaltype, "")).strip().upper(),
        }
    symbols = sorted({k[0] for k in pair_map})
    dates = sorted({k[1] for k in pair_map})
    if len(symbols) != 39 or len(dates) != 86 or len(pair_map) != 3354:
        raise ValueError(f"Pair audit scope mismatch: symbols={len(symbols)}, dates={len(dates)}, pairs={len(pair_map)}")
    if any(v["eligibility_status"] != "PASS" for v in pair_map.values()):
        raise ValueError("Raw source audit contains non-PASS pairs.")
    flag_fields = ("allow_morning_session", "allow_evening_session", "allow_weekend_session")
    bad_flags = [(k, [v[f] for f in flag_fields]) for k, v in pair_map.items()
                 if any(v[f] not in ("Y", "N") for f in flag_fields)]
    if bad_flags:
        raise ValueError(f"Blank/invalid eligibility flags remain: {bad_flags[:5]}")

    # Read M5 partial policy (all incomplete buckets).
    qh, qrows, qenc, qdelim = read_table(partial_path)
    qsym = find_col(qh, ["symbol", "secid"], "partial.symbol")
    qdt = find_col(qh, ["datetime", "timestamp", "candle_datetime"], "partial.datetime")
    partial_keys = set()
    for r in qrows:
        key = (normalise_symbol(r.get(qsym)), parse_dt(r.get(qdt)).strftime("%Y-%m-%d %H:%M:%S"))
        if key in partial_keys:
            raise ValueError(f"Duplicate partial-M5 policy key: {key}")
        partial_keys.add(key)
    if len(partial_keys) != EXPECTED_PARTIAL_M5:
        raise ValueError(f"Partial M5 policy count mismatch: {len(partial_keys)} != {EXPECTED_PARTIAL_M5}")

    # Read M5 source.
    mh, mrows, menc, mdelim = read_table(m5_path)
    msym = find_col(mh, ["symbol", "secid", "ticker"], "M5.symbol")
    mdt = find_col(mh, ["datetime", "timestamp", "candle_datetime", "date_time"], "M5.datetime")
    mopen = find_col(mh, ["open", "open_price", "o"], "M5.open")
    mhigh = find_col(mh, ["high", "high_price", "h"], "M5.high")
    mlow = find_col(mh, ["low", "low_price", "l"], "M5.low")
    mclose = find_col(mh, ["close", "close_price", "c"], "M5.close")
    mvolume = find_col(mh, ["volume", "vol", "qty"], "M5.volume")
    if len(mrows) != EXPECTED_M5_ROWS:
        raise ValueError(
            f"M5 row count mismatch: {len(mrows)} != {EXPECTED_M5_ROWS}. "
            "No dataset created; inspect the selected input file/schema."
        )

    keys_seen = set()
    classified = []
    partial_seen = set()
    session_counts = Counter()
    symbol_session = defaultdict(Counter)
    missing_pair_rows = 0
    noncore_rows = 0
    bad_numeric_rows = 0

    original_fields = mh[:]
    appended = [
        "calendar_date", "exchange_trading_date", "calendar_type",
        "moex_isin", "allow_morning_session", "allow_evening_session", "allow_weekend_session",
        "session_class_v06", "m5_quality_v06", "strict_weekday_main_candidate_v06",
        "sensitivity_uds_candidate_v06", "sensitivity_vds_candidate_v06", "sensitivity_dsvs_candidate_v06",
        "eligibility_pair_status_v06",
    ]
    out_fields = original_fields + [x for x in appended if x not in original_fields]

    for idx, r in enumerate(mrows, start=1):
        sym = normalise_symbol(r.get(msym))
        dt = parse_dt(r.get(mdt))
        date_key = dt.date().isoformat()
        dt_key = dt.strftime("%Y-%m-%d %H:%M:%S")
        key = (sym, dt_key)
        if key in keys_seen:
            raise ValueError(f"Duplicate M5 symbol/datetime key: {key}")
        keys_seen.add(key)

        # Ensure the required OHLCV cells are not blank or non-numeric.
        for col in (mopen, mhigh, mlow, mclose, mvolume):
            raw = str(r.get(col, "")).strip().replace(",", ".")
            try:
                float(raw)
            except Exception:
                bad_numeric_rows += 1
                break

        pair = pair_map.get((sym, date_key))
        if pair is None:
            missing_pair_rows += 1
            caltype = "UNRESOLVED"
            trade_date = ""
            isin = ""
            uds = vds = dsvs = ""
            eligibility_status = "UNRESOLVED"
        else:
            caltype = pair["calendar_type"]
            trade_date = pair["exchange_trading_date"]
            isin = pair["isin"]
            uds = pair["allow_morning_session"]
            vds = pair["allow_evening_session"]
            dsvs = pair["allow_weekend_session"]
            eligibility_status = pair["eligibility_status"]

        sess = classify_session(caltype, dt)
        partial = key in partial_keys
        if partial:
            partial_seen.add(key)
            quality = "INCOMPLETE_M5_IN_V04_POLICY"
        else:
            quality = "COMPLETE_M5_BY_V04_POLICY_COMPLEMENT"

        main_candidate = (sess == "WEEKDAY_MAIN_CONTINUOUS" and not partial
                          and eligibility_status == "PASS")
        uds_candidate = (sess == "WEEKDAY_UDS_CONTINUOUS" and not partial and uds == "Y"
                         and eligibility_status == "PASS")
        vds_candidate = (sess == "WEEKDAY_VDS_CONTINUOUS" and not partial and vds == "Y"
                         and eligibility_status == "PASS")
        dsvs_candidate = (sess == "DSVS_CONTINUOUS" and not partial and dsvs == "Y"
                          and eligibility_status == "PASS")

        new = dict(r)
        extra = {
            "calendar_date": date_key,
            "exchange_trading_date": trade_date,
            "calendar_type": caltype,
            "moex_isin": isin,
            "allow_morning_session": uds,
            "allow_evening_session": vds,
            "allow_weekend_session": dsvs,
            "session_class_v06": sess,
            "m5_quality_v06": quality,
            "strict_weekday_main_candidate_v06": "Y" if main_candidate else "N",
            "sensitivity_uds_candidate_v06": "Y" if uds_candidate else "N",
            "sensitivity_vds_candidate_v06": "Y" if vds_candidate else "N",
            "sensitivity_dsvs_candidate_v06": "Y" if dsvs_candidate else "N",
            "eligibility_pair_status_v06": eligibility_status,
        }
        new.update(extra)
        classified.append(new)
        session_counts[sess] += 1
        symbol_session[(sym, sess)]["bars"] += 1
        symbol_session[(sym, sess)]["partial"] += int(partial)
        symbol_session[(sym, sess)]["complete"] += int(not partial)
        symbol_session[(sym, sess)]["strict_main"] += int(main_candidate)
        symbol_session[(sym, sess)]["uds"] += int(uds_candidate)
        symbol_session[(sym, sess)]["vds"] += int(vds_candidate)
        symbol_session[(sym, sess)]["dsvs"] += int(dsvs_candidate)

    if missing_pair_rows:
        raise ValueError(f"{missing_pair_rows} M5 rows have no verified symbol/date pair.")
    if bad_numeric_rows:
        raise ValueError(f"{bad_numeric_rows} M5 rows have blank/invalid OHLCV values.")
    if partial_seen != partial_keys:
        missing = len(partial_keys - partial_seen)
        raise ValueError(f"{missing} partial policy rows do not match the M5 source.")
    complete_count = len(classified) - len(partial_seen)
    if complete_count != EXPECTED_COMPLETE_M5:
        raise ValueError(f"Complete M5 count mismatch: {complete_count} != {EXPECTED_COMPLETE_M5}")

    # Output tables; all rows preserved in full classified file.
    all_path = out / "core39_m5_all_classified_v06.csv"
    write_csv(all_path, classified, out_fields)

    main_rows = [r for r in classified if r["strict_weekday_main_candidate_v06"] == "Y"]
    uds_rows = [r for r in classified if r["sensitivity_uds_candidate_v06"] == "Y"]
    vds_rows = [r for r in classified if r["sensitivity_vds_candidate_v06"] == "Y"]
    dsvs_rows = [r for r in classified if r["sensitivity_dsvs_candidate_v06"] == "Y"]
    review_rows = [r for r in classified if
                   r["m5_quality_v06"] != "COMPLETE_M5_BY_V04_POLICY_COMPLEMENT"
                   or "AUCTION" in r["session_class_v06"]
                   or r["session_class_v06"].startswith("UNCLASSIFIED")]

    write_csv(out / "core39_m5_weekday_main_strict_v06.csv", main_rows, out_fields)
    write_csv(out / "core39_m5_weekday_uds_sensitivity_v06.csv", uds_rows, out_fields)
    write_csv(out / "core39_m5_weekday_vds_sensitivity_v06.csv", vds_rows, out_fields)
    write_csv(out / "core39_m5_dsvs_sensitivity_v06.csv", dsvs_rows, out_fields)
    write_csv(out / "core39_m5_auction_partial_unclassified_review_v06.csv", review_rows, out_fields)

    summary = []
    for (sym, sess), c in sorted(symbol_session.items()):
        summary.append({
            "symbol": sym, "session_class_v06": sess, "bars": c["bars"],
            "complete_bars": c["complete"], "partial_bars": c["partial"],
            "strict_main_candidate_bars": c["strict_main"], "uds_sensitivity_bars": c["uds"],
            "vds_sensitivity_bars": c["vds"], "dsvs_sensitivity_bars": c["dsvs"],
        })
    write_csv(out / "core39_m5_symbol_session_summary_v06.csv", summary, list(summary[0].keys()) if summary else
              ["symbol","session_class_v06","bars","complete_bars","partial_bars",
               "strict_main_candidate_bars","uds_sensitivity_bars","vds_sensitivity_bars","dsvs_sensitivity_bars"])

    hashes_after = {p.name: sha256(p) for p in inputs}
    if hashes_before != hashes_after:
        raise RuntimeError("An input SHA256 changed during the read-only dataset build.")

    unclassified = sum(v for k,v in session_counts.items() if k.startswith("UNCLASSIFIED"))
    meta = {
        "version": VERSION,
        "status": "DATASET_PARTITIONED_WITH_REVIEW" if unclassified else "DATASET_PARTITIONED",
        "input_m5_path": str(m5_path),
        "input_pair_audit_path": str(pair_path),
        "input_partial_policy_path": str(partial_path),
        "m5_symbol_column": msym,
        "m5_datetime_column": mdt,
        "input_m5_rows": len(mrows),
        "input_partial_policy_rows": len(partial_keys),
        "input_pair_audit_rows": len(pair_map),
        "symbols": len(symbols),
        "calendar_dates": len(dates),
        "expected_symbol_date_pairs": len(pair_map),
        "m5_complete_rows": complete_count,
        "m5_partial_rows": len(partial_seen),
        "session_class_counts": dict(sorted(session_counts.items())),
        "strict_weekday_main_rows": len(main_rows),
        "weekday_uds_sensitivity_rows": len(uds_rows),
        "weekday_vds_sensitivity_rows": len(vds_rows),
        "dsvs_sensitivity_rows": len(dsvs_rows),
        "auction_partial_unclassified_review_rows": len(review_rows),
        "unclassified_rows": unclassified,
        "missing_pair_rows": missing_pair_rows,
        "bad_numeric_rows": bad_numeric_rows,
        "source_hashes_before": hashes_before,
        "source_hashes_after": hashes_after,
        "source_hashes_unchanged": hashes_before == hashes_after,
        "source_mutated": False,
        "candles_created": False,
        "interpolation_or_forward_fill": False,
        "network_or_quik": False,
        "orders_sent": False,
        "eligibility_flags": {
            "all_pair_rows_pass": True,
            "uds_values": sorted({v["allow_morning_session"] for v in pair_map.values()}),
            "vds_values": sorted({v["allow_evening_session"] for v in pair_map.values()}),
            "dsvs_values": sorted({v["allow_weekend_session"] for v in pair_map.values()}),
        },
        "moex_schedule": MOEX_SCHEDULE,
        "m5_datetime_semantics": "interval_start",
    }
    (out / "core39_session_m5_meta_v06.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    findings = f"""# CORE39 Session-Aware M5 Research Dataset v0.6

Status: **{meta['status']}**

- M5 source rows: {len(mrows):,}
- Complete by v0.4 policy complement: {complete_count:,}
- Partial by v0.4 policy: {len(partial_seen):,}
- Symbols: {len(symbols)}
- Calendar dates: {len(dates)}
- Strict weekday main continuous rows: {len(main_rows):,}
- UDS sensitivity rows: {len(uds_rows):,}
- VDS sensitivity rows: {len(vds_rows):,}
- DSVS sensitivity rows: {len(dsvs_rows):,}
- Auction/partial/unclassified review rows: {len(review_rows):,}
- Unclassified rows: {unclassified:,}
- Input SHA256 unchanged: {hashes_before == hashes_after}

## Interpretation
The strict baseline contains only complete M5 bars in the weekday main continuous trading period. UDS, VDS and DSVS are separate sensitivity datasets. Opening/closing auction bars, partial M5 bars and unclassified bars are retained in a review table and excluded from strict/sensitivity candidate files.

This stage partitions existing bars only. It does not rebuild candles, infer missing bars, forward-fill prices, calculate indicators, prove why an M1 record is absent, or grant trading approval.
"""
    (out / "CORE39_SESSION_M5_FINDINGS_V06.md").write_text(findings, encoding="utf-8")
    print("\n========== CORE39 SESSION-AWARE M5 DATASET V0.6 ==========")
    print(f"M5 rows: {len(mrows):,}; complete: {complete_count:,}; partial: {len(partial_seen):,}")
    for k,v in sorted(session_counts.items()):
        print(f"{k}: {v:,}")
    print(f"Strict weekday main: {len(main_rows):,}")
    print(f"UDS / VDS / DSVS sensitivity: {len(uds_rows):,} / {len(vds_rows):,} / {len(dsvs_rows):,}")
    print(f"Review rows: {len(review_rows):,}; unclassified: {unclassified:,}")
    print(f"Source SHA256 unchanged: {hashes_before == hashes_after}")
    print(f"Output: {out}")
    print(f"STATUS: {meta['status']}")
    return out

def self_test():
    tests = [
        ("WEEKDAY_NORMAL","2026-11-27 06:55:00","WEEKDAY_UDS_OPENING_AUCTION"),
        ("WEEKDAY_NORMAL","2026-11-27 07:00:00","WEEKDAY_UDS_CONTINUOUS"),
        ("WEEKDAY_NORMAL","2026-11-27 08:55:00","WEEKDAY_UDS_CONTINUOUS"),
        ("WEEKDAY_NORMAL","2026-11-27 09:00:00","WEEKDAY_MAIN_CONTINUOUS"),
        ("WEEKDAY_NORMAL","2026-11-27 18:50:00","WEEKDAY_MAIN_CONTINUOUS"),
        ("WEEKDAY_NORMAL","2026-11-27 18:55:00","WEEKDAY_CLOSING_AUCTION"),
        ("WEEKDAY_NORMAL","2026-11-27 19:00:00","WEEKDAY_VDS_CONTINUOUS"),
        ("WEEKDAY_NORMAL","2026-11-27 23:45:00","WEEKDAY_VDS_CONTINUOUS"),
        ("WEEKEND_DSVS","2026-11-28 09:55:00","DSVS_OPENING_AUCTION"),
        ("WEEKEND_DSVS","2026-11-28 10:00:00","DSVS_CONTINUOUS"),
        ("HOLIDAY_DSVS","2026-11-04 18:55:00","DSVS_CONTINUOUS"),
    ]
    for ct, ds, expected in tests:
        got = classify_session(ct, parse_dt(ds))
        if got != expected:
            raise AssertionError(f"{ct} {ds}: got {got}, expected {expected}")
    print("SELF-TEST: PASSED")
    print("Weekday UDS/main/VDS, closing auction, weekend and holiday DSVS boundaries validated.")
    print("No project files read or written.")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--history", default=None)
    ap.add_argument("--m5-path", default=None, help="Optional explicit M5 CSV path, absolute or relative to history folder.")
    args = ap.parse_args()
    if args.self_test:
        self_test()
        return 0
    root = Path(args.history) if args.history else Path.cwd()
    history = root if root.name == "20260825_20261122" else root / HISTORY_REL
    run(history, args.m5_path)
    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        sys.exit(2)
