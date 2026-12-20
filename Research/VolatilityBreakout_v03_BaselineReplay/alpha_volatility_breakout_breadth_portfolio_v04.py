from __future__ import annotations
import json, math
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(r"C:\New\TradingRobot\Research")
PKG = ROOT / "VolatilityBreakout_v02"
BASELINE_REPLAY = ROOT / "VolatilityBreakout_v03_BaselineReplay"
OUT = ROOT / "VolatilityBreakout_v04_BreadthPortfolio"
CAPITAL, COST_BPS = 1_000_000.0, 5.0
COST_PCT = COST_BPS / 100.0  # 5 bps = 0.05 percent
CAPS = [3, 5, 8]
ATOL, RTOL = 1e-6, 1e-9

CAND = PKG / "core39_volatility_breakout_candidate_signals_v02.csv"
BREADTH = PKG / "MarketBreadth_Research_v03" / "market_breadth_robustness_events_v03.csv"
REF_DEC = PKG / "core39_volatility_breakout_execution_decision_log_v02.csv"
REF_FILLS = PKG / "core39_volatility_breakout_fills_v02.csv"
REF_DAILY = PKG / "core39_volatility_breakout_daily_equity_v02.csv"
REF_SUMMARY = PKG / "core39_volatility_breakout_summary_v02.csv"
REPLAY_QA = BASELINE_REPLAY / "baseline_replay_qa_v03.json"

BINS = [-0.001, 0.25, 0.50, 0.75, 1.001]
BUCKETS = ["0-25%", "25-50%", "50-75%", "75-100%"]
# Fixed hypothesis: both extreme regimes are prioritized equally.
PRIORITY = {"0-25%": 0, "75-100%": 0, "25-50%": 1, "50-75%": 2}


def require_files(paths):
    missing = [str(p) for p in paths if not p.exists()]
    if missing:
        raise FileNotFoundError("Missing required files:\n" + "\n".join(missing))


def dtstr(x):
    return pd.Timestamp(x).strftime("%Y-%m-%d %H:%M:%S")


def load_inputs():
    require_files([CAND, BREADTH, REF_DEC, REF_FILLS, REF_DAILY, REF_SUMMARY, REPLAY_QA])
    prior_qa = json.loads(REPLAY_QA.read_text(encoding="utf-8"))
    if prior_qa.get("status") != "PASS":
        raise RuntimeError("Baseline Replay v03 QA is not PASS; variants are blocked.")

    c = pd.read_csv(CAND, encoding="utf-8-sig")
    b = pd.read_csv(BREADTH, usecols=[
        "signal_id", "breadth_loo", "breadth_all", "time_split", "session_class_v06"
    ], encoding="utf-8-sig")
    if c.signal_id.duplicated().any() or b.signal_id.duplicated().any():
        raise RuntimeError("Duplicate signal_id in candidate or breadth input")
    e = c.merge(b, on="signal_id", how="left", validate="one_to_one")
    if len(e) != len(c) or e.breadth_loo.isna().any() or e.time_split.isna().any():
        raise RuntimeError("Candidate-to-breadth mapping or split labels incomplete")

    for col in ["signal_datetime", "entry_datetime", "exit_datetime"]:
        e[col] = pd.to_datetime(e[col], errors="raise")
    numeric = ["entry_price", "exit_price", "breakout_strength", "volume_ratio",
               "atr_pct_at_signal", "breadth_loo", "breadth_all"]
    for col in numeric:
        e[col] = pd.to_numeric(e[col], errors="raise")
    if not np.isfinite(e[numeric].to_numpy(dtype=float)).all():
        raise RuntimeError("Non-finite numeric input")
    if ((e.breadth_loo < 0) | (e.breadth_loo > 1)).any():
        raise RuntimeError("breadth_loo outside [0,1]")

    e["breadth_bucket"] = pd.cut(e.breadth_loo, bins=BINS, labels=BUCKETS).astype("object")
    if e.breadth_bucket.isna().any():
        raise RuntimeError("Unbucketed breadth values")
    e["breadth_priority"] = e.breadth_bucket.map(PRIORITY).astype(int)

    split_counts = e.groupby("exchange_trading_date").time_split.nunique()
    if (split_counts > 1).any():
        raise RuntimeError("Train/test label varies within a trading date")
    split = e.groupby("exchange_trading_date").time_split.first().to_dict()
    train_dates = sorted(d for d, v in split.items() if v == "EARLY_70_TRAIN")
    test_dates = sorted(d for d, v in split.items() if v == "LATE_30_TEST")
    if not train_dates or not test_dates or max(train_dates) >= min(test_dates):
        raise RuntimeError("Invalid chronological split")

    refs = {
        "dec": pd.read_csv(REF_DEC, encoding="utf-8-sig"),
        "fills": pd.read_csv(REF_FILLS, encoding="utf-8-sig"),
        "daily": pd.read_csv(REF_DAILY, encoding="utf-8-sig"),
        "summary": pd.read_csv(REF_SUMMARY, encoding="utf-8-sig"),
    }
    return e, refs, train_dates, test_dates


