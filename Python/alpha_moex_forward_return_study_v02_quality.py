#!/usr/bin/env python3
"""Independent QA for PROJECT ALPHA Forward Return Study v0.2.

This module deliberately does not import the study implementation. It rebuilds
WATCH episodes and forward outcomes from Scanner v0.2 source history, then
compares them with the persisted research outputs.
"""
from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

DATE_FMT = "%Y-%m-%d %H:%M:%S"
HORIZONS = (1, 3, 6, 12, 24)
CONFIRMATIONS = (1, 2, 3)
SIDE_BY_STATUS = {"LONG_SETUP_WATCH": "LONG", "DOWNSIDE_PRESSURE_WATCH": "SHORT"}
REQUIRED = {
    "datetime", "symbol", "open", "high", "low", "close", "m1_count",
    "session_date", "session_type", "session_phase", "decision_eligible",
    "indicator_ready", "scanner_ready", "candidate_status", "volatility_regime",
    "data_continuity_state", "long_setup_score", "downside_pressure_score",
}


def yes(v: object) -> bool:
    return str(v or "").strip().upper() in {"Y", "YES", "TRUE", "1"}


def val(v: object):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def stamp(v: str) -> datetime:
    return datetime.strptime(v.strip(), DATE_FMT)


def continuous(r: dict) -> bool:
    p = str(r.get("session_phase", "")).strip()
    return "CONTINUOUS_TRADING" in p and not p.startswith("DSWD")


def bar_ok(r: dict) -> tuple[bool, str]:
    if not yes(r.get("decision_eligible")): return False, "NOT_DECISION_ELIGIBLE"
    if r.get("session_type") != "STANDARD_EXTENDED": return False, "NON_STANDARD_SESSION"
    if not continuous(r): return False, "NON_CONTINUOUS_PHASE"
    if r.get("data_continuity_state") != "CONTIGUOUS_5M": return False, "CONTINUITY_FLAG_NOT_CONTIGUOUS"
    mc = val(r.get("m1_count"))
    if mc is None or int(mc) != 5: return False, "INCOMPLETE_M1_COVERAGE"
    o, h, l, c = [val(r.get(k)) for k in ("open", "high", "low", "close")]
    if any(x is None or x <= 0 for x in (o, h, l, c)): return False, "INVALID_OHLC"
    if h < max(o, c, l) or l > min(o, c, h): return False, "INVALID_OHLC_RANGE"
    return True, "OK"


def signal_ok(r: dict) -> bool:
    ok, _ = bar_ok(r)
    return ok and yes(r.get("indicator_ready")) and yes(r.get("scanner_ready")) and r.get("candidate_status") in SIDE_BY_STATUS


def same_segment(a: dict, b: dict) -> bool:
    return (a["symbol"] == b["symbol"] and a["session_date"] == b["session_date"]
            and a["session_type"] == b["session_type"] == "STANDARD_EXTENDED"
            and a["session_phase"] == b["session_phase"] and continuous(a) and continuous(b))


def load_source(path: Path):
    groups = defaultdict(list)
    count = 0
    invalid_dt = 0
    duplicates = 0
    if not path.is_file(): raise FileNotFoundError(path)
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f, delimiter=";")
        missing = REQUIRED - set(rd.fieldnames or [])
        if missing: raise ValueError("Scanner v0.2 source missing columns: " + ", ".join(sorted(missing)))
        for line, r in enumerate(rd, 2):
            count += 1
            if not r.get("symbol"): raise ValueError(f"Empty symbol at source line {line}")
            try: r["_dt"] = stamp(r["datetime"])
            except Exception:
                invalid_dt += 1
                continue
            r["_line"] = line
            groups[r["symbol"]].append(r)
    for sym, rows in groups.items():
        rows.sort(key=lambda x: x["_dt"])
        seen = set()
        for i, r in enumerate(rows):
            if r["_dt"] in seen: duplicates += 1
            seen.add(r["_dt"])
            r["_i"] = i
    return groups, {"source_rows": count, "loaded_rows": sum(map(len, groups.values())),
                    "invalid_datetime_rows": invalid_dt, "duplicate_rows": duplicates,
                    "symbols": sorted(groups)}


