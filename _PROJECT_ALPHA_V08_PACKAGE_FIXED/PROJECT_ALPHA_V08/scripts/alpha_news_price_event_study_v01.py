#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PROJECT ALPHA — news-to-price event study v0.1.

Read-only event study. It does not infer news sentiment or causal impact.
News timestamps are converted to Europe/Moscow; naive M5 timestamps are
interpreted as Europe/Moscow (matching the project's QUIK time series).
Only complete M5 bars are eligible. Entry uses the OPEN of the first complete
bar whose start timestamp is >= publication time, avoiding use of a bar that
started before the news arrived.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

VERSION = "0.1"
TZ = timezone(timedelta(hours=3), name="Europe/Moscow")
HORIZONS = (1, 3, 6, 12, 24)  # bars: 5, 15, 30, 60, 120 minutes
MARKET_WIDE_CATEGORIES = {"MACROECONOMIC_STATISTICS", "CENTRAL_BANK"}

REACTION_FIELDS = [
    "event_id", "published_at_utc", "published_at_moscow", "entry_datetime_moscow",
    "entry_delay_minutes", "symbol", "event_kind", "event_category", "classification_status",
    "operational_relevance", "risk_state", "severity", "classification_confidence",
    "duplicate_count", "title", "source", "horizon_bars", "horizon_nominal_minutes",
    "exit_datetime_moscow", "horizon_actual_minutes", "cross_session", "entry_price",
    "exit_price", "raw_return_pct", "peer_median_return_pct", "peer_relative_return_pct",
    "peer_count", "entry_volume", "prior_20_median_volume", "volume_ratio_20",
    "pre_event_30m_return_pct", "outcome_status",
]

AUDIT_FIELDS = [
    "event_id", "published_at", "event_category", "classified_scope", "classified_symbols",
    "event_kind", "symbol", "mapping_status", "mapping_reason", "m5_bar_count",
]

SUMMARY_FIELDS = [
    "event_kind", "event_category", "symbol", "horizon_bars", "horizon_nominal_minutes",
    "n_events", "mean_raw_return_pct", "median_raw_return_pct", "median_peer_relative_return_pct",
    "mean_peer_relative_return_pct", "positive_peer_relative_pct", "mean_abs_peer_relative_pct",
    "median_volume_ratio_20", "cross_session_count",
]

CORR_FIELDS = ["horizon_bars", "event_kind", "feature", "target", "n_unique_events", "spearman_rho", "interpretation_limit"]


def txt(v: Any) -> str:
    return str(v or "").strip()


def num(v: Any) -> float | None:
    s = txt(v).replace(" ", "").replace(",", ".")
    if not s or s.lower() in {"nan", "none", "null", "-"}:
        return None
    try:
        x = float(s)
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Input not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f, delimiter=";")
        if not r.fieldnames:
            raise ValueError(f"Missing CSV header: {path}")
        return list(r)


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, delimiter=";", extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow({k: "" if row.get(k) is None else row.get(k) for k in fields})


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def parse_news_time(value: str) -> datetime:
    s = txt(value)
    if not s:
        raise ValueError("empty published_at")
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"published_at has no timezone offset: {s}")
    return dt.astimezone(TZ)


def parse_m5_time(value: str) -> datetime:
    dt = datetime.fromisoformat(txt(value))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ)


def split_symbols(value: str) -> list[str]:
    raw = txt(value)
    if not raw:
        return []
    for sep in [",", ";", "/", " "]:
        raw = raw.replace(sep, "|")
    out: list[str] = []
    seen: set[str] = set()
    for item in raw.split("|"):
        s = item.strip().upper()
        if s and s not in seen and len(s) <= 20 and s.replace("_", "").replace("-", "").isalnum():
            out.append(s)
            seen.add(s)
    return out


