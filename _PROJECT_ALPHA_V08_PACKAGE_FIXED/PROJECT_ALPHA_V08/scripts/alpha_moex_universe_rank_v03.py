#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PROJECT ALPHA — dynamic MOEX equity universe merge and ranking v0.3.

Read-only. No network, QUIK connection, or order placement.
Uses existing discovery, instrument-master and liquidity layers; does not
hard-code a ticker universe. All discovered instruments remain in the audit.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

VERSION = "0.3"
EQUITY_CLASSES = {"COMMON_SHARE", "PREFERRED_SHARE"}
DEFAULT_MIN_P25 = 10_000_000.0
DEFAULT_CORE_P25 = 100_000_000.0

OUT_FIELDS = [
    "secid", "shortname", "security_name", "isin", "instrument_class",
    "universe_bucket", "primary_boardid", "listing_level", "lot_size",
    "high_risk_flag", "qualified_investor_flag", "master_join_status",
    "type_crosscheck_status", "liquidity_data_present", "data_status",
    "activity_status", "coverage_pct", "active_session_pct",
    "calendar_session_count", "candle_count", "latest_candle_date",
    "latest_candle_age_days", "p25_turnover_rub", "median_session_turnover_rub",
    "median_active_turnover_rub", "latest_turnover_rub", "orderbook_preselected",
    "liquidity_score", "universe_tier", "signal_scan_eligible",
    "orderbook_subscription_candidate", "eligibility_reasons", "strategy_eligibility",
    "rank_all_equities", "rank_scan_eligible",
]


def clean(v: Any) -> str:
    return str(v or "").strip()


def number(v: Any) -> float | None:
    s = clean(v).replace(" ", "").replace(",", ".")
    if not s or s.lower() in {"nan", "none", "null", "-"}:
        return None
    try:
        x = float(s)
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        if not reader.fieldnames:
            raise ValueError(f"Missing CSV header: {path}")
        rows = list(reader)
    return rows


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def percentile_ranks(values: list[float | None]) -> list[float | None]:
    """Average-tie percentile ranks in [0, 1], preserving missing values."""
    indexed = [(v, i) for i, v in enumerate(values) if v is not None]
    if not indexed:
        return [None] * len(values)
    ordered = sorted(indexed, key=lambda x: x[0])
    result: list[float | None] = [None] * len(values)
    if len(ordered) == 1:
        result[ordered[0][1]] = 0.5
        return result
    pos = 0
    while pos < len(ordered):
        end = pos + 1
        while end < len(ordered) and ordered[end][0] == ordered[pos][0]:
            end += 1
        avg_rank = (pos + (end - 1)) / 2.0
        pct = avg_rank / (len(ordered) - 1)
        for k in range(pos, end):
            result[ordered[k][1]] = pct
        pos = end
    return result