def rebuild_events(groups):
    events = []
    for sym, rows in sorted(groups.items()):
        episode = []
        side = None
        def flush():
            nonlocal episode, side
            if episode:
                first = episode[0]
                eid = f"{sym}|{side}|{first['_dt']:%Y%m%d_%H%M%S}"
                for n in CONFIRMATIONS:
                    if len(episode) >= n:
                        r = episode[n-1]
                        score_key = "long_setup_score" if side == "LONG" else "downside_pressure_score"
                        events.append({"event_id": f"{eid}|C{n}", "episode_id": eid,
                            "symbol": sym, "side": side, "candidate_status": r["candidate_status"],
                            "confirmation_bars": n, "signal_datetime": r["datetime"],
                            "signal_dt": r["_dt"], "signal_index": r["_i"],
                            "session_date": r["session_date"], "session_type": r["session_type"],
                            "session_phase": r["session_phase"], "volatility_regime": r["volatility_regime"],
                            "signal_score": val(r.get(score_key))})
            episode, side = [], None
        for r in rows:
            new_side = SIDE_BY_STATUS.get(r.get("candidate_status")) if signal_ok(r) else None
            if new_side is None:
                flush(); continue
            if episode and new_side == side and same_segment(episode[-1], r) and r["_dt"] - episode[-1]["_dt"] == timedelta(minutes=5):
                episode.append(r)
            else:
                flush(); episode, side = [r], new_side
        flush()
    return events


def independent_outcome(event, rows, horizon):
    si = event["signal_index"]
    future = rows[si+1:si+1+horizon]
    if si + 1 >= len(rows): return None, "NO_NEXT_SOURCE_BAR"
    if len(future) != horizon: return None, "INSUFFICIENT_FORWARD_BARS"
    prev = rows[si]
    for r in future:
        ok, why = bar_ok(r)
        if not ok: return None, why
        if not same_segment(rows[si], r): return None, "SESSION_DATE_OR_PHASE_BOUNDARY"
        if r["_dt"] - prev["_dt"] != timedelta(minutes=5): return None, "MISSING_OR_NON_FIVE_MINUTE_STEP"
        prev = r
    entry, exitp = val(future[0]["open"]), val(future[-1]["close"])
    if entry is None or exitp is None or entry <= 0: return None, "INVALID_ENTRY_OR_EXIT_PRICE"
    highs, lows = [val(r["high"]) for r in future], [val(r["low"]) for r in future]
    if any(x is None for x in highs+lows): return None, "INVALID_FORWARD_OHLC"
    raw = (exitp/entry-1)*100
    if event["side"] == "LONG":
        adj, mfe, mae = raw, (max(highs)/entry-1)*100, (min(lows)/entry-1)*100
    else:
        adj, mfe, mae = -raw, (entry/min(lows)-1)*100, (entry/max(highs)-1)*100
    return {"event_id": event["event_id"], "episode_id": event["episode_id"], "symbol": event["symbol"],
        "side": event["side"], "confirmation_bars": str(event["confirmation_bars"]),
        "signal_datetime": event["signal_datetime"], "entry_datetime": future[0]["datetime"],
        "exit_datetime": future[-1]["datetime"], "session_date": event["session_date"],
        "session_type": event["session_type"], "session_phase": event["session_phase"],
        "volatility_regime": event["volatility_regime"], "signal_score": event["signal_score"], "horizon_bars": str(horizon),
        "horizon_minutes": str(horizon*5), "entry_open": entry, "exit_close": exitp,
        "price_return_pct": raw, "side_adjusted_gross_return_pct": adj,
        "mfe_pct": mfe, "mae_pct": mae}, "OK"


def read_csv(path: Path):
    if not path.is_file(): raise FileNotFoundError(path)
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def close(a, b, tol=2e-6):
    x, y = val(a), val(b)
    return x is not None and y is not None and abs(x-y) <= tol