def load_m5_dir(m5_dir: Path, session_overlay_path: Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    if not m5_dir.exists() or not m5_dir.is_dir():
        raise FileNotFoundError(f"M5 directory not found: {m5_dir}")
    paths = sorted(m5_dir.glob("*_m5.csv"))
    if not paths:
        raise FileNotFoundError(f"No *_m5.csv files found in: {m5_dir}")
    overlay_rows = read_csv(session_overlay_path)
    required_overlay = {"symbol", "datetime", "decision_eligible", "quality_flag", "session_phase"}
    if not overlay_rows or not required_overlay.issubset(set(overlay_rows[0])):
        missing = sorted(required_overlay - set(overlay_rows[0] if overlay_rows else []))
        raise ValueError(f"Session overlay missing required columns: {missing}")
    overlay_by_key: dict[tuple[str, str], dict[str, str]] = {}
    for row in overlay_rows:
        key = (txt(row.get("symbol")).upper(), txt(row.get("datetime")))
        if not all(key):
            raise ValueError("Empty symbol/datetime in session overlay")
        if key in overlay_by_key:
            raise ValueError(f"Duplicate session overlay key: {key}")
        overlay_by_key[key] = row

    result: dict[str, list[dict[str, Any]]] = {}
    stats: dict[str, Any] = {"session_overlay_rows": len(overlay_rows), "symbols": {}}
    overlay_keys_seen: set[tuple[str, str]] = set()
    for path in paths:
        rows = read_csv(path)
        bars: list[dict[str, Any]] = []
        complete_count = 0
        eligible_count = 0
        for row in rows:
            try:
                dt = parse_m5_time(row.get("datetime", ""))
            except ValueError:
                continue
            symbol = path.name[:-7].upper()  # remove _m5.csv
            overlay_key = (symbol, dt.strftime("%Y-%m-%d %H:%M:%S"))
            overlay = overlay_by_key.get(overlay_key)
            if overlay is None:
                raise ValueError(f"Session overlay row missing for {symbol} {overlay_key[1]}")
            overlay_keys_seen.add(overlay_key)
            is_complete = txt(row.get("bar_quality")).upper() == "COMPLETE_M1_5_OF_5"
            if is_complete:
                complete_count += 1
            if not is_complete or txt(overlay.get("decision_eligible")).upper() != "Y" or txt(overlay.get("quality_flag")).upper() != "COMPLETE_CONTINUOUS_BAR":
                continue
            op, close, volume = num(row.get("open")), num(row.get("close")), num(row.get("volume"))
            if op is None or close is None or op <= 0 or close <= 0:
                continue
            bars.append({"dt": dt, "open": op, "close": close, "volume": volume or 0.0})
        bars.sort(key=lambda x: x["dt"])
        if len({b["dt"] for b in bars}) != len(bars):
            raise ValueError(f"Duplicate eligible M5 timestamps in {path.name}")
        if bars:
            result[path.name[:-7].upper()] = bars
        stats["symbols"][path.name[:-7].upper()] = {
            "source_m5_rows": len(rows),
            "complete_m5_rows": complete_count,
            "decision_eligible_continuous_rows": len(bars),
            "excluded_from_event_study": len(rows) - len(bars),
        }
    unexpected_overlay_keys = sorted(k for k in overlay_by_key if k[0] in result and k not in overlay_keys_seen)
    if unexpected_overlay_keys:
        raise ValueError(f"Session overlay contains rows without matching source M5 bars; first keys: {unexpected_overlay_keys[:5]}")
    if not result:
        raise ValueError("No session-eligible complete M5 bars found")
    return result, stats


def is_market_wide_event(news_row: dict[str, str], category: str) -> bool:
    """Conservative gate; unresolved exchange halts/regulatory notices are not market-wide."""
    reason = txt(news_row.get("classification_reason")).upper()
    title = txt(news_row.get("title")).lower()
    status = txt(news_row.get("classification_status")).upper()
    if status not in {"CLASSIFIED", "REVIEW"}:
        return False
    if category == "MACROECONOMIC_STATISTICS":
        return "MACRO_STATISTICS_TERM_OR_STEM" in reason
    if category == "CENTRAL_BANK":
        # Only a concrete Central Bank decision/announcement is a broad event.
        # Articles explaining how to trade rate futures are not policy events.
        return "CENTRAL_BANK_POLICY_DECISION" in reason and title.startswith("банк россии принял")
    # MARKET_SHOCK and REGULATORY often refer to a single halted security or
    # a narrow regulatory action. Without a confirmed issuer/scope, do not
    # fan such an item out to every stock.
    return False


def average_rank(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and values[order[j]] == values[order[i]]:
            j += 1
        r = (i + j - 1) / 2.0 + 1.0
        for k in range(i, j):
            ranks[order[k]] = r
        i = j
    return ranks


def spearman(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    rx, ry = average_rank(xs), average_rank(ys)
    mx, my = statistics.mean(rx), statistics.mean(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    if vx <= 0 or vy <= 0:
        return None
    return cov / math.sqrt(vx * vy)


def median_or_none(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def mean_or_none(values: list[float]) -> float | None:
    return statistics.mean(values) if values else None


def build_event_rows(news_rows: list[dict[str, str]], bars_by_symbol: dict[str, list[dict[str, Any]]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    reactions: list[dict[str, Any]] = []
    audit: list[dict[str, Any]] = []
    bar_times = {s: [b["dt"] for b in bars] for s, bars in bars_by_symbol.items()}
    bar_maps = {s: {b["dt"]: i for i, b in enumerate(bars)} for s, bars in bars_by_symbol.items()}

    seen_event_ids: set[str] = set()
    for n in news_rows:
        event_id = txt(n.get("event_id"))
        if not event_id or event_id in seen_event_ids:
            continue
        seen_event_ids.add(event_id)
        category = txt(n.get("classified_category")).upper() or txt(n.get("category")).upper() or "UNKNOWN"
        scope = txt(n.get("classified_scope")).upper()
        symbols = split_symbols(n.get("classified_symbols") or n.get("affected_symbols", ""))
        try:
            published = parse_news_time(n.get("published_at", ""))
        except ValueError:
            audit.append({
                "event_id": event_id, "published_at": txt(n.get("published_at")),
                "event_category": category, "classified_scope": scope,
                "classified_symbols": "|".join(symbols), "event_kind": "UNMAPPED", "symbol": "",
                "mapping_status": "INVALID_TIMESTAMP", "mapping_reason": "PUBLISHED_AT_MISSING_OR_TIMEZONE_NAIVE",
                "m5_bar_count": 0,
            })
            continue

        if scope == "SYMBOL" and symbols:
            event_kind = "SYMBOL_SPECIFIC"
            targets = symbols
            reason = "EXPLICIT_CLASSIFIED_SYMBOL"
        elif scope != "SYMBOL" and is_market_wide_event(n, category):
            event_kind = "MARKET_WIDE_PROXY"
            targets = sorted(bars_by_symbol)
            reason = "APPROVED_MARKET_WIDE_CATEGORY_NO_SYMBOL_MAPPING"
        else:
            audit.append({
                "event_id": event_id, "published_at": txt(n.get("published_at")),
                "event_category": category, "classified_scope": scope,
                "classified_symbols": "|".join(symbols), "event_kind": "UNMAPPED", "symbol": "",
                "mapping_status": "NOT_MAPPED", "mapping_reason": "NO_EXPLICIT_SYMBOL_OR_APPROVED_MARKET_CATEGORY",
                "m5_bar_count": 0,
            })
            continue

        for symbol in targets:
            if symbol not in bars_by_symbol:
                audit.append({
                    "event_id": event_id, "published_at": txt(n.get("published_at")),
                    "event_category": category, "classified_scope": scope,
                    "classified_symbols": "|".join(symbols), "event_kind": event_kind, "symbol": symbol,
                    "mapping_status": "NO_M5_HISTORY", "mapping_reason": reason,
                    "m5_bar_count": 0,
                })
                continue
            bars = bars_by_symbol[symbol]
            times = bar_times[symbol]
            entry_idx = bisect.bisect_left(times, published)
            if entry_idx >= len(bars):
                audit.append({
                    "event_id": event_id, "published_at": txt(n.get("published_at")),
                    "event_category": category, "classified_scope": scope,
                    "classified_symbols": "|".join(symbols), "event_kind": event_kind, "symbol": symbol,
                    "mapping_status": "NO_FORWARD_BAR", "mapping_reason": "NO_COMPLETE_BAR_AFTER_PUBLICATION",
                    "m5_bar_count": len(bars),
                })
                continue
            entry = bars[entry_idx]
            delay = (entry["dt"] - published).total_seconds() / 60.0
            prior_start_idx = entry_idx - 6
            prior_end_idx = entry_idx - 1
            pre_ret = None
            if prior_start_idx >= 0 and prior_end_idx >= 0:
                p0, p1 = bars[prior_start_idx], bars[prior_end_idx]
                if p0["dt"].date() == p1["dt"].date():
                    pre_ret = (p1["close"] / p0["open"] - 1.0) * 100.0

            prior_volumes = [b["volume"] for b in bars[max(0, entry_idx - 20):entry_idx] if b["volume"] > 0]
            prior_med_vol = median_or_none(prior_volumes) if len(prior_volumes) >= 5 else None
            volume_ratio = entry["volume"] / prior_med_vol if prior_med_vol and prior_med_vol > 0 else None

            audit.append({
                "event_id": event_id, "published_at": txt(n.get("published_at")),
                "event_category": category, "classified_scope": scope,
                "classified_symbols": "|".join(symbols), "event_kind": event_kind, "symbol": symbol,
                "mapping_status": "MAPPED_TO_M5", "mapping_reason": reason,
                "m5_bar_count": len(bars),
            })

            for h in HORIZONS:
                exit_idx = entry_idx + h - 1
                if exit_idx >= len(bars):
                    reactions.append(_empty_reaction(n, published, symbol, event_kind, h, entry, delay,
                                                      prior_med_vol, volume_ratio, pre_ret, "INSUFFICIENT_FORWARD_BARS"))
                    continue
                exit_bar = bars[exit_idx]
                raw_ret = (exit_bar["close"] / entry["open"] - 1.0) * 100.0
                actual_minutes = (exit_bar["dt"] - entry["dt"]).total_seconds() / 60.0 + 5.0
                cross_session = exit_bar["dt"].date() != entry["dt"].date()

                peer_returns: list[float] = []
                for peer, peer_bars in bars_by_symbol.items():
                    if peer == symbol:
                        continue
                    peer_start_idx = bar_maps[peer].get(entry["dt"])
                    peer_end_idx = bar_maps[peer].get(exit_bar["dt"])
                    if peer_start_idx is None or peer_end_idx is None or peer_end_idx < peer_start_idx:
                        continue
                    peer_ret = (peer_bars[peer_end_idx]["close"] / peer_bars[peer_start_idx]["open"] - 1.0) * 100.0
                    peer_returns.append(peer_ret)
                peer_median = median_or_none(peer_returns) if len(peer_returns) >= 2 else None
                peer_relative = raw_ret - peer_median if peer_median is not None else None
                reactions.append({
                    **_event_metadata(n, published, symbol, event_kind, h, entry, delay, prior_med_vol, volume_ratio, pre_ret),
                    "exit_datetime_moscow": exit_bar["dt"].isoformat(),
                    "horizon_actual_minutes": round(actual_minutes, 3),
                    "cross_session": cross_session,
                    "entry_price": entry["open"], "exit_price": exit_bar["close"],
                    "raw_return_pct": round(raw_ret, 8),
                    "peer_median_return_pct": round(peer_median, 8) if peer_median is not None else None,
                    "peer_relative_return_pct": round(peer_relative, 8) if peer_relative is not None else None,
                    "peer_count": len(peer_returns), "entry_volume": entry["volume"],
                    "outcome_status": "OK" if peer_relative is not None else "OK_NO_PEER_BENCHMARK",
                })
    return reactions, audit


def _event_metadata(n: dict[str, str], published: datetime, symbol: str, event_kind: str,
                    h: int, entry: dict[str, Any], delay: float, prior_med_vol: float | None,
                    volume_ratio: float | None, pre_ret: float | None) -> dict[str, Any]:
    return {
        "event_id": txt(n.get("event_id")), "published_at_utc": txt(n.get("published_at")),
        "published_at_moscow": published.isoformat(), "entry_datetime_moscow": entry["dt"].isoformat(),
        "entry_delay_minutes": round(delay, 3), "symbol": symbol, "event_kind": event_kind,
        "event_category": txt(n.get("classified_category") or n.get("category")).upper(),
        "classification_status": txt(n.get("classification_status")),
        "operational_relevance": txt(n.get("operational_relevance")),
        "risk_state": txt(n.get("risk_state")), "severity": num(n.get("preliminary_severity") or n.get("severity")),
        "classification_confidence": num(n.get("classification_confidence") or n.get("confidence")),
        "duplicate_count": num(n.get("duplicate_count")), "title": txt(n.get("title")),
        "source": txt(n.get("source")), "horizon_bars": h, "horizon_nominal_minutes": h * 5,
        "prior_20_median_volume": prior_med_vol, "volume_ratio_20": round(volume_ratio, 6) if volume_ratio is not None else None,
        "pre_event_30m_return_pct": round(pre_ret, 8) if pre_ret is not None else None,
    }


def _empty_reaction(n: dict[str, str], published: datetime, symbol: str, event_kind: str,
                    h: int, entry: dict[str, Any], delay: float, prior_med_vol: float | None,
                    volume_ratio: float | None, pre_ret: float | None, status: str) -> dict[str, Any]:
    return {
        **_event_metadata(n, published, symbol, event_kind, h, entry, delay, prior_med_vol, volume_ratio, pre_ret),
        "exit_datetime_moscow": "", "horizon_actual_minutes": None, "cross_session": None,
        "entry_price": entry["open"], "exit_price": None, "raw_return_pct": None,
        "peer_median_return_pct": None, "peer_relative_return_pct": None, "peer_count": 0,
        "entry_volume": entry["volume"], "outcome_status": status,
    }


def build_summary(reactions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for r in reactions:
        if r.get("outcome_status") not in {"OK", "OK_NO_PEER_BENCHMARK"} or r.get("raw_return_pct") is None:
            continue
        key = (r["event_kind"], r["event_category"], r["symbol"], r["horizon_bars"])
        groups[key].append(r)
    out: list[dict[str, Any]] = []
    for (kind, category, symbol, h), rows in sorted(groups.items()):
        raw = [float(r["raw_return_pct"]) for r in rows]
        relative = [float(r["peer_relative_return_pct"]) for r in rows if r.get("peer_relative_return_pct") is not None]
        vr = [float(r["volume_ratio_20"]) for r in rows if r.get("volume_ratio_20") is not None]
        out.append({
            "event_kind": kind, "event_category": category, "symbol": symbol,
            "horizon_bars": h, "horizon_nominal_minutes": h * 5, "n_events": len(rows),
            "mean_raw_return_pct": round(statistics.mean(raw), 8),
            "median_raw_return_pct": round(statistics.median(raw), 8),
            "median_peer_relative_return_pct": round(statistics.median(relative), 8) if relative else None,
            "mean_peer_relative_return_pct": round(statistics.mean(relative), 8) if relative else None,
            "positive_peer_relative_pct": round(sum(x > 0 for x in relative) / len(relative) * 100, 4) if relative else None,
            "mean_abs_peer_relative_pct": round(statistics.mean(abs(x) for x in relative), 8) if relative else None,
            "median_volume_ratio_20": round(statistics.median(vr), 6) if vr else None,
            "cross_session_count": sum(bool(r.get("cross_session")) for r in rows),
        })
    return out


def build_correlations(reactions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # One observation per event_id. For a market-wide release that maps to
    # several stocks, first aggregate stock reactions to a within-event median
    # so that the same release is never counted five times as independent news.
    selected = [r for r in reactions if r.get("horizon_bars") == 6
                and r.get("outcome_status") in {"OK", "OK_NO_PEER_BENCHMARK"}
                and r.get("peer_relative_return_pct") is not None]
    by_event: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in selected:
        by_event[(txt(r.get("event_kind")), txt(r.get("event_id")))].append(r)

    event_obs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (kind, event_id), rows in by_event.items():
        feature_values = {}
        for feature in ["severity", "classification_confidence", "duplicate_count"]:
            vals = [num(r.get(feature)) for r in rows]
            vals = [v for v in vals if v is not None]
            feature_values[feature] = statistics.median(vals) if vals else None
        signed = [float(r["peer_relative_return_pct"]) for r in rows]
        abs_vals = [abs(x) for x in signed]
        event_obs[kind].append({
            "event_id": event_id,
            **feature_values,
            "abs_peer_relative": statistics.median(abs_vals),
            "signed_peer_relative": statistics.median(signed),
        })

    out: list[dict[str, Any]] = []
    for kind in ["ALL", "MARKET_WIDE_PROXY", "SYMBOL_SPECIFIC"]:
        if kind == "ALL":
            obs = [x for group in event_obs.values() for x in group]
        else:
            obs = event_obs.get(kind, [])
        for feature in ["severity", "classification_confidence", "duplicate_count"]:
            for target in ["abs_peer_relative", "signed_peer_relative"]:
                pairs = [(num(r.get(feature)), float(r[target])) for r in obs if num(r.get(feature)) is not None]
                rho = spearman([x for x, _ in pairs], [y for _, y in pairs]) if pairs else None
                out.append({
                    "horizon_bars": 6, "event_kind": kind, "feature": feature,
                    "target": "ABS_PEER_RELATIVE_RETURN_PCT" if target == "abs_peer_relative" else "SIGNED_PEER_RELATIVE_RETURN_PCT",
                    "n_unique_events": len(pairs),
                    "spearman_rho": round(rho, 6) if rho is not None else None,
                    "interpretation_limit": "DESCRIPTIVE_ONLY; one row per event_id; dependence across event dates remains; no causality or sentiment inference",
                })
    return out


def run(args: argparse.Namespace) -> dict[str, Any]:
    news_path = Path(args.news)
    m5_dir = Path(args.m5_dir)
    outdir = Path(args.output_dir)
    news = read_csv(news_path)
    overlay_path = Path(args.session_overlay)
    bars, m5_load_stats = load_m5_dir(m5_dir, overlay_path)
    reactions, audit = build_event_rows(news, bars)
    summary = build_summary(reactions)
    correlations = build_correlations(reactions)
    outdir.mkdir(parents=True, exist_ok=True)
    outputs = {
        "reactions": outdir / "alpha_news_price_event_reactions_v01.csv",
        "summary": outdir / "alpha_news_price_event_summary_v01.csv",
        "mapping_audit": outdir / "alpha_news_price_event_mapping_audit_v01.csv",
        "correlations": outdir / "alpha_news_price_event_correlations_v01.csv",
    }
    write_csv(outputs["reactions"], reactions, REACTION_FIELDS)
    write_csv(outputs["summary"], summary, SUMMARY_FIELDS)
    write_csv(outputs["mapping_audit"], audit, AUDIT_FIELDS)
    write_csv(outputs["correlations"], correlations, CORR_FIELDS)

    mapped = sum(1 for r in audit if r["mapping_status"] == "MAPPED_TO_M5")
    no_m5 = sum(1 for r in audit if r["mapping_status"] == "NO_M5_HISTORY")
    no_forward = sum(1 for r in audit if r["mapping_status"] == "NO_FORWARD_BAR")
    not_mapped = sum(1 for r in audit if r["mapping_status"] == "NOT_MAPPED")
    meta = {
        "version": VERSION,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "news_input": str(news_path), "news_sha256": sha256(news_path),
        "m5_dir": str(m5_dir),
        "session_overlay": str(overlay_path),
        "session_overlay_sha256": sha256(overlay_path),
        "m5_symbols_loaded": sorted(bars),
        "m5_decision_eligible_continuous_bars": {s: len(b) for s, b in bars.items()},
        "m5_load_audit": m5_load_stats,
        "news_rows": len(news), "unique_event_ids": len({txt(n.get("event_id")) for n in news if txt(n.get("event_id"))}),
        "mapping_audit_rows": len(audit), "mapped_event_symbol_pairs": mapped,
        "symbols_without_m5": no_m5, "events_without_forward_bar": no_forward,
        "not_mapped_events": not_mapped, "reaction_rows": len(reactions),
        "valid_reaction_rows": sum(1 for r in reactions if r.get("raw_return_pct") is not None),
        "event_categories_market_wide": sorted(MARKET_WIDE_CATEGORIES),
        "market_wide_gate": "MACRO_STATISTICS_TERM_OR_STEM; CENTRAL_BANK_POLICY_DECISION plus headline prefix “Банк России принял”; unresolved MARKET_SHOCK and REGULATORY notices are not broadcast to all stocks",
        "horizons_bars": list(HORIZONS),
        "time_rules": {
            "news_timestamp": "parse aware ISO-8601 offset then convert to Europe/Moscow",
            "m5_timestamp": "naive timestamps interpreted as Europe/Moscow",
            "entry": "OPEN of first complete M5 bar whose start is >= published_at",
            "peer_benchmark": "median return of other loaded symbols at exact same entry/exit timestamps; requires >=2 peers",
        },
        "sentiment_polarity_available": False,
        "causal_claim": False,
        "input_modified": False,
        "orders_sent": False,
        "outputs": [p.name for p in outputs.values()],
    }
    (outdir / "alpha_news_price_event_meta_v01.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("NEWS-TO-PRICE EVENT STUDY v0.1 COMPLETED")
    print(f"News rows: {len(news)}; M5 symbols: {len(bars)} ({', '.join(sorted(bars))})")
    print(f"Mapped event-symbol pairs: {mapped}; no M5 history: {no_m5}; no forward bar: {no_forward}; not mapped: {not_mapped}")
    print(f"Valid reaction rows: {meta['valid_reaction_rows']}/{len(reactions)}")
    print("Sentiment polarity available: False; causal claim: False")
    print(f"News input unchanged: True")
    print(f"Output: {outdir}")
    return meta


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--news", required=True)
    p.add_argument("--m5-dir", required=True)
    p.add_argument("--session-overlay", required=True, help="Session-Aware v0.2 overlay CSV; only decision_eligible continuous bars are used")
    p.add_argument("--output-dir", required=True)
    args = p.parse_args()
    try:
        run(args)
        return 0
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