def parse_date(s: str) -> date | None:
    s = clean(s)
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def build_rows(
    universe: list[dict[str, str]],
    master: list[dict[str, str]],
    liquidity: list[dict[str, str]],
    orderbook_watchlist: list[dict[str, str]] | None = None,
    *,
    as_of: date,
    min_p25_turnover: float = DEFAULT_MIN_P25,
    core_p25_turnover: float = DEFAULT_CORE_P25,
    min_coverage_pct: float = 95.0,
    min_active_session_pct: float = 80.0,
    max_stale_days: int = 3,
) -> list[dict[str, Any]]:
    def unique_map(rows: list[dict[str, str]], key: str, label: str) -> dict[str, dict[str, str]]:
        out: dict[str, dict[str, str]] = {}
        dup: set[str] = set()
        for row in rows:
            k = clean(row.get(key)).upper()
            if not k:
                continue
            if k in out:
                dup.add(k)
            out[k] = row
        if dup:
            raise ValueError(f"Duplicate {label} keys: {len(dup)}; sample={sorted(dup)[:5]}")
        return out

    master_map = unique_map(master, "secid", "instrument master")
    liq_map = unique_map(liquidity, "secid", "liquidity")
    ob_symbols = {
        clean(r.get("secid")).upper()
        for r in (orderbook_watchlist or []) if clean(r.get("secid"))
    }

    base: list[dict[str, Any]] = []
    for u in universe:
        secid = clean(u.get("secid")).upper()
        if not secid:
            continue
        m = master_map.get(secid, {})
        l = liq_map.get(secid, {})
        instrument_class = clean(m.get("instrument_class_resolved") or u.get("instrument_class")).upper()
        board = clean(m.get("listing_boardid") or u.get("primary_boardid")).upper()
        high_risk = clean(m.get("high_risk_flag")).upper() or "UNKNOWN"
        qualified = clean(m.get("qualified_investor_flag")).upper() or "UNKNOWN"
        lot = number(m.get("lot_size_official") or u.get("lot_size"))
        coverage = number(l.get("candle_coverage_pct"))
        active_pct = number(l.get("active_session_pct"))
        p25 = number(l.get("p25_turnover_per_calendar_session_rub"))
        median_session = number(l.get("median_turnover_per_calendar_session_rub"))
        median_active = number(l.get("median_active_turnover_rub"))
        latest_turnover = number(l.get("latest_turnover_rub"))
        latest_date = clean(l.get("latest_candle_date"))
        latest_d = parse_date(latest_date)
        stale_days = (as_of - latest_d).days if latest_d else None
        data_present = bool(l)
        data_status = clean(l.get("data_status_v02")) or "NO_LIQUIDITY_DATA"
        activity_status = clean(l.get("activity_status_v02")) or "NO_LIQUIDITY_DATA"
        master_status = clean(m.get("join_status")) or "MASTER_ROW_MISSING"
        type_status = clean(m.get("type_crosscheck_status")) or "NOT_CHECKED"
        listing_level = clean(m.get("listing_level"))

        reasons: list[str] = []
        if instrument_class not in EQUITY_CLASSES:
            reasons.append("NOT_CONFIRMED_COMMON_OR_PREFERRED_SHARE")
        if board != "TQBR":
            reasons.append("PRIMARY_BOARD_NOT_TQBR")
        if master_status != "MATCHED_PRIMARY_BOARD":
            reasons.append("INSTRUMENT_MASTER_NOT_MATCHED")
        if type_status not in {"CONSISTENT", "RESOLVED_BY_OFFICIAL_SECTYPE"}:
            reasons.append("SECURITY_TYPE_REQUIRES_REVIEW")
        if high_risk != "N":
            reasons.append("HIGH_RISK_OR_UNKNOWN_FLAG")
        if qualified != "N":
            reasons.append("QUALIFIED_INVESTOR_OR_UNKNOWN_FLAG")
        if lot is None or lot <= 0:
            reasons.append("INVALID_OR_MISSING_LOT_SIZE")
        if not data_present:
            reasons.append("LIQUIDITY_HISTORY_MISSING")
        if coverage is None or coverage < min_coverage_pct:
            reasons.append("CANDLE_COVERAGE_BELOW_MINIMUM")
        if active_pct is None or active_pct < min_active_session_pct:
            reasons.append("ACTIVE_SESSION_PCT_BELOW_MINIMUM")
        if stale_days is None or stale_days < 0 or stale_days > max_stale_days:
            reasons.append("LATEST_CANDLE_STALE_OR_INVALID")
        if p25 is None or p25 < min_p25_turnover:
            reasons.append("P25_TURNOVER_BELOW_SCAN_FLOOR")

        is_equity = instrument_class in EQUITY_CLASSES and board == "TQBR"
        scan_eligible = is_equity and not reasons
        core = bool(scan_eligible and p25 is not None and p25 >= core_p25_turnover
                    and coverage is not None and coverage >= 99.999
                    and stale_days == 0)
        orderbook_candidate = bool(
            core and high_risk == "N" and qualified == "N" and lot is not None and lot > 0
        )

        if instrument_class not in EQUITY_CLASSES:
            tier = "NON_EQUITY_OR_UNRESOLVED"
        elif not is_equity or high_risk != "N" or qualified != "N" or master_status != "MATCHED_PRIMARY_BOARD":
            tier = "REVIEW_REQUIRED"
        elif not data_present or coverage is None or coverage < min_coverage_pct or stale_days is None or stale_days > max_stale_days:
            tier = "DATA_BUILD_REQUIRED"
        elif scan_eligible and p25 is not None and p25 >= core_p25_turnover:
            tier = "CORE_LIQUIDITY"
        elif scan_eligible:
            tier = "EXPANDED_LIQUIDITY"
        else:
            tier = "RESEARCH_ONLY_BELOW_LIQUIDITY_FLOOR"

        base.append({
            "secid": secid,
            "shortname": clean(u.get("shortname") or m.get("shortname")),
            "security_name": clean(u.get("security_name") or m.get("issuer_title")),
            "isin": clean(u.get("isin") or m.get("isin")),
            "instrument_class": instrument_class,
            "universe_bucket": clean(u.get("universe_bucket")),
            "primary_boardid": board,
            "listing_level": listing_level,
            "lot_size": lot,
            "high_risk_flag": high_risk,
            "qualified_investor_flag": qualified,
            "master_join_status": master_status,
            "type_crosscheck_status": type_status,
            "liquidity_data_present": data_present,
            "data_status": data_status,
            "activity_status": activity_status,
            "coverage_pct": coverage,
            "active_session_pct": active_pct,
            "calendar_session_count": number(l.get("calendar_session_count")),
            "candle_count": number(l.get("candle_count")),
            "latest_candle_date": latest_date,
            "latest_candle_age_days": stale_days,
            "p25_turnover_rub": p25,
            "median_session_turnover_rub": median_session,
            "median_active_turnover_rub": median_active,
            "latest_turnover_rub": latest_turnover,
            "orderbook_preselected": secid in ob_symbols,
            "universe_tier": tier,
            "signal_scan_eligible": scan_eligible,
            "orderbook_subscription_candidate": orderbook_candidate,
            "eligibility_reasons": "|".join(reasons),
            "strategy_eligibility": "NOT_APPROVED",
        })

    # Relative liquidity score: ranks across the discovered universe, not a fixed ticker list.
    features = [
        ("p25_turnover_rub", 0.50, True),
        ("median_active_turnover_rub", 0.20, True),
        ("active_session_pct", 0.20, True),
        ("coverage_pct", 0.10, True),
    ]
    component_ranks: dict[str, list[float | None]] = {}
    for name, _, log_transform in features:
        vals = []
        for row in base:
            v = row.get(name)
            if isinstance(v, (int, float)) and math.isfinite(float(v)):
                vals.append(math.log1p(max(0.0, float(v))) if log_transform else float(v))
            else:
                vals.append(None)
        component_ranks[name] = percentile_ranks(vals)

    for i, row in enumerate(base):
        weighted = 0.0
        total_w = 0.0
        for name, weight, _ in features:
            r = component_ranks[name][i]
            if r is not None:
                weighted += float(r) * weight
                total_w += weight
        row["liquidity_score"] = round(100.0 * weighted / total_w, 4) if total_w else None

    all_equities = [r for r in base if r["instrument_class"] in EQUITY_CLASSES and r["primary_boardid"] == "TQBR"]
    all_equities.sort(key=lambda r: (r["liquidity_score"] is None, -(r["liquidity_score"] or 0), r["secid"]))
    for rank, row in enumerate(all_equities, 1):
        row["rank_all_equities"] = rank
    scan = [r for r in base if r["signal_scan_eligible"]]
    scan.sort(key=lambda r: (r["liquidity_score"] is None, -(r["liquidity_score"] or 0), r["secid"]))
    for rank, row in enumerate(scan, 1):
        row["rank_scan_eligible"] = rank
    return base