def run(date_key: str, root: Path) -> int:
    base = root / "TradingRobotData" / "alpha_multistock_history_v01" / date_key / "coverage_audit_v01"
    src = base / "multistock_scanner_v02" / "alpha_multistock_scanner_history_v02.csv"
    outdir = base / "multistock_forward_return_study_v02"
    outcomes_path = outdir / "alpha_forward_return_outcomes_v02.csv"
    summary_path = outdir / "alpha_forward_return_summary_v02.csv"
    skipped_path = outdir / "alpha_forward_return_skipped_v02.csv"
    groups, meta = load_source(src)
    if meta["invalid_datetime_rows"] or meta["duplicate_rows"]:
        raise ValueError(f"Source integrity issue: invalid datetime rows={meta['invalid_datetime_rows']}; duplicates={meta['duplicate_rows']}")
    events = rebuild_events(groups)
    expected, expected_skips, attempts = {}, {}, Counter()
    for e in events:
        for h in HORIZONS:
            key = (e["symbol"], e["side"], str(e["confirmation_bars"]), str(h))
            attempts[key] += 1
            res, reason = independent_outcome(e, groups[e["symbol"]], h)
            k = (e["event_id"], h)
            if res is not None: expected[k] = res
            else: expected_skips[k] = reason
    actual_rows = read_csv(outcomes_path)
    actual = {}
    for r in actual_rows:
        k=(r.get("event_id", ""), int(r.get("horizon_bars", 0)))
        if k in actual: raise ValueError(f"Duplicate outcome key: {k}")
        actual[k]=r
    errors=[]
    if set(actual) != set(expected):
        errors.append(f"Outcome key mismatch: expected={len(expected)} actual={len(actual)} missing={len(set(expected)-set(actual))} extra={len(set(actual)-set(expected))}")
    numeric_fields=("signal_score","entry_open","exit_close","price_return_pct","side_adjusted_gross_return_pct","mfe_pct","mae_pct")
    text_fields=("episode_id","symbol","side","confirmation_bars","signal_datetime","entry_datetime","exit_datetime","session_date","session_type","session_phase","volatility_regime","horizon_minutes")
    for k in set(actual)&set(expected):
        a,e=actual[k],expected[k]
        if a.get("costs_included") != "N": errors.append(f"{k}: costs_included must be N")
        for f in text_fields:
            if str(a.get(f,"")) != str(e.get(f,"")):
                errors.append(f"{k}: {f} mismatch")
                break
        else:
            for f in numeric_fields:
                if not close(a.get(f),e.get(f)):
                    errors.append(f"{k}: {f} mismatch: output={a.get(f)} expected={e.get(f)}")
                    break
    actual_skips = read_csv(skipped_path)
    skip_map={}
    for r in actual_skips:
        k=(r.get("event_id", ""), int(r.get("horizon_bars",0)))
        if k in skip_map: errors.append(f"Duplicate skipped key: {k}")
        skip_map[k]=r.get("skip_reason","")
    if set(skip_map) != set(expected_skips): errors.append(f"Skipped key mismatch expected={len(expected_skips)} actual={len(skip_map)}")
    for k,reason in expected_skips.items():
        if skip_map.get(k) != reason: errors.append(f"{k}: skip reason mismatch")
    # Verify summary counts and recompute gross means/win rates from independently rebuilt outcomes.
    summary=read_csv(summary_path)
    summary_map={}
    for r in summary:
        k=(r.get("symbol",""),r.get("side",""),r.get("confirmation_bars",""),r.get("horizon_bars",""))
        if k in summary_map: errors.append(f"Duplicate summary key: {k}")
        summary_map[k]=r
    bucket=defaultdict(list)
    event_index={e["event_id"]: e for e in events}
    for (eid,h),r in expected.items():
        ev=event_index[eid]
        bucket[(ev["symbol"],ev["side"],str(ev["confirmation_bars"]),str(h))].append(r)
    if set(summary_map) != set(attempts): errors.append("Summary group-key set differs from independent event attempts")
    for k,n in attempts.items():
        r=summary_map.get(k)
        if not r: continue
        vals=[x["side_adjusted_gross_return_pct"] for x in bucket[k]]
        if int(r.get("attempted_events",-1)) != n: errors.append(f"{k}: attempted_events mismatch")
        if int(r.get("evaluated_events",-1)) != len(vals): errors.append(f"{k}: evaluated_events mismatch")
        if vals:
            mean=statistics.mean(vals); win=100*sum(x>0 for x in vals)/len(vals)
            if not close(r.get("mean_gross_return_pct"),mean,1.1e-5): errors.append(f"{k}: mean gross return mismatch")
            if not close(r.get("win_rate_pct"),win,0.011): errors.append(f"{k}: win rate mismatch")
    print("="*76)
    print("PROJECT ALPHA — FORWARD RETURN STUDY QUALITY AUDIT v0.2")
    print(f"Dataset: {date_key}")
    print("Mode: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS")
    print("="*76)
    print(f"Source rows: {meta['source_rows']:,}; symbols: {', '.join(meta['symbols'])}")
    print(f"Independent WATCH event variants: {len(events):,}")
    print(f"Expected outcomes: {len(expected):,}; output outcomes: {len(actual_rows):,}")
    print(f"Expected skipped horizons: {len(expected_skips):,}; output skipped: {len(actual_skips):,}")
    print(f"Errors: {len(errors)}")
    if errors:
        for e in errors[:30]: print("ERROR:",e)
        print("STATUS: FORWARD RETURN STUDY VALIDATION FAILED")
        return 2
    print("STATUS: FORWARD RETURN STUDY VALIDATION PASSED")
    print("Outcomes, skip reasons, summary counts and gross-return statistics independently recomputed.")
    print("No network. No QUIK. No orders.")
    return 0


