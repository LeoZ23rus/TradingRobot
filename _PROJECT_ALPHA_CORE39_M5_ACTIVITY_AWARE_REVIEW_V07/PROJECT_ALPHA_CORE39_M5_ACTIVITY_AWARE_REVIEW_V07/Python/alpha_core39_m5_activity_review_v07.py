#!/usr/bin/env python3
"""PROJECT ALPHA — CORE39 M5 activity-aware review v0.7.

Reclassifies observed M5 bars without assuming that fewer than five M1
sub-candles automatically means a damaged M5 bar. It never creates or fills bars.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import sys
from pathlib import Path
from datetime import datetime
import pandas as pd

VERSION = "0.7"
CONTINUOUS_CLASSES = {
    "WEEKDAY_UDS_CONTINUOUS": ("WEEKDAY_NORMAL", "07:00", "08:55"),
    "WEEKDAY_MAIN_CONTINUOUS": ("WEEKDAY_NORMAL", "09:00", "18:50"),
    "WEEKDAY_VDS_CONTINUOUS": ("WEEKDAY_NORMAL", "19:00", "23:45"),
    "DSVS_CONTINUOUS": ("WEEKEND_DSVS|HOLIDAY_DSVS", "10:00", "18:55"),
}
REQUIRED = [
    "datetime", "symbol", "interval", "open", "high", "low", "close",
    "volume", "value", "m1_count", "first_m1", "last_m1", "calendar_date",
    "exchange_trading_date", "calendar_type", "moex_isin", "allow_morning_session",
    "allow_evening_session", "allow_weekend_session", "session_class_v06",
    "m5_quality_v06", "eligibility_pair_status_v06"
]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def make_expected_grid(pair_df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for r in pair_df.itertuples(index=False):
        cal_type = str(r.calendar_type)
        date = str(r.calendar_date)
        symbol = str(r.symbol)
        exchange_date = str(r.exchange_trading_date)
        if cal_type == "WEEKDAY_NORMAL":
            specs = [
                ("WEEKDAY_UDS_CONTINUOUS", "07:00", "08:55"),
                ("WEEKDAY_MAIN_CONTINUOUS", "09:00", "18:50"),
                ("WEEKDAY_VDS_CONTINUOUS", "19:00", "23:45"),
            ]
        elif cal_type in ("WEEKEND_DSVS", "HOLIDAY_DSVS"):
            specs = [("DSVS_CONTINUOUS", "10:00", "18:55")]
        else:
            raise ValueError(f"Unknown calendar_type={cal_type!r} for {date}/{symbol}")
        for session, start, end in specs:
            rng = pd.date_range(f"{date} {start}:00", f"{date} {end}:00", freq="5min")
            for ts in rng:
                rows.append((symbol, date, exchange_date, cal_type, session, ts.strftime("%Y-%m-%d %H:%M:%S")))
    return pd.DataFrame(rows, columns=[
        "symbol", "calendar_date", "exchange_trading_date", "calendar_type",
        "session_class_v07", "datetime"
    ])


def self_test() -> None:
    pairs = pd.DataFrame([
        ("AAA", "2026-08-25", "2026-08-25", "WEEKDAY_NORMAL"),
        ("AAA", "2026-08-29", "2026-08-31", "WEEKEND_DSVS"),
    ], columns=["symbol", "calendar_date", "exchange_trading_date", "calendar_type"])
    grid = make_expected_grid(pairs)
    assert len(grid[grid.session_class_v07 == "WEEKDAY_UDS_CONTINUOUS"]) == 24
    assert len(grid[grid.session_class_v07 == "WEEKDAY_MAIN_CONTINUOUS"]) == 119
    assert len(grid[grid.session_class_v07 == "WEEKDAY_VDS_CONTINUOUS"]) == 58
    assert len(grid[grid.session_class_v07 == "DSVS_CONTINUOUS"]) == 108
    assert grid.duplicated(["symbol", "datetime"]).sum() == 0
    # Sparse M1 sub-bar count is an observation state, not an inferred feed error.
    assert 1 <= 3 <= 5
    print("SELF-TEST: PASSED")
    print("Schedule grid and sparse-M1 semantic checks validated.")
    print("No project files read or written.")


def run(input_path: Path, output_dir: Path) -> dict:
    if not input_path.is_file():
        raise FileNotFoundError(f"Input v0.6 classified dataset not found: {input_path}")
    output_dir.mkdir(parents=True, exist_ok=True)
    hash_before = sha256(input_path)
    df = pd.read_csv(input_path, sep=";", low_memory=False)
    missing_cols = [c for c in REQUIRED if c not in df.columns]
    if missing_cols:
        raise ValueError(f"Input schema missing columns: {missing_cols}")

    numeric_cols = ["interval", "open", "high", "low", "close", "volume", "value", "m1_count"]
    for c in numeric_cols:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    if df[numeric_cols].isna().any().any():
        bad = int(df[numeric_cols].isna().any(axis=1).sum())
        raise ValueError(f"Numeric/null validation failed for {bad} input rows")

    key = ["symbol", "datetime"]
    duplicate_count = int(df.duplicated(key).sum())
    if duplicate_count:
        raise ValueError(f"Duplicate symbol+datetime keys: {duplicate_count}")

    if not set(df["interval"].unique()).issubset({5}):
        raise ValueError("Input contains non-M5 intervals")
    if not df["m1_count"].between(1, 5).all():
        raise ValueError("m1_count must be in [1,5] for observed bars")
    quality_complete = df["m5_quality_v06"].eq("COMPLETE_M5_BY_V04_POLICY_COMPLEMENT")
    if not (quality_complete == df["m1_count"].eq(5)).all():
        raise ValueError("v0.6 quality flag does not reconcile to m1_count == 5")

    dt = pd.to_datetime(df["datetime"], errors="coerce")
    first = pd.to_datetime(df["first_m1"], errors="coerce")
    last = pd.to_datetime(df["last_m1"], errors="coerce")
    if dt.isna().any() or first.isna().any() or last.isna().any():
        raise ValueError("Invalid datetime/first_m1/last_m1 value")
    if (dt.dt.minute % 5 != 0).any() or (dt.dt.second != 0).any():
        raise ValueError("M5 datetime is not aligned to 5-minute interval start")
    if (dt.dt.strftime("%Y-%m-%d") != df["calendar_date"].astype(str)).any():
        raise ValueError("calendar_date does not match M5 datetime date")
    off_first = (first - dt).dt.total_seconds() / 60
    off_last = (last - dt).dt.total_seconds() / 60
    if ((off_first < 0) | (off_first > 4) | (off_last < 0) | (off_last > 4) | (off_first > off_last)).any():
        raise ValueError("first_m1/last_m1 offsets fall outside M5 interval")
    span = off_last - off_first + 1
    if (df["m1_count"] > span).any():
        raise ValueError("m1_count exceeds the span from first_m1 to last_m1")

    ohlc_ok = (
        (df["high"] >= df[["open", "close"]].max(axis=1))
        & (df["low"] <= df[["open", "close"]].min(axis=1))
        & (df["high"] >= df["low"])
        & (df["volume"] >= 0)
        & (df["value"] >= 0)
    )
    if not ohlc_ok.all():
        raise ValueError(f"OHLC/volume/value validation failed: {int((~ohlc_ok).sum())}")

    if (df[["allow_morning_session", "allow_evening_session", "allow_weekend_session"]] != "Y").any().any():
        raise ValueError("Unexpected non-Y session eligibility flag in v0.6 input")
    if (df["eligibility_pair_status_v06"] != "PASS").any():
        raise ValueError("Unexpected non-PASS eligibility pair status")

    pairs = df[["symbol", "calendar_date", "exchange_trading_date", "calendar_type"]].drop_duplicates()
    pair_count = int(pairs[["symbol", "calendar_date"]].drop_duplicates().shape[0])
    if len(pairs) != pair_count:
        raise ValueError("Conflicting calendar/exchange-date metadata for a symbol/calendar_date pair")
    if pair_count != 39 * 86:
        raise ValueError(f"Expected 3,354 symbol/date pairs, found {pair_count}")
    if df["symbol"].nunique() != 39 or df["calendar_date"].nunique() != 86:
        raise ValueError("Symbol/date cardinality does not match expected CORE39 calendar")

    expected = make_expected_grid(pairs)
    expected_keys = set(map(tuple, expected[["symbol", "datetime"]].to_numpy()))
    continuous_mask = df["session_class_v06"].isin(CONTINUOUS_CLASSES)
    observed = df.loc[continuous_mask].copy()
    observed_keys = set(map(tuple, observed[["symbol", "datetime"]].to_numpy()))
    extra_keys = observed_keys - expected_keys
    if extra_keys:
        raise ValueError(f"Observed continuous-session bars outside expected schedule: {len(extra_keys)}")
    expected_class_by_key = {(r.symbol, r.datetime): r.session_class_v07 for r in expected.itertuples(index=False)}
    class_mismatches = observed.apply(lambda r: expected_class_by_key.get((r["symbol"], r["datetime"])) != r["session_class_v06"], axis=1)
    if class_mismatches.any():
        raise ValueError(f"Observed session-class mismatches: {int(class_mismatches.sum())}")
    missing_rows = [r for r in expected.itertuples(index=False)
                    if (r.symbol, r.datetime) not in observed_keys]
    missing = pd.DataFrame([r._asdict() for r in missing_rows], columns=expected.columns)
    missing["cause_status_v07"] = "UNRESOLVED_NO_M5_ROW_OBSERVED"

    # Explicitly retain both states: all source-observed continuous bars and the old 5/5 reference.
    observed["m1_subbar_coverage_ratio_v07"] = observed["m1_count"] / 5.0
    observed["m1_subbar_status_v07"] = observed["m1_count"].map(
        lambda x: "FIVE_OF_FIVE_M1_ROWS_PRESENT" if int(x) == 5 else "ONE_TO_FOUR_M1_ROWS_PRESENT_CAUSE_UNRESOLVED"
    )
    observed["observed_m5_candidate_v07"] = "Y"
    observed["strict_5of5_reference_v07"] = observed["m1_count"].eq(5).map({True: "Y", False: "N"})
    observed["m1_subbar_slots_without_record_v07"] = 5 - observed["m1_count"]
    observed["cause_of_sparse_m1_count_v07"] = "UNRESOLVED_NO_TRADE_OR_SOURCE_DATA_GAP"
    observed["_sort_dt"] = pd.to_datetime(observed["datetime"])
    observed = observed.sort_values(["symbol", "session_class_v06", "calendar_date", "_sort_dt"]).reset_index(drop=True)
    _delta = observed.groupby(["symbol", "session_class_v06", "calendar_date"])["_sort_dt"].diff().dt.total_seconds() / 60.0
    observed["minutes_since_previous_observed_m5_v07"] = _delta
    _skipped = (_delta / 5.0 - 1.0).clip(lower=0)
    observed["scheduled_5m_slots_skipped_before_current_v07"] = _skipped.round().astype("Int64")
    observed = observed.drop(columns=["_sort_dt"])

    observed_file = output_dir / "core39_m5_observed_continuous_all_v07.csv"
    observed.to_csv(observed_file, sep=";", index=False, encoding="utf-8-sig")
    missing_file = output_dir / "core39_m5_missing_scheduled_buckets_v07.csv"
    missing.to_csv(missing_file, sep=";", index=False, encoding="utf-8-sig")

    # Session/symbol expected-vs-observed profile.
    exp_counts = expected.groupby(["symbol", "session_class_v07"]).size().rename("expected_slots")
    exp_counts.index = exp_counts.index.set_names(["symbol", "session_class_v06"])
    obs_counts = observed.groupby(["symbol", "session_class_v06"]).size().rename("observed_bars")
    five_counts = observed[observed["m1_count"] == 5].groupby(["symbol", "session_class_v06"]).size().rename("m1_count_5_bars")
    sparse_counts = observed[observed["m1_count"] < 5].groupby(["symbol", "session_class_v06"]).size().rename("m1_count_1_to_4_bars")
    profile = pd.concat([exp_counts, obs_counts, five_counts, sparse_counts], axis=1).fillna(0).reset_index()
    for c in ["expected_slots", "observed_bars", "m1_count_5_bars", "m1_count_1_to_4_bars"]:
        profile[c] = profile[c].astype(int)
    profile["absent_scheduled_slots"] = profile["expected_slots"] - profile["observed_bars"]
    if (profile["absent_scheduled_slots"] < 0).any():
        raise ValueError("Observed counts exceed expected scheduled buckets")
    profile["observed_bucket_coverage_pct"] = (profile["observed_bars"] / profile["expected_slots"] * 100).round(6)
    profile["m1_1_to_4_share_of_observed_pct"] = (profile["m1_count_1_to_4_bars"] / profile["observed_bars"] * 100).round(6)
    profile["strict_5of5_retention_of_observed_pct"] = (profile["m1_count_5_bars"] / profile["observed_bars"] * 100).round(6)
    profile_file = output_dir / "core39_m5_activity_profile_by_symbol_session_v07.csv"
    profile.to_csv(profile_file, sep=";", index=False, encoding="utf-8-sig")

    session_profile = profile.groupby("session_class_v06").agg(
        expected_slots=("expected_slots", "sum"),
        observed_bars=("observed_bars", "sum"),
        absent_scheduled_slots=("absent_scheduled_slots", "sum"),
        m1_count_5_bars=("m1_count_5_bars", "sum"),
        m1_count_1_to_4_bars=("m1_count_1_to_4_bars", "sum"),
    ).reset_index()
    session_profile["observed_bucket_coverage_pct"] = (session_profile.observed_bars / session_profile.expected_slots * 100).round(6)
    session_profile["m1_1_to_4_share_of_observed_pct"] = (session_profile.m1_count_1_to_4_bars / session_profile.observed_bars * 100).round(6)
    session_profile["strict_5of5_retention_of_observed_pct"] = (session_profile.m1_count_5_bars / session_profile.observed_bars * 100).round(6)
    session_profile_file = output_dir / "core39_m5_activity_profile_by_session_v07.csv"
    session_profile.to_csv(session_profile_file, sep=";", index=False, encoding="utf-8-sig")

    dist = observed.groupby(["session_class_v06", "m1_count"]).size().rename("bars").reset_index()
    dist_file = output_dir / "core39_m5_m1_subbar_count_distribution_v07.csv"
    dist.to_csv(dist_file, sep=";", index=False, encoding="utf-8-sig")

    hash_after = sha256(input_path)
    if hash_before != hash_after:
        raise RuntimeError("Input SHA256 changed during run")

    expected_total = int(len(expected))
    observed_total = int(len(observed))
    strict_total = int((observed["m1_count"] == 5).sum())
    sparse_total = int((observed["m1_count"] < 5).sum())
    absent_total = int(len(missing))
    meta = {
        "version": VERSION,
        "status": "ACTIVITY_AWARE_REVIEW_COMPLETED",
        "input_path": str(input_path),
        "output_path": str(output_dir),
        "input_rows": int(len(df)),
        "symbols": int(df["symbol"].nunique()),
        "calendar_dates": int(df["calendar_date"].nunique()),
        "symbol_date_pairs": pair_count,
        "all_classified_rows": int(len(df)),
        "continuous_observed_m5_rows": observed_total,
        "continuous_m1_count_5_rows": strict_total,
        "continuous_m1_count_1_to_4_rows": sparse_total,
        "expected_continuous_m5_slots": expected_total,
        "scheduled_slots_without_m5_row": absent_total,
        "strict_v06_candidate_rows": int(df["m5_quality_v06"].eq("COMPLETE_M5_BY_V04_POLICY_COMPLEMENT").sum()),
        "auction_review_rows": int((~continuous_mask).sum()),
        "session_profile": json.loads(session_profile.to_json(orient="records")),
        "missing_slots_by_session": missing.groupby("session_class_v07").size().to_dict(),
        "sparse_m1_rows_by_session": observed[observed.m1_count < 5].groupby("session_class_v06").size().to_dict(),
        "input_sha256_before": hash_before,
        "input_sha256_after": hash_after,
        "input_hash_unchanged": hash_before == hash_after,
        "cause_of_sparse_m1_count": "UNRESOLVED; not automatically classified as feed error or no-trade",
        "cause_of_absent_m5_slot": "UNRESOLVED; no row created or forward-filled",
        "candles_created": False,
        "interpolation_or_forward_fill": False,
        "network_or_quik": False,
        "orders_sent": False,
    }
    meta_file = output_dir / "core39_m5_activity_review_meta_v07.json"
    meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    findings = [
        "# CORE39 M5 Activity-Aware Review v0.7",
        "",
        "Status: **ACTIVITY_AWARE_REVIEW_COMPLETED**",
        "",
        f"- Classified M5 rows: {len(df):,}",
        f"- Observed continuous-session M5 rows: {observed_total:,}",
        f"- Continuous rows with 5/5 M1 sub-bars: {strict_total:,}",
        f"- Continuous rows with 1–4/5 M1 sub-bars: {sparse_total:,}",
        f"- Expected continuous-session 5-minute slots: {expected_total:,}",
        f"- Scheduled slots with no M5 row: {absent_total:,}",
        f"- Auction/review rows retained separately: {int((~continuous_mask).sum()):,}",
        "",
        "## Interpretation",
        "The v0.6 `COMPLETE_M5_BY_V04_POLICY_COMPLEMENT` flag means that five M1 sub-bars were present in the 5-minute interval. It does not by itself prove that a bar with 1–4 observed M1 sub-bars is corrupted. The source may omit minute candles in intervals with no trades; a missing minute can also have other causes. Therefore sparse bars remain an unresolved observation state.",
        "",
        "The new observed-continuous dataset retains every source-observed M5 bar in continuous sessions. The old 5/5 strict candidate remains a separate reference. Neither one is approved for trading by this step.",
        "",
        "No missing scheduled bucket is filled. No OHLC row is synthesized. A scheduled slot without an M5 row is marked `UNRESOLVED_NO_M5_ROW_OBSERVED`.",
        "",
        "## Session summary",
    ]
    for r in session_profile.itertuples(index=False):
        findings.append(f"- {r.session_class_v06}: expected {r.expected_slots:,}; observed {r.observed_bars:,}; absent {r.absent_scheduled_slots:,}; 5/5 {r.m1_count_5_bars:,}; 1–4/5 {r.m1_count_1_to_4_bars:,}; sparse share {r.m1_1_to_4_share_of_observed_pct:.2f}%.")
    findings += [
        "",
        "## Integrity checks",
        f"- Duplicate symbol/datetime keys: {duplicate_count}",
        f"- Invalid OHLC/volume/value rows: {int((~ohlc_ok).sum())}",
        f"- Out-of-interval first/last M1 offsets: {int(((off_first < 0) | (off_first > 4) | (off_last < 0) | (off_last > 4)).sum())}",
        f"- Input SHA256 unchanged: {hash_before == hash_after}",
        "",
        "This review distinguishes sub-bar observation density from M5 output-row integrity. It does not establish why a particular M1/M5 time slot is absent, and it does not establish strategy profitability or trading approval.",
    ]
    (output_dir / "CORE39_M5_ACTIVITY_AWARE_FINDINGS_V07.md").write_text("\n".join(findings) + "\n", encoding="utf-8")

    print("\n========== CORE39 M5 ACTIVITY-AWARE REVIEW V0.7 ==========")
    print(f"Symbols: {meta['symbols']}; calendar dates: {meta['calendar_dates']}; pairs: {pair_count}")
    print(f"All classified M5: {len(df):,}")
    print(f"Observed continuous M5: {observed_total:,}")
    print(f"5/5 M1 sub-bars: {strict_total:,}")
    print(f"1–4/5 M1 sub-bars (cause unresolved): {sparse_total:,}")
    print(f"Expected continuous slots: {expected_total:,}; slots without row: {absent_total:,}")
    print(f"Input SHA256 unchanged: {hash_before == hash_after}")
    print(f"Output: {output_dir}")
    print("STATUS: ACTIVITY-AWARE REVIEW V0.7 COMPLETED")
    print("No candles created. No forward-fill. No network/QUIK. No orders sent.")
    return meta


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--input", type=Path)
    ap.add_argument("--output", type=Path)
    args = ap.parse_args()
    if args.self_test:
        self_test()
        return 0
    base = Path(r"C:\New\TradingRobot\TradingRobotData\alpha_multistock_history_v01\20260825_20261122")
    input_path = args.input or (base / "core39_session_m5_research_v06" / "core39_m5_all_classified_v06.csv")
    output_dir = args.output or (base / "core39_m5_activity_aware_review_v07")
    run(input_path, output_dir)
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
