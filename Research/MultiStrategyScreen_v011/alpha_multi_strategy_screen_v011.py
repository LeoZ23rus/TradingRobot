#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PROJECT ALPHA — Multi-Strategy Screening v0.1.1
Offline event-study screen for Mean Reversion, Time-Series Trend, Opening Range.
No network, no QUIK connection, no order submission.

Important:
- This is a research screen, NOT a portfolio backtest or trade approval.
- Signals are evaluated on bar close; entry is the next contiguous 5-minute bar OPEN.
- Each instrument/session is kept separate; no forward-fill and no overnight holds.
- Cost scenarios are fixed round-trip proxies; spread/impact/partial-fill modeling is not included.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

VERSION = "0.1.1"
COST_BPS = [5.0, 15.0, 30.0, 60.0, 66.0, 76.0]
MAIN_TOKEN = "MAIN"
BAR_MINUTES = 5

DATASET_SPECS = [
    {
        "dataset_id": "YEAR_5_SYMBOL_SESSION_AWARE",
        "relative_path": Path("alpha_multistock_history_v01") / "20251122_20261121" / "coverage_audit_v01" /
                         "session_indicators_v02" / "alpha_multistock_session_indicators_v02.csv",
        "kind": "session_v02",
    },
    {
        "dataset_id": "CORE39_RECENT_STRICT",
        "relative_path": Path("alpha_multistock_history_v01") / "20260825_20261122" / "core39_indicators_engine_v08" /
                         "core39_m5_indicators_observed_and_strict_v08.csv",
        "kind": "core39_v08",
    },
]

REGISTRY = {
    "version": VERSION,
    "mode": "OFFLINE_EVENT_STUDY_SCREEN_ONLY",
    "execution": {
        "signal": "bar close",
        "entry": "next exact contiguous 5-minute bar OPEN",
        "exit": "CLOSE of the H-th holding bar",
        "overnight": False,
        "same_symbol_overlapping_events": False,
        "synthetic_bars": False,
        "forward_fill": False,
    },
    "families": [
        {"id": "MR_Z20_1P5_H6", "family": "MEAN_REVERSION", "rule": "close below rolling 20-bar mean by at least 1.5 rolling standard deviations; long-only", "horizon_bars": 6},
        {"id": "MR_Z20_2P0_H12", "family": "MEAN_REVERSION", "rule": "close below rolling 20-bar mean by at least 2.0 rolling standard deviations; long-only", "horizon_bars": 12},
        {"id": "MR_Z40_2P0_H12", "family": "MEAN_REVERSION", "rule": "close below rolling 40-bar mean by at least 2.0 rolling standard deviations; long-only", "horizon_bars": 12},
        {"id": "TREND_EMA_MOM_H12", "family": "TIME_SERIES_TREND", "rule": "close > EMA20, EMA20 > EMA50, Momentum10 > 0", "horizon_bars": 12},
        {"id": "TREND_EMA_MOM_H24", "family": "TIME_SERIES_TREND", "rule": "close > EMA20, EMA20 > EMA50, Momentum10 > 0", "horizon_bars": 24},
        {"id": "OPEN_RANGE_6_H12", "family": "OPENING_RANGE", "rule": "after first six eligible main-session bars, first close above their high", "horizon_bars": 12},
        {"id": "OPEN_RANGE_6_H24", "family": "OPENING_RANGE", "rule": "after first six eligible main-session bars, first close above their high", "horizon_bars": 24},
    ],
    "cost_scenarios_round_trip_bps": COST_BPS,
    "limitations": [
        "Fixed bps costs are scenario proxies, not verified account charges.",
        "No bid/ask replay, slippage, market impact, partial fills, latency, queue priority, or capacity model.",
        "No cash/portfolio allocation simulation; event returns cannot be summed as portfolio PnL.",
        "Opening range uses first six available eligible main-session bars, not a separately reconstructed auction/opening print.",
        "Only long signals are screened in this version.",
        "The two datasets have different universes and date coverage and must not be pooled into one result.",
    ],
}

def detect_encoding(path: Path) -> str:
    for enc in ("utf-8-sig", "cp1251", "utf-16"):
        try:
            with path.open("r", encoding=enc, newline="") as f:
                f.read(4096)
            return enc
        except Exception:
            continue
    raise UnicodeError(f"Unsupported encoding: {path}")

