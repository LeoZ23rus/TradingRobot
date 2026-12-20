#!/usr/bin/env python3
"""PROJECT ALPHA EOD calendar/corporate-action discovery v0.1.

Read-only: does not adjust prices, mutate source candles, connect to QUIK or send orders.
"""
from __future__ import annotations
import argparse, hashlib, json, logging, time
from datetime import date, datetime
from pathlib import Path
from typing import Any
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE = "https://iss.moex.com/iss"
LOG = logging.getLogger("alpha_eod_ca")


def inject_truststore() -> str:
    try:
        import truststore
        truststore.inject_into_ssl()
        return "WINDOWS_NATIVE_TRUSTSTORE"
    except ImportError:
        return "PYTHON_DEFAULT_CA_STORE"


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": "PROJECT-ALPHA-EOD-CA-CALENDAR/0.1", "Accept": "application/json"})
    retry = Retry(total=3, connect=3, read=3, status=3, backoff_factor=0.7,
                  status_forcelist=(429, 500, 502, 503, 504), allowed_methods=frozenset(["GET"]),
                  respect_retry_after_header=True)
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
    result = {}
    for name, block in payload.items():
        if isinstance(block, dict) and isinstance(block.get("columns"), list) and isinstance(block.get("data"), list):
            cols = block["columns"]
            rows = []
            for row in block["data"]:
                if isinstance(row, list):
                    rows.append(row[:len(cols)] + [None] * max(0, len(cols) - len(row)))
            result[name] = pd.DataFrame(rows, columns=cols)
    return result


def get_json(session, path, params, timeout=25):
    try:
        r = session.get(BASE + path, params=params, timeout=timeout)
        marker = r.headers.get("X-MicexPassport-Marker")
        if r.status_code != 200:
            return r.status_code, None, marker, f"HTTP_{r.status_code}: {r.text[:240]}"
        try:
            payload = r.json()
        except Exception as exc:
            return r.status_code, None, marker, f"JSON_PARSE_ERROR: {exc}"
        if not isinstance(payload, dict):
            return r.status_code, None, marker, f"UNEXPECTED_ROOT: {type(payload).__name__}"
        return r.status_code, payload, marker, None
    except requests.RequestException as exc:
        return None, None, None, f"REQUEST_ERROR: {type(exc).__name__}: {exc}"


def pick_block(blocks, preferred=()):
    for name in list(preferred) + [x for x in blocks if x not in preferred]:
        if name in blocks:
            return name, blocks[name]
    return None, pd.DataFrame()


def fetch_calendar(session, d_from, d_till, delay, timeout, page_size):
    all_rows, audits = [], []
    for year in range(d_from.year, d_till.year + 1):
        lo, hi = max(d_from, date(year, 1, 1)), min(d_till, date(year, 12, 31))
        offset, total, pages = 0, 0, 0
        while True:
            pages += 1
            params = {"show_all_days": 1, "iss.only": "off_days", "from": lo.isoformat(),
                      "till": hi.isoformat(), "start": offset, "limit": page_size}
            status, payload, marker, error = get_json(session, "/calendars/stock.json", params, timeout)
            if error or payload is None:
                audits.append({"source": "MOEX_STOCK_CALENDAR", "year": year, "status": "REQUEST_OR_SCHEMA_ERROR",
                               "http_status": status, "passport_marker": marker, "rows": total, "pages": pages, "error": error})
                break
            name, frame = pick_block(iss_blocks(payload), ("off_days",))
            if name is None:
                audits.append({"source": "MOEX_STOCK_CALENDAR", "year": year, "status": "EXPECTED_BLOCK_MISSING",
                               "http_status": status, "passport_marker": marker, "rows": total, "pages": pages,
                               "error": "off_days block absent"})
                break
            n = len(frame)
            if n:
                all_rows.extend({"source": "MOEX_STOCK_CALENDAR", **r} for r in frame.to_dict("records"))
                total += n
                offset += n
                LOG.info("calendar %d page %d rows=%d", year, pages, n)
            if n < page_size:
                audits.append({"source": "MOEX_STOCK_CALENDAR", "year": year,
                               "status": "ROWS_RETURNED" if total else "EMPTY_NO_ROWS",
                               "http_status": status, "passport_marker": marker, "rows": total, "pages": pages, "error": None})
                break
            time.sleep(delay)
    df = pd.DataFrame(all_rows)
    if not df.empty and "tradedate" in df:
        df = df.drop_duplicates("tradedate", keep="last").sort_values("tradedate").reset_index(drop=True)
    return df, audits


