from __future__ import annotations

import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

# =============================================================================
# PROJECT ALPHA / VolatilityBreakout v09
# Freeze and audit the selected exploratory candidate from v08.
# This is a READ-ONLY research/reporting script. No QUIK connection or orders.
# =============================================================================
ROOT = Path(r"C:\New\TradingRobot\Research")
V08_DIR = ROOT / "VolatilityBreakout_v08_MainSessionQuality"
V09_DIR = ROOT / "VolatilityBreakout_v09_FrozenCandidate"

SUMMARY_FILE = "exit_research_summary_v08.csv"
QA_FILE = "exit_research_qa_v08.json"
DIAG_FILE = "exit_diagnostics_v08.csv"
FILLS_FILE = "exit_research_fills_v08.csv"       # optional for concentration
DAILY_FILE = "exit_research_daily_equity_v08.csv" # optional for daily concentration
DECISIONS_FILE = "exit_research_decisions_v08.csv" # optional audit only

# Frozen candidate — do not tune these values in v09.
FROZEN = {
    "variant": "MID_ZONE_EXCLUSION",
    "exit_policy": "TIME_48",
    "position_limit": 8,
    "starting_capital_rub": 1_000_000.0,
    "side": "LONG_ONLY",
    "session_scope": "WEEKDAY_MAIN_CONTINUOUS",
    "breadth_measure": "leave_one_symbol_out_share_of_other_ready_instruments_with_close_gt_EMA20_EMA20_gt_EMA50_Momentum10_gt_0",
    "breadth_exclusion_bucket": "50-75%",
    "entry_parameters": {
        "breakout_lookback_bars": 48,
        "volume_ratio_min": 1.0,
        "volatility_compression_percentile": 30,
        "atr_percentile_lookback_bars": 252,
        "atr_percentile_min_observations": 60,
        "volume_median_lookback_bars": 20,
    },
    "exit_parameters": {
        "type": "TIME_EXIT",
        "holding_bars_max": 48,
        "bar_minutes": 5,
        "exit_price": "close_of_48th_contiguous_observed_main_session_bar_or_last_available_bar_before_session_end_or_internal_gap",
        "overnight_positions": False,
    },
    "portfolio_rules": {
        "max_positions": 8,
        "slot_target_rule": "starting_capital_divided_by_position_limit; cash constraints and partial slots follow v04 engine",
        "leverage": False,
        "same_symbol_reentry_while_open": False,
        "entry_priority": "breakout_strength_desc_then_symbol_asc",
    },
    "primary_cost_bps": 15.0,
    "stress_cost_bps": [12.0, 18.0],
    "investment_tariff_cost_bps": [60.0, 66.0, 76.0],
}