def self_test():
    # A compact synthetic case validates independent long/short arithmetic and gap rejection.
    base=datetime(2026,1,5,10,0)
    rows=[]
    for i in range(8):
        p=100+i
        rows.append({"datetime":(base+timedelta(minutes=5*i)).strftime(DATE_FMT),"symbol":"TST",
            "open":str(p),"high":str(p+2),"low":str(p-1),"close":str(p+1),"m1_count":"5",
            "session_date":"2026-01-05","session_type":"STANDARD_EXTENDED","session_phase":"DAY_CONTINUOUS_TRADING",
            "decision_eligible":"Y","indicator_ready":"Y","scanner_ready":"Y","candidate_status":"LONG_SETUP_WATCH" if i<2 else "NO_CLEAR_SETUP",
            "volatility_regime":"NORMAL","data_continuity_state":"CONTIGUOUS_5M","_dt":base+timedelta(minutes=5*i),"_i":i})
    ev=rebuild_events({"TST":rows})
    assert len(ev)==2 and {e["confirmation_bars"] for e in ev}=={1,2}
    result,reason=independent_outcome(ev[0],rows,1)
    assert reason=="OK" and result and result["side_adjusted_gross_return_pct"]>0
    rows[2]["data_continuity_state"]="INTRADAY_ELIGIBLE_GAP"
    _,reason=independent_outcome(ev[0],rows,2)
    assert reason=="CONTINUITY_FLAG_NOT_CONTIGUOUS"
    print("SELF-TEST PASSED: independent event reconstruction, forward return, continuity rejection")
    print("No project data was read or modified.")
    return 0


def main():
    p=argparse.ArgumentParser(description="Independent QA for Forward Return Study v0.2")
    p.add_argument("--date-key",default="20251122_20261121")
    p.add_argument("--project-root",default=None)
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test: return self_test()
    root=Path(a.project_root).resolve() if a.project_root else Path(__file__).resolve().parents[1]
    try: return run(a.date_key,root)
    except Exception as exc:
        print(f"QUALITY AUDIT ERROR: {type(exc).__name__} {exc}",file=sys.stderr)
        return 1

if __name__=="__main__": raise SystemExit(main())