def decision_row(variant, cap, r, rank, label, open_before, cash_before, slot, assigned):
    return {
        "variant": variant, "position_limit": cap, "signal_id": r["signal_id"],
        "symbol": str(r["symbol"]), "signal_datetime": dtstr(r["signal_datetime"]),
        "entry_datetime": dtstr(r["entry_datetime"]),
        "exchange_trading_date": str(r["exchange_trading_date"]),
        "entry_rank_at_timestamp": rank, "decision": label,
        "open_positions_before_decision": open_before,
        "available_cash_before_decision_rub": cash_before,
        "slot_target_rub": slot, "assigned_notional_rub": assigned,
        "breadth_loo": float(r["breadth_loo"]),
        "breadth_bucket": str(r["breadth_bucket"]),
        "breadth_priority": int(r["breadth_priority"]),
    }


def simulate(events, cap, variant, all_dates):
    slot, cash = CAPITAL / cap, CAPITAL
    active, decisions, fills, daily = [], [], [], []
    max_positions = 0
    reject_mask = events.breadth_bucket.eq("50-75%") if variant == "MID_ZONE_EXCLUSION" else pd.Series(False, index=events.index)
    rejected_ids = set(events.index[reject_mask])
    filtered_count = len(rejected_ids)

    for day in all_dates:
        de = events[events.exchange_trading_date.astype(str) == day].copy()
        timeline = sorted(set(de.entry_datetime.tolist()) | set(de.exit_datetime.tolist()))
        for ts in timeline:
            batch = de[de.entry_datetime == ts]
            # Screened-out signals are logged but do not rank or consume slots.
            rejected = batch[batch.index.isin(rejected_ids)]
            for r in rejected.to_dict("records"):
                decisions.append(decision_row(variant, cap, r, None,
                    "REJECTED_BREADTH_FILTER", len(active), cash, slot, 0.0))

            eligible = batch[~batch.index.isin(rejected_ids)].copy()
            if variant == "BREADTH_RANKING":
                eligible = eligible.sort_values(
                    ["breadth_priority", "breakout_strength", "symbol"],
                    ascending=[True, False, True], kind="mergesort")
            else:
                # Exact v02 order: breakout_strength DESC, symbol ASC.
                eligible = eligible.sort_values(
                    ["breakout_strength", "symbol"],
                    ascending=[False, True], kind="mergesort")

            for rank, r in enumerate(eligible.to_dict("records"), 1):
                sym = str(r["symbol"])
                open_before, cash_before, assigned = len(active), cash, 0.0
                # Keep original v02 decision precedence.
                if open_before >= cap:
                    label = "REJECTED_POSITION_LIMIT"
                elif any(p["symbol"] == sym for p in active):
                    label = "REJECTED_SYMBOL_ALREADY_OPEN"
                elif cash <= 1e-9:
                    label = "REJECTED_INSUFFICIENT_CASH"
                else:
                    assigned = min(slot, cash)
                    label = ("SELECTED_FULL_SLOT" if np.isclose(assigned, slot, atol=1e-8, rtol=0)
                             else "SELECTED_PARTIAL_AVAILABLE_CASH")
                    gross_ret = (float(r["exit_price"]) / float(r["entry_price"]) - 1) * 100
                    net_ret = gross_ret - COST_PCT
                    gross_pnl = assigned * gross_ret / 100
                    net_pnl = assigned * net_ret / 100
                    active.append({"symbol": sym, "exit_datetime": r["exit_datetime"],
                                   "notional": assigned, "net_pnl": net_pnl})
                    cash -= assigned
                    max_positions = max(max_positions, len(active))
                    fills.append({
                        "variant": variant, "signal_id": r["signal_id"], "symbol": sym,
                        "signal_datetime": dtstr(r["signal_datetime"]),
                        "entry_datetime": dtstr(r["entry_datetime"]),
                        "exit_datetime": dtstr(r["exit_datetime"]),
                        "exchange_trading_date": day,
                        "entry_price": float(r["entry_price"]), "exit_price": float(r["exit_price"]),
                        "breakout_strength": float(r["breakout_strength"]),
                        "volume_ratio": float(r["volume_ratio"]),
                        "atr_pct_at_signal": float(r["atr_pct_at_signal"]),
                        "breadth_loo": float(r["breadth_loo"]),
                        "breadth_bucket": str(r["breadth_bucket"]),
                        "breadth_priority": int(r["breadth_priority"]),
                        "notional": assigned, "gross_return_pct": gross_ret,
                        "cost_bps_round_trip": COST_BPS, "net_return_pct": net_ret,
                        "gross_pnl": gross_pnl, "net_pnl": net_pnl,
                        "lookback_bars": int(r["lookback_bars"]),
                        "volume_threshold": float(r["volume_threshold"]),
                        "horizon_bars": int(r["horizon_bars"]),
                        "position_limit": cap, "slot_notional": slot,
                        "run_label": f"BASE_CAP{cap}" if variant == "BASELINE" else f"{variant}_CAP{cap}",
                    })
                decisions.append(decision_row(variant, cap, r, rank, label,
                                              open_before, cash_before, slot, assigned))

            # Entries first; an expiring position still occupied a slot above.
            closing = [p for p in active if p["exit_datetime"] == ts]
            for p in closing:
                cash += p["notional"] + p["net_pnl"]
            active = [p for p in active if p["exit_datetime"] != ts]

        if active:
            raise RuntimeError(f"Open positions remain after {day}: {active}")
        previous = daily[-1]["equity"] if daily else CAPITAL
        daily.append({"variant": variant, "date": day, "equity": cash,
                      "net_pnl": cash - previous, "position_limit": cap,
                      "run_label": f"BASE_CAP{cap}" if variant == "BASELINE" else f"{variant}_CAP{cap}"})

    return pd.DataFrame(decisions), pd.DataFrame(fills), pd.DataFrame(daily), max_positions, filtered_count