def detect_delimiter(path: Path, encoding: str) -> str:
    with path.open("r", encoding=encoding, newline="") as f:
        sample = f.read(12000)
    try:
        return csv.Sniffer().sniff(sample, delimiters=";,\t|").delimiter
    except Exception:
        first = sample.splitlines()[0] if sample else ""
        counts = {d: first.count(d) for d in (";", ",", "\t", "|")}
        return max(counts, key=counts.get)

def norm(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value).replace("\ufeff", "").lower())

def find_col(columns: list[str], aliases: list[str]) -> str | None:
    lookup = {norm(c): c for c in columns}
    for alias in aliases:
        if norm(alias) in lookup:
            return lookup[norm(alias)]
    return None

def is_yes(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip().str.upper().isin(
        {"Y", "YES", "TRUE", "1", "PASS", "ALLOWED", "ALLOW", "ELIGIBLE"}
    )

def load_source(root: Path, spec: dict, chunksize: int) -> tuple[pd.DataFrame, dict]:
    path = root / spec["relative_path"]
    if not path.exists():
        raise FileNotFoundError(f"Required source missing: {path}")

    enc = detect_encoding(path)
    sep = detect_delimiter(path, enc)
    cols = pd.read_csv(path, nrows=0, encoding=enc, sep=sep, engine="python").columns.tolist()

    base_aliases = {
        "datetime": ["datetime", "timestamp", "begin"],
        "symbol": ["symbol", "secid", "ticker"],
        "open": ["open"], "high": ["high"], "low": ["low"], "close": ["close"],
    }
    mapped = {k: find_col(cols, v) for k, v in base_aliases.items()}
    missing = [k for k, v in mapped.items() if v is None]
    if missing:
        raise ValueError(f"{spec['dataset_id']}: missing required columns {missing}; columns={cols[:30]}")

    if spec["kind"] == "core39_v08":
        extra_aliases = {
            "date": ["exchange_trading_date"],
            "session_class": ["session_class_v06"],
            "strict_candidate": ["strict_weekday_main_candidate_v06"],
            "ema20": ["strict_ema20_v08"],
            "ema50": ["strict_ema50_v08"],
            "momentum10": ["strict_momentum10_v08"],
            "indicator_ready": ["strict_indicator_ready_v08"],
        }
    else:
        extra_aliases = {
            "date": ["session_date"],
            "session_phase": ["session_phase"],
            "phase_permission": ["phase_permission"],
            "decision_eligible": ["decision_eligible"],
            "indicator_ready": ["indicator_ready"],
            "ema20": ["ema20"],
            "ema50": ["ema50"],
            "momentum10": ["momentum10"],
        }
    extra = {k: find_col(cols, v) for k, v in extra_aliases.items()}
    required_extra = ["date", "ema20", "ema50", "momentum10", "indicator_ready"]
    missing_extra = [k for k in required_extra if extra.get(k) is None]
    if spec["kind"] == "core39_v08":
        missing_extra += [k for k in ("session_class", "strict_candidate") if extra.get(k) is None]
    else:
        missing_extra += [k for k in ("session_phase", "decision_eligible") if extra.get(k) is None]
    if missing_extra:
        raise ValueError(f"{spec['dataset_id']}: missing required metadata columns {missing_extra}")

    selected = list(dict.fromkeys(
        [v for v in mapped.values() if v] + [v for v in extra.values() if v]
    ))
    df = pd.read_csv(path, sep=sep, encoding=enc, engine="python", usecols=selected,
                     dtype=str, on_bad_lines="error")
    rename = {v: k for k, v in {**mapped, **extra}.items() if v is not None}
    df.rename(columns=rename, inplace=True)

    df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date.astype("string")
    for c in ("open", "high", "low", "close", "ema20", "ema50", "momentum10"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()

    before = len(df)
    # Keep all eligible OHLC bars, including indicator warm-up rows. The opening
    # range must use the actual first session bars, not the first indicator-ready bar.
    df = df.dropna(subset=["datetime", "date", "symbol", "open", "high", "low", "close"]).copy()

    bad_ohlc = (
        (df["open"] <= 0) | (df["high"] <= 0) | (df["low"] <= 0) | (df["close"] <= 0)
        | (df["high"] < df[["open", "close", "low"]].max(axis=1))
        | (df["low"] > df[["open", "close", "high"]].min(axis=1))
    )
    bad_ohlc_count = int(bad_ohlc.sum())
    if bad_ohlc_count:
        raise ValueError(f"{spec['dataset_id']}: {bad_ohlc_count} invalid OHLC rows")

    if spec["kind"] == "core39_v08":
        phase_mask = df["session_class"].astype(str).str.upper().eq("WEEKDAY_MAIN_CONTINUOUS")
        candidate_mask = is_yes(df["strict_candidate"])
        df = df[phase_mask & candidate_mask].copy()
        df["indicator_ready_flag"] = is_yes(df["indicator_ready"])
    else:
        phase = df["session_phase"].astype(str).str.upper()
        main_mask = phase.eq("MAIN_CONTINUOUS_TRADING")
        if not main_mask.any():
            examples = sorted(phase.dropna().unique().tolist())[:30]
            raise ValueError(
                f"{spec['dataset_id']}: no MAIN_CONTINUOUS_TRADING rows found; "
                f"refusing to mix sessions. Examples: {examples}"
            )
        decision_mask = is_yes(df["decision_eligible"])
        # phase_permission is a reason/status field, not a Y/N flag.
        permission_mask = df["phase_permission"].astype(str).str.strip().str.upper().eq("MAIN_SESSION_AVAILABLE")
        df = df[main_mask & decision_mask & permission_mask].copy()
        df["indicator_ready_flag"] = is_yes(df["indicator_ready"])

    df.sort_values(["symbol", "date", "datetime"], inplace=True)
    duplicates = df.duplicated(["symbol", "date", "datetime"], keep=False)
    if duplicates.any():
        examples = df.loc[duplicates, ["symbol", "date", "datetime"]].head(5).to_dict("records")
        raise ValueError(f"{spec['dataset_id']}: duplicate symbol/date/datetime bars; examples={examples}")
    df.reset_index(drop=True, inplace=True)
    ready_count = int(df["indicator_ready_flag"].sum())
    info = {
        "dataset_id": spec["dataset_id"],
        "source_path": str(path),
        "source_bytes": path.stat().st_size,
        "encoding": enc,
        "delimiter": repr(sep),
        "rows_raw": before,
        "rows_research_eligible": len(df),
        "indicator_ready_rows": ready_count,
        "warmup_rows_retained_for_opening_range_and_rolling_features": len(df) - ready_count,
        "symbols": sorted(df["symbol"].unique().tolist()),
        "symbols_count": int(df["symbol"].nunique()),
        "first_datetime": str(df["datetime"].min()) if len(df) else None,
        "last_datetime": str(df["datetime"].max()) if len(df) else None,
        "sessions": int(df[["symbol", "date"]].drop_duplicates().shape[0]),
        "session_phases": sorted(df.get("session_phase", pd.Series(dtype=str)).dropna().astype(str).unique().tolist()),
        "phase_permissions": sorted(df.get("phase_permission", pd.Series(dtype=str)).dropna().astype(str).unique().tolist()),
    }
    return df, info

def add_features(group: pd.DataFrame) -> pd.DataFrame:
    g = group.copy()
    for window in (20, 40):
        mean = g["close"].rolling(window, min_periods=window).mean()
        std = g["close"].rolling(window, min_periods=window).std(ddof=0)
        g[f"z{window}"] = (g["close"] - mean) / std.replace(0, np.nan)
    return g

def signal_map(groups: list[pd.DataFrame]) -> dict[str, list[tuple[pd.DataFrame, pd.Series]]]:
    out = {k: [] for k in ("MR_Z20_1P5_H6", "MR_Z20_2P0_H12", "MR_Z40_2P0_H12",
                          "TREND_EMA_MOM_H12", "TREND_EMA_MOM_H24",
                          "OPEN_RANGE_6_H12", "OPEN_RANGE_6_H24")}
    for g0 in groups:
        g = add_features(g0)
        # Trigger only on false -> true transition.
        mr15 = g["z20"] <= -1.5
        mr20 = g["z20"] <= -2.0
        mr40 = g["z40"] <= -2.0
        ready = g["indicator_ready_flag"].fillna(False).astype(bool)
        trend = ready & (g["close"] > g["ema20"]) & (g["ema20"] > g["ema50"]) & (g["momentum10"] > 0)

        def edge(s: pd.Series) -> pd.Series:
            s = s.fillna(False).astype(bool)
            return s & ~s.shift(1, fill_value=False)

        for key, s in (("MR_Z20_1P5_H6", mr15), ("MR_Z20_2P0_H12", mr20),
                       ("MR_Z40_2P0_H12", mr40), ("TREND_EMA_MOM_H12", trend),
                       ("TREND_EMA_MOM_H24", trend)):
            out[key].append((g, edge(s)))

        # Opening range: first six eligible bars of the same symbol/session.
        or_signal = pd.Series(False, index=g.index)
        if len(g) > 6:
            range_high = g["high"].iloc[:6].max()
            hits = np.flatnonzero((g["close"].iloc[6:] > range_high).to_numpy())
            if len(hits):
                or_signal.iloc[6 + int(hits[0])] = True
        out["OPEN_RANGE_6_H12"].append((g, or_signal))
        out["OPEN_RANGE_6_H24"].append((g, or_signal))
    return out

def make_events(strategy_id: str, family: str, horizon: int,
                signal_groups: list[tuple[pd.DataFrame, pd.Series]]) -> tuple[list[dict], int, int]:
    events = []
    skipped_no_next = skipped_gap = skipped_horizon = skipped_overlap = 0
    for g, signal in signal_groups:
        idxs = np.flatnonzero(signal.to_numpy(dtype=bool))
        last_exit = -1
        dt = g["datetime"].to_numpy()
        for sig_i in idxs:
            entry_i = int(sig_i) + 1
            exit_i = entry_i + horizon - 1
            if entry_i >= len(g):
                skipped_no_next += 1
                continue
            if entry_i <= last_exit:
                skipped_overlap += 1
                continue
            if exit_i >= len(g):
                skipped_horizon += 1
                continue
            # Require exact 5-minute adjacency from signal through exit.
            window = g.iloc[int(sig_i):exit_i + 1]
            deltas = pd.Series(window["datetime"]).diff().dropna()
            if not (deltas == pd.Timedelta(minutes=BAR_MINUTES)).all():
                skipped_gap += 1
                continue

            entry = float(g.iloc[entry_i]["open"])
            exit_price = float(g.iloc[exit_i]["close"])
            if not np.isfinite(entry) or entry <= 0:
                continue
            path = g.iloc[entry_i:exit_i + 1]
            ret = (exit_price / entry - 1.0) * 100.0
            mfe = (float(path["high"].max()) / entry - 1.0) * 100.0
            mae = (float(path["low"].min()) / entry - 1.0) * 100.0
            events.append({
                "strategy_id": strategy_id,
                "family": family,
                "symbol": str(g.iloc[sig_i]["symbol"]),
                "session_date": str(g.iloc[sig_i]["date"]),
                "signal_datetime": str(g.iloc[sig_i]["datetime"]),
                "entry_datetime": str(g.iloc[entry_i]["datetime"]),
                "exit_datetime": str(g.iloc[exit_i]["datetime"]),
                "horizon_bars": horizon,
                "entry_price": entry,
                "exit_price": exit_price,
                "gross_return_pct": ret,
                "mfe_pct": mfe,
                "mae_pct": mae,
            })
            last_exit = exit_i
    return events, skipped_no_next + skipped_gap + skipped_horizon + skipped_overlap, len(signal_groups)

def summarize(events: pd.DataFrame, dataset_id: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    summary = []
    symbol_rows = []
    monthly_rows = []
    if events.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    for strategy_id, e in events.groupby("strategy_id"):
        for cost in COST_BPS:
            net = e["gross_return_pct"] - cost / 100.0
            summary.append({
                "dataset_id": dataset_id, "strategy_id": strategy_id,
                "family": e["family"].iloc[0], "round_trip_cost_bps": cost,
                "trades": len(e), "symbols": e["symbol"].nunique(),
                "sessions": e["session_date"].nunique(),
                "gross_mean_pct": e["gross_return_pct"].mean(),
                "gross_median_pct": e["gross_return_pct"].median(),
                "gross_win_rate_pct": (e["gross_return_pct"] > 0).mean() * 100,
                "net_mean_pct": net.mean(),
                "net_median_pct": net.median(),
                "net_win_rate_pct": (net > 0).mean() * 100,
                "net_sum_trade_returns_pct_not_portfolio": net.sum(),
                "mean_mfe_pct": e["mfe_pct"].mean(),
                "mean_mae_pct": e["mae_pct"].mean(),
            })
            for symbol, se in e.groupby("symbol"):
                sn = se["gross_return_pct"] - cost / 100.0
                symbol_rows.append({
                    "dataset_id": dataset_id, "strategy_id": strategy_id,
                    "symbol": symbol, "round_trip_cost_bps": cost, "trades": len(se),
                    "gross_mean_pct": se["gross_return_pct"].mean(),
                    "net_mean_pct": sn.mean(),
                    "net_win_rate_pct": (sn > 0).mean() * 100,
                    "net_sum_trade_returns_pct_not_portfolio": sn.sum(),
                })
        tmp = e.copy()
        tmp["month"] = pd.to_datetime(tmp["session_date"]).dt.to_period("M").astype(str)
        for month, me in tmp.groupby("month"):
            monthly_rows.append({
                "dataset_id": dataset_id, "strategy_id": strategy_id,
                "month": month, "trades": len(me),
                "gross_mean_pct": me["gross_return_pct"].mean(),
                "gross_win_rate_pct": (me["gross_return_pct"] > 0).mean() * 100,
                "mfe_mean_pct": me["mfe_pct"].mean(), "mae_mean_pct": me["mae_pct"].mean(),
            })
    return pd.DataFrame(summary), pd.DataFrame(symbol_rows), pd.DataFrame(monthly_rows)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=r"C:\New\TradingRobot\TradingRobotData")
    ap.add_argument("--output", default=r"C:\New\TradingRobot\Research\MultiStrategyScreen_v011")
    ap.add_argument("--chunksize", type=int, default=200000, help="reserved for future streaming loader")
    ap.add_argument("--skip-year", action="store_true")
    ap.add_argument("--skip-core39", action="store_true")
    args = ap.parse_args()

    root = Path(args.root)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    (out / "strategy_registry_v011.json").write_text(
        json.dumps(REGISTRY, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    specs = [s for s in DATASET_SPECS
             if not (args.skip_year and s["kind"] == "session_v02")
             and not (args.skip_core39 and s["kind"] == "core39_v08")]
    all_summaries, all_symbols, all_months = [], [], []
    qa = {"status": "COMPLETED_WITH_DATASET_RESULTS", "version": VERSION, "datasets": [], "errors": []}

    for spec in specs:
        try:
            df, info = load_source(root, spec, args.chunksize)
            if df.empty:
                raise ValueError("No eligible rows remain after session/quality filters.")
            groups = [g.reset_index(drop=True) for _, g in df.groupby(["symbol", "date"], sort=False)]
            smap = signal_map(groups)
            all_events = []
            strategy_specs = {x["id"]: x for x in REGISTRY["families"]}
            skip_records = []
            for sid, signal_groups in smap.items():
                s = strategy_specs[sid]
                ev, skipped, group_count = make_events(
                    sid, s["family"], int(s["horizon_bars"]), signal_groups
                )
                all_events.extend(ev)
                skip_records.append({
                    "strategy_id": sid, "groups": group_count,
                    "events": len(ev), "skipped_total": skipped
                })
            events = pd.DataFrame(all_events)
            if not events.empty:
                events.insert(0, "dataset_id", spec["dataset_id"])
                events.to_csv(out / f"{spec['dataset_id']}_events_v011.csv", index=False, encoding="utf-8-sig")
                su, sy, mo = summarize(events, spec["dataset_id"])
                su.to_csv(out / f"{spec['dataset_id']}_summary_by_cost_v011.csv", index=False, encoding="utf-8-sig")
                sy.to_csv(out / f"{spec['dataset_id']}_by_symbol_cost_v011.csv", index=False, encoding="utf-8-sig")
                mo.to_csv(out / f"{spec['dataset_id']}_monthly_v011.csv", index=False, encoding="utf-8-sig")
                all_summaries.append(su); all_symbols.append(sy); all_months.append(mo)
            info["strategy_event_counts"] = skip_records
            info["events_total"] = len(events)
            qa["datasets"].append(info)
            print(f"{spec['dataset_id']}: rows={len(df):,}, symbols={info['symbols_count']}, sessions={info['sessions']}, events={len(events):,}")
        except FileNotFoundError as e:
            qa["errors"].append({"dataset_id": spec["dataset_id"], "error": str(e)})
            print("DATASET NOT FOUND:", e)
        except Exception as e:
            qa["errors"].append({"dataset_id": spec["dataset_id"], "error": repr(e)})
            print("DATASET ERROR:", spec["dataset_id"], repr(e))

    if all_summaries:
        pd.concat(all_summaries, ignore_index=True).to_csv(
            out / "ALL_DATASETS_summary_by_cost_v011.csv", index=False, encoding="utf-8-sig"
        )
    if all_symbols:
        pd.concat(all_symbols, ignore_index=True).to_csv(
            out / "ALL_DATASETS_by_symbol_cost_v011.csv", index=False, encoding="utf-8-sig"
        )
    if all_months:
        pd.concat(all_months, ignore_index=True).to_csv(
            out / "ALL_DATASETS_monthly_v011.csv", index=False, encoding="utf-8-sig"
        )

    qa["files_written"] = sorted(p.name for p in out.iterdir() if p.is_file())
    qa["note"] = "A run with no successful datasets is not a successful research run."
    (out / "multi_strategy_screen_qa_v011.json").write_text(
        json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    report = [
        "# PROJECT ALPHA — Multi-Strategy Screening v0.1.1", "",
        f"- Run timestamp: {datetime.now().isoformat(timespec='seconds')}",
        f"- Status: {qa['status']}",
        f"- Datasets completed: {len(qa['datasets'])}",
        f"- Dataset errors/missing paths: {len(qa['errors'])}",
        "",
        "## Dataset checks", "",
        "| Dataset | Eligible rows | Ready indicators | Warm-up retained | Symbols | Sessions | Events | Date range |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for d in qa["datasets"]:
        report.append(
            f"| {d['dataset_id']} | {d['rows_research_eligible']} | {d['indicator_ready_rows']} | "
            f"{d['warmup_rows_retained_for_opening_range_and_rolling_features']} | {d['symbols_count']} | "
            f"{d['sessions']} | {d['events_total']} | {d['first_datetime']} – {d['last_datetime']} |"
        )
    report += [
        "", "## Strategy event counts", "",
        "| Dataset | Strategy | Events | Skipped |", "|---|---|---:|---:|"
    ]
    for d in qa["datasets"]:
        for s in d["strategy_event_counts"]:
            report.append(f"| {d['dataset_id']} | {s['strategy_id']} | {s['events']} | {s['skipped_total']} |")
    report += [
        "", "## Interpretation", "",
        "- This is a first-pass event-study screen, not a portfolio backtest.",
        "- Results from the two datasets must be interpreted separately because universe and coverage differ.",
        "- The summed trade returns column is not portfolio return.",
        "- Fixed bps cost scenarios do not substitute for spread/slippage/market-impact replay.",
        "- Positive screening results require independent validation, realistic execution modeling and a frozen holdout.",
        "- A strategy with negative net expectancy at realistic costs should be stopped, not repeatedly tuned on the same sample.",
        "",
        "## Errors", ""
    ]
    if qa["errors"]:
        report += [f"- {x['dataset_id']}: `{x['error']}`" for x in qa["errors"]]
    else:
        report.append("- None.")
    (out / "PROJECT_ALPHA_MULTI_STRATEGY_SCREEN_V011.md").write_text("\n".join(report), encoding="utf-8")
    print("\nSCREEN COMPLETE. Review PROJECT_ALPHA_MULTI_STRATEGY_SCREEN_V011.md and QA JSON.")
    if not qa["datasets"]:
        sys.exit(3)

if __name__ == "__main__":
    main()
