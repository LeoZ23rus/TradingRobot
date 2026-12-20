#!/usr/bin/env python3
"""Project Alpha Daily Strategy Lab v0.1.3.2.

Exploratory cross-sectional signal research on MOEX daily OHLCV.
No orders, no source mutation, no price/volume adjustment, no live trading.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from scipy.stats import spearmanr, t as student_t
import statsmodels.api as sm

PACKAGE = "PROJECT_ALPHA_DAILY_STRATEGY_LAB_V0131"
VERSION = "0.1.3.2"
RANK_IC_ZERO_TOLERANCE = 1e-12

REQUIRED = {"symbol", "market_date", "open", "high", "low", "close", "volume", "value"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def hac_mean(values: Iterable[float], maxlags: int) -> tuple[float, float, float]:
    x = pd.Series(list(values), dtype="float64").replace([np.inf, -np.inf], np.nan).dropna()
    if len(x) < 3 or x.std(ddof=1) == 0:
        return float(x.mean()) if len(x) else np.nan, np.nan, np.nan
    fit = sm.OLS(x.to_numpy(), np.ones((len(x), 1))).fit(
        cov_type="HAC", cov_kwds={"maxlags": min(maxlags, len(x) - 1)}
    )
    mean = float(fit.params[0])
    se = float(fit.bse[0])
    tstat = mean / se if se > 0 else np.nan
    pvalue = float(2 * student_t.sf(abs(tstat), df=max(1, len(x) - 1))) if np.isfinite(tstat) else np.nan
    return mean, tstat, pvalue


def positive_percentage(values: Iterable[float], zero_tolerance: float = RANK_IC_ZERO_TOLERANCE) -> float:
    """Percentage of observations strictly above a numerical-zero tolerance.

    NaNs remain in the denominator and are not counted as positive, preserving
    the v0130 aggregation convention. Values in [-tol, +tol] are neutral.
    """
    x = pd.Series(values, dtype="float64")
    return float((x > zero_tolerance).mean() * 100)


def bh_adjust(pvalues: Iterable[float]) -> np.ndarray:
    p = np.asarray(list(pvalues), dtype=float)
    q = np.full(p.shape, np.nan, dtype=float)
    valid = np.where(np.isfinite(p))[0]
    if len(valid) == 0:
        return q
    order = valid[np.argsort(p[valid])]
    ranked = p[order] * len(order) / np.arange(1, len(order) + 1)
    ranked = np.minimum.accumulate(ranked[::-1])[::-1]
    q[order] = np.minimum(ranked, 1.0)
    return q


def load_and_prepare(input_path: Path, weekdays_only: bool = True) -> tuple[pd.DataFrame, dict]:
    raw = pd.read_csv(input_path, low_memory=False)
    missing = sorted(REQUIRED - set(raw.columns))
    if missing:
        raise ValueError(f"Missing required columns: {missing}")
    source_rows = len(raw)
    raw["market_date"] = pd.to_datetime(raw["market_date"], errors="coerce")
    for c in ["open", "high", "low", "close", "volume", "value"]:
        raw[c] = pd.to_numeric(raw[c], errors="coerce")
    if raw["market_date"].isna().any():
        raise ValueError("market_date contains unparseable values")
    if raw.duplicated(["symbol", "market_date"]).any():
        raise ValueError("Duplicate symbol/market_date rows found")
    raw = raw.sort_values(["symbol", "market_date"]).reset_index(drop=True)
    weekend_rows = int(raw.market_date.dt.day_of_week.ge(5).sum())
    zero_vol_value = int(((raw.volume <= 0) & (raw.value > 0)).sum())
    invalid_ohlc = int((
        raw[["open", "high", "low", "close"]].isna().any(axis=1)
        | (raw[["open", "high", "low", "close"]] <= 0).any(axis=1)
        | (raw.high < raw[["open", "low", "close"]].max(axis=1))
        | (raw.low > raw[["open", "high", "close"]].min(axis=1))
        | (raw.volume < 0)
    ).sum())
    # Conservative research baseline: weekday observations with tradable positive volume.
    d = raw.copy()
    if weekdays_only:
        d = d[d.market_date.dt.day_of_week < 5]
    d = d[
        d[["open", "high", "low", "close", "volume", "value"]].notna().all(axis=1)
        & (d[["open", "high", "low", "close"]] > 0).all(axis=1)
        & (d.volume > 0)
        & (d.value > 0)
        & (d.high >= d[["open", "low", "close"]].max(axis=1))
        & (d.low <= d[["open", "high", "close"]].min(axis=1))
    ].copy()
    d = d.sort_values(["symbol", "market_date"]).reset_index(drop=True)
    diag = {
        "source_rows": source_rows,
        "source_symbols": int(raw.symbol.nunique()),
        "source_first_date": raw.market_date.min().date().isoformat(),
        "source_last_date": raw.market_date.max().date().isoformat(),
        "source_weekend_rows": weekend_rows,
        "zero_volume_positive_value_rows": zero_vol_value,
        "invalid_ohlc_rows_detected": invalid_ohlc,
        "research_rows_after_filters": len(d),
        "research_symbols": int(d.symbol.nunique()),
        "research_first_date": d.market_date.min().date().isoformat(),
        "research_last_date": d.market_date.max().date().isoformat(),
        "weekdays_only": weekdays_only,
        "filter_policy": "positive OHLC, positive VOLUME and VALUE, valid OHLC envelope; weekdays only by default",
    }
    return d, diag


def build_features(d: pd.DataFrame, extreme_threshold: float = 0.50) -> pd.DataFrame:
    parts = []
    for sym, g0 in d.groupby("symbol", sort=False):
        g = g0.sort_values("market_date").copy()
        c = g.close
        g["mom_5"] = c / c.shift(5) - 1
        g["mom_20"] = c / c.shift(20) - 1
        g["mom_60"] = c / c.shift(60) - 1
        g["mom_120"] = c / c.shift(120) - 1
        g["mom_252"] = c / c.shift(252) - 1
        g["mom_12_1"] = c.shift(21) / c.shift(252) - 1
        daily_ret = c.pct_change(fill_method=None)
        prev_close = c.shift(1)
        gap_ret = g.open / prev_close - 1
        intraday_range = (g.high - g.low) / prev_close
        g["extreme_price_event"] = (
            (daily_ret.abs() >= extreme_threshold)
            | (gap_ret.abs() >= extreme_threshold)
            | (intraday_range.abs() >= extreme_threshold)
        ).fillna(False)
        g["event_close_return"] = daily_ret
        g["event_open_gap"] = gap_ret
        g["event_intraday_range"] = intraday_range
        g["realized_vol_60"] = daily_ret.rolling(60, min_periods=60).std() * np.sqrt(252)
        g["vol_adjusted_mom_60"] = g.mom_60 / g.realized_vol_60.replace(0, np.nan)
        g["reversal_5"] = -g.mom_5
        g["reversal_20"] = -g.mom_20
        g["prior_high_55"] = g.high.shift(1).rolling(55, min_periods=55).max()
        g["donchian_55"] = c / g.prior_high_55 - 1
        g["ema_50"] = c.ewm(span=50, adjust=False, min_periods=50).mean()
        g["ema_200"] = c.ewm(span=200, adjust=False, min_periods=200).mean()
        g["trend_50_200"] = g.ema_50 / g.ema_200 - 1
        factor_lookbacks = {
            "mom_20": 20, "mom_60": 60, "mom_120": 120, "mom_252": 252,
            "mom_12_1": 252, "vol_adjusted_mom_60": 60, "reversal_5": 5,
            "reversal_20": 20, "donchian_55": 55, "trend_50_200": 200,
        }
        event_int = g["extreme_price_event"].astype(int)
        for factor, lookback in factor_lookbacks.items():
            contaminated = event_int.rolling(lookback + 1, min_periods=1).max().gt(0)
            g[f"{factor}_clean"] = g[factor].where(~contaminated)
        # Execution-aware forward returns: signal after close t, enter next observed open,
        # exit at close after H subsequent observations for this instrument.
        entry = g.open.shift(-1)
        for h in (5, 20, 60):
            g[f"fwd_{h}"] = g.close.shift(-h) / entry - 1
            future_events = event_int.shift(-1).iloc[::-1].rolling(h, min_periods=h).max().iloc[::-1]
            g[f"fwd_{h}_clean"] = g[f"fwd_{h}"].where(future_events.eq(0))
        parts.append(g)
    return pd.concat(parts, ignore_index=True).sort_values(["market_date", "symbol"]).reset_index(drop=True)


def research_factor_panel(panel: pd.DataFrame, factors: list[str], horizons=(5, 20, 60), min_cs=15) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Vectorized date-wise rank IC and quintile spreads, raw and extreme-event-censored."""
    daily_parts = []
    yearly_rows = []
    for sample_type in ("RAW", "EXTREME_EVENT_CENSORED"):
        for factor in factors:
            factor_col = factor if sample_type == "RAW" else f"{factor}_clean"
            for h in horizons:
                target = f"fwd_{h}" if sample_type == "RAW" else f"fwd_{h}_clean"
                use = panel[["market_date", "symbol", factor_col, target]].rename(
                    columns={factor_col: "factor_value", target: "forward_return"}
                ).replace([np.inf, -np.inf], np.nan).dropna().copy()
                grp = use.groupby("market_date", sort=True)
                use["n_symbols"] = grp["factor_value"].transform("count")
                use["factor_rank"] = grp["factor_value"].rank(method="average", pct=True)
                use["target_rank"] = grp["forward_return"].rank(method="average", pct=True)
                use["rx"] = use["factor_rank"] - grp["factor_rank"].transform("mean")
                use["ry"] = use["target_rank"] - grp["target_rank"].transform("mean")
                use["xy"] = use["rx"] * use["ry"]
                use["xx"] = use["rx"] ** 2
                use["yy"] = use["ry"] ** 2
                use["top_ret"] = use["forward_return"].where(use.factor_rank >= 0.80)
                use["bottom_ret"] = use["forward_return"].where(use.factor_rank <= 0.20)
                agg = use.groupby("market_date", sort=True).agg(
                    n_symbols=("symbol", "count"), xy=("xy", "sum"), xx=("xx", "sum"), yy=("yy", "sum"),
                    top=("top_ret", "mean"), bottom=("bottom_ret", "mean")
                ).reset_index()
                agg = agg[agg.n_symbols >= min_cs].copy()
                agg["rank_ic"] = agg.xy / np.sqrt(agg.xx * agg.yy).replace(0, np.nan)
                agg["top_minus_bottom"] = agg.top - agg.bottom
                agg["year"] = agg.market_date.dt.year
                agg["factor"] = factor
                agg["horizon_days"] = h
                agg["sample_type"] = sample_type
                agg = agg.rename(columns={"top": "top_quintile_mean_fwd_return", "bottom": "bottom_quintile_mean_fwd_return"})
                daily_parts.append(agg[["market_date", "year", "factor", "horizon_days", "sample_type", "n_symbols", "rank_ic",
                                       "top_quintile_mean_fwd_return", "bottom_quintile_mean_fwd_return", "top_minus_bottom"]])
    daily = pd.concat(daily_parts, ignore_index=True)
    for (sample_type, factor, h), x in daily.groupby(["sample_type", "factor", "horizon_days"], sort=False):
        ic_mean, ic_t, ic_p = hac_mean(x.rank_ic, maxlags=h - 1)
        spread_mean, spread_t, spread_p = hac_mean(x.top_minus_bottom, maxlags=h - 1)
        top_mean, top_t, top_p = hac_mean(x.top_quintile_mean_fwd_return, maxlags=h - 1)
        yearly_rows.append({
            "sample_type": sample_type, "factor": factor, "horizon_days": h, "year": np.nan, "dates": len(x),
            "mean_cross_section_symbols": x.n_symbols.mean(),
            "mean_rank_ic": ic_mean, "rank_ic_hac_t": ic_t, "rank_ic_p_raw": ic_p,
            "mean_top_quintile_fwd_return": top_mean, "top_hac_t": top_t, "top_p_raw": top_p,
            "mean_top_minus_bottom": spread_mean, "spread_hac_t": spread_t, "spread_p_raw": spread_p,
            "positive_ic_date_pct": positive_percentage(x.rank_ic),
            "positive_spread_date_pct": float((x.top_minus_bottom > 0).mean() * 100),
        })
        for year, y in x.groupby("year"):
            yearly_rows.append({
                "sample_type": sample_type, "factor": factor, "horizon_days": h, "year": int(year),
                "dates": len(y), "mean_cross_section_symbols": y.n_symbols.mean(),
                "mean_rank_ic": y.rank_ic.mean(), "mean_top_quintile_fwd_return": y.top_quintile_mean_fwd_return.mean(),
                "mean_top_minus_bottom": y.top_minus_bottom.mean(),
                "positive_ic_date_pct": positive_percentage(y.rank_ic),
                "positive_spread_date_pct": (y.top_minus_bottom > 0).mean() * 100,
            })
    summary = pd.DataFrame(yearly_rows)
    summary["rank_ic_q_bh"] = np.nan
    summary["spread_q_bh"] = np.nan
    for sample_type, idx in summary[summary.year.isna()].groupby("sample_type").groups.items():
        block = summary.loc[idx]
        summary.loc[idx, "rank_ic_q_bh"] = bh_adjust(block.rank_ic_p_raw)
        summary.loc[idx, "spread_q_bh"] = bh_adjust(block.spread_p_raw)
    return daily, summary