def compare(name, ref, calc, keys, numeric_cols, exact_cols):
    out = {"name": name, "reference_rows": len(ref), "replayed_rows": len(calc),
           "missing_or_extra_rows": 0, "column_mismatches": {}, "max_abs_diff": {}}
    m = ref.merge(calc, on=keys, how="outer", suffixes=("_ref", "_calc"), indicator=True)
    out["missing_or_extra_rows"] = int((m._merge != "both").sum())
    both = m[m._merge == "both"]
    for c in exact_cols:
        a, b = both[f"{c}_ref"].fillna("").astype(str), both[f"{c}_calc"].fillna("").astype(str)
        out["column_mismatches"][c] = int((a != b).sum())
    for c in numeric_cols:
        a, b = pd.to_numeric(both[f"{c}_ref"], errors="coerce"), pd.to_numeric(both[f"{c}_calc"], errors="coerce")
        diff = (a - b).abs()
        out["max_abs_diff"][c] = float(diff.max()) if len(diff) else 0.0
        out["column_mismatches"][c] = int((~np.isclose(a, b, atol=ATOL, rtol=RTOL, equal_nan=True)).sum())
    out["pass"] = out["missing_or_extra_rows"] == 0 and all(v == 0 for v in out["column_mismatches"].values())
    return out