def flatten_records(symbol, source, block, frame):
    rows = []
    for rec in frame.to_dict("records"):
        clean = {}
        for k, v in rec.items():
            if isinstance(v, (dict, list)):
                v = json.dumps(v, ensure_ascii=False, default=str)
            elif pd.isna(v):
                v = None
            clean[k] = v
        rows.append({"source": source, "symbol": symbol, "block": block,
                     **clean, "raw_record_json": json.dumps(rec, ensure_ascii=False, default=str)})
    return rows


def fetch_symbol_events(session, symbols, delay, timeout, kind):
    all_rows, audits = [], []
    for symbol in symbols:
        if kind == "splits":
            path, source, expected = f"/statistics/engines/stock/splits/{symbol}.json", "MOEX_ISS_SPLITS", ("splits",)
            note = "MOEX stock split/consolidation statistics route"
        else:
            path, source, expected = f"/securities/{symbol}/dividends.json", "MOEX_ISS_DIVIDENDS_CANDIDATE", ("dividends",)
            note = "candidate legacy route; schema and dates require verification before use"
        status, payload, marker, error = get_json(session, path, {"iss.meta": "off"}, timeout)
        if error or payload is None:
            audits.append({"source": source, "symbol": symbol, "status": "REQUEST_OR_SCHEMA_ERROR",
                           "http_status": status, "passport_marker": marker, "rows": 0, "error": error, "note": note})
        else:
            name, frame = pick_block(iss_blocks(payload), expected)
            if name is None:
                audits.append({"source": source, "symbol": symbol, "status": "EXPECTED_BLOCK_MISSING",
                               "http_status": status, "passport_marker": marker, "rows": 0,
                               "error": f"blocks={list(iss_blocks(payload))}", "note": note})
            else:
                n = len(frame)
                all_rows.extend(flatten_records(symbol, source, name, frame))
                audits.append({"source": source, "symbol": symbol, "status": "ROWS_RETURNED" if n else "EMPTY_NO_ROWS",
                               "http_status": status, "passport_marker": marker, "rows": n, "error": None, "note": note})
                LOG.info("%s %s rows=%d", kind, symbol, n)
        time.sleep(delay)
    return pd.DataFrame(all_rows), audits


def fetch_changeover(session, d_from, d_till, timeout):
    path = "/history/engines/stock/markets/shares/securities/changeover.json"
    params = {"from": d_from.isoformat(), "till": d_till.isoformat(), "iss.meta": "off"}
    status, payload, marker, error = get_json(session, path, params, timeout)
    if error or payload is None:
        return pd.DataFrame(), {"source": "MOEX_ISS_CHANGEOVER", "status": "REQUEST_OR_SCHEMA_ERROR",
                                "http_status": status, "passport_marker": marker, "rows": 0, "error": error,
                                "note": "ISS history namespace may require subscription"}
    name, frame = pick_block(iss_blocks(payload))
    if name is None:
        return pd.DataFrame(), {"source": "MOEX_ISS_CHANGEOVER", "status": "EXPECTED_BLOCK_MISSING",
                                "http_status": status, "passport_marker": marker, "rows": 0,
                                "error": "no tabular block", "note": "ISS history namespace may require subscription"}
    return pd.DataFrame(flatten_records(None, "MOEX_ISS_CHANGEOVER", name, frame)), {
        "source": "MOEX_ISS_CHANGEOVER", "status": "ROWS_RETURNED" if len(frame) else "EMPTY_NO_ROWS",
        "http_status": status, "passport_marker": marker, "rows": len(frame), "error": None,
        "note": "ISS history namespace may require subscription"}


def event_date_candidate(rec):
    norm = {str(k).lower().replace("_", ""): k for k in rec}
    for field in ("eventdate", "splitdate", "tradedate", "date", "recorddate", "registryclosedate",
                  "exdate", "begindate", "fromdate", "effectivedate"):
        key = norm.get(field)
        if key and rec.get(key) not in (None, "", "nan"):
            try:
                return pd.to_datetime(rec[key], errors="raise").date().isoformat()
            except Exception:
                pass
    return None