def main() -> None:
    ap = argparse.ArgumentParser(description=PACKAGE)
    ap.add_argument("--input", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--include-weekends", action="store_true", help="Include all supplied market_date rows")
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    input_hash_before = sha256_file(args.input)
    d, diag = load_and_prepare(args.input, weekdays_only=not args.include_weekends)
    panel = build_features(d, extreme_threshold=0.50)
    factors = ["mom_20", "mom_60", "mom_120", "mom_252", "mom_12_1",
               "vol_adjusted_mom_60", "reversal_5", "reversal_20", "donchian_55", "trend_50_200"]
    daily, summary = research_factor_panel(panel, factors)
    daily.to_csv(args.output / "daily_factor_observations_v0131.csv", index=False)
    summary.to_csv(args.output / "factor_horizon_summary_v0131.csv", index=False)
    yearly = summary[summary.year.notna()].copy()
    yearly.to_csv(args.output / "factor_yearly_stability_v0131.csv", index=False)
    event_cols = ["symbol", "market_date", "open", "high", "low", "close", "volume", "value",
                  "event_close_return", "event_open_gap", "event_intraday_range"]
    panel.loc[panel.extreme_price_event, event_cols].to_csv(args.output / "extreme_price_event_audit_v0131.csv", index=False)
    # Input hash after read ensures no mutation by this program.
    input_hash_after = sha256_file(args.input)
    meta = {
        "package": PACKAGE, "version": VERSION, "status": "COMPLETED_EXPLORATORY_RESEARCH_NOT_TRADE_APPROVED",
        "input_path": str(args.input.resolve()), "input_sha256_before": input_hash_before,
        "input_sha256_after": input_hash_after, "input_hash_unchanged": input_hash_before == input_hash_after,
        **diag,
        "factors": factors, "forward_horizons_observations": [5, 20, 60],
        "rank_ic_zero_tolerance": RANK_IC_ZERO_TOLERANCE,
        "positive_ic_date_pct_definition": "percentage of daily rank IC values strictly greater than 1e-12; values in [-1e-12, +1e-12] are treated as numerical zero and not counted as positive",
        "extreme_event_censoring_sensitivity": "parallel EXTREME_EVENT_CENSORED sample; event threshold 50% for absolute close return, open gap, or intraday range; signal lookback and forward outcome windows crossing event days are excluded",
        "extreme_price_event_rows": int(panel.extreme_price_event.sum()),
        "execution_timing": "factor computed after market_date close; hypothetical entry at next observed instrument open; exit at close after H subsequent valid observations",
        "cross_section_min_symbols": 15, "portfolio_costs": "NOT MODELED; gross forward-return diagnostics only",
        "price_adjustment_status": "UNKNOWN_RAW_EXCHANGE_CANDLES; no split/dividend/total-return adjustment applied by this module",
        "universe_status": "CORE39 CURRENT-UNIVERSE SURVIVOR SAMPLE; survivorship and historical membership bias remain",
        "calendar_status": "weekday-only conservative baseline by default; no authoritative MOEX calendar join",
        "orders_sent": False, "quik_used": False,
        "limitations": [
            "Exploratory cross-sectional predictive study, not a tradable strategy backtest.",
            "No broker fees, spread, slippage, market impact, lot-size or capacity model.",
            "No dividend total-return adjustment; source price-adjustment provenance is UNKNOWN.",
            "No authoritative full corporate-actions adjustment or historical universe membership reconstruction.",
            "CORE39 survivor universe creates survivorship and selection bias.",
            "Overlapping forward-return horizons require cautious inference; HAC lag is set to horizon-1.",
            "Benjamini-Hochberg q-values are exploratory multiple-testing controls, not proof of out-of-sample edge."
        ],
        "outputs": ["daily_factor_observations_v0131.csv", "factor_horizon_summary_v0131.csv", "factor_yearly_stability_v0131.csv"]
    }
    (args.output / "daily_strategy_lab_run_summary_v0131.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    clean_overall = summary[(summary.year.isna()) & (summary.sample_type == "EXTREME_EVENT_CENSORED")].copy()
    clean_overall = clean_overall.sort_values(["spread_q_bh", "mean_top_minus_bottom"], ascending=[True, False])
    report_table = [
        "| Factor | Horizon | Mean rank IC | Top quintile forward return | Top-bottom spread | HAC t (spread) | BH q (spread) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for _, r in clean_overall.head(8).iterrows():
        report_table.append(
            f"| {r.factor} | {int(r.horizon_days)} | {r.mean_rank_ic:.4f} | "
            f"{r.mean_top_quintile_fwd_return:.2%} | {r.mean_top_minus_bottom:.2%} | "
            f"{r.spread_hac_t:.2f} | {r.spread_q_bh:.4f} |"
        )
    lines = [
        "# Project Alpha — Daily Strategy Lab v0.1.3.2",
        "",
        "## Purpose",
        "Exploratory cross-sectional factor research on MOEX D1 data. This is not a trade-approved backtest.",
        "",
        "## Run summary",
        f"- Input rows: {diag['source_rows']:,}; symbols: {diag['source_symbols']}",
        f"- Source dates: {diag['source_first_date']} — {diag['source_last_date']}",
        f"- Research rows after filters: {diag['research_rows_after_filters']:,}; symbols: {diag['research_symbols']}",
        f"- Weekday-only baseline: {not args.include_weekends}",
        f"- Zero-volume/positive-value rows excluded: {diag['zero_volume_positive_value_rows']}",
        "",
        "## Research design",
        "- Factors: 20/60/120/252-observation momentum, 12-1 momentum, volatility-adjusted 60-observation momentum, 5/20-observation reversal, 55-observation Donchian breakout, EMA50/EMA200 trend spread.",
        "- Both RAW and EXTREME_EVENT_CENSORED samples are reported. The latter excludes factor lookbacks and forward windows crossing a 50% close-return, open-gap, or intraday-range event; this is a sensitivity, not an assertion that every such event is bad data.",
        "- Horizons: 5, 20, 60 subsequent valid observations.",
        "- Timing: factor after close t; entry next observed open; exit close after H subsequent observations.",
        "- Cross-section: at least 15 symbols; top and bottom 20% equal-weight groups; rank IC and top-minus-bottom spread.",
        "- Inference: Newey-West/HAC standard errors with lag H-1; Benjamini-Hochberg q-values across factor/horizon tests.",
        "",
        "## First-pass event-censored candidates",
        *report_table,
        "",
        "Returns in the table are forward holding-period diagnostics, not portfolio CAGR or a net trading result.",
        "",
        "## Numerical classification",
        "- Positive rank-IC date percentage counts only observations with `rank_ic > 1e-12`. Values in `[-1e-12, +1e-12]` are treated as numerical zero to prevent floating-point sign flips from changing annual/overall percentages. Raw rank IC values and all return/inference calculations are unchanged.",
        "",
        "## Critical limitations",
        "- No costs, dividend total return, verified split-adjustment provenance, authoritative calendar, or historical universe reconstruction.",
        "- CORE39 is a current survivor sample and is not a historically investable universe.",
        "- Weekday-only is a conservative filter, not an authoritative exchange-calendar solution.",
        "- Results are signal diagnostics only; no orders or QUIK connection.",
        "",
        "## Outputs",
        "- `factor_horizon_summary_v0131.csv`: aggregate factor/horizon metrics and BH q-values, separately for RAW and EXTREME_EVENT_CENSORED samples.",
        "- `extreme_price_event_audit_v0131.csv`: flagged extreme daily price observations for review.",
        "- `factor_yearly_stability_v0131.csv`: annual stability breakdown.",
        "- `daily_factor_observations_v0131.csv`: date-level IC and quintile spreads.",
        "- `daily_strategy_lab_run_summary_v0131.json`: provenance and limitations.",
        ""
    ]
    (args.output / "RUN_REPORT_DAILY_STRATEGY_LAB_V0131.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"COMPLETE symbols={diag['research_symbols']} rows={diag['research_rows_after_filters']} factor_horizon_rows={len(summary[summary.year.isna()])} extreme_events={int(panel.extreme_price_event.sum())} output={args.output}")

if __name__ == "__main__":
    main()