def run(args: argparse.Namespace) -> dict[str, Any]:
    paths = {
        "universe": Path(args.universe),
        "instrument_master": Path(args.instrument_master),
        "liquidity": Path(args.liquidity),
    }
    if args.orderbook_watchlist:
        paths["orderbook_watchlist"] = Path(args.orderbook_watchlist)
    for p in paths.values():
        if not p.exists():
            raise FileNotFoundError(f"Input file not found: {p}")
    universe = read_csv(paths["universe"])
    master = read_csv(paths["instrument_master"])
    liquidity = read_csv(paths["liquidity"])
    watchlist = read_csv(paths["orderbook_watchlist"]) if args.orderbook_watchlist else []
    available_dates = [d for d in (parse_date(r.get("latest_candle_date", "")) for r in liquidity) if d is not None]
    as_of = date.fromisoformat(args.as_of_date) if args.as_of_date else (max(available_dates) if available_dates else date.today())
    rows = build_rows(
        universe, master, liquidity, watchlist, as_of=as_of,
        min_p25_turnover=args.min_p25_turnover_rub,
        core_p25_turnover=args.core_p25_turnover_rub,
        min_coverage_pct=args.min_coverage_pct,
        min_active_session_pct=args.min_active_session_pct,
        max_stale_days=args.max_stale_days,
    )
    outdir = Path(args.output_dir)
    outdir.mkdir(parents=True, exist_ok=True)
    all_path = outdir / "alpha_moex_universe_rank_v03.csv"
    scan_path = outdir / "alpha_moex_signal_scan_watchlist_v03.csv"
    book_path = outdir / "alpha_moex_orderbook_subscription_candidates_v03.csv"
    with all_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=OUT_FIELDS, delimiter=";", extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow({k: "" if row.get(k) is None else row.get(k) for k in OUT_FIELDS})
    scan_eligible_count = sum(1 for r in rows if r["signal_scan_eligible"])
    scan_rows = sorted([r for r in rows if r["signal_scan_eligible"]],
                       key=lambda r: (r["rank_scan_eligible"] or 10**9, r["secid"]))
    if args.max_watchlist > 0:
        scan_rows = scan_rows[:args.max_watchlist]
    with scan_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=OUT_FIELDS, delimiter=";", extrasaction="ignore")
        w.writeheader()
        for row in scan_rows:
            w.writerow({k: "" if row.get(k) is None else row.get(k) for k in OUT_FIELDS})
    books = sorted([r for r in rows if r["orderbook_subscription_candidate"]],
                   key=lambda r: (r["rank_scan_eligible"] or 10**9, r["secid"]))
    with book_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=OUT_FIELDS, delimiter=";", extrasaction="ignore")
        w.writeheader()
        for row in books:
            w.writerow({k: "" if row.get(k) is None else row.get(k) for k in OUT_FIELDS})

    tiers = Counter(r["universe_tier"] for r in rows)
    meta = {
        "version": VERSION,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "as_of_date": as_of.isoformat(),
        "source_rows": {"market_universe": len(universe), "instrument_master": len(master), "liquidity": len(liquidity)},
        "discovered_instruments": len(rows),
        "distinct_secids": len({r["secid"] for r in rows}),
        "equity_tqbr_count": sum(1 for r in rows if r["instrument_class"] in EQUITY_CLASSES and r["primary_boardid"] == "TQBR"),
        "signal_scan_eligible_count": scan_eligible_count,
        "signal_scan_watchlist_output_count": len(scan_rows),
        "orderbook_subscription_candidate_count": len(books),
        "orderbook_preselected_count": sum(1 for r in rows if r["orderbook_preselected"]),
        "tier_counts": dict(tiers),
        "thresholds": {
            "min_p25_turnover_rub": args.min_p25_turnover_rub,
            "core_p25_turnover_rub": args.core_p25_turnover_rub,
            "min_coverage_pct": args.min_coverage_pct,
            "min_active_session_pct": args.min_active_session_pct,
            "max_stale_days": args.max_stale_days,
            "max_watchlist": args.max_watchlist,
        },
        "input_sha256": {k: sha256(p) for k, p in paths.items()},
        "outputs": [all_path.name, scan_path.name, book_path.name],
        "safety": {"strategy_approval": False, "quik_connection": False, "orders_sent": False, "network_access": False},
    }
    (outdir / "alpha_moex_universe_rank_v03_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("MOEX DYNAMIC UNIVERSE RANK v0.3 COMPLETED")
    print(f"Discovered SECIDs: {meta['discovered_instruments']}; unique: {meta['distinct_secids']}")
    print(f"Common/preferred TQBR candidates: {meta['equity_tqbr_count']}")
    print(f"Scan eligible: {meta['signal_scan_eligible_count']}; orderbook candidates: {meta['orderbook_subscription_candidate_count']}")
    print(f"Tiers: {json.dumps(meta['tier_counts'], ensure_ascii=False)}")
    print(f"Inputs unchanged: True (read-only)")
    print(f"Output: {outdir}")
    return meta


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--universe", required=True)
    p.add_argument("--instrument-master", required=True)
    p.add_argument("--liquidity", required=True)
    p.add_argument("--orderbook-watchlist", default="")
    p.add_argument("--output-dir", required=True)
    p.add_argument("--as-of-date", default="")
    p.add_argument("--min-p25-turnover-rub", type=float, default=DEFAULT_MIN_P25)
    p.add_argument("--core-p25-turnover-rub", type=float, default=DEFAULT_CORE_P25)
    p.add_argument("--min-coverage-pct", type=float, default=95.0)
    p.add_argument("--min-active-session-pct", type=float, default=80.0)
    p.add_argument("--max-stale-days", type=int, default=3)
    p.add_argument("--max-watchlist", type=int, default=0, help="0 = keep all scan-eligible shares")
    args = p.parse_args()
    try:
        run(args)
        return 0
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