def build_calendar_join(d1, calendar):
    x = d1.copy()
    x["market_date"] = pd.to_datetime(x["market_date"], errors="coerce").dt.date.astype("string")
    if calendar.empty or "tradedate" not in calendar:
        x["calendar_is_traded"] = pd.NA
        x["calendar_trade_session_date"] = pd.NA
        x["calendar_reason"] = pd.NA
        x["calendar_mapping_status"] = "CALENDAR_NOT_AVAILABLE"
    else:
        c = calendar.copy()
        c["tradedate"] = pd.to_datetime(c["tradedate"], errors="coerce").dt.date.astype("string")
        c = c.rename(columns={"tradedate": "calendar_tradedate", "is_traded": "calendar_is_traded",
                              "trade_session_date": "calendar_trade_session_date", "reason": "calendar_reason",
                              "updatetime": "calendar_updatetime"})
        keep = [k for k in ("calendar_tradedate", "calendar_is_traded", "calendar_trade_session_date",
                            "calendar_reason", "calendar_updatetime") if k in c]
        x = x.merge(c[keep], left_on="market_date", right_on="calendar_tradedate", how="left", validate="many_to_one")
        x["calendar_mapping_status"] = x["calendar_tradedate"].notna().map({True: "MATCHED", False: "NO_CALENDAR_ROW"})
    x["input_date_is_weekend"] = pd.to_datetime(x["market_date"], errors="coerce").dt.dayofweek.ge(5).astype("int8")
    # Candidate mapping only: raw market_date remains untouched.
    x["candidate_session_date"] = x["market_date"].astype("string")
    if "calendar_trade_session_date" in x:
        use = x["calendar_trade_session_date"].notna() & x["calendar_trade_session_date"].astype("string").ne("")
        x.loc[use, "candidate_session_date"] = x.loc[use, "calendar_trade_session_date"].astype("string")
    sizes = x.groupby(["symbol", "candidate_session_date"], dropna=False).size().rename("candidate_session_key_rows").reset_index()
    x = x.merge(sizes, on=["symbol", "candidate_session_date"], how="left", validate="many_to_one")
    x["candidate_session_collision"] = x["candidate_session_key_rows"].gt(1).astype("int8")
    summary = x.groupby(["calendar_mapping_status", "calendar_reason"], dropna=False).agg(
        rows=("symbol", "size"), symbols=("symbol", "nunique"),
        weekend_rows=("input_date_is_weekend", "sum"),
        collision_rows=("candidate_session_collision", "sum")).reset_index()
    return x, summary


def build_action_alignment(anomalies, splits, dividends, window=5):
    cols = ["symbol", "anomaly_date", "anomaly_flags", "action_source", "action_date_candidate",
            "delta_calendar_days", "interpretation", "action_record_json"]
    if anomalies is None or anomalies.empty:
        return pd.DataFrame(columns=cols)
    flag_cols = [c for c in ("flag_zero_volume_positive_value", "flag_large_gap_20pct",
                              "flag_large_close_return_20pct", "flag_large_intraday_range_25pct") if c in anomalies]
    a = anomalies.copy()
    a["anomaly_date"] = pd.to_datetime(a["market_date"], errors="coerce").dt.date.astype("string")
    a["anomaly_flags"] = a.apply(lambda r: ",".join(c for c in flag_cols if pd.notna(r.get(c)) and int(r.get(c) or 0) == 1), axis=1)
    a = a[a["anomaly_flags"].ne("")]
    actions = []
    for source, frame in (("MOEX_ISS_SPLITS", splits), ("MOEX_ISS_DIVIDENDS_CANDIDATE", dividends)):
        if frame is None or frame.empty:
            continue
        for rec in frame.to_dict("records"):
            d = event_date_candidate(rec)
            if d:
                actions.append({"symbol": rec.get("symbol"), "action_source": source,
                                "action_date_candidate": d, "action_record_json": json.dumps(rec, ensure_ascii=False, default=str)})
    if not actions:
        return pd.DataFrame(columns=cols)
    act = pd.DataFrame(actions)
    a["_dt"] = pd.to_datetime(a["anomaly_date"], errors="coerce")
    act["_dt"] = pd.to_datetime(act["action_date_candidate"], errors="coerce")
    out = []
    for r in a.to_dict("records"):
        aa = act[act["symbol"].astype("string") == str(r["symbol"])]
        for e in aa.to_dict("records"):
            delta = (e["_dt"] - pd.to_datetime(r["_dt"])).days
            if abs(delta) <= window:
                out.append({**{k: r.get(k) for k in ("symbol", "anomaly_date", "anomaly_flags")},
                            **{k: e.get(k) for k in ("action_source", "action_date_candidate", "action_record_json")},
                            "delta_calendar_days": delta,
                            "interpretation": "DATE_PROXIMITY_ONLY_NOT_CAUSALITY_OR_ADJUSTMENT"})
    return pd.DataFrame(out, columns=cols)