COMPARATOR_POLICIES = ["TIME_12", "TIME_36"]
COMPARATOR_VARIANTS = ["MID_ZONE_EXCLUSION", "BASELINE"]
COSTS_FOR_COMPARISON = [12.0, 15.0, 18.0, 66.0]
PERIODS = ["ALL_PERIOD", "EARLY_70_TRAIN", "LATE_30_TEST"]
ATOL = 1e-6


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def read_csv_required(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Required v08 output is missing: {path}")
    df = pd.read_csv(path, encoding="utf-8-sig", low_memory=False)
    if df.empty:
        raise RuntimeError(f"Required v08 output is empty: {path}")
    return df


def read_csv_optional(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    df = pd.read_csv(path, encoding="utf-8-sig", low_memory=False)
    return df


def as_bool(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip().str.lower().isin(["true", "1", "yes", "y"])


def require_columns(df: pd.DataFrame, cols: list[str], label: str) -> None:
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise RuntimeError(f"{label} missing required columns: {missing}")


def load_or_create_freeze_spec(qa: dict[str, Any], input_hashes: dict[str, str]) -> tuple[dict[str, Any], bool]:
    path = V09_DIR / "frozen_candidate_spec_v09.json"
    current_config_hash = hashlib.sha256(
        json.dumps(FROZEN, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()

    if path.exists():
        spec = json.loads(path.read_text(encoding="utf-8"))
        if spec.get("frozen_config_sha256") != current_config_hash:
            raise RuntimeError(
                "Existing frozen_candidate_spec_v09.json does not match this script's locked parameters. "
                "Do not overwrite it; create a separately versioned candidate for any new configuration."
            )
        return spec, False

    source_meta = qa.get("core39_source", {})
    source_cutoff = source_meta.get("datetime_max")
    spec = {
        "module": "VOLATILITY_BREAKOUT_FROZEN_CANDIDATE",
        "version": "0.9.0",
        "status": "FROZEN_EXPLORATORY_CANDIDATE_NOT_APPROVED",
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "frozen_config_sha256": current_config_hash,
        "candidate": FROZEN,
        "control_variants": [
            {"variant": "MID_ZONE_EXCLUSION", "exit_policy": "TIME_12", "position_limit": 8},
            {"variant": "MID_ZONE_EXCLUSION", "exit_policy": "TIME_36", "position_limit": 8},
            {"variant": "BASELINE", "exit_policy": "TIME_48", "position_limit": 8},
            {"variant": "MID_ZONE_EXCLUSION", "exit_policy": "TIME_48", "position_limit": 5},
            {"variant": "MID_ZONE_EXCLUSION", "exit_policy": "TIME_48", "position_limit": 3},
        ],
        "source_snapshot": {
            "core39_source_path": source_meta.get("source_path"),
            "core39_datetime_max": source_cutoff,
            "session_scope": source_meta.get("session_filter"),
            "source_rows_after_filters": source_meta.get("source_rows_after_main_session_and_ohlc_filters"),
            "symbols": source_meta.get("symbols"),
            "m1_count_distribution": source_meta.get("m1_count_distribution"),
        },
        "v08_input_sha256_at_freeze": input_hashes,
        "selection_disclosure": (
            "Candidate selected after exploratory review of the same historical sample. "
            "Existing EARLY_70_TRAIN/LATE_30_TEST results are diagnostic only and are not an untouched holdout."
        ),
        "candidate_universe_disclosure": (
            "The event set is the 1,248 v02 eligible signals, already conditioned on the original complete H12 eligibility rules. "
            "The 368 other raw triggers (337 horizon gap/missing bar; 31 entry not next M5) are not included in this candidate set."
        ),
        "future_holdout_contract": {
            "required_start_date": "strictly_after_freeze_timestamp_date",
            "data_must_be_newly_collected_after_freeze": True,
            "parameters_must_remain_unchanged": True,
            "no_threshold_or_exit_tuning_on_holdout": True,
            "minimum_holdout_requirement": "At least 60 new exchange trading dates across the same 39-instrument CORE universe; preserve unresolved data-quality flags and official session scope.",
            "must_rebuild_signals_from_raw_or_validated_history_using_frozen_rules": True,
        },
        "orders_sent": False,
        "quik_connected": False,
    }
    write_json(path, spec)
    return spec, True


def ensure_input_qa(qa: dict[str, Any]) -> None:
    if qa.get("status") != "PASS":
        raise RuntimeError(f"v08 QA status is not PASS: {qa.get('status')}")
    if qa.get("version") != "0.8.0":
        raise RuntimeError(f"Expected v08.0.0 QA; got {qa.get('version')}")
    if qa.get("data_scope") != "WEEKDAY_MAIN_CONTINUOUS only; observed M5 OHLC retained, m1_count=1..4 bars explicitly measured and reported.":
        raise RuntimeError("v08 data_scope does not match the locked main-session candidate.")
    if qa.get("candidate_events") != 1248:
        raise RuntimeError(f"Unexpected candidate event count: {qa.get('candidate_events')}")
    if qa.get("orders_sent") is not False or qa.get("quik_connected") is not False:
        raise RuntimeError("Safety flags in v08 QA are not both false.")
    checks = qa.get("time12_reproduction_checks", [])
    if not checks:
        raise RuntimeError("v08 QA has no TIME_12 reproduction checks.")
    for item in checks:
        for key in ["decisions", "fills", "daily"]:
            if key in item and item[key].get("pass") is False:
                raise RuntimeError(f"TIME_12 reproduction failed: {item.get('variant')}/{item.get('cap')}/{key}")


def summary_comparisons(summary: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    require_columns(
        summary,
        ["variant", "position_limit", "period", "executed_trades", "net_pnl_rub", "return_pct",
         "max_drawdown_pct", "profit_factor_net", "win_rate_pct", "exit_policy", "cost_bps"],
        "v08 summary",
    )
    summary = summary.copy()
    summary["cost_bps"] = pd.to_numeric(summary["cost_bps"], errors="coerce")
    summary["position_limit"] = pd.to_numeric(summary["position_limit"], errors="coerce").astype("Int64")

    candidate = summary[
        (summary["variant"] == FROZEN["variant"])
        & (summary["exit_policy"] == FROZEN["exit_policy"])
        & (summary["position_limit"] == FROZEN["position_limit"])
    ].copy()
    candidate = candidate[candidate["cost_bps"].isin([12.0, 15.0, 18.0, 60.0, 66.0, 76.0])]
    candidate["candidate_id"] = "FROZEN_MID_ZONE_TIME48_CAP8"

    comps = []
    # Same filter/cap: TIME_12 and TIME_36 controls.
    for pol in COMPARATOR_POLICIES:
        comps.append(summary[
            (summary["variant"] == "MID_ZONE_EXCLUSION")
            & (summary["exit_policy"] == pol)
            & (summary["position_limit"] == 8)
            & summary["cost_bps"].isin(COSTS_FOR_COMPARISON)
        ].copy().assign(comparator=pol, comparator_group="EXIT_POLICY_CONTROL"))
    # Same exit/cap: original Baseline entry selection.
    comps.append(summary[
        (summary["variant"] == "BASELINE")
        & (summary["exit_policy"] == "TIME_48")
        & (summary["position_limit"] == 8)
        & summary["cost_bps"].isin(COSTS_FOR_COMPARISON)
    ].copy().assign(comparator="BASELINE_TIME48_CAP8", comparator_group="ENTRY_FILTER_CONTROL"))
    # Same filter/exit: Cap 3 and 5 position-limit sensitivity.
    for cap in [3, 5]:
        comps.append(summary[
            (summary["variant"] == "MID_ZONE_EXCLUSION")
            & (summary["exit_policy"] == "TIME_48")
            & (summary["position_limit"] == cap)
            & summary["cost_bps"].isin(COSTS_FOR_COMPARISON)
        ].copy().assign(comparator=f"MID_ZONE_TIME48_CAP{cap}", comparator_group="POSITION_LIMIT_SENSITIVITY"))
    comparator_df = pd.concat(comps, ignore_index=True) if comps else pd.DataFrame()

    comparison_rows = []
    for _, c in candidate.iterrows():
        for _, x in comparator_df[
            (comparator_df["cost_bps"] == c["cost_bps"])
            & (comparator_df["period"] == c["period"])
        ].iterrows():
            comparison_rows.append({
                "candidate_id": "FROZEN_MID_ZONE_TIME48_CAP8",
                "cost_bps": float(c["cost_bps"]),
                "period": c["period"],
                "candidate_net_pnl_rub": float(c["net_pnl_rub"]),
                "candidate_return_pct": float(c["return_pct"]),
                "candidate_max_drawdown_pct": float(c["max_drawdown_pct"]),
                "candidate_profit_factor_net": float(c["profit_factor_net"]),
                "candidate_trades": int(c["executed_trades"]),
                "comparator": x.get("comparator", x.get("exit_policy")),
                "comparator_group": x.get("comparator_group", ""),
                "comparator_net_pnl_rub": float(x["net_pnl_rub"]),
                "comparator_return_pct": float(x["return_pct"]),
                "delta_net_pnl_rub": float(c["net_pnl_rub"] - x["net_pnl_rub"]),
                "delta_return_pct_points": float(c["return_pct"] - x["return_pct"]),
            })
    comparison = pd.DataFrame(comparison_rows)

    # Pre-registered status gates for candidate; existing sample remains exploratory.
    def get_row(cost: float, period: str) -> pd.Series | None:
        q = candidate[(candidate.cost_bps == cost) & (candidate.period == period)]
        return q.iloc[0] if len(q) == 1 else None

    def row_metrics(cost: float, period: str) -> dict[str, Any] | None:
        r = get_row(cost, period)
        if r is None:
            return None
        return {k: (float(r[k]) if pd.notna(r[k]) else None) for k in [
            "net_pnl_rub", "return_pct", "max_drawdown_pct", "profit_factor_net", "win_rate_pct", "daily_sharpe_annualized"
        ]} | {"executed_trades": int(r["executed_trades"])}

    a15 = get_row(15.0, "ALL_PERIOD")
    t15 = get_row(15.0, "LATE_30_TEST")
    a18 = get_row(18.0, "ALL_PERIOD")
    t18 = get_row(18.0, "LATE_30_TEST")
    a66 = get_row(66.0, "ALL_PERIOD")
    gates = {
        "research_proxy_15bps_all_period_positive": bool(a15 is not None and a15["net_pnl_rub"] > 0),
        "research_proxy_15bps_diagnostic_test_positive": bool(t15 is not None and t15["net_pnl_rub"] > 0),
        "stress_18bps_all_period_positive": bool(a18 is not None and a18["net_pnl_rub"] > 0),
        "stress_18bps_diagnostic_test_positive": bool(t18 is not None and t18["net_pnl_rub"] > 0),
        "investment_tariff_66bps_all_period_positive": bool(a66 is not None and a66["net_pnl_rub"] > 0),
        "untouched_holdout_passed": False,
        "trade_approval": False,
    }
    status = "WATCHLIST_ONLY_NOT_APPROVED"
    if gates["investment_tariff_66bps_all_period_positive"] and gates["untouched_holdout_passed"]:
        status = "REQUIRES_INDEPENDENT_REVIEW"
    gate_payload = {
        "status": status,
        "gates": gates,
        "selected_candidate_metrics": {
            "12bps_all": row_metrics(12.0, "ALL_PERIOD"),
            "15bps_all": row_metrics(15.0, "ALL_PERIOD"),
            "15bps_train": row_metrics(15.0, "EARLY_70_TRAIN"),
            "15bps_test_diagnostic_only": row_metrics(15.0, "LATE_30_TEST"),
            "18bps_all": row_metrics(18.0, "ALL_PERIOD"),
            "18bps_test_diagnostic_only": row_metrics(18.0, "LATE_30_TEST"),
            "66bps_all": row_metrics(66.0, "ALL_PERIOD"),
        },
        "interpretation": (
            "The 15 bps scenario is a lower-cost-tariff proxy, not the user's current Investment tariff. "
            "The existing LATE_30_TEST period is not an untouched holdout because the candidate was selected after review of this sample."
        ),
    }
    return candidate, comparison, gate_payload


def build_concentration(fills: pd.DataFrame | None, daily: pd.DataFrame | None, diagnostics: pd.DataFrame):
    symbol_rows, day_rows, trade_rows, quality_rows = [], [], [], []
    candidate_costs = [12.0, 15.0, 18.0, 66.0]
    if fills is not None:
        require_columns(fills, ["variant", "exit_policy", "position_limit", "cost_bps", "signal_id", "symbol", "net_pnl", "exchange_trading_date"], "v08 fills")
        f = fills.copy()
        f["cost_bps"] = pd.to_numeric(f["cost_bps"], errors="coerce")
        f["position_limit"] = pd.to_numeric(f["position_limit"], errors="coerce")
        f["net_pnl"] = pd.to_numeric(f["net_pnl"], errors="coerce")
        for cost in candidate_costs:
            x = f[(f.variant == "MID_ZONE_EXCLUSION") & (f.exit_policy == "TIME_48") & (f.position_limit == 8) & (f.cost_bps == cost)].copy()
            if x.empty:
                continue
            for symbol, g in x.groupby("symbol"):
                symbol_rows.append({
                    "cost_bps": cost, "symbol": symbol, "trades": int(len(g)),
                    "net_pnl_rub": float(g.net_pnl.sum()), "win_rate_pct": float((g.net_pnl > 0).mean() * 100.0),
                    "avg_net_pnl_rub": float(g.net_pnl.mean()),
                })
            # Full ranking by individual trade PnL; store top winners and losers, not just top 10.
            x = x.sort_values("net_pnl", ascending=False).reset_index(drop=True)
            total = float(x.net_pnl.sum())
            for rank, r in x.iterrows():
                if rank < 20 or rank >= max(0, len(x) - 10):
                    trade_rows.append({
                        "cost_bps": cost, "rank_desc_net_pnl": rank + 1, "signal_id": r.signal_id,
                        "symbol": r.symbol, "exchange_trading_date": r.exchange_trading_date,
                        "net_pnl_rub": float(r.net_pnl), "notional_rub": float(r.get("notional", float("nan"))),
                        "share_of_total_net_pnl_pct": float(100.0 * r.net_pnl / total) if abs(total) > 1e-9 else None,
                    })

        # Path-quality grouping is descriptive only. It must not be used to select trades,
        # because sparse status is learned from the post-entry path.
        if not diagnostics.empty:
            d = diagnostics[diagnostics.exit_policy == "TIME_48"].copy()
            d = d[["signal_id", "held_sparse_1to4_bars", "held_complete_5of5_bars", "held_all_bars_5of5", "held_m1_coverage_pct"]].drop_duplicates("signal_id")
            if not d.empty:
                for cost in [15.0, 18.0]:
                    x = f[(f.variant == "MID_ZONE_EXCLUSION") & (f.exit_policy == "TIME_48") & (f.position_limit == 8) & (f.cost_bps == cost)].merge(d, on="signal_id", how="left", validate="one_to_one")
                    x["path_quality_group"] = x["held_all_bars_5of5"].map(lambda v: "ALL_HELD_BARS_5OF5" if str(v).lower() in ["true", "1"] else "AT_LEAST_ONE_SPARSE_HELD_BAR")
                    for group, g in x.groupby("path_quality_group", dropna=False):
                        quality_rows.append({
                            "cost_bps": cost, "path_quality_group": group, "trades": int(len(g)),
                            "net_pnl_rub": float(g.net_pnl.sum()), "win_rate_pct": float((g.net_pnl > 0).mean() * 100.0) if len(g) else None,
                            "avg_net_trade_bps": float((g.net_return_pct.mean() * 100.0)) if "net_return_pct" in g.columns and len(g) else None,
                            "median_held_m1_coverage_pct": float(pd.to_numeric(g.held_m1_coverage_pct, errors="coerce").median()),
                            "warning": "POST_ENTRY_DIAGNOSTIC_ONLY_NOT_AN_ELIGIBILITY_FILTER",
                        })

    if daily is not None:
        require_columns(daily, ["variant", "exit_policy", "position_limit", "cost_bps", "date", "net_pnl", "equity"], "v08 daily equity")
        z = daily.copy()
        z["cost_bps"] = pd.to_numeric(z["cost_bps"], errors="coerce")
        z["position_limit"] = pd.to_numeric(z["position_limit"], errors="coerce")
        z["net_pnl"] = pd.to_numeric(z["net_pnl"], errors="coerce")
        z = z[(z.variant == "MID_ZONE_EXCLUSION") & (z.exit_policy == "TIME_48") & (z.position_limit == 8) & z.cost_bps.isin(candidate_costs)]
        for cost, g in z.groupby("cost_bps"):
            g = g.sort_values("date").copy()
            g["rank_desc_net_pnl"] = g["net_pnl"].rank(method="first", ascending=False).astype(int)
            total = float(g.net_pnl.sum())
            for _, r in g.iterrows():
                day_rows.append({
                    "cost_bps": float(cost), "date": r.date, "net_pnl_rub": float(r.net_pnl),
                    "equity_rub": float(r.equity), "rank_desc_net_pnl": int(r.rank_desc_net_pnl),
                    "share_of_total_net_pnl_pct": float(100.0 * r.net_pnl / total) if abs(total) > 1e-9 else None,
                    "top_1_day": bool(r.rank_desc_net_pnl <= 1), "top_3_days": bool(r.rank_desc_net_pnl <= 3),
                    "top_5_days": bool(r.rank_desc_net_pnl <= 5),
                })

    return pd.DataFrame(symbol_rows), pd.DataFrame(day_rows), pd.DataFrame(trade_rows), pd.DataFrame(quality_rows)


def main() -> None:
    V09_DIR.mkdir(parents=True, exist_ok=True)
    summary_path = V08_DIR / SUMMARY_FILE
    qa_path = V08_DIR / QA_FILE
    diag_path = V08_DIR / DIAG_FILE
    fills_path = V08_DIR / FILLS_FILE
    daily_path = V08_DIR / DAILY_FILE
    decisions_path = V08_DIR / DECISIONS_FILE

    summary = read_csv_required(summary_path)
    diagnostics = read_csv_required(diag_path)
    qa = json.loads(qa_path.read_text(encoding="utf-8")) if qa_path.exists() else None
    if not isinstance(qa, dict):
        raise FileNotFoundError(f"Required v08 QA JSON is missing or invalid: {qa_path}")
    ensure_input_qa(qa)

    fills = read_csv_optional(fills_path)
    daily = read_csv_optional(daily_path)
    decisions = read_csv_optional(decisions_path)
    input_files = [summary_path, qa_path, diag_path] + [p for p in [fills_path, daily_path, decisions_path] if p.exists()]
    input_hashes = {p.name: sha256_file(p) for p in input_files}
    spec, spec_created = load_or_create_freeze_spec(qa, input_hashes)

    require_columns(diagnostics, ["signal_id", "symbol", "trade_date", "exit_policy", "exit_status", "exit_reason", "bars_held", "held_sparse_1to4_bars", "held_all_bars_5of5", "held_m1_coverage_pct"], "v08 diagnostics")
    diagnostics["bars_held"] = pd.to_numeric(diagnostics["bars_held"], errors="coerce")
    diag48 = diagnostics[diagnostics.exit_policy == "TIME_48"].copy()
    if len(diag48) != 1248 or diag48.signal_id.nunique() != 1248:
        raise RuntimeError(f"TIME_48 diagnostics count/uniqueness mismatch: rows={len(diag48)}, unique={diag48.signal_id.nunique()}")
    if not diag48.exit_status.eq("OK").all():
        raise RuntimeError("TIME_48 has non-OK exit events; freeze audit aborted")

    candidate, comparison, gates = summary_comparisons(summary)
    if len(candidate) != 18:  # 6 costs x 3 periods for the single frozen config
        raise RuntimeError(f"Frozen candidate summary expected 18 rows, received {len(candidate)}")

    # Candidate path diagnostics are event-level; portfolio fills are a subset.
    diag_reason = diag48.exit_reason.value_counts(dropna=False).to_dict()
    sparse_n = int((pd.to_numeric(diag48.held_sparse_1to4_bars, errors="coerce").fillna(0) > 0).sum())
    path_payload = {
        "candidate_events": int(len(diag48)),
        "events_with_sparse_held_bars": sparse_n,
        "pct_events_with_sparse_held_bars": float(100.0 * sparse_n / len(diag48)),
        "all_held_bars_5of5_events": int(as_bool(diag48.held_all_bars_5of5).sum()),
        "median_held_m1_coverage_pct": float(pd.to_numeric(diag48.held_m1_coverage_pct, errors="coerce").median()),
        "exit_reason_counts": {str(k): int(v) for k, v in diag_reason.items()},
        "interpretation": "Path quality is measured after entry. It is descriptive and must not be used as an entry-time filter.",
    }

    symbol_df, day_df, trade_df, quality_df = build_concentration(fills, daily, diagnostics)
    if not symbol_df.empty:
        symbol_df.to_csv(V09_DIR / "frozen_candidate_symbol_concentration_v09.csv", index=False, encoding="utf-8-sig")
    if not day_df.empty:
        day_df.to_csv(V09_DIR / "frozen_candidate_daily_concentration_v09.csv", index=False, encoding="utf-8-sig")
    if not trade_df.empty:
        trade_df.to_csv(V09_DIR / "frozen_candidate_trade_extremes_v09.csv", index=False, encoding="utf-8-sig")
    if not quality_df.empty:
        quality_df.to_csv(V09_DIR / "frozen_candidate_path_quality_v09.csv", index=False, encoding="utf-8-sig")

    candidate.to_csv(V09_DIR / "frozen_candidate_summary_v09.csv", index=False, encoding="utf-8-sig")
    comparison.to_csv(V09_DIR / "frozen_candidate_comparison_v09.csv", index=False, encoding="utf-8-sig")

    # The v08 snapshot was collected before the v09 freeze. It cannot be called a future holdout.
    freeze_date = str(spec.get("frozen_at_utc", ""))[:10]
    source_max_dt = str(qa.get("core39_source", {}).get("datetime_max", ""))
    source_max_date = source_max_dt[:10] if source_max_dt else None
    future_rows = 0
    future_dates = 0
    future_summary = None
    if daily is not None and not daily.empty:
        require_columns(daily, ["date", "variant", "exit_policy", "position_limit", "cost_bps", "net_pnl"], "v08 daily equity")
        dd = daily.copy()
        dd["cost_bps"] = pd.to_numeric(dd["cost_bps"], errors="coerce")
        dd["position_limit"] = pd.to_numeric(dd["position_limit"], errors="coerce")
        future = dd[(dd.variant == "MID_ZONE_EXCLUSION") & (dd.exit_policy == "TIME_48") & (dd.position_limit == 8) & (dd.cost_bps == 15.0) & (dd.date.astype(str) > freeze_date)]
        future_rows = int(len(future))
        future_dates = int(future.date.nunique())
        if future_rows:
            future_summary = {"daily_rows": future_rows, "trading_dates": future_dates, "net_pnl_rub": float(pd.to_numeric(future.net_pnl, errors="coerce").sum())}

    holdout_ready = {
        "status": "NOT_AVAILABLE_IN_V08_SNAPSHOT" if future_rows == 0 else "POST_FREEZE_ROWS_DETECTED_REQUIRES_SOURCE_AUDIT",
        "freeze_date_utc": freeze_date,
        "v08_core39_source_max_datetime": source_max_dt,
        "post_freeze_candidate_daily_rows_at_15bps": future_rows,
        "post_freeze_trading_dates_at_15bps": future_dates,
        "post_freeze_summary": future_summary,
        "requirements": spec.get("future_holdout_contract", {}),
        "note": "A true holdout must be generated from new market observations collected after freeze. Merely re-labelling existing dates or re-running the same sample is not an untouched holdout.",
    }
    write_json(V09_DIR / "frozen_candidate_holdout_readiness_v09.json", holdout_ready)

    # Independent v09 audit checks.
    checks = {
        "v08_qa_pass": qa.get("status") == "PASS",
        "v08_main_session_scope": "WEEKDAY_MAIN_CONTINUOUS" in str(qa.get("data_scope", "")),
        "time48_event_count_1248": len(diag48) == 1248,
        "time48_all_exit_status_ok": bool(diag48.exit_status.eq("OK").all()),
        "candidate_summary_has_all_costs_periods": len(candidate) == 18,
        "frozen_config_hash_matches": spec.get("frozen_config_sha256") == hashlib.sha256(json.dumps(FROZEN, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest(),
        "no_untouched_holdout_claimed": holdout_ready["status"] != "PASS",
        "quik_not_connected": qa.get("quik_connected") is False,
        "orders_not_sent": qa.get("orders_sent") is False,
    }
    if fills is not None:
        checks["fills_file_available"] = True
    else:
        checks["fills_file_available"] = False
    if daily is not None:
        checks["daily_equity_file_available"] = True
    else:
        checks["daily_equity_file_available"] = False

    qa_v09 = {
        "module": "VOLATILITY_BREAKOUT_FROZEN_CANDIDATE_VALIDATION",
        "version": "0.9.0",
        "status": "PASS" if all(checks[k] for k in ["v08_qa_pass", "v08_main_session_scope", "time48_event_count_1248", "time48_all_exit_status_ok", "candidate_summary_has_all_costs_periods", "frozen_config_hash_matches", "no_untouched_holdout_claimed", "quik_not_connected", "orders_not_sent"]) else "FAIL",
        "freeze_spec_created_this_run": spec_created,
        "frozen_candidate": FROZEN,
        "input_files": {p.name: {"path": str(p), "sha256": input_hashes[p.name]} for p in input_files},
        "input_v08_qa_status": qa.get("status"),
        "source_max_datetime": source_max_dt,
        "source_session_filter": qa.get("core39_source", {}).get("session_filter"),
        "train_dates": qa.get("train_dates"),
        "test_dates": qa.get("test_dates"),
        "time48_path_diagnostics": path_payload,
        "candidate_gate_assessment": gates,
        "holdout_readiness": holdout_ready,
        "checks": checks,
        "limitations": [
            "Candidate selection is based on the already reviewed v08 historical sample; existing late test period is not untouched.",
            "The candidate pool inherits v02 eligibility: 1,248 events only; 337 horizon-gap/missing-bar triggers and 31 non-next-bar entries were excluded from that pool.",
            "12/15/18 bps are lower-cost tariff sensitivity assumptions, not confirmed account totals; 60/66/76 bps are Investment tariff cost scenarios.",
            "No bid-ask reconstruction, order-book replay, spread, latency, queue priority, market impact or partial-fill simulation.",
            "Sparse M5 path-quality grouping is post-entry diagnostic and cannot be applied as an entry-time rule.",
            "This package freezes a candidate and audits the existing v08 run; it does not create new market data or run a future holdout.",
        ],
        "orders_sent": False,
        "quik_connected": False,
        "network_access": False,
    }
    write_json(V09_DIR / "frozen_candidate_qa_v09.json", qa_v09)

    metric_cols = ["cost_bps", "period", "executed_trades", "net_pnl_rub", "return_pct", "max_drawdown_pct", "profit_factor_net", "daily_sharpe_annualized"]
    metric_view = candidate[metric_cols]
    md_header = "| " + " | ".join(metric_cols) + " |"
    md_sep = "|" + "|".join(["---"] * len(metric_cols)) + "|"
    md_rows = ["| " + " | ".join(str(v) for v in row) + " |" for row in metric_view.itertuples(index=False, name=None)]
    report_lines = [
        "# VolatilityBreakout v09 — Frozen Candidate Validation",
        "",
        f"Status: **{qa_v09['status']}**",
        f"Frozen candidate: **{FROZEN['variant']} / {FROZEN['exit_policy']} / Cap {FROZEN['position_limit']}**",
        f"Source cutoff: **{source_max_dt}**",
        f"Frozen at UTC: **{spec.get('frozen_at_utc')}**",
        "",
        "## Candidate metrics",
        "",
        md_header,
        md_sep,
        *md_rows,
        "",
        "## Gate assessment",
        "",
    ]
    for k, v in gates["gates"].items():
        report_lines.append(f"- {'PASS' if v else 'FAIL / NOT AVAILABLE'} — `{k}`")
    report_lines += [
        "",
        "## Holdout readiness",
        "",
        f"- Status: `{holdout_ready['status']}`",
        f"- New post-freeze dates present: `{future_dates}`",
        "- Existing v08 train/test split is diagnostic only. It is not an untouched holdout.",
        "",
        "## Important limitations",
        "",
        "- This is a freeze/audit of an exploratory candidate, not strategy approval.",
        "- 15 bps is a lower-cost-tariff proxy; the user's current Investment tariff scenarios remain 60–76 bps.",
        "- No spread, order-book, liquidity, slippage, queue, impact or partial-fill model is present.",
        "- `held_all_bars_5of5` is post-entry path metadata and is descriptive only.",
        "- No QUIK connection and no orders.",
    ]
    (V09_DIR / "frozen_candidate_report_v09.md").write_text("\n".join(report_lines), encoding="utf-8")

    display_cols = ["cost_bps", "period", "executed_trades", "net_pnl_rub", "return_pct", "max_drawdown_pct", "profit_factor_net", "daily_sharpe_annualized"]
    print("\n=== FROZEN CANDIDATE V09 ===")
    print(f"Candidate: {FROZEN['variant']} / {FROZEN['exit_policy']} / Cap {FROZEN['position_limit']}")
    print(f"Source cutoff: {source_max_dt}; frozen UTC: {spec.get('frozen_at_utc')}")
    print(candidate[display_cols].to_string(index=False))
    print("\n=== GATES ===")
    for k, v in gates["gates"].items():
        print(f"{k}: {'PASS' if v else 'FAIL / NOT AVAILABLE'}")
    print("\nHoldout status:", holdout_ready["status"])
    print("QA STATUS:", qa_v09["status"])
    print("Output:", V09_DIR)
    print("QUIK_CONNECTED=false; ORDERS_SENT=false")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("\nV09 FAILED:", repr(exc), file=sys.stderr)
        raise
