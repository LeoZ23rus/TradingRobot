#!/usr/bin/env python3
"""PROJECT ALPHA — EOD Calendar & Corporate Actions v0.1.2.4.

Corrective release based on real v0.1.1 provider diagnostics.
- Accepts both normal ISS JSON objects and `iss.json=extended` list roots.
- Uses the documented public stock-market /iss/calendars/stock.json route first;
  APIM stock calendar is an optional token-protected fallback.
- Keeps strict event-block and schema validation.
- Probe mode validates known endpoint examples before a 39-symbol run.
- Read-only: never adjusts prices/volumes, mutates source files, connects to QUIK,
  or sends orders.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ISS_BASE = "https://iss.moex.com/iss"
CALENDAR_BASES = ["https://iss.moex.com/iss", "https://apim.moex.com/iss"]
LOG = logging.getLogger("alpha_eod_ca_v0124")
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


def make_session(retries_enabled: bool = True) -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": "PROJECT-ALPHA-EOD-CA-CALENDAR/0.1.2.4",
        "Accept": "application/json",
    })
    if retries_enabled:
        retry = Retry(
            total=3, connect=3, read=3, status=3, backoff_factor=0.7,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset(["GET"]), respect_retry_after_header=True,
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=8, pool_maxsize=8)
    else:
        # A diagnostic probe should fail fast and report which endpoint failed.
        adapter = HTTPAdapter(max_retries=0, pool_connections=4, pool_maxsize=4)
    s.mount("https://", adapter)
    return s


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def iss_blocks(payload: Any) -> dict[str, pd.DataFrame]:
    """Decode standard ISS object OR extended ISS list-root payload.

    Standard JSON typically looks like {"splits": {"columns": [...], "data": [...]}}.
    With `iss.json=extended` the same blocks may be wrapped in a list like
    [{"charsetinfo": ...}, {"splits": {...}}]. The v0.1.1 parser only accepted dict roots.
    """
    containers: list[dict[str, Any]] = []
    if isinstance(payload, dict):
        containers = [payload]
    elif isinstance(payload, list):
        containers = [item for item in payload if isinstance(item, dict)]
    else:
        return {}

    out: dict[str, pd.DataFrame] = {}
    for container in containers:
        for name, block in container.items():
            if not (isinstance(block, dict)
                    and isinstance(block.get("columns"), list)
                    and isinstance(block.get("data"), list)):
                continue
            cols = block["columns"]
            rows = []
            for row in block["data"]:
                if isinstance(row, list):
                    rows.append(row[:len(cols)] + [None] * max(0, len(cols) - len(row)))
            frame = pd.DataFrame(rows, columns=cols)
            if name in out and not frame.empty:
                out[name] = pd.concat([out[name], frame], ignore_index=True)
            elif name not in out:
                out[name] = frame
    return out


def request_json(session: requests.Session, base: str, path: str,
                 params: dict[str, Any], timeout: int = 25, headers: dict[str, str] | None = None):
    """Request JSON without silently forcing `iss.json=extended`.

    A caller may request extended JSON explicitly, and iss_blocks() supports it,
    but the .json endpoints are simpler and more reliable in the standard form.
    """
    url = base.rstrip("/") + path
    p = dict(params)
    p.setdefault("iss.meta", "off")
    try:
        r = session.get(url, params=p, timeout=timeout, headers=headers)
        marker = r.headers.get("X-MicexPassport-Marker")
        ctype = r.headers.get("Content-Type", "")
        request_id = r.headers.get("X-Request-ID")
        preview = r.text[:700]
        root_type = None
        if r.status_code != 200:
            return {
                "ok": False, "http_status": r.status_code, "passport_marker": marker,
                "content_type": ctype, "request_id": request_id, "root_type": root_type,
                "payload": None, "blocks": {},
                "error": f"HTTP_{r.status_code}: {preview[:250]}", "response_preview": preview,
                "url": r.url,
            }
        # Do not mistake HTTP 200 with a WAF/denial HTML page for API success.
        if "json" not in ctype.lower() and "text/plain" not in ctype.lower():
            return {
                "ok": False, "http_status": r.status_code, "passport_marker": marker,
                "content_type": ctype, "request_id": request_id, "root_type": "NON_JSON_CONTENT",
                "payload": None, "blocks": {},
                "error": f"NON_JSON_CONTENT_TYPE: {ctype}", "response_preview": preview,
                "url": r.url,
            }
        try:
            payload = r.json()
        except Exception as exc:
            return {
                "ok": False, "http_status": r.status_code, "passport_marker": marker,
                "content_type": ctype, "request_id": request_id, "root_type": "INVALID_JSON",
                "payload": None, "blocks": {},
                "error": f"JSON_PARSE_ERROR: {type(exc).__name__}: {exc}",
                "response_preview": preview, "url": r.url,
            }
        root_type = type(payload).__name__
        blocks = iss_blocks(payload)
        return {
            "ok": True, "http_status": r.status_code, "passport_marker": marker,
            "content_type": ctype, "request_id": request_id, "root_type": root_type,
            "payload": payload, "blocks": blocks, "error": None,
            "response_preview": preview, "url": r.url,
        }
    except requests.RequestException as exc:
        return {
            "ok": False, "http_status": None, "passport_marker": None,
            "content_type": "", "request_id": None, "root_type": None,
            "payload": None, "blocks": {},
            "error": f"REQUEST_ERROR: {type(exc).__name__}: {exc}",
            "response_preview": "", "url": url,
        }


def calendar_headers(base: str) -> dict[str, str] | None:
    """Optional MOEX AlgoPack bearer token; token is read only from environment."""
    if "apim.moex.com" not in base:
        return None
    token = os.environ.get("MOEX_APIM_TOKEN", "").strip()
    return {"Authorization": f"Bearer {token}"} if token else None


def result_audit(source: str, symbol: str | None, result: dict[str, Any],
                 status: str, rows: int, **extra) -> dict[str, Any]:
    return {
        "source": source, "symbol": symbol or "", "status": status, "rows": int(rows),
        "http_status": result.get("http_status"),
        "passport_marker": result.get("passport_marker"),
        "content_type": result.get("content_type"),
        "root_type": result.get("root_type"),
        "blocks": ",".join(result.get("blocks", {}).keys()),
        "request_id": result.get("request_id"),
        "url": result.get("url"), "error": result.get("error"),
        "response_preview": (result.get("response_preview") or "")[:350],
        **extra,
    }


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


def flatten_records(symbol: str | None, source: str, block: str,
                    frame: pd.DataFrame) -> list[dict[str, Any]]:
    rows = []
    for raw in frame.to_dict("records"):
        rec = clean_record(raw)
        rows.append({
            "source": source,
            "symbol": symbol or rec.get("secid") or rec.get("SECID"),
            "block": block, **rec,
            "raw_record_json": json.dumps(rec, ensure_ascii=False, default=str),
        })
    return rows


def normalize_calendar(frame: pd.DataFrame) -> pd.DataFrame:
    x = frame.copy()
    rename = {}
    if "stock_workday" in x.columns:
        rename.update({"stock_workday": "is_traded", "stock_trade_session_date": "trade_session_date",
                       "stock_reason": "reason"})
    x = x.rename(columns=rename)
    required = {"tradedate", "is_traded", "trade_session_date", "reason"}
    missing = required - set(x.columns)
    if missing:
        raise ValueError(f"off_days missing columns {sorted(missing)}; got={list(x.columns)}")
    keep = [c for c in ("tradedate", "is_traded", "trade_session_date", "reason", "updatetime") if c in x.columns]
    x = x[keep].copy()
    x["tradedate"] = pd.to_datetime(x["tradedate"], errors="coerce").dt.date.astype("string")
    x["trade_session_date"] = pd.to_datetime(x["trade_session_date"], errors="coerce").dt.date.astype("string")
    x["is_traded"] = pd.to_numeric(x["is_traded"], errors="coerce").astype("Int64")
    x["reason"] = x["reason"].astype("string").str.upper()
    x = x.dropna(subset=["tradedate"]).drop_duplicates("tradedate", keep="last").sort_values("tradedate")
    return x.reset_index(drop=True)


def extract_block(result: dict[str, Any], expected: str):
    blocks = result.get("blocks", {})
    return blocks.get(expected), list(blocks.keys())



def fetch_calendar(session, d_from: date, d_till: date, delay: float,
                   timeout: int, page_size: int):
    """Fetch the official public stock-market calendar from MOEX ISS.

    The v0.1.2.3 probe exposed a wrong route: /calendars.json returned HTML.
    MOEX's machine-readable calendar manual documents the stock-specific
    resource /iss/calendars/stock with fields is_traded, trade_session_date,
    reason, and updatetime. We request the JSON representation at
    /calendars/stock.json. APIM remains an optional authenticated fallback.
    """
    empty = pd.DataFrame(columns=["tradedate", "is_traded", "trade_session_date", "reason", "updatetime"])
    all_frames, audits = [], []
    public_base = "https://iss.moex.com/iss"
    apim_base = "https://apim.moex.com/iss"
    token = os.environ.get("MOEX_APIM_TOKEN", "").strip()

    for year in range(d_from.year, d_till.year + 1):
        lo, hi = max(d_from, date(year, 1, 1)), min(d_till, date(year, 12, 31))
        params = {
            "show_all_days": 1, "iss.only": "off_days",
            "from": lo.isoformat(), "till": hi.isoformat(),
            "start": 0, "limit": max(page_size, 1000), "iss.meta": "off",
        }
        # Public stock-specific route documented by MOEX:
        # https://iss.moex.com/iss/calendars/stock?show_all_days=1&iss.only=off_days
        # .json selects the JSON representation supported by ISS.
        r = request_json(session, public_base, "/calendars/stock.json", params, timeout)
        frame, blocks = extract_block(r, "off_days")
        route = "PUBLIC_ISS_STOCK_CALENDAR"
        if r.get("ok") and frame is not None:
            try:
                norm = normalize_calendar(frame)
                if not norm.empty:
                    all_frames.append(norm)
                    audits.append(result_audit("MOEX_STOCK_CALENDAR", None, r,
                                               "ROWS_RETURNED_PUBLIC_STOCK_CALENDAR", len(norm),
                                               year=year, route=route,
                                               source_fields="is_traded,trade_session_date,reason"))
                    LOG.info("calendar public year=%d rows=%d", year, len(norm))
                    time.sleep(delay)
                    continue
                else:
                    r = dict(r)
                    r["error"] = "EMPTY_OFF_DAYS_BLOCK"
            except Exception as exc:
                r = dict(r)
                r["error"] = f"PUBLIC_CALENDAR_SCHEMA_ERROR: {type(exc).__name__}: {exc}"
        # Token-protected APIM fallback only if explicitly configured.
        if token:
            apim_params = {
                "show_all_days": 1, "iss.only": "off_days",
                "from": lo.isoformat(), "till": hi.isoformat(),
                "start": 0, "limit": max(page_size, 1000), "iss.meta": "off",
            }
            ar = request_json(session, apim_base, "/calendars/stock.json", apim_params, timeout,
                              headers={"Authorization": f"Bearer {token}"})
            aframe, ablocks = extract_block(ar, "off_days")
            if ar.get("ok") and aframe is not None:
                try:
                    norm = normalize_calendar(aframe)
                    if not norm.empty:
                        all_frames.append(norm)
                        audits.append(result_audit("MOEX_STOCK_CALENDAR", None, ar,
                                                   "ROWS_RETURNED_APIM", len(norm), year=year,
                                                   route="APIM_STOCK_CALENDAR"))
                        LOG.info("calendar APIM year=%d rows=%d", year, len(norm))
                        time.sleep(delay)
                        continue
                except Exception as exc:
                    ar = dict(ar)
                    ar["error"] = f"APIM_CALENDAR_SCHEMA_ERROR: {type(exc).__name__}: {exc}"
            audits.append(result_audit("MOEX_STOCK_CALENDAR", None, ar,
                                       "REQUEST_OR_SCHEMA_ERROR", 0, year=year,
                                       route="APIM_STOCK_CALENDAR", expected_block="off_days",
                                       blocks=ablocks))
        else:
            audits.append(result_audit(
                "MOEX_STOCK_CALENDAR", None, r,
                "PUBLIC_ROUTE_UNAVAILABLE_APIM_AUTH_REQUIRED", 0, year=year,
                route=route, expected_block="off_days",
                apim_status="AUTH_REQUIRED", apim_token_configured=False,
                public_blocks=blocks,
                next_action="Public generic calendar endpoint failed; set MOEX_APIM_TOKEN only if authorized AlgoPack token is available."
            ))
            LOG.warning("calendar public route unavailable year=%d; APIM fallback requires token", year)

    if all_frames:
        cal = pd.concat(all_frames, ignore_index=True).drop_duplicates("tradedate", keep="last")
        cal = cal.sort_values("tradedate").reset_index(drop=True)
        return cal, audits
    return empty, audits

def build_observed_d1_dates(d1: pd.DataFrame) -> pd.DataFrame:
    """Observed market dates only; never label these as the official MOEX calendar."""
    x = d1.copy()
    x["market_date"] = pd.to_datetime(x["market_date"], errors="coerce").dt.date.astype("string")
    out = x.groupby("market_date", dropna=True).agg(
        observed_symbols=("symbol", "nunique"),
        observed_rows=("symbol", "size"),
    ).reset_index().rename(columns={"market_date": "tradedate"})
    out["is_weekend"] = pd.to_datetime(out["tradedate"], errors="coerce").dt.day_of_week.ge(5).astype("int8")
    out["calendar_source"] = "INFERRED_FROM_MOEX_D1_OBSERVATIONS"
    out["official_calendar_status"] = "NOT_CONFIRMED"
    out["trade_session_date"] = pd.NA
    out["reason"] = pd.NA
    return out[["tradedate", "observed_symbols", "observed_rows", "is_weekend",
                "calendar_source", "official_calendar_status", "trade_session_date", "reason"]]


def fetch_splits(session, symbols, delay: float, timeout: int):
    rows, audits = [], []
    for i, symbol in enumerate(symbols, 1):
        path = f"/statistics/engines/stock/splits/{symbol}.json"
        r = request_json(session, ISS_BASE, path, {"iss.meta": "off"}, timeout)
        frame, blocks = extract_block(r, "splits")
        if not r["ok"] or frame is None:
            audits.append(result_audit("MOEX_ISS_SPLITS", symbol, r, "REQUEST_OR_SCHEMA_ERROR", 0,
                                       error_detail=f"expected splits block; blocks={blocks}"))
        else:
            cols = {c.lower() for c in frame.columns}
            req = {"tradedate", "secid", "before", "after"}
            if req - cols:
                audits.append(result_audit("MOEX_ISS_SPLITS", symbol, r, "SCHEMA_INCOMPLETE", 0,
                                           columns=list(frame.columns), missing=sorted(req-cols)))
            else:
                n = len(frame)
                rows.extend(flatten_records(symbol, "MOEX_ISS_SPLITS", "splits", frame))
                audits.append(result_audit("MOEX_ISS_SPLITS", symbol, r,
                                           "ROWS_RETURNED" if n else "EMPTY_NO_ROWS", n))
                LOG.info("splits %s rows=%d", symbol, n)
        if i < len(symbols):
            time.sleep(delay)
    return pd.DataFrame(rows), audits



DATE_FIELDS = {"registryclosedate", "recorddate", "exdate", "tradedate", "effectivedate",
               "eventdate", "splitdate", "date", "paymentdate", "dividenddate"}
AMOUNT_FIELDS = {"value", "amount", "dividend", "dividendpershare"}


def validate_dividend_frame(frame: pd.DataFrame) -> tuple[bool, list[str], list[str]]:
    names = {str(c).lower().replace("_", "") for c in frame.columns}
    date_hit = sorted(DATE_FIELDS & names)
    amount_hit = sorted(AMOUNT_FIELDS & names)
    missing = []
    if not date_hit:
        missing.append("date_field")
    if not amount_hit:
        missing.append("amount_field")
    return not missing, date_hit, amount_hit


def extract_isin_from_description(frame: pd.DataFrame | None) -> str | None:
    if frame is None or frame.empty or "name" not in frame.columns or "value" not in frame.columns:
        return None
    names = frame["name"].astype("string").str.upper().str.strip()
    values = frame["value"].astype("string").str.strip()
    hit = frame.loc[names.isin(["ISIN", "ISIN_CODE"]), "value"]
    if hit.empty:
        return None
    value = str(hit.iloc[0]).strip()
    return value if value and value.lower() not in {"nan", "none", "<na>"} else None


def discover_related_secids_by_isin(session, symbol: str, timeout: int,
                                     progress_log: bool = False) -> tuple[str | None, list[str], list[dict[str, Any]]]:
    """Discover historical SECIDs sharing the current instrument ISIN.

    MOEX's dividends table is attached to SECIDs. A current ticker can have an
    empty dividends block while an earlier trading code for the same ISIN has
    historical distributions. Search the ISIN and retain each SECID as provenance.
    """
    attempts: list[dict[str, Any]] = []
    desc = request_json(
        session, ISS_BASE, f"/securities/{symbol}.json",
        {"iss.only": "description", "description.columns": "name,title,value"}, timeout
    )
    desc_frame, desc_blocks = extract_block(desc, "description")
    isin = extract_isin_from_description(desc_frame)
    attempts.append({
        "stage": "SECURITY_DESCRIPTION_ISIN",
        "symbol": symbol, "http_status": desc.get("http_status"),
        "blocks": desc_blocks, "isin_found": bool(isin), "isin": isin,
        "error": desc.get("error"),
    })
    candidates = [symbol]
    if isin:
        search = request_json(
            session, ISS_BASE, "/securities.json",
            {"q": isin, "iss.only": "securities",
             "securities.columns": "secid,shortname,isin", "limit": 100, "start": 0},
            timeout
        )
        sec_frame, sec_blocks = extract_block(search, "securities")
        attempts.append({
            "stage": "SECURITIES_SEARCH_BY_ISIN",
            "symbol": symbol, "isin": isin,
            "http_status": search.get("http_status"), "blocks": sec_blocks,
            "rows": 0 if sec_frame is None else len(sec_frame),
            "columns": [] if sec_frame is None else list(sec_frame.columns),
            "error": search.get("error"),
        })
        if search.get("ok") and sec_frame is not None:
            secid_col = next((c for c in sec_frame.columns if str(c).lower() == "secid"), None)
            isin_col = next((c for c in sec_frame.columns if str(c).lower() == "isin"), None)
            if secid_col is not None:
                matched = sec_frame
                if isin_col is not None:
                    matched_isin = matched[isin_col].astype("string").str.upper()
                    matched = matched[matched_isin.eq(isin.upper())]
                candidates.extend(matched[secid_col].dropna().astype(str).str.upper().tolist())
    candidates = list(dict.fromkeys([x for x in candidates if x and x.lower() != "nan"]))
    return isin, candidates, attempts


def fetch_dividend_symbol(session, symbol: str, delay: float, timeout: int,
                          progress_log: bool = False):
    isin, candidates, discovery_attempts = discover_related_secids_by_isin(
        session, symbol, timeout, progress_log=progress_log
    )
    attempts = list(discovery_attempts)
    frames = []
    accepted_secids = []
    for candidate in candidates[:25]:
        path = f"/securities/{candidate}/dividends.json"
        if progress_log:
            LOG.info("PROBE dividends request start root_symbol=%s candidate_secid=%s timeout=%ss",
                     symbol, candidate, timeout)
        t0 = time.monotonic()
        r = request_json(session, ISS_BASE, path, {"iss.only": "dividends"}, timeout)
        frame, blocks = extract_block(r, "dividends")
        if progress_log:
            LOG.info("PROBE dividends response root_symbol=%s candidate_secid=%s elapsed=%.1fs HTTP=%s blocks=%s rows=%s error=%s",
                     symbol, candidate, time.monotonic()-t0, r.get("http_status"), blocks,
                     0 if frame is None else len(frame), r.get("error"))
        a = {"stage": "DIVIDENDS_BY_SECID", "root_symbol": symbol,
             "candidate_secid": candidate, "path": path,
             "http_status": r.get("http_status"), "content_type": r.get("content_type"),
             "root_type": r.get("root_type"), "blocks": blocks,
             "error": r.get("error"), "url": r.get("url"),
             "response_preview": (r.get("response_preview") or "")[:250]}
        if not r.get("ok") or frame is None:
            attempts.append(a)
            continue
        valid, date_fields, amount_fields = validate_dividend_frame(frame)
        a.update({"schema_valid": valid, "rows": len(frame), "columns": list(frame.columns),
                  "date_fields": date_fields, "amount_fields": amount_fields})
        attempts.append(a)
        if valid and not frame.empty:
            f = frame.copy()
            f["source_secid"] = candidate
            f["source_isin"] = isin
            f["symbol"] = symbol
            frames.append(f)
            accepted_secids.append(candidate)
        elif not valid:
            # Only an explicit dividends table is considered; unrelated blocks are ignored.
            LOG.warning("dividends schema incomplete for %s/%s columns=%s", symbol, candidate, list(frame.columns))

    if frames:
        combined = pd.concat(frames, ignore_index=True).drop_duplicates().reset_index(drop=True)
        audit = {
            "source": "MOEX_ISS_DIVIDENDS", "symbol": symbol, "status": "ROWS_RETURNED",
            "rows": len(combined), "isin": isin, "candidate_secids": ",".join(candidates),
            "accepted_secids": ",".join(accepted_secids), "schema_status": "SCHEMA_VALID",
        }
    else:
        combined = None
        audit = {
            "source": "MOEX_ISS_DIVIDENDS", "symbol": symbol,
            "status": "NO_ROWS_FOR_DISCOVERED_SECIDS" if isin else "ISIN_NOT_FOUND",
            "rows": 0, "isin": isin, "candidate_secids": ",".join(candidates),
            "accepted_secids": "", "schema_status": "NOT_CONFIRMED",
            "error": "No explicit nonempty dividends block found among current/historical SECIDs discovered by ISIN.",
        }
    return combined, audit, attempts


def fetch_dividends(session, symbols, delay: float, timeout: int):
    rows, audits, diagnostics = [], [], []
    for i, symbol in enumerate(symbols, 1):
        frame, audit, attempts = fetch_dividend_symbol(session, symbol, delay, timeout)
        audits.append(audit)
        diagnostics.append({"symbol": symbol, "attempts": attempts, "accepted": audit.get("status") in {"ROWS_RETURNED", "EMPTY_NO_ROWS"}})
        if frame is not None and not frame.empty:
            rows.extend(flatten_records(symbol, "MOEX_ISS_DIVIDENDS", "dividends", frame))
        LOG.info("dividends %s status=%s rows=%s", symbol, audit["status"], audit.get("rows", 0))
        if i < len(symbols):
            time.sleep(delay)
    return pd.DataFrame(rows), audits, diagnostics



def _finam_date(value: Any) -> str | None:
    if isinstance(value, dict):
        try:
            y, m, d = int(value.get("year", 0)), int(value.get("month", 0)), int(value.get("day", 0))
            return date(y, m, d).isoformat() if y and m and d else None
        except Exception:
            return None
    if value is None:
        return None
    try:
        return pd.to_datetime(value, errors="coerce").date().isoformat()
    except Exception:
        return None


def finam_authenticate(session: requests.Session, timeout: int) -> tuple[str | None, dict[str, Any]]:
    """Obtain a short-lived Finam Trade API JWT from an environment secret.

    FINAM_TRADE_API_TOKEN is never printed, stored in reports, or passed on the
    command line. This is a corporate-actions API, not the finam-export package.
    """
    secret = os.environ.get("FINAM_TRADE_API_TOKEN", "").strip()
    if not secret:
        return None, {"status": "AUTH_REQUIRED_TOKEN_NOT_SET",
                      "detail": "Set FINAM_TRADE_API_TOKEN locally if a Finam Trade API key is available."}
    try:
        resp = session.post("https://api.finam.ru/v1/sessions",
                            json={"secret": secret}, timeout=timeout,
                            headers={"Accept": "application/json"})
        try:
            payload = resp.json()
        except Exception:
            payload = {}
        token = payload.get("token") or payload.get("access_token") or payload.get("accessToken")
        if resp.status_code == 200 and token:
            return str(token), {"status": "AUTHENTICATED", "http_status": 200}
        return None, {"status": "AUTH_FAILED", "http_status": resp.status_code,
                      "response_preview": resp.text[:300]}
    except requests.RequestException as exc:
        return None, {"status": "AUTH_REQUEST_ERROR", "error": f"{type(exc).__name__}: {exc}"}


def fetch_finam_past_dividends(session: requests.Session, symbols: list[str],
                               d_from: date, d_till: date, delay: float,
                               timeout: int, progress_log: bool = False):
    """Fetch candidate past-dividend records through Finam Trade API if token exists.

    Finam's documented GetPastDividends endpoint uses symbol=ticker@mic and
    requires a Trade API access token. The provider field `date` is preserved
    as `finam_date`; it is NOT silently relabelled as ex-date or record date.
    """
    token, auth_audit = finam_authenticate(session, timeout)
    if not token:
        audits = [{"source": "FINAM_TRADE_API_PAST_DIVIDENDS", "symbol": s,
                   "status": auth_audit["status"], "rows": 0,
                   "error": auth_audit.get("detail") or auth_audit.get("error"),
                   "http_status": auth_audit.get("http_status")}
                  for s in symbols]
        return pd.DataFrame(), audits, {"authentication": auth_audit}
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    all_rows, audits = [], []
    for i, symbol in enumerate(symbols, 1):
        provider_symbol = f"{symbol}@MISX"
        offset, page, seen = 0, 0, set()
        symbol_rows = []
        terminal = "UNKNOWN"
        while page < 50:
            page += 1
            params = {
                "symbol": provider_symbol, "sort_direction": "asc",
                "date_from.year": d_from.year, "date_from.month": d_from.month, "date_from.day": d_from.day,
                "date_to.year": d_till.year, "date_to.month": d_till.month, "date_to.day": d_till.day,
                "limit": 100, "offset": offset,
            }
            if progress_log:
                LOG.info("Finam past dividends %s page=%d offset=%d start", provider_symbol, page, offset)
            t0 = time.monotonic()
            try:
                resp = session.get("https://api.finam.ru/v1/past-dividends", params=params,
                                   headers=headers, timeout=timeout)
                http = resp.status_code
                try:
                    payload = resp.json()
                except Exception:
                    payload = {}
                if http != 200:
                    terminal = "HTTP_ERROR"
                    audits.append({"source": "FINAM_TRADE_API_PAST_DIVIDENDS", "symbol": symbol,
                                   "provider_symbol": provider_symbol, "status": terminal,
                                   "http_status": http, "rows": len(symbol_rows),
                                   "response_preview": resp.text[:300]})
                    break
                divs = payload.get("dividends") if isinstance(payload, dict) else None
                pagination = payload.get("pagination", {}) if isinstance(payload, dict) else {}
                if not isinstance(divs, list):
                    terminal = "SCHEMA_INCOMPLETE"
                    audits.append({"source": "FINAM_TRADE_API_PAST_DIVIDENDS", "symbol": symbol,
                                   "provider_symbol": provider_symbol, "status": terminal,
                                   "http_status": http, "rows": len(symbol_rows),
                                   "error": "Expected dividends array"})
                    break
                fingerprint = hashlib.sha256(json.dumps(divs, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
                if fingerprint in seen:
                    terminal = "REPEATED_PAGE_STOP"
                    audits.append({"source": "FINAM_TRADE_API_PAST_DIVIDENDS", "symbol": symbol,
                                   "provider_symbol": provider_symbol, "status": terminal,
                                   "http_status": http, "rows": len(symbol_rows),
                                   "page": page, "repeated_page_hash": fingerprint})
                    break
                seen.add(fingerprint)
                for rec in divs:
                    if not isinstance(rec, dict):
                        continue
                    event_date = _finam_date(rec.get("date"))
                    amount_obj = rec.get("amount")
                    amount_value = amount_obj.get("value") if isinstance(amount_obj, dict) else amount_obj
                    if not event_date or amount_value in (None, ""):
                        continue
                    symbol_rows.append({
                        "source": "FINAM_TRADE_API_PAST_DIVIDENDS",
                        "symbol": symbol, "provider_symbol": provider_symbol,
                        "finam_date": event_date, "amount_value": amount_value,
                        "currency": rec.get("currency"),
                        "raw_record_json": json.dumps(rec, ensure_ascii=False, default=str),
                    })
                if not pagination.get("has_next", False):
                    terminal = "ROWS_RETURNED" if symbol_rows else "EMPTY_VALID_RESPONSE"
                    audits.append({"source": "FINAM_TRADE_API_PAST_DIVIDENDS", "symbol": symbol,
                                   "provider_symbol": provider_symbol, "status": terminal,
                                   "http_status": http, "rows": len(symbol_rows), "pages": page,
                                   "pagination_total": pagination.get("total")})
                    break
                offset = int(pagination.get("offset", offset)) + len(divs)
                if page >= 50:
                    terminal = "MAX_PAGES_GUARD_PARTIAL"
                if progress_log:
                    LOG.info("Finam past dividends %s page=%d rows=%d elapsed=%.1fs",
                             provider_symbol, page, len(divs), time.monotonic()-t0)
            except requests.RequestException as exc:
                terminal = "REQUEST_ERROR"
                audits.append({"source": "FINAM_TRADE_API_PAST_DIVIDENDS", "symbol": symbol,
                               "provider_symbol": provider_symbol, "status": terminal,
                               "rows": len(symbol_rows), "error": f"{type(exc).__name__}: {exc}"})
                break
        if terminal in {"UNKNOWN", "MAX_PAGES_GUARD_PARTIAL"} and not any(
            a.get("symbol") == symbol and a.get("source") == "FINAM_TRADE_API_PAST_DIVIDENDS"
            for a in audits
        ):
            audits.append({"source": "FINAM_TRADE_API_PAST_DIVIDENDS", "symbol": symbol,
                           "provider_symbol": provider_symbol, "status": "MAX_PAGES_GUARD_PARTIAL",
                           "rows": len(symbol_rows), "pages": page})
        all_rows.extend(symbol_rows)
        if progress_log:
            LOG.info("Finam past dividends %s finished status=%s rows=%d",
                     provider_symbol, terminal, len(symbol_rows))
        if i < len(symbols):
            time.sleep(delay)
    return pd.DataFrame(all_rows), audits, {"authentication": auth_audit}


def changeover_page_fingerprint(frame: pd.DataFrame) -> str:
    payload = {
        "columns": [str(c) for c in frame.columns],
        "data": frame.fillna("").astype(str).values.tolist(),
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()



def fetch_changeover(session, d_from: date, d_till: date, timeout: int,
                     page_size: int = 100, progress_log: bool = False,
                     max_pages: int = 1):
    """Fetch the global changeover register once.

    The live v0.1.2.2 probe returned 639 rows on start=0 even with limit=100;
    start=639 then returned an identical page. We therefore make one unbounded
    collection request (start=0, no limit) and do not loop over the repeated
    response. The audit states explicitly that completeness is bounded by the
    endpoint response; it does not claim an independently verified total.
    """
    path = "/history/engines/stock/markets/shares/securities/changeover.json"
    params = {"start": 0, "iss.meta": "off"}
    if progress_log:
        LOG.info("changeover single collection request start=0 (no limit; repeated offset paging disabled)")
    t0 = time.monotonic()
    r = request_json(session, ISS_BASE, path, params, timeout)
    blocks = r.get("blocks", {})
    frame = blocks.get("changeover")
    if frame is None and r.get("ok"):
        for candidate in blocks.values():
            cols = {str(c).lower() for c in candidate.columns}
            if {"action_date", "old_secid", "new_secid"}.issubset(cols):
                frame = candidate
                break
    if progress_log:
        LOG.info("changeover single response elapsed=%.1fs HTTP=%s blocks=%s rows=%s error=%s",
                 time.monotonic()-t0, r.get("http_status"), list(blocks),
                 0 if frame is None else len(frame), r.get("error"))
    if not r.get("ok") or frame is None:
        audit = result_audit("MOEX_ISS_CHANGEOVER", None, r, "REQUEST_OR_SCHEMA_ERROR", 0,
                             pages=1, expected_block="changeover")
        return pd.DataFrame(), audit
    req = {"action_date", "old_secid", "new_secid"}
    missing = req - {str(c).lower() for c in frame.columns}
    if missing:
        audit = result_audit("MOEX_ISS_CHANGEOVER", None, r, "SCHEMA_INCOMPLETE", 0,
                             pages=1, columns=list(frame.columns), missing=sorted(missing))
        return pd.DataFrame(), audit
    raw_n = len(frame)
    if raw_n == 0:
        audit = result_audit("MOEX_ISS_CHANGEOVER", None, r, "EMPTY_VALID_RESPONSE", 0, pages=1)
        return pd.DataFrame(), audit
    clean = frame.copy().drop_duplicates().reset_index(drop=True)
    clean["action_date"] = pd.to_datetime(clean["action_date"], errors="coerce").dt.date.astype("string")
    clean = clean[clean["action_date"].between(d_from.isoformat(), d_till.isoformat())].copy()
    out = pd.DataFrame(flatten_records(None, "MOEX_ISS_CHANGEOVER", "changeover", clean))
    audit = result_audit(
        "MOEX_ISS_CHANGEOVER", None, r, "ROWS_RETURNED_SINGLE_RESPONSE", raw_n,
        pages=1, raw_rows_downloaded=raw_n, rows_in_requested_date_range=int(len(out)),
        pagination_policy="single start=0 response; repeated-page behavior confirmed in v0.1.2.2; no offset loop",
        completeness_note="Endpoint returned 639 rows in observed probe; no independent total/cursor was present in probe diagnostics."
    )
    if progress_log:
        LOG.info("changeover finished status=ROWS_RETURNED_SINGLE_RESPONSE raw_rows=%d rows_in_range=%d",
                 raw_n, len(out))
    return out, audit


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
                  "eventdate", "splitdate", "date", "paymentdate", "dividenddate"):
        key = norm.get(field)
        if key and rec.get(key) not in (None, "", "nan"):
            try:
                return pd.to_datetime(rec[key], errors="raise").date().isoformat()
            except Exception:
                pass
    return None


def build_action_alignment(anomalies: pd.DataFrame, splits: pd.DataFrame,
                           dividends: pd.DataFrame, window: int = 5):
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


def run_probe(session, d_from: date, d_till: date, timeout: int) -> dict[str, Any]:
    """Bounded live diagnostics: no probe may paginate without a hard page cap."""
    results: list[dict[str, Any]] = []


    # Calendar: test documented public stock-market route, then optional APIM auth.
    LOG.info("PROBE 1/4 calendar start: public stock ISS calendar sample 2025-03-01")
    params = {"show_all_days": 1, "iss.only": "off_days", "from": "2025-03-01",
              "till": "2025-03-03", "start": 0, "limit": 1000, "iss.meta": "off"}
    public_base = "https://iss.moex.com/iss"
    t0 = time.monotonic()
    r = request_json(session, public_base, "/calendars/stock.json", params, timeout)
    frame, blocks = extract_block(r, "off_days")
    LOG.info("PROBE calendar public response elapsed=%.1fs HTTP=%s content_type=%s blocks=%s error=%s",
             time.monotonic()-t0, r.get("http_status"), r.get("content_type"), blocks, r.get("error"))
    cal_status = "PUBLIC_ROUTE_UNAVAILABLE"
    cal_detail: dict[str, Any] = {"http_status": r.get("http_status"), "content_type": r.get("content_type"),
                                  "root_type": r.get("root_type"), "blocks": blocks,
                                  "error": r.get("error"), "url": r.get("url"),
                                  "route": "https://iss.moex.com/iss/calendars/stock.json"}
    if r.get("ok") and frame is not None:
        try:
            n = normalize_calendar(frame)
            row = n[n["tradedate"].eq("2025-03-01")]
            sample_match = bool(not row.empty and str(row.iloc[0]["reason"]) == "W"
                                and str(row.iloc[0]["trade_session_date"]) == "2025-03-03")
            cal_detail.update({"rows": len(n), "sample_rows": row.to_dict("records"),
                               "sample_match": sample_match,
                               "source_fields": list(frame.columns)})
            cal_status = "PASS" if sample_match else "SCHEMA_VALID_SAMPLE_MISMATCH"
        except Exception as exc:
            cal_status = "SCHEMA_ERROR"
            cal_detail["error"] = f"{type(exc).__name__}: {exc}"
    # If the public route is unavailable, report APIM status without repeatedly
    # calling it when no token is configured.
    if cal_status != "PASS" and os.environ.get("MOEX_APIM_TOKEN", "").strip():
        base = "https://apim.moex.com/iss"
        ar = request_json(session, base, "/calendars/stock.json", params, timeout,
                          headers=calendar_headers(base))
        aframe, ablocks = extract_block(ar, "off_days")
        cal_detail["apim"] = {"http_status": ar.get("http_status"), "content_type": ar.get("content_type"),
                              "blocks": ablocks, "error": ar.get("error"), "url": ar.get("url")}
        if ar.get("ok") and aframe is not None:
            try:
                an = normalize_calendar(aframe)
                arow = an[an["tradedate"].eq("2025-03-01")]
                amatch = bool(not arow.empty and str(arow.iloc[0]["reason"]) == "W"
                              and str(arow.iloc[0]["trade_session_date"]) == "2025-03-03")
                if amatch:
                    cal_status = "PASS"
                    cal_detail.update({"rows": len(an), "sample_rows": arow.to_dict("records"),
                                       "sample_match": True, "route": "APIM"})
            except Exception as exc:
                cal_detail["apim"]["schema_error"] = f"{type(exc).__name__}: {exc}"
    elif cal_status != "PASS":
        cal_detail["apim"] = {"status": "AUTH_REQUIRED", "token_configured": False,
                              "required_action": "Only use MOEX_APIM_TOKEN if you hold an authorized MOEX AlgoPack token."}
        cal_status = "PUBLIC_ROUTE_UNAVAILABLE_APIM_AUTH_REQUIRED"
    results.append({"endpoint": "stock_calendar", "status": cal_status, "detail": cal_detail})
    LOG.info("PROBE 1/4 calendar finished status=%s", cal_status)

    # Splits: known GMKN event from the previously captured MOEX response.
    LOG.info("PROBE 2/4 splits start: GMKN event 2024-04-08")
    t0 = time.monotonic()
    r = request_json(session, ISS_BASE, "/statistics/engines/stock/splits/GMKN.json",
                     {"iss.meta": "off"}, timeout)
    sf, blocks = extract_block(r, "splits")
    split_detail: dict[str, Any] = {"http_status": r.get("http_status"), "content_type": r.get("content_type"),
                                    "root_type": r.get("root_type"), "blocks": blocks,
                                    "error": r.get("error"), "rows": 0}
    split_ok = False
    if r.get("ok") and sf is not None:
        split_detail["columns"] = list(sf.columns)
        lower = {str(c).lower(): c for c in sf.columns}
        required = {"tradedate", "secid", "before", "after"}
        if required.issubset(lower):
            dates = pd.to_datetime(sf[lower["tradedate"]], errors="coerce").dt.date.astype("string")
            secids = sf[lower["secid"]].astype(str).str.upper()
            split_ok = bool(((dates == "2024-04-08") & (secids == "GMKN")).any())
            split_detail["rows"] = len(sf)
            split_detail["known_event_match"] = split_ok
            split_detail["sample_records"] = sf.head(5).to_dict("records")
    split_status = "PASS" if split_ok else "SCHEMA_OR_KNOWN_EVENT_NOT_CONFIRMED"
    results.append({"endpoint": "splits", "status": split_status, "detail": split_detail})
    LOG.info("PROBE 2/4 splits finished status=%s rows=%s elapsed=%.1fs",
             split_status, split_detail.get("rows", 0), time.monotonic()-t0)


    # Dividends: MOEX ISS yielded no explicit dividends block for current or
    # discovered same-ISIN SECIDs in v0.1.2.2. Try documented Finam Trade API
    # only when a local API token is configured; never confuse it with finam-export.
    LOG.info("PROBE 3/4 dividends start: MOEX ISS plus optional Finam Trade API")
    df, da, dattempts = fetch_dividend_symbol(session, "SBER", 0, timeout, progress_log=True)
    div_status = da.get("status", "NOT_CONFIRMED")
    finam_divs = pd.DataFrame()
    finam_audit = []
    finam_diag = {}
    if df is None or df.empty:
        finam_divs, finam_audit, finam_diag = fetch_finam_past_dividends(
            session, ["SBER"], date(2007, 1, 1), d_till, 0, timeout, progress_log=True
        )
        if not finam_divs.empty:
            div_status = "FINAM_TRADE_API_ROWS_RETURNED_DATE_SEMANTICS_REVIEW_REQUIRED"
        elif finam_audit and finam_audit[0].get("status") == "AUTH_REQUIRED_TOKEN_NOT_SET":
            div_status = "MOEX_ISS_NO_ROWS_FINAM_TOKEN_REQUIRED"
        else:
            div_status = "NO_DIVIDEND_ROWS_REVIEW_PROVIDER_AUDIT"
    else:
        div_status = "MOEX_ISS_ROWS_RETURNED_SCHEMA_REVIEW_REQUIRED"
    div_rows = len(df) if df is not None else 0
    finam_rows = len(finam_divs)
    div_ok = div_rows > 0 or finam_rows > 0
    results.append({
        "endpoint": "dividends",
        "status": "PASS" if div_ok else div_status,
        "moex_iss_audit": da,
        "moex_iss_attempts": dattempts,
        "finam_trade_api_audit": finam_audit,
        "finam_trade_api_auth": finam_diag,
        "moex_iss_rows": div_rows,
        "finam_trade_api_rows": finam_rows,
        "interpretation": "Finam date field is preserved as finam_date; not assumed to be ex-date/record-date until provider semantics are verified."
    })
    LOG.info("PROBE 3/4 dividends finished status=%s MOEX_rows=%d Finam_rows=%d",
             "PASS" if div_ok else div_status, div_rows, finam_rows)

    # Changeover: one response only; v0.1.2.2 showed repeated identical response on next offset.
    LOG.info("PROBE 4/4 changeover start: single global register response; known sample TCSG -> T")
    co, co_audit = fetch_changeover(session, date(2024, 11, 27), date(2024, 11, 27),
                                    timeout, page_size=100, progress_log=True, max_pages=1)
    change_ok = False
    if not co.empty and {"old_secid", "new_secid"}.issubset(co.columns):
        old = co["old_secid"].astype(str).str.upper()
        new = co["new_secid"].astype(str).str.upper()
        change_ok = bool(((old == "TCSG") & (new == "T")).any())
    if change_ok:
        change_status = "PASS"
    elif co_audit.get("status") == "ROWS_RETURNED_SINGLE_RESPONSE":
        change_status = "SINGLE_RESPONSE_SAMPLE_NOT_CONFIRMED"
    elif co_audit.get("status") == "MAX_PAGES_GUARD_PARTIAL":
        change_status = "BOUNDED_SCAN_INCOMPLETE_SAMPLE_NOT_CONFIRMED"
    else:
        change_status = "SCHEMA_VALID_SAMPLE_NOT_FOUND_IN_RETURNED_RANGE"
    results.append({"endpoint": "changeover", "status": change_status, "audit": co_audit,
                    "rows_in_date_range": len(co),
                    "sample_match_TCSG_to_T_2024_11_27": change_ok})
    LOG.info("PROBE 4/4 changeover finished status=%s rows_in_date_range=%d audit_status=%s",
             change_status, len(co), co_audit.get("status"))

    strict_passed = sum(x["status"] == "PASS" for x in results)
    return {
        "engine": "PROJECT_ALPHA_EOD_CORPORATE_ACTIONS_CALENDAR_V0124_PROBE",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "probe_checks_passed": strict_passed, "probe_checks_total": len(results),
        "status": "ALL_ENDPOINT_EXAMPLES_CONFIRMED" if strict_passed == 4 else "PARTIAL_ENDPOINT_RESULTS_REVIEW_REQUIRED",
        "price_adjustment_applied": False, "quik_connected": False, "orders_sent": False,
        "results": results,
    }


def run_full(args, session, d1: pd.DataFrame, symbols: list[str], input_path: Path, out: Path, tls_mode: str):
    d_from, d_till = date.fromisoformat(args.from_date), date.fromisoformat(args.till_date)
    calendar, cal_audit = fetch_calendar(session, d_from, d_till, args.delay, args.timeout, args.page_size)
    splits, split_audit = fetch_splits(session, symbols, args.delay, args.timeout)
    if args.skip_dividends:
        dividends, div_audit, div_diagnostics = pd.DataFrame(), [{"source": "MOEX_ISS_DIVIDENDS", "status": "SKIPPED_BY_USER", "rows": 0}], []
        finam_dividends, finam_div_audit, finam_auth_diag = pd.DataFrame(), [], {"status": "SKIPPED_BY_USER"}
    else:
        dividends, div_audit, div_diagnostics = fetch_dividends(session, symbols, args.delay, args.timeout)
        finam_dividends, finam_div_audit, finam_auth_diag = fetch_finam_past_dividends(
            session, symbols, d_from, d_till, args.delay, args.timeout, progress_log=False
        )
    if args.skip_changeover:
        changeover, change_audit = pd.DataFrame(), {"source": "MOEX_ISS_CHANGEOVER", "status": "SKIPPED_BY_USER", "rows": 0}
    else:
        changeover, change_audit = fetch_changeover(session, d_from, d_till, args.timeout, page_size=100, max_pages=100)
    matches = match_changeover_core39(changeover)
    joined, join_summary = build_calendar_join(d1, calendar)
    observed_dates = build_observed_d1_dates(d1)
    anomalies = pd.read_csv(args.anomalies, encoding="utf-8-sig", low_memory=False) if args.anomalies and Path(args.anomalies).exists() else pd.DataFrame()
    alignment = build_action_alignment(anomalies, splits, dividends, 5)

    outputs = {
        "moex_stock_calendar_v0124.csv": calendar,
        "moex_stock_splits_raw_v0124.csv": splits,
        "moex_dividends_raw_v0124.csv": dividends,
        "finam_trade_api_past_dividends_raw_v0124.csv": finam_dividends,
        "moex_security_changeover_raw_v0124.csv": changeover,
        "moex_security_changeover_core39_matches_v0124.csv": matches,
        "moex_d1_calendar_join_audit_v0124.csv": joined,
        "moex_d1_calendar_join_summary_v0124.csv": join_summary,
        "moex_d1_anomaly_action_alignment_v0124.csv": alignment,
        "moex_d1_observed_trade_dates_v0124.csv": observed_dates,
    }
    for name, frame in outputs.items():
        write_csv(frame, out / name)
    audits = cal_audit + split_audit + div_audit + finam_div_audit + [change_audit]
    audit_df = pd.DataFrame(audits)
    write_csv(audit_df, out / "corporate_action_provider_audit_v0124.csv")
    (out / "dividend_route_diagnostics_v0124.json").write_text(
        json.dumps({"moex_iss": div_diagnostics, "finam_trade_api": finam_auth_diag},
                   ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    status_counts = audit_df.get("status", pd.Series(dtype=str)).value_counts().to_dict()
    calendar_mapped = int(joined["calendar_mapping_status"].eq("MAPPED").sum()) if not joined.empty else 0
    weekend_rows = int(joined["input_date_is_weekend"].sum()) if not joined.empty else 0
    dividend_schema_good = int(audit_df.get("schema_status", pd.Series(dtype=str)).eq("SCHEMA_VALID").sum()) if "schema_status" in audit_df else 0
    summary = {
        "engine": "PROJECT_ALPHA_EOD_CORPORATE_ACTIONS_CALENDAR_V0124",
        "status": "COMPLETED_WITH_SOURCE_AUDIT",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "input_path": str(input_path), "input_sha256": sha256(input_path),
        "input_rows": int(len(d1)), "symbols": symbols,
        "from_date": args.from_date, "till_date": args.till_date, "tls_mode": tls_mode,
        "output_rows": {k: int(len(v)) for k, v in outputs.items()},
        "calendar_rows": int(len(calendar)), "calendar_join_mapped_d1_rows": calendar_mapped,
        "d1_weekend_rows_preserved": weekend_rows, "dividend_symbols_with_valid_schema": dividend_schema_good,
        "moex_dividend_rows": int(len(dividends)), "finam_trade_api_dividend_rows": int(len(finam_dividends)),
        "finam_trade_api_auth_status": finam_auth_diag.get("status"),
        "provider_audit_status_counts": status_counts,
        "price_adjustment_applied": False, "source_mutated": False,
        "quik_connected": False, "orders_sent": False,
        "parser_rules": [
            "Standard JSON dict roots and ISS extended list roots are both parsed by block name.",
            "No implicit iss.json=extended is added to .json endpoints.",
            "Public stock-market calendar route /iss/calendars/stock.json is attempted first; its documented fields is_traded, trade_session_date, reason are validated. APIM is fallback only with MOEX_APIM_TOKEN.",
            "Calendar requires explicit off_days with tradedate,is_traded,trade_session_date,reason.",
            "Dividends require explicit dividends block and recognized date plus amount columns.",
            "Description/security metadata is never accepted as dividend history.",
            "Missing/failed endpoints are UNKNOWN/ERROR, never interpreted as zero events.",
            "Changeover is fetched once from start=0 because v0.1.2.2 live probe showed 639 rows on first response and an identical repeated response at start=639; the one-response completeness limitation is explicitly audited.",
            "Observed D1 dates are exported separately and are not mislabeled as the official MOEX calendar.",
            "MOEX ISS dividend discovery enumerates SECIDs sharing ISIN; absent a dividends block, optional Finam Trade API GetPastDividends is used only with FINAM_TRADE_API_TOKEN.",
            "Finam provider date is preserved as finam_date, not relabelled as ex-date or record date without provider confirmation.",
            "Original market_date and all source OHLCV remain unchanged.",
            "No price/volume adjustment; no QUIK; no orders.",
        ],
    }
    (out / "corporate_action_calendar_run_summary_v0124.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    lines = [
        "# PROJECT ALPHA — EOD Calendar & Corporate Actions v0.1.2.4", "",
        f"- Generated UTC: {summary['generated_utc']}",
        f"- Input rows: {len(d1):,}; symbols: {len(symbols)}; range: {args.from_date} — {args.till_date}",
        f"- TLS: {tls_mode}; certificate verification ON.",
        "- Read-only; no QUIK; no orders; no price or volume adjustments.", "",
        "## Output row counts", "", "| File | Rows |", "|---|---:|",
    ]
    lines += [f"| `{k}` | {len(v):,} |" for k, v in outputs.items()]
    lines += ["", "## Provider audit", "", "| Source | Symbol/year | Status | Rows | HTTP | Content type | Error |", "|---|---|---|---:|---:|---|---|"]
    for a in audits:
        lines.append(f"| {a.get('source')} | {a.get('symbol', a.get('year',''))} | {a.get('status')} | {a.get('rows',0)} | {a.get('http_status','')} | {a.get('content_type','')} | {str(a.get('error') or '')[:100]} |")
    lines += ["", "## Interpretation gates", "",
              "- HTTP 200 alone is not success: content type and expected ISS block/schema must validate.",
              "- Empty valid event blocks are distinct from failed/missing endpoint responses.",
              "- Calendar unknowns remain unknown; weekend D1 rows are preserved.",
              "- Changeover matches are identifier links only, not a guarantee of price continuity.",
              "- No adjusted-price layer is created by this module.",
              "", "## Next gate", "",
              "Review provider audit and sample records. Verify event dates, ratios, issuer/share class, currency and pagination before any separate adjusted-price research layer."]
    (out / "PROJECT_ALPHA_EOD_CALENDAR_CORPORATE_ACTIONS_V012.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    LOG.info("COMPLETE output=%s calendar=%d splits=%d dividends=%d changeover=%d changeover_core39=%d",
             out, len(calendar), len(splits), len(dividends), len(changeover), len(matches))
    return summary


def main():
    ap = argparse.ArgumentParser(description="MOEX calendar/corporate actions strict probe/fetch v0.1.2.4")
    ap.add_argument("--input", required=True)
    ap.add_argument("--anomalies")
    ap.add_argument("--from-date", default="2007-01-01")
    ap.add_argument("--till-date", default="2026-12-05")
    ap.add_argument("--output", required=True)
    ap.add_argument("--delay", type=float, default=0.25)
    ap.add_argument("--timeout", type=int, default=12, help="HTTP timeout seconds; probe defaults to 12s")
    ap.add_argument("--page-size", type=int, default=100)
    ap.add_argument("--probe-only", action="store_true", help="Probe one known example per endpoint; do not download CORE39")
    ap.add_argument("--skip-dividends", action="store_true")
    ap.add_argument("--skip-changeover", action="store_true")
    args = ap.parse_args()
    d_from, d_till = date.fromisoformat(args.from_date), date.fromisoformat(args.till_date)
    if d_till < d_from:
        raise SystemExit("till-date must be >= from-date")
    input_path, out = Path(args.input), Path(args.output)
    if not input_path.exists():
        raise SystemExit(f"Input not found: {input_path}")
    out.mkdir(parents=True, exist_ok=True)
    tls_mode = inject_truststore()
    session = make_session(retries_enabled=not args.probe_only)
    LOG.info("TLS=%s (verification ON), mode=%s, timeout=%ss, retries=%s", tls_mode,
             "PROBE_ONLY" if args.probe_only else "FULL", args.timeout,
             "OFF (fail-fast diagnostic)" if args.probe_only else "ON")

    if args.probe_only:
        probe = run_probe(session, d_from, d_till, args.timeout)
        (out / "probe_endpoint_diagnostics_v0124.json").write_text(
            json.dumps(probe, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        lines = ["# PROJECT ALPHA — Endpoint Probe v0.1.2.4", "",
                 f"- Status: {probe['status']}",
                 f"- Checks passed: {probe['probe_checks_passed']}/{probe['probe_checks_total']}",
                 "- This is a read-only endpoint probe; no prices adjusted, no QUIK, no orders.", "",
                 "| Endpoint | Result |", "|---|---|"]
        lines += [f"| {x['endpoint']} | {x['status']} |" for x in probe["results"]]
        lines += ["", "See `probe_endpoint_diagnostics_v0124.json` for HTTP status, content type, block names, response preview and known-record checks."]
        (out / "PROJECT_ALPHA_EOD_CA_PROBE_V0124.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        LOG.info("PROBE COMPLETE passed=%d/%d output=%s", probe["probe_checks_passed"], probe["probe_checks_total"], out)
        return 0

    d1 = pd.read_csv(input_path, encoding="utf-8-sig", low_memory=False)
    required = {"symbol", "market_date", "open", "high", "low", "close", "volume"}
    if required - set(d1):
        raise SystemExit(f"Input missing columns: {sorted(required - set(d1))}; found {list(d1)}")
    d1["market_date"] = pd.to_datetime(d1["market_date"], errors="coerce").dt.date.astype("string")
    d1 = d1[d1["market_date"].between(d_from.isoformat(), d_till.isoformat())].copy()
    symbols = sorted(d1["symbol"].dropna().astype(str).str.upper().unique())
    if not symbols:
        raise SystemExit("No symbols in filtered input")
    LOG.info("input_rows=%d symbols=%d sha256=%s", len(d1), len(symbols), sha256(input_path))
    run_full(args, session, d1, symbols, input_path, out, tls_mode)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        raise SystemExit(main())
    except Exception:
        LOG.exception("FATAL")
        raise SystemExit(2)