def mdd(values):
    s = pd.Series(values, dtype=float)
    return float(((s / s.cummax()) - 1).min() * 100) if len(s) else 0.0


def stats(variant, cap, period, day, fills, train_end, filtered, max_pos):
    if period == "ALL_PERIOD":
        d, f, start = day, fills, CAPITAL
    elif period == "EARLY_70_TRAIN":
        d = day[day.date <= train_end]
        f = fills[fills.exchange_trading_date <= train_end]
        start = CAPITAL
    else:
        prior = day[day.date <= train_end]
        d = day[day.date > train_end]
        f = fills[fills.exchange_trading_date > train_end]
        start = float(prior.iloc[-1].equity)
    end = float(d.iloc[-1].equity) if len(d) else start
    pnl = float(f.net_pnl.sum()) if len(f) else 0.0
    pos_pnl = float(f.loc[f.net_pnl > 0, "net_pnl"].sum()) if len(f) else 0.0
    neg_pnl = float(f.loc[f.net_pnl < 0, "net_pnl"].sum()) if len(f) else 0.0
    pf = pos_pnl / abs(neg_pnl) if neg_pnl < 0 else (math.inf if pos_pnl > 0 else 0.0)
    prev_eq = [start] + d.equity.astype(float).tolist()[:-1]
    rets = d.net_pnl.astype(float).to_numpy() / np.asarray(prev_eq, dtype=float) if len(d) else np.array([])
    sd = np.std(rets, ddof=1) if len(rets) > 1 else 0.0
    sharpe = float(np.mean(rets) / sd * np.sqrt(252)) if sd > 0 else 0.0
    return {
        "variant": variant, "position_limit": cap, "period": period,
        "filtered_signals": filtered, "executed_trades": int(len(f)),
        "unique_symbols": int(f.symbol.nunique()) if len(f) else 0,
        "trading_days_with_trades": int(f.exchange_trading_date.nunique()) if len(f) else 0,
        "start_equity_rub": start, "ending_equity_rub": end, "net_pnl_rub": pnl,
        "return_pct": (end / start - 1) * 100 if start else 0.0,
        "max_drawdown_pct": mdd([start] + d.equity.astype(float).tolist()),
        "profit_factor_net": pf,
        "win_rate_pct": float((f.net_pnl > 0).mean() * 100) if len(f) else 0.0,
        "avg_net_trade_bps": float(f.net_return_pct.mean() * 100) if len(f) else 0.0,
        "daily_sharpe_annualized": sharpe,
        "positive_days": int((d.net_pnl > 1e-10).sum()),
        "negative_days": int((d.net_pnl < -1e-10).sum()),
        "zero_trade_days": int((d.net_pnl.abs() <= 1e-10).sum()),
        "max_concurrent_positions": max_pos,
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    print("1. Loading inputs...")
    events, refs, train_dates, test_dates = load_inputs()
    print("Candidate events:", len(events))
    print("LOO breadth buckets:\n", events.breadth_bucket.value_counts().reindex(BUCKETS).to_string())
    print("Sessions:\n", events.session_class_v06.value_counts().to_string())
    print("Train:", len(train_dates), "dates through", max(train_dates))
    print("Test:", len(test_dates), "dates from", min(test_dates))

    all_dates = sorted(refs["daily"].date.astype(str).unique())
    train_end = max(train_dates)
    variants = ["BASELINE", "MID_ZONE_EXCLUSION", "BREADTH_RANKING"]
    decisions_all, fills_all, daily_all = [], [], []
    max_pos, filtered_n, baseline_checks = {}, {}, []

    print("\n2. Running portfolio variants...")
    for variant in variants:
        for cap in CAPS:
            print(f"  {variant} / Cap{cap}")
            d, f, day, maxp, filt = simulate(events, cap, variant, all_dates)
            decisions_all.append(d); fills_all.append(f); daily_all.append(day)
            max_pos[(variant, cap)] = maxp; filtered_n[(variant, cap)] = filt
            if variant != "BASELINE":
                continue

            rd = refs["dec"][refs["dec"].position_limit == cap].copy()
            cd = d.copy()
            dc = compare(f"decisions_cap{cap}", rd, cd,
                ["position_limit", "signal_id"],
                ["entry_rank_at_timestamp", "open_positions_before_decision",
                 "available_cash_before_decision_rub", "slot_target_rub", "assigned_notional_rub"],
                ["symbol", "decision"])

            rf = refs["fills"][refs["fills"].position_limit == cap].copy()
            fc = compare(f"fills_cap{cap}", rf, f,
                ["position_limit", "signal_id"],
                ["entry_price", "exit_price", "breakout_strength", "volume_ratio", "atr_pct_at_signal",
                 "notional", "gross_return_pct", "cost_bps_round_trip", "net_return_pct", "gross_pnl",
                 "net_pnl", "lookback_bars", "volume_threshold", "horizon_bars", "slot_notional"],
                ["symbol", "signal_datetime", "entry_datetime", "exit_datetime", "exchange_trading_date", "run_label"])

            rday = refs["daily"][refs["daily"].position_limit == cap].copy()
            yc = compare(f"daily_cap{cap}", rday, day,
                ["position_limit", "date"], ["equity", "net_pnl"], ["run_label"])
            expected = refs["summary"][refs["summary"].position_limit == cap].iloc[0]
            count_equity_ok = (len(f) == int(expected.executed_trades)
                and np.isclose(float(day.iloc[-1].equity), float(expected.ending_equity_rub), atol=ATOL, rtol=RTOL)
                and maxp <= cap)
            baseline_checks.append({"cap": cap, "decision_check": dc, "fill_check": fc,
                "daily_equity_check": yc, "scenario_counts_and_equity_pass": bool(count_equity_ok)})

    decisions = pd.concat(decisions_all, ignore_index=True)
    fills = pd.concat(fills_all, ignore_index=True)
    daily = pd.concat(daily_all, ignore_index=True)
    baseline_pass = all(x["decision_check"]["pass"] and x["fill_check"]["pass"]
        and x["daily_equity_check"]["pass"] and x["scenario_counts_and_equity_pass"] for x in baseline_checks)

    if not baseline_pass:
        decisions.to_csv(OUT / "portfolio_decisions_v04_partial.csv", index=False, encoding="utf-8-sig")
        fills.to_csv(OUT / "portfolio_fills_v04_partial.csv", index=False, encoding="utf-8-sig")
        daily.to_csv(OUT / "portfolio_daily_equity_v04_partial.csv", index=False, encoding="utf-8-sig")
        qa = {"status": "BASELINE_REPLAY_FAILED", "baseline_checks": baseline_checks,
              "orders_sent": False, "quik_connected": False}
        (OUT / "breadth_portfolio_qa_v04.json").write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")
        raise RuntimeError("Baseline reproduction failed; variant comparison aborted.")

    print("\nBaseline reproduction: PASS for Cap3/Cap5/Cap8.")
    summary_rows = []
    for variant in variants:
        for cap in CAPS:
            day = daily[(daily.variant == variant) & (daily.position_limit == cap)].copy()
            f = fills[(fills.variant == variant) & (fills.position_limit == cap)].copy()
            for period in ["ALL_PERIOD", "EARLY_70_TRAIN", "LATE_30_TEST"]:
                summary_rows.append(stats(variant, cap, period, day, f, train_end,
                    filtered_n[(variant, cap)], max_pos[(variant, cap)]))
    summary = pd.DataFrame(summary_rows)

    decisions.to_csv(OUT / "portfolio_decisions_v04.csv", index=False, encoding="utf-8-sig")
    fills.to_csv(OUT / "portfolio_fills_v04.csv", index=False, encoding="utf-8-sig")
    daily.to_csv(OUT / "portfolio_daily_equity_v04.csv", index=False, encoding="utf-8-sig")
    summary.to_csv(OUT / "portfolio_summary_v04.csv", index=False, encoding="utf-8-sig")

    qa = {
        "module": "VOLATILITY_BREAKOUT_BREADTH_PORTFOLIO", "version": "0.4.0",
        "status": "PASS_BASELINE_AND_VARIANTS_COMPLETE", "candidate_events": len(events),
        "breadth_measure": "breadth_loo (leave signal stock out)",
        "session_classes": sorted(events.session_class_v06.dropna().unique().tolist()),
        "train_dates": len(train_dates), "train_end_date": train_end,
        "test_dates": len(test_dates), "test_start_date": min(test_dates),
        "filter_rule": "Reject breadth_loo bucket 50-75%, i.e. (0.50, 0.75]",
        "ranking_rule": "0-25% and 75-100% tied first; 25-50% second; 50-75% third; then breakout_strength DESC and symbol ASC",
        "baseline_checks": baseline_checks, "variants": variants, "caps": CAPS,
        "capital_rub": CAPITAL, "slot_rule": "Fixed initial capital/cap, capped by available cash; no leverage",
        "round_trip_cost_bps": COST_BPS,
        "execution_convention": "Entries before closes at same timestamp; expiring positions still occupy slots during entry processing",
        "orders_sent": False, "quik_connected": False,
        "limitations": ["5 bps is an assumption, not a confirmed broker tariff",
            "No spread, slippage, market impact, lot rounding or partial-fill model",
            "All eligible events in this sample are WEEKDAY_MAIN_CONTINUOUS",
            "Chronological 70/30 split is not an untouched holdout because breadth hypothesis was developed after viewing the sample",
            "Breadth ranking is a fixed diagnostic rule, not an optimized score"]
    }
    (OUT / "breadth_portfolio_qa_v04.json").write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")

    report = f"""# PROJECT ALPHA — Volatility Breakout Breadth Portfolio v0.4

## Variants
- BASELINE: original ranking, breakout_strength DESC then symbol ASC.
- MID_ZONE_EXCLUSION: exclude candidates where leave-signal-stock-out breadth is in (50%, 75%].
- BREADTH_RANKING: 0–25% and 75–100% tied first, 25–50% second, 50–75% third; original breakout ranking within each tier.

## Portfolio rules
- Capital: {CAPITAL:,.0f} RUB; limits: {CAPS}; fixed slot = initial capital / cap, capped by available cash.
- Long-only, no leverage, no overnight holdings; fixed 5 bps round-trip cost.
- Entries are processed before closes at the same timestamp.

## Chronological split
- Train: {len(train_dates)} event dates, ending {train_end}.
- Test: {len(test_dates)} event dates, starting {min(test_dates)}.
- Diagnostic split only, not an untouched holdout: the breadth hypothesis was developed after seeing the full sample.

## Outputs
- portfolio_summary_v04.csv; portfolio_fills_v04.csv; portfolio_decisions_v04.csv; portfolio_daily_equity_v04.csv; breadth_portfolio_qa_v04.json.

## Limitations
No spread, slippage, market impact, lot rounding or partial fills. 5 bps is not a verified broker tariff. All strategy events in this sample are WEEKDAY_MAIN_CONTINUOUS. No QUIK connection or live orders.
"""
    (OUT / "README_V04.md").write_text(report, encoding="utf-8")

    print("\n=== BASELINE CHECKS ===")
    for x in baseline_checks:
        print(f"Cap{x['cap']}: decisions={x['decision_check']['pass']}, fills={x['fill_check']['pass']}, daily={x['daily_equity_check']['pass']}, scenario={x['scenario_counts_and_equity_pass']}")
    print("\n=== PORTFOLIO SUMMARY ===")
    cols = ["variant", "position_limit", "period", "executed_trades", "net_pnl_rub",
            "return_pct", "max_drawdown_pct", "profit_factor_net", "win_rate_pct",
            "daily_sharpe_annualized", "trading_days_with_trades", "max_concurrent_positions"]
    print(summary[cols].to_string(index=False))
    print("\nQA STATUS: PASS_BASELINE_AND_VARIANTS_COMPLETE")
    print("Output:", OUT)

if __name__ == "__main__":
    main()