def main():
    ap = argparse.ArgumentParser()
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
    splits, split_audit = fetch_symbol_events(session, symbols, args.delay, args.timeout, "splits")
    if args.skip_dividends:
        dividends, div_audit = pd.DataFrame(), [{"source": "MOEX_ISS_DIVIDENDS_CANDIDATE", "status": "SKIPPED_BY_USER", "rows": 0}]
    else:
        dividends, div_audit = fetch_symbol_events(session, symbols, args.delay, args.timeout, "dividends")
    if args.skip_changeover:
        changeover, change_audit = pd.DataFrame(), {"source": "MOEX_ISS_CHANGEOVER", "status": "SKIPPED_BY_USER", "rows": 0}
    else:
        changeover, change_audit = fetch_changeover(session, d_from, d_till, args.timeout)
    joined, join_summary = build_calendar_join(d1, calendar)
    anomalies = pd.read_csv(args.anomalies, low_memory=False) if args.anomalies and Path(args.anomalies).exists() else pd.DataFrame()
    alignment = build_action_alignment(anomalies, splits, dividends, 5)
    outputs = {
        "moex_stock_calendar_v01.csv": calendar,
        "moex_stock_splits_raw_v01.csv": splits,
        "moex_dividends_raw_candidate_v01.csv": dividends,
        "moex_security_changeover_raw_v01.csv": changeover,
        "moex_d1_calendar_join_audit_v01.csv": joined,
        "moex_d1_calendar_join_summary_v01.csv": join_summary,
        "moex_d1_anomaly_action_alignment_v01.csv": alignment,
    }
    for name, frame in outputs.items():
        frame.to_csv(out / name, index=False, encoding="utf-8-sig")
    audits = cal_audit + split_audit + div_audit + [change_audit]
    pd.DataFrame(audits).to_csv(out / "corporate_action_provider_audit_v01.csv", index=False, encoding="utf-8-sig")
    status_counts = pd.DataFrame(audits).get("status", pd.Series(dtype=str)).value_counts().to_dict()
    summary = {
        "engine": "PROJECT_ALPHA_EOD_CORPORATE_ACTIONS_CALENDAR_V01",
        "status": "COMPLETED_WITH_SOURCE_AUDIT",
        "generated_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "input_path": str(input_path), "input_sha256": sha256(input_path),
        "input_rows": int(len(d1)), "symbols": symbols, "from_date": args.from_date, "till_date": args.till_date,
        "tls_mode": tls_mode, "output_rows": {k: int(len(v)) for k, v in outputs.items()},
        "provider_audit_status_counts": status_counts,
        "price_adjustment_applied": False, "source_mutated": False, "quik_connected": False, "orders_sent": False,
        "rules": ["No price or volume adjustment is applied.",
                  "Missing calendar rows stay unknown; they are not treated as holidays.",
                  "Original market_date is preserved; trade_session_date is a candidate mapping only.",
                  "Dividend route is an unverified candidate; inspect returned schema before use.",
                  "Action/anomaly date proximity is not causality.",
                  "Historical /iss/history can require subscription; errors are not evidence of no events."]
    }
    (out / "corporate_action_calendar_run_summary_v01.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    lines = ["# PROJECT ALPHA — EOD Calendar & Corporate Actions v0.1", "",
             f"- Generated UTC: {summary['generated_utc']}",
             f"- Rows: {len(d1):,}; symbols: {len(symbols)}; range: {args.from_date} — {args.till_date}",
             f"- TLS: {tls_mode}; certificate verification remains enabled.",
             "- Read-only; no QUIK; no orders; no price adjustment.", "",
             "## Outputs", "", "| File | Rows |", "|---|---:|"]
    lines += [f"| `{k}` | {len(v):,} |" for k, v in outputs.items()]
    lines += ["", "## Provider audit", "", "| Source | Symbol/year | Status | Rows | HTTP | Error |", "|---|---|---|---:|---:|---|"]
    for a in audits:
        lines.append(f"| {a.get('source')} | {a.get('symbol', a.get('year',''))} | {a.get('status')} | {a.get('rows',0)} | {a.get('http_status','')} | {str(a.get('error') or '')[:100]} |")
    lines += ["", "## Interpretation gates", "",
              "- Calendar reason H=holiday, W=additional weekend session, N=normal, T=transferred trading date.",
              "- Weekend `trade_session_date` is retained as a candidate execution/session mapping; never shift or merge raw D1 candles automatically.",
              "- Raw split/dividend/changeover rows are event references only; no factors are applied.",
              "- Candidate dividend route must be schema-checked; empty/failed response does not prove there were no dividends.",
              "- Event date proximity is not causal attribution.",
              "", "## Source documentation", "",
              "- MOEX machine-readable calendar: https://www.moex.com/files/4qa0v882mt8xp7erfzs3bcjwxn",
              "- MOEX calendar API announcement: https://www.moex.com/n89023?nt=106",
              "- MOEX ISS interface: https://www.moex.com/a8531",
              "", "## Next gate", "",
              "Inspect actual schemas and coverage, independently verify effective dates and factors, then design a separately versioned adjusted-price layer. Never overwrite raw `moex_iss_d1.csv`."]
    (out / "PROJECT_ALPHA_EOD_CALENDAR_CORPORATE_ACTIONS_V01.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    LOG.info("COMPLETE output=%s calendar=%d splits=%d dividends=%d changeover=%d", out, len(calendar), len(splits), len(dividends), len(changeover))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        raise SystemExit(main())
    except Exception:
        LOG.exception("FATAL")
        raise SystemExit(2)
