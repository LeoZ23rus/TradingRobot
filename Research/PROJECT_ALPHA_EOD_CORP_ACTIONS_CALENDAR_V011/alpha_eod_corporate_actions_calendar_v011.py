#!/usr/bin/env python3
"""PROJECT ALPHA — EOD Calendar & Corporate Actions v0.1.1.

Read-only discovery and strict schema validation.
- Never adjusts price or volume.
- Never modifies source candles.
- Never connects to QUIK or submits orders.
- Missing/invalid API blocks remain UNKNOWN/ERROR, never converted to zero events.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import logging
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE = "https://iss.moex.com/iss"
LOG = logging.getLogger("alpha_eod_ca_v011")
CORE39 = {
    "AFKS", "AFLT", "ALRS", "CHMF", "FLOT", "GAZP", "GMKN", "HEAD", "IRAO", "LKOH",
    "MAGN", "MGNT", "MOEX", "MTLR", "MTSS", "NLMK", "NVTK", "OZON", "PHOR", "PLZL",
    "POSI", "ROSN", "RUAL", "SBER", "SBERP", "SIBN", "SMLT", "SNGS", "SNGSP", "SPBE",
    "SVCB", "T", "TATN", "TATNP", "TRNFP", "VKCO", "VTBR", "X5", "YDEX",
}


def inject_truststore() -> str:
    try:
        import truststore
        truststore.inject_into_ssl()
        return "WINDOWS_NATIVE_TRUSTSTORE"
    except ImportError:
        return "PYTHON_DEFAULT_CA_STORE"


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": "PROJECT-ALPHA-EOD-CA-CALENDAR/0.1.1",
        "Accept": "application/json, text/plain, */*",
    })
    retry = Retry(
        total=3, connect=3, read=3, status=3, backoff_factor=0.7,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET"]), respect_retry_after_header=True,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=8, pool_maxsize=8)
    s.mount("https://", adapter)
    return s


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def iss_blocks(payload: dict[str, Any]) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for name, block in payload.items():
        if not (isinstance(block, dict) and isinstance(block.get("columns"), list)
                and isinstance(block.get("data"), list)):
            continue
        cols = block["columns"]
        rows = []
        for row in block["data"]:
            if isinstance(row, list):
                rows.append(row[:len(cols)] + [None] * max(0, len(cols) - len(row)))
        out[name] = pd.DataFrame(rows, columns=cols)
    return out


def get_json(session: requests.Session, path: str, params: dict[str, Any], timeout: int = 25):
    """Return status, JSON payload, marker, content type, error, response preview."""
    p = dict(params)
    # For ISS paths without a .json suffix, explicitly request extended JSON.
    p.setdefault("iss.json", "extended")
    try:
        r = session.get(BASE + path, params=p, timeout=timeout)
        marker = r.headers.get("X-MicexPassport-Marker")
        content_type = r.headers.get("Content-Type", "")
        preview = r.text[:500]
        if r.status_code != 200:
            return r.status_code, None, marker, content_type, f"HTTP_{r.status_code}: {preview}", preview
        try:
            payload = r.json()
        except Exception as exc:
            return r.status_code, None, marker, content_type, f"JSON_PARSE_ERROR: {exc}", preview
        if not isinstance(payload, dict):
            return r.status_code, None, marker, content_type, f"UNEXPECTED_ROOT: {type(payload).__name__}", preview
        return r.status_code, payload, marker, content_type, None, preview
    except requests.RequestException as exc:
        return None, None, None, "", f"REQUEST_ERROR: {type(exc).__name__}: {exc}", ""


def frame_for_block(payload: dict[str, Any], expected: str):
    blocks = iss_blocks(payload)
    if expected not in blocks:
        return None, blocks
    return blocks[expected], blocks


def clean_record(rec: dict[str, Any]) -> dict[str, Any]:
    clean = {}
    for k, v in rec.items():
        if isinstance(v, (dict, list)):
            clean[k] = json.dumps(v, ensure_ascii=False, default=str)
        elif v is None:
            clean[k] = None
        else:
            try:
                clean[k] = None if pd.isna(v) else v
            except (TypeError, ValueError):
                clean[k] = v
    return clean


def flatten_records(symbol: str | None, source: str, block: str, frame: pd.DataFrame) -> list[dict[str, Any]]:
    rows = []
    for raw in frame.to_dict("records"):
        rec = clean_record(raw)
        rows.append({
            "source": source,
            "symbol": symbol or rec.get("secid") or rec.get("SECID"),
            "block": block,
            **rec,
            "raw_record_json": json.dumps(rec, ensure_ascii=False, default=str),
        })
    return rows


def normalize_calendar(frame: pd.DataFrame) -> pd.DataFrame:
    """Normalize dedicated stock calendar and all-market off_days table."""
    x = frame.copy()
    rename = {}
    if "stock_workday" in x.columns:
        rename.update({"stock_workday": "is_traded", "stock_trade_session_date": "trade_session_date",
                       "stock_reason": "reason"})
    x = x.rename(columns=rename)
    required = {"tradedate", "is_traded", "trade_session_date", "reason"}
    missing = required - set(x.columns)
    if missing:
        raise ValueError(f"off_days block missing calendar columns {sorted(missing)}; got {list(x.columns)}")
    keep = [c for c in ("tradedate", "is_traded", "trade_session_date", "reason", "updatetime") if c in x.columns]
    x = x[keep].copy()
    x["tradedate"] = pd.to_datetime(x["tradedate"], errors="coerce").dt.date.astype("string")
    x["trade_session_date"] = pd.to_datetime(x["trade_session_date"], errors="coerce").dt.date.astype("string")
    x["is_traded"] = pd.to_numeric(x["is_traded"], errors="coerce").astype("Int64")
    x["reason"] = x["reason"].astype("string").str.upper()
    x = x.dropna(subset=["tradedate"]).drop_duplicates("tradedate", keep="last").sort_values("tradedate")
    return x.reset_index(drop=True)


def fetch_calendar(session, d_from: date, d_till: date, delay: float, timeout: int, page_size: int):
    all_frames, audits = [], []
    # MOEX stock-calendar documentation defines /iss/calendars/stock (without .json)
    # and the off_days block. iss.json=extended requests JSON explicitly.
    for year in range(d_from.year, d_till.year + 1):
        lo = max(d_from, date(year, 1, 1))
        hi = min(d_till, date(year, 12, 31))
        offset = 0
        total = 0
        page = 0
        errors = []
        while True:
            page += 1
            params = {
                "show_all_days": 1,
                "iss.only": "off_days",
                "from": lo.isoformat(),
                "till": hi.isoformat(),
                "start": offset,
                "limit": page_size,
                "iss.json": "extended",
                "iss.meta": "off",
            }
            status, payload, marker, ctype, error, preview = get_json(
                session, "/calendars/stock", params, timeout
            )
            if error or payload is None:
                errors.append(error)
                audits.append({
                    "source": "MOEX_STOCK_CALENDAR", "year": year, "status": "REQUEST_OR_SCHEMA_ERROR",
                    "http_status": status, "passport_marker": marker, "content_type": ctype,
                    "rows": total, "pages": page, "error": error, "response_preview": preview[:250],
                })
                break
            frame, blocks = frame_for_block(payload, "off_days")
            if frame is None:
                error = f"EXPECTED_BLOCK_MISSING: blocks={list(blocks)}"
                audits.append({
                    "source": "MOEX_STOCK_CALENDAR", "year": year, "status": "EXPECTED_BLOCK_MISSING",
                    "http_status": status, "passport_marker": marker, "content_type": ctype,
                    "rows": total, "pages": page, "error": error, "response_preview": preview[:250],
                })
                break
            try:
                normalized = normalize_calendar(frame)
            except Exception as exc:
                error = f"SCHEMA_ERROR: {type(exc).__name__}: {exc}"
                audits.append({
                    "source": "MOEX_STOCK_CALENDAR", "year": year, "status": "SCHEMA_ERROR",
                    "http_status": status, "passport_marker": marker, "content_type": ctype,
                    "rows": total, "pages": page, "error": error, "response_preview": preview[:250],
                })
                break
            n = len(normalized)
            if n:
                all_frames.append(normalized)
                total += n
                LOG.info("calendar %d page %d rows=%d start=%d", year, page, n, offset)
            # Count actual rows before normalization as pagination advances.
            raw_n = len(frame)
            if raw_n < page_size:
                audits.append({
                    "source": "MOEX_STOCK_CALENDAR", "year": year,
                    "status": "ROWS_RETURNED" if total else "EMPTY_NO_ROWS",
                    "http_status": status, "passport_marker": marker, "content_type": ctype,
                    "rows": total, "pages": page, "error": None, "response_preview": "",
                })
                break
            offset += raw_n
            time.sleep(delay)
    if all_frames:
        cal = pd.concat(all_frames, ignore_index=True)
        cal = cal.drop_duplicates("tradedate", keep="last").sort_values("tradedate").reset_index(drop=True)
    else:
        cal = pd.DataFrame(columns=["tradedate", "is_traded", "trade_session_date", "reason", "updatetime"])
    return cal, audits


def fetch_splits(session, symbols, delay, timeout):
    rows, audits = [], []
    for symbol in symbols:
        path = f"/statistics/engines/stock/splits/{symbol}.json"
        status, payload, marker, ctype, error, preview = get_json(
            session, path, {"iss.meta": "off"}, timeout
        )
        if error or payload is None:
            audits.append({"source": "MOEX_ISS_SPLITS", "symbol": symbol, "status": "REQUEST_OR_SCHEMA_ERROR",
                           "http_status": status, "passport_marker": marker, "content_type": ctype,
                           "rows": 0, "error": error, "response_preview": preview[:250]})
        else:
            frame, blocks = frame_for_block(payload, "splits")
            if frame is None:
                audits.append({"source": "MOEX_ISS_SPLITS", "symbol": symbol, "status": "EXPECTED_BLOCK_MISSING",
                               "http_status": status, "passport_marker": marker, "content_type": ctype,
                               "rows": 0, "error": f"blocks={list(blocks)}", "response_preview": preview[:250]})
            else:
                n = len(frame)
                rows.extend(flatten_records(symbol, "MOEX_ISS_SPLITS", "splits", frame))
                audits.append({"source": "MOEX_ISS_SPLITS", "symbol": symbol,
                               "status": "ROWS_RETURNED" if n else "EMPTY_NO_ROWS",
                               "http_status": status, "passport_marker": marker, "content_type": ctype,
                               "rows": n, "error": None, "response_preview": ""})
                LOG.info("splits %s rows=%d", symbol, n)
        time.sleep(delay)
    return pd.DataFrame(rows), audits


def fetch_dividends(session, symbols, delay, timeout):
    """Try documented/community-used route variants, but accept ONLY dividends block.

    The v0.1 bug was a permissive fallback that treated the `description` block as dividend events.
    This version rejects that silently-successful wrong schema.
    """
    rows, audits, diagnostics = [], [], []
    candidates = [
        ("/securities/{symbol}/dividends", {"iss.meta": "off", "iss.json": "extended"}),
        ("/securities/{symbol}/dividends.json", {"iss.meta": "off"}),
        ("/securities/{symbol}.json", {"iss.meta": "off", "iss.only": "dividends", "iss.json": "extended"}),
    ]
    for symbol in symbols:
        accepted = False
        attempts = []
        for route_template, params in candidates:
            path = route_template.format(symbol=symbol)
            status, payload, marker, ctype, error, preview = get_json(session, path, params, timeout)
            attempt = {"path": path, "http_status": status, "passport_marker": marker,
                       "content_type": ctype, "error": error}
            if payload is not None:
                blocks = iss_blocks(payload)
                attempt["blocks"] = list(blocks)
                if "dividends" in blocks:
                    frame = blocks["dividends"]
                    rows.extend(flatten_records(symbol, "MOEX_ISS_DIVIDENDS", "dividends", frame))
                    required_date = {"registryclosedate", "recorddate", "exdate", "paymentdate", "declaredate"}
                    required_value = {"value", "amount", "dividend"}
                    names = {c.lower() for c in frame.columns}
                    has_date = bool(required_date & names)
                    has_value = bool(required_value & names)
                    schema_status = "SCHEMA_VALID" if has_date and has_value else "SCHEMA_INCOMPLETE"
                    attempt["schema_status"] = schema_status
                    attempt["rows"] = int(len(frame))
                    audits.append({"source": "MOEX_ISS_DIVIDENDS", "symbol": symbol,
                                   "status": ("ROWS_RETURNED" if len(frame) else "EMPTY_NO_ROWS") if schema_status == "SCHEMA_VALID" else "SCHEMA_INCOMPLETE",
                                   "http_status": status, "passport_marker": marker, "content_type": ctype,
                                   "rows": int(len(frame)), "error": None if schema_status == "SCHEMA_VALID" else f"required date/value fields missing; columns={list(frame.columns)}",
                                   "accepted_path": path, "schema_status": schema_status})
                    LOG.info("dividends %s rows=%d schema=%s route=%s", symbol, len(frame), schema_status, path)
                    accepted = True
                    break
            attempts.append(attempt)
        if not accepted:
            audit = {"source": "MOEX_ISS_DIVIDENDS", "symbol": symbol,
                     "status": "EXPECTED_BLOCK_MISSING_OR_REQUEST_ERROR", "rows": 0,
                     "error": "No candidate response contained an explicit `dividends` block; v0.1 fallback metadata was rejected.",
                     "attempts_json": json.dumps(attempts, ensure_ascii=False)}
            audits.append(audit)
            diagnostics.append({"symbol": symbol, "attempts": attempts})
        time.sleep(delay)
    return pd.DataFrame(rows), audits, diagnostics


def fetch_changeover(session, d_from, d_till, timeout):
    path = "/history/engines/stock/markets/shares/securities/changeover.json"
    params = {"from": d_from.isoformat(), "till": d_till.isoformat(), "iss.meta": "off"}
    status, payload, marker, ctype, error, preview = get_json(session, path, params, timeout)
    if error or payload is None:
        return pd.DataFrame(), {"source": "MOEX_ISS_CHANGEOVER", "status": "REQUEST_OR_SCHEMA_ERROR",
                                "http_status": status, "passport_marker": marker, "content_type": ctype,
                                "rows": 0, "error": error, "response_preview": preview[:250]}
    blocks = iss_blocks(payload)
    name = "changeover" if "changeover" in blocks else next(iter(blocks), None)
    if name is None:
        return pd.DataFrame(), {"source": "MOEX_ISS_CHANGEOVER", "status": "EXPECTED_BLOCK_MISSING",
                                "http_status": status, "passport_marker": marker, "content_type": ctype,
                                "rows": 0, "error": f"no tabular block; blocks={list(blocks)}"}
    frame = blocks[name]
    required = {"action_date", "old_secid", "new_secid"}
    if required - set(frame.columns):
        return pd.DataFrame(), {"source": "MOEX_ISS_CHANGEOVER", "status": "SCHEMA_INCOMPLETE",
                                "http_status": status, "passport_marker": marker, "content_type": ctype,
                                "rows": 0, "error": f"missing fields {sorted(required-set(frame.columns))}; columns={list(frame.columns)}"}
    out = pd.DataFrame(flatten_records(None, "MOEX_ISS_CHANGEOVER", name, frame))
    return out, {"source": "MOEX_ISS_CHANGEOVER", "status": "ROWS_RETURNED" if len(frame) else "EMPTY_NO_ROWS",
                 "http_status": status, "passport_marker": marker, "content_type": ctype,
                 "rows": len(frame), "error": None,
                 "note": "Global changeover register; match old_secid/new_secid to CORE39 explicitly."}


def match_changeover_core39(changeover: pd.DataFrame) -> pd.DataFrame:
    cols = ["action_date", "old_secid", "new_secid", "matched_symbol", "match_side", "raw_record_json"]
    if changeover.empty or not {"old_secid", "new_secid"}.issubset(changeover.columns):
        return pd.DataFrame(columns=cols)
    out = []
    for r in changeover.to_dict("records"):
        for field, side in (("old_secid", "OLD"), ("new_secid", "NEW")):
            secid = str(r.get(field) or "").upper()
            if secid in CORE39:
                out.append({"action_date": r.get("action_date"), "old_secid": r.get("old_secid"),
                            "new_secid": r.get("new_secid"), "matched_symbol": secid,
                            "match_side": side, "raw_record_json": r.get("raw_record_json")})
    return pd.DataFrame(out, columns=cols).drop_duplicates().reset_index(drop=True)


def build_calendar_join(d1: pd.DataFrame, calendar: pd.DataFrame):
    x = d1.copy()
    x["market_date"] = pd.to_datetime(x["market_date"], errors="coerce").dt.date.astype("string")
    if calendar.empty or "tradedate" not in calendar:
        x["calendar_is_traded"] = pd.NA
        x["calendar_trade_session_date"] = pd.NA
        x["calendar_reason"] = pd.NA
        x["calendar_mapping_status"] = "CALENDAR_NOT_AVAILABLE"
    else:
        cal = calendar.rename(columns={"is_traded": "calendar_is_traded",
                                       "trade_session_date": "calendar_trade_session_date",
                                       "reason": "calendar_reason"}).copy()
        cal["tradedate"] = cal["tradedate"].astype("string")
        x = x.merge(cal, how="left", left_on="market_date", right_on="tradedate", validate="many_to_one")
        x["calendar_mapping_status"] = x["calendar_is_traded"].notna().map({True: "MAPPED", False: "CALENDAR_NOT_AVAILABLE"})
    x["input_date_is_weekend"] = pd.to_datetime(x["market_date"], errors="coerce").dt.day_of_week.ge(5).astype("int8")
    x["candidate_session_date"] = x["market_date"]
    wknd_session = x["calendar_reason"].astype("string").eq("W") & x["calendar_trade_session_date"].notna()
    x.loc[wknd_session, "candidate_session_date"] = x.loc[wknd_session, "calendar_trade_session_date"].astype("string")
    x["candidate_session_key_rows"] = x.groupby(["symbol", "candidate_session_date"])["symbol"].transform("size")
    x["candidate_session_collision"] = x["candidate_session_key_rows"].gt(1).astype("int8")
    summary = x.groupby(["calendar_mapping_status", "calendar_reason"], dropna=False).agg(
        rows=("symbol", "size"), symbols=("symbol", "nunique"),
        weekend_rows=("input_date_is_weekend", "sum"),
        collision_rows=("candidate_session_collision", "sum"),
    ).reset_index()
    return x, summary


def event_date_candidate(rec: dict[str, Any]):
    norm = {str(k).lower().replace("_", ""): k for k in rec}
    for field in ("exdate", "registryclosedate", "recorddate", "tradedate", "effectivedate",
                  "eventdate", "splitdate", "date", "paymentdate"):
        key = norm.get(field)
        if key and rec.get(key) not in (None, "", "nan"):
            try:
                return pd.to_datetime(rec[key], errors="raise").date().isoformat()
            except Exception:
                pass
    return None


def build_action_alignment(anomalies: pd.DataFrame, splits: pd.DataFrame, dividends: pd.DataFrame, window: int = 5):
    cols = ["symbol", "anomaly_date", "anomaly_flags", "action_source", "action_date_candidate",
            "delta_calendar_days", "interpretation", "action_record_json"]
    if anomalies is None or anomalies.empty or "market_date" not in anomalies:
        return pd.DataFrame(columns=cols)
    flag_cols = [c for c in ("flag_zero_volume_positive_value", "flag_large_gap_20pct",
                             "flag_large_close_return_20pct", "flag_large_intraday_range_25pct") if c in anomalies]
    a = anomalies.copy()
    a["anomaly_date"] = pd.to_datetime(a["market_date"], errors="coerce").dt.date.astype("string")
    if flag_cols:
        a["anomaly_flags"] = a.apply(lambda r: ",".join(c for c in flag_cols if pd.notna(r.get(c)) and int(r.get(c) or 0) == 1), axis=1)
        a = a[a["anomaly_flags"].ne("")]
    else:
        a["anomaly_flags"] = "ANOMALY_ROW"
    actions = []
    for source, frame in (("MOEX_ISS_SPLITS", splits), ("MOEX_ISS_DIVIDENDS", dividends)):
        if frame is None or frame.empty or "symbol" not in frame:
            continue
        for rec in frame.to_dict("records"):
            d = event_date_candidate(rec)
            if d and rec.get("symbol"):
                actions.append({"symbol": str(rec.get("symbol")).upper(), "action_source": source,
                                "action_date_candidate": d,
                                "action_record_json": json.dumps(rec, ensure_ascii=False, default=str)})
    if not actions or a.empty:
        return pd.DataFrame(columns=cols)
    act = pd.DataFrame(actions)
    a["symbol"] = a["symbol"].astype("string").str.upper()
    a["_dt"] = pd.to_datetime(a["anomaly_date"], errors="coerce")
    act["_dt"] = pd.to_datetime(act["action_date_candidate"], errors="coerce")
    out = []
    for r in a.to_dict("records"):
        aa = act[act["symbol"] == str(r["symbol"]).upper()]
        for e in aa.to_dict("records"):
            delta = (e["_dt"] - pd.to_datetime(r["_dt"])).days
            if abs(delta) <= window:
                out.append({**{k: r.get(k) for k in ("symbol", "anomaly_date", "anomaly_flags")},
                            **{k: e.get(k) for k in ("action_source", "action_date_candidate", "action_record_json")},
                            "delta_calendar_days": delta,
                            "interpretation": "DATE_PROXIMITY_ONLY_NOT_CAUSALITY_OR_ADJUSTMENT"})
    return pd.DataFrame(out, columns=cols)


def write_csv(frame: pd.DataFrame, path: Path):
    frame.to_csv(path, index=False, encoding="utf-8-sig")


def main():
    ap = argparse.ArgumentParser(description="MOEX calendar/corporate action strict schema retry v0.1.1")
    ap.add_argument("--input", required=True)
    ap.add_argument("--anomalies")
    ap.add_argument("--from-date", default="2007-01-01")
    ap.add_argument("--till-date", default="2026-12-05")
    ap.add_argument("--output", required=True)
    ap.add_argument("--delay", type=float, default=0.25)
    ap.add_argument("--timeout", type=int, default=25)
    ap.add_argument("--page-size", type=int, default=100)
    ap.add_argument("--skip-dividends", action="store_true")
    ap.add_argument("--skip-changeover", action="store_true")
    args = ap.parse_args()
    d_from, d_till = date.fromisoformat(args.from_date), date.fromisoformat(args.till_date)
    if d_till < d_from:
        raise SystemExit("till-date must be >= from-date")
    input_path, out = Path(args.input), Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    d1 = pd.read_csv(input_path, encoding="utf-8-sig", low_memory=False)
    required = {"symbol", "market_date", "open", "high", "low", "close", "volume"}
    if required - set(d1):
        raise SystemExit(f"Input missing columns: {sorted(required - set(d1))}; found {list(d1)}")
    d1["market_date"] = pd.to_datetime(d1["market_date"], errors="coerce").dt.date.astype("string")
    d1 = d1[d1["market_date"].between(d_from.isoformat(), d_till.isoformat())].copy()
    symbols = sorted(d1["symbol"].dropna().astype(str).str.upper().unique())
    if not symbols:
        raise SystemExit("No symbols in filtered input")
    tls_mode = inject_truststore()
    session = make_session()
    LOG.info("TLS=%s (verification ON), input_rows=%d symbols=%d sha256=%s", tls_mode, len(d1), len(symbols), sha256(input_path))

    calendar, cal_audit = fetch_calendar(session, d_from, d_till, args.delay, args.timeout, args.page_size)
    splits, split_audit = fetch_splits(session, symbols, args.delay, args.timeout)
    if args.skip_dividends:
        dividends, div_audit, div_diagnostics = pd.DataFrame(), [{"source": "MOEX_ISS_DIVIDENDS", "status": "SKIPPED_BY_USER", "rows": 0}], []
    else:
        dividends, div_audit, div_diagnostics = fetch_dividends(session, symbols, args.delay, args.timeout)
    if args.skip_changeover:
        changeover, change_audit = pd.DataFrame(), {"source": "MOEX_ISS_CHANGEOVER", "status": "SKIPPED_BY_USER", "rows": 0}
    else:
        changeover, change_audit = fetch_changeover(session, d_from, d_till, args.timeout)
    changeover_core39 = match_changeover_core39(changeover)
    joined, join_summary = build_calendar_join(d1, calendar)
    anomalies = pd.read_csv(args.anomalies, encoding="utf-8-sig", low_memory=False) if args.anomalies and Path(args.anomalies).exists() else pd.DataFrame()
    alignment = build_action_alignment(anomalies, splits, dividends, 5)

    outputs = {
        "moex_stock_calendar_v011.csv": calendar,
        "moex_stock_splits_raw_v011.csv": splits,
        "moex_dividends_raw_v011.csv": dividends,
        "moex_security_changeover_raw_v011.csv": changeover,
        "moex_security_changeover_core39_matches_v011.csv": changeover_core39,
        "moex_d1_calendar_join_audit_v011.csv": joined,
        "moex_d1_calendar_join_summary_v011.csv": join_summary,
        "moex_d1_anomaly_action_alignment_v011.csv": alignment,
    }
    for name, frame in outputs.items():
        write_csv(frame, out / name)

    audits = cal_audit + split_audit + div_audit + [change_audit]
    audit_df = pd.DataFrame(audits)
    write_csv(audit_df, out / "corporate_action_provider_audit_v011.csv")
    (out / "dividend_route_diagnostics_v011.json").write_text(
        json.dumps(div_diagnostics, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    status_counts = audit_df.get("status", pd.Series(dtype=str)).value_counts().to_dict()
    calendar_mapped = int(joined["calendar_mapping_status"].eq("MAPPED").sum()) if not joined.empty else 0
    weekend_rows = int(joined["input_date_is_weekend"].sum()) if not joined.empty else 0
    dividend_schema_good = 0
    if not audit_df.empty and "schema_status" in audit_df:
        dividend_schema_good = int(audit_df.get("schema_status", pd.Series(dtype=str)).eq("SCHEMA_VALID").sum())
    summary = {
        "engine": "PROJECT_ALPHA_EOD_CORPORATE_ACTIONS_CALENDAR_V011",
        "status": "COMPLETED_WITH_SOURCE_AUDIT",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "input_path": str(input_path), "input_sha256": sha256(input_path),
        "input_rows": int(len(d1)), "symbols": symbols, "from_date": args.from_date, "till_date": args.till_date,
        "tls_mode": tls_mode, "output_rows": {k: int(len(v)) for k, v in outputs.items()},
        "calendar_rows": int(len(calendar)), "calendar_join_mapped_d1_rows": calendar_mapped,
        "d1_weekend_rows_preserved": weekend_rows, "dividend_symbols_with_valid_schema": dividend_schema_good,
        "provider_audit_status_counts": status_counts,
        "price_adjustment_applied": False, "source_mutated": False, "quik_connected": False, "orders_sent": False,
        "rules": [
            "No price or volume adjustment is applied.",
            "Calendar route uses official /iss/calendars/stock without a .json suffix and explicit iss.json=extended.",
            "Calendar mapping is applied only when the exact off_days block and required columns are present.",
            "No fallback from missing dividends block to description/security metadata is permitted.",
            "Dividend rows require date and amount fields; schema-incomplete rows are not accepted as events.",
            "Missing calendar rows stay unknown; they are not treated as holidays.",
            "Original market_date is preserved; weekend trade_session_date is a candidate mapping only.",
            "Split/dividend/changeover rows are event references only; no factors are applied.",
            "Action/anomaly date proximity is not causality.",
            "Historical /iss/history may require subscription; errors are not evidence of no events.",
        ],
    }
    (out / "corporate_action_calendar_run_summary_v011.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )

    lines = [
        "# PROJECT ALPHA — EOD Calendar & Corporate Actions v0.1.1", "",
        f"- Generated UTC: {summary['generated_utc']}",
        f"- Input rows: {len(d1):,}; symbols: {len(symbols)}; range: {args.from_date} — {args.till_date}",
        f"- TLS: {tls_mode}; certificate verification ON.",
        "- Read-only; no QUIK; no orders; no price or volume adjustments.", "",
        "## Output row counts", "", "| File | Rows |", "|---|---:|",
    ]
    lines += [f"| `{k}` | {len(v):,} |" for k, v in outputs.items()]
    lines += ["", "## Provider audit", "", "| Source | Symbol/year | Status | Rows | HTTP | Error |", "|---|---|---|---:|---:|---|"]
    for a in audits:
        lines.append(f"| {a.get('source')} | {a.get('symbol', a.get('year',''))} | {a.get('status')} | {a.get('rows',0)} | {a.get('http_status','')} | {str(a.get('error') or '')[:100]} |")
    lines += [
        "", "## Strict interpretation", "",
        "- Calendar is accepted only from the explicit `off_days` block with `tradedate`, `is_traded`, `trade_session_date`, `reason`.",
        "- Calendar `H`=holiday, `W`=additional weekend session, `N`=normal, `T`=transferred trading date.",
        "- `market_date` is never overwritten; weekend session dates are candidate mappings only.",
        "- Dividend fetches are accepted only when an explicit `dividends` block exists and carries date + amount fields.",
        "- A `description` block is never treated as dividend history.",
        "- Split and changeover data remain raw event references; no adjustment factors are applied.",
        "- Empty/failed endpoints are not interpreted as proof that no events exist.",
        "- Date proximity between action and anomaly is not causal attribution.",
        "", "## Official MOEX documentation", "",
        "- Machine-readable calendar: https://www.moex.com/files/4qa0v882mt8xp7erfzs3bcjwxn",
        "- Stock calendar endpoint: https://iss.moex.com/iss/calendars/stock?show_all_days=1&iss.only=off_days",
        "- ISS interface: https://www.moex.com/a8531",
        "", "## Next gate", "",
        "Inspect returned calendar/event schemas and coverage. Only after independent factor/date verification create a separately versioned adjusted-price layer. Never overwrite `moex_iss_d1.csv`.",
    ]
    (out / "PROJECT_ALPHA_EOD_CALENDAR_CORPORATE_ACTIONS_V011.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    LOG.info("COMPLETE output=%s calendar=%d splits=%d dividends=%d changeover=%d changeover_core39=%d",
             out, len(calendar), len(splits), len(dividends), len(changeover), len(changeover_core39))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        raise SystemExit(main())
    except Exception:
        LOG.exception("FATAL")
        raise SystemExit(2)
