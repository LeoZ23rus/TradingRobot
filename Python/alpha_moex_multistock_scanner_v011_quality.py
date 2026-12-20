from __future__ import annotations

import argparse
import bisect
import csv
import math
import sys
from collections import Counter, deque
from datetime import datetime
from pathlib import Path

# ============================================================
# PROJECT ALPHA
# MODULE: MULTI-STOCK SCANNER INDEPENDENT QUALITY AUDIT
# VERSION: 0.1
# MODE: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS
# ============================================================

VERSION = "0.1.1"
SYMBOLS = ["GAZP", "LKOH", "SBER", "OZON", "T"]
DELIMITER = ";"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
WINDOW = 252
LONG_THRESHOLD = 70
DOWN_THRESHOLD = 70
SEPARATION = 15
TOLERANCE = 1e-8
PERCENTILE_DECIMALS = 6

PROJECT_ROOT = Path(__file__).resolve().parents[1]
HISTORY_ROOT = PROJECT_ROOT / "TradingRobotData" / "alpha_multistock_history_v01"
INDICATOR_DIR = "session_indicators_v01"
OUTPUT_DIR = "multistock_scanner_v01"
INPUT_FILE = "alpha_multistock_session_indicators_v01.csv"
HISTORY_FILE = "alpha_multistock_scanner_history_v01.csv"
LATEST_FILE = "alpha_multistock_scanner_latest_v01.csv"
SUMMARY_FILE = "alpha_multistock_scanner_summary_v01.csv"

SCANNER_FIELDS = [
    "scanner_version", "scanner_ready", "scanner_status", "candidate_status",
    "trend_state", "price_vs_ema20", "ema20_slope_3_pct", "ema50_slope_3_pct",
    "momentum_atr_ratio", "rsi_regime", "atr_pct_percentile_252",
    "volatility_regime", "data_continuity_state",
    "long_trend_points", "long_price_points", "long_slope_points",
    "long_momentum_points", "long_rsi_points", "long_volatility_points",
    "long_setup_score", "downside_trend_points", "downside_price_points",
    "downside_slope_points", "downside_momentum_points", "downside_rsi_points",
    "downside_volatility_points", "downside_pressure_score",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(path)
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f, delimiter=DELIMITER)
        if not reader.fieldnames:
            raise ValueError(f"Missing CSV header: {path}")
        rows = []
        for n, row in enumerate(reader, 2):
            if None in row:
                raise ValueError(f"{path.name}:{n}: malformed row width")
            rows.append({k: (v or "").strip() for k, v in row.items() if k is not None})
    return rows


def dt(value: str) -> datetime:
    return datetime.strptime(value, TIME_FORMAT)


def num(value: str, name: str) -> float:
    x = float(value)
    if not math.isfinite(x):
        raise ValueError(f"Non-finite {name}")
    return x


def close(actual: str, expected: float, key: str, field: str, errors: list[str]) -> None:
    try:
        value = num(actual, field)
    except Exception as exc:
        errors.append(f"{key} {field}: {exc}")
        return
    if not math.isclose(value, expected, rel_tol=0.0, abs_tol=TOLERANCE):
        errors.append(f"{key} {field}: actual={value:.12g}, expected={expected:.12g}")


def close_formatted_percentile(actual: str, expected: float, key: str, errors: list[str]) -> None:
    """Validate the six-decimal value actually serialized by Scanner v0.1."""
    try:
        value = num(actual, "atr_pct_percentile_252")
    except Exception as exc:
        errors.append(f"{key} atr_pct_percentile_252: {exc}")
        return

    expected_serialized = float(f"{expected:.{PERCENTILE_DECIMALS}f}")
    if not math.isclose(value, expected_serialized, rel_tol=0.0, abs_tol=1e-12):
        errors.append(
            f"{key} atr_pct_percentile_252: actual={value:.12g}, "
            f"expected_serialized={expected_serialized:.12g} "
            f"(independent_raw={expected:.12g}, decimals={PERCENTILE_DECIMALS})"
        )


def independent_atr_rank(sorted_values: list[float], current: float) -> float:
    return 100.0 * bisect.bisect_right(sorted_values, current) / len(sorted_values)


def independent_volatility(rank: float) -> tuple[int, str]:
    if rank < 10.0:
        return 5, "VERY_LOW"
    if rank <= 80.0:
        return 10, "NORMAL"
    if rank <= 95.0:
        return 5, "ELEVATED"
    return 0, "EXTREME"


def independent_rsi(rsi: float, is_long: bool) -> int:
    if is_long:
        if 50 <= rsi <= 65:
            return 15
        if 65 < rsi <= 70:
            return 10
        if 45 <= rsi < 50:
            return 5
        return 0
    if 35 <= rsi <= 50:
        return 15
    if 30 <= rsi < 35:
        return 10
    if 50 < rsi <= 55:
        return 5
    return 0


def independent_momentum(norm: float, is_long: bool) -> int:
    x = norm if is_long else -norm
    if x >= 0.5:
        return 20
    if x > 0:
        return 10
    return 0


def independent_candidate(long_score: int, down_score: int) -> str:
    if long_score >= LONG_THRESHOLD and long_score - down_score >= SEPARATION:
        return "LONG_SETUP_WATCH"
    if down_score >= DOWN_THRESHOLD and down_score - long_score >= SEPARATION:
        return "DOWNSIDE_PRESSURE_WATCH"
    if long_score >= 60 and down_score >= 60:
        return "CONFLICTED"
    if max(long_score, down_score) >= 60 and abs(long_score - down_score) < SEPARATION:
        return "MIXED"
    return "NO_CLEAR_SETUP"


def validate(date_key: str) -> tuple[int, int, list[str], Counter]:
    root = HISTORY_ROOT / date_key / "coverage_audit_v01"
    indicator_path = root / INDICATOR_DIR / INPUT_FILE
    out_dir = root / OUTPUT_DIR
    input_rows = read_csv(indicator_path)
    output_rows = read_csv(out_dir / HISTORY_FILE)
    latest_rows = read_csv(out_dir / LATEST_FILE)
    summary_rows = read_csv(out_dir / SUMMARY_FILE)

    errors: list[str] = []
    category_counts: Counter = Counter()
    expected_keys = [(r.get("symbol"), r.get("datetime")) for r in input_rows]
    actual_keys = [(r.get("symbol"), r.get("datetime")) for r in output_rows]
    if len(expected_keys) != len(set(expected_keys)):
        errors.append("Input has duplicate (symbol, datetime) keys")
    if len(actual_keys) != len(set(actual_keys)):
        errors.append("Scanner output has duplicate (symbol, datetime) keys")
    if expected_keys != actual_keys:
        errors.append("Scanner history is not a one-to-one, order-preserving copy of source rows")

    if len(output_rows) != len(input_rows):
        errors.append(f"Row count mismatch: input={len(input_rows)}, scanner={len(output_rows)}")

    # Compare key upstream fields and independently recompute every ready score.
    by_symbol: dict[str, list[tuple[dict[str, str], dict[str, str]]]] = {s: [] for s in SYMBOLS}
    source_fields = [
        "datetime", "symbol", "interval", "open", "high", "low", "close", "volume", "value",
        "m1_count", "bar_quality", "session_date", "session_type", "session_phase",
        "phase_permission", "quality_flag", "decision_eligible", "indicator_ready",
        "scanner_input_eligible", "ema20", "ema50", "rsi14", "atr14", "atr_pct", "momentum10",
    ]
    out_map = {(r.get("symbol"), r.get("datetime")): r for r in output_rows}
    for src in input_rows:
        key = (src.get("symbol"), src.get("datetime"))
        out = out_map.get(key)
        if out is None:
            continue
        for field in source_fields:
            if src.get(field, "") != out.get(field, ""):
                errors.append(f"{key} source field changed: {field}")
                break
        if src["symbol"] not in by_symbol:
            errors.append(f"Unexpected symbol: {src['symbol']}")
        else:
            by_symbol[src["symbol"]].append((src, out))

    computed_latest: dict[str, dict[str, str]] = {}
    computed_summary: dict[str, dict[str, int | str]] = {}
    for symbol in SYMBOLS:
        pairs = by_symbol[symbol]
        if not pairs:
            errors.append(f"{symbol}: no source rows")
            continue
        prev_dt = None
        stream = []
        score_counts = Counter()
        intraday_gaps = 0
        first_scanner_dt = ""
        last_source_dt = pairs[-1][0]["datetime"]

        for src, out in pairs:
            stamp = dt(src["datetime"])
            if prev_dt is not None and stamp <= prev_dt:
                errors.append(f"{symbol}: chronology/duplicate error at {src['datetime']}")
            prev_dt = stamp
            if src["scanner_input_eligible"] == "Y":
                stream.append((src, out, stamp))
            else:
                if out["scanner_ready"] != "N":
                    errors.append(f"{symbol} {src['datetime']}: non-eligible row marked scanner-ready")
                if out["long_setup_score"] or out["downside_pressure_score"]:
                    errors.append(f"{symbol} {src['datetime']}: score emitted for non-ready row")
                expected_status = "NOT_DECISION_ELIGIBLE" if src["decision_eligible"] != "Y" else (
                    "INDICATOR_WARMUP" if src["indicator_ready"] != "Y" else "PENDING_SCANNER_CONTEXT"
                )
                # For indicator-ready rows before 252-observation warm-up, candidate must be WARMUP.
                if src["decision_eligible"] == "Y" and src["indicator_ready"] == "Y":
                    # scanner rows are handled below after stream index is known
                    pass
                elif out["scanner_status"] != expected_status:
                    errors.append(f"{symbol} {src['datetime']}: wrong blocked scanner_status")

        sorted_atr: list[float] = []
        atr_queue: deque[float] = deque()
        last_scanner_out = None
        for index, (src, out, stamp) in enumerate(stream):
            atr_pct = num(src["atr_pct"], "atr_pct")
            close_price = num(src["close"], "close")
            ema20 = num(src["ema20"], "ema20")
            ema50 = num(src["ema50"], "ema50")
            rsi_value = num(src["rsi14"], "rsi14")
            atr_value = num(src["atr14"], "atr14")
            momentum_value = num(src["momentum10"], "momentum10")
            if atr_value <= 0:
                errors.append(f"{symbol} {src['datetime']}: ATR is not positive")
                continue
            bisect.insort(sorted_atr, atr_pct)
            atr_queue.append(atr_pct)
            if len(atr_queue) > WINDOW:
                old = atr_queue.popleft()
                pos = bisect.bisect_left(sorted_atr, old)
                if pos >= len(sorted_atr):
                    errors.append(f"{symbol}: internal rolling window error")
                else:
                    sorted_atr.pop(pos)

            ready = len(atr_queue) >= WINDOW and index >= 3
            if not ready:
                if out["scanner_ready"] != "N":
                    errors.append(f"{symbol} {src['datetime']}: scanner warm-up row marked ready")
                if out["scanner_status"] != "SCANNER_CONTEXT_WARMUP" or out["candidate_status"] != "WARMUP":
                    errors.append(f"{symbol} {src['datetime']}: incorrect scanner warm-up labels")
                if out["long_setup_score"] or out["downside_pressure_score"]:
                    errors.append(f"{symbol} {src['datetime']}: scores present during scanner warm-up")
                continue

            prev3_src = stream[index - 3][0]
            prev20 = num(prev3_src["ema20"], "previous ema20")
            prev50 = num(prev3_src["ema50"], "previous ema50")
            slope20 = (ema20 / prev20 - 1.0) * 100.0
            slope50 = (ema50 / prev50 - 1.0) * 100.0
            mom_atr = momentum_value / atr_value
            atr_rank = independent_atr_rank(sorted_atr, atr_pct)
            vol_pts, vol_state = independent_volatility(atr_rank)

            lt = 25 if ema20 > ema50 else 0
            lp = 15 if close_price > ema20 else 0
            ls = (10 if slope20 > 0 else 0) + (5 if slope50 > 0 else 0)
            lm = independent_momentum(mom_atr, True)
            lr = independent_rsi(rsi_value, True)
            lv = vol_pts
            long_score = lt + lp + ls + lm + lr + lv

            dtp = 25 if ema20 < ema50 else 0
            dp = 15 if close_price < ema20 else 0
            ds = (10 if slope20 < 0 else 0) + (5 if slope50 < 0 else 0)
            dm = independent_momentum(mom_atr, False)
            dr = independent_rsi(rsi_value, False)
            dv = vol_pts
            down_score = dtp + dp + ds + dm + dr + dv
            key = f"{symbol} {src['datetime']}"
            for field, expected in {
                "ema20_slope_3_pct": slope20,
                "ema50_slope_3_pct": slope50,
                "momentum_atr_ratio": mom_atr,
            }.items():
                close(out[field], expected, key, field, errors)
            # Scanner v0.1 intentionally writes this percentile to six decimals.
            # Validate against that exact serialization precision rather than
            # incorrectly requiring the unrounded floating-point value.
            close_formatted_percentile(
                out["atr_pct_percentile_252"], atr_rank, key, errors
            )
            expected_trend = "BULLISH" if ema20 > ema50 else ("BEARISH" if ema20 < ema50 else "FLAT")
            expected_price = "ABOVE" if close_price > ema20 else ("BELOW" if close_price < ema20 else "AT")
            if out["trend_state"] != expected_trend:
                errors.append(f"{key}: trend_state mismatch")
            if out["price_vs_ema20"] != expected_price:
                errors.append(f"{key}: price_vs_ema20 mismatch")
            if out["volatility_regime"] != vol_state:
                errors.append(f"{key}: volatility_regime mismatch")
            if out["long_setup_score"] != str(long_score) or out["downside_pressure_score"] != str(down_score):
                errors.append(f"{key}: score mismatch, expected {long_score}/{down_score}, got {out['long_setup_score']}/{out['downside_pressure_score']}")
            if out["scanner_ready"] != "Y" or out["scanner_status"] != "READY":
                errors.append(f"{key}: ready scanner row has wrong flags")

            previous_eligible = src.get("previous_eligible_datetime", "")
            expected_continuity = "FIRST_ELIGIBLE_BAR"
            if previous_eligible:
                pdt = dt(previous_eligible)
                if pdt.date() != stamp.date():
                    expected_continuity = "SESSION_DATE_TRANSITION"
                elif (stamp - pdt).total_seconds() > 300:
                    expected_continuity = "INTRADAY_ELIGIBLE_GAP"
                    intraday_gaps += 1
                else:
                    expected_continuity = "CONTIGUOUS_5M"
            if out["data_continuity_state"] != expected_continuity:
                errors.append(f"{key}: data continuity mismatch")
            candidate = "DATA_GAP_REVIEW" if expected_continuity == "INTRADAY_ELIGIBLE_GAP" else independent_candidate(long_score, down_score)
            if out["candidate_status"] != candidate:
                errors.append(f"{key}: candidate mismatch, expected {candidate}, got {out['candidate_status']}")

            if out["rsi_regime"] != ("OVERSOLD" if rsi_value < 30 else "WEAK" if rsi_value < 45 else "RECOVERING_WEAK" if rsi_value < 50 else "CONSTRUCTIVE" if rsi_value <= 65 else "STRONG_EXTENDED" if rsi_value <= 70 else "OVERBOUGHT"):
                errors.append(f"{key}: rsi_regime mismatch")
            if out["long_trend_points"] != str(lt) or out["long_price_points"] != str(lp) or out["long_slope_points"] != str(ls) or out["long_momentum_points"] != str(lm) or out["long_rsi_points"] != str(lr) or out["long_volatility_points"] != str(lv):
                errors.append(f"{key}: long score component mismatch")
            if out["downside_trend_points"] != str(dtp) or out["downside_price_points"] != str(dp) or out["downside_slope_points"] != str(ds) or out["downside_momentum_points"] != str(dm) or out["downside_rsi_points"] != str(dr) or out["downside_volatility_points"] != str(dv):
                errors.append(f"{key}: downside score component mismatch")

            score_counts[candidate] += 1
            first_scanner_dt = first_scanner_dt or src["datetime"]
            last_scanner_out = {"src": src, "out": out}

        if last_scanner_out:
            computed_latest[symbol] = last_scanner_out
        computed_summary[symbol] = {
            "source_rows": len(pairs),
            "indicator_ready_rows": len(stream),
            "scanner_ready_rows": sum(1 for _, out, _ in stream if out["scanner_ready"] == "Y"),
            "long_watch_rows": score_counts["LONG_SETUP_WATCH"],
            "downside_watch_rows": score_counts["DOWNSIDE_PRESSURE_WATCH"],
            "mixed_rows": score_counts["MIXED"] + score_counts["CONFLICTED"],
            "no_clear_setup_rows": score_counts["NO_CLEAR_SETUP"],
            "data_gap_review_rows": score_counts["DATA_GAP_REVIEW"],
            "intraday_gap_rows": intraday_gaps,
            "first_scanner_datetime": first_scanner_dt,
            "last_source_datetime": last_source_dt,
            "last_scanner_datetime": last_scanner_out["src"]["datetime"] if last_scanner_out else "",
            "latest_long_score": last_scanner_out["out"]["long_setup_score"] if last_scanner_out else "",
            "latest_downside_score": last_scanner_out["out"]["downside_pressure_score"] if last_scanner_out else "",
            "latest_candidate_status": last_scanner_out["out"]["candidate_status"] if last_scanner_out else "NO_SCANNER_READY_ROW",
        }

    # Latest snapshots: one per symbol, selected from the last scanner-ready row.
    latest_map = {r.get("symbol"): r for r in latest_rows}
    if set(latest_map) != set(SYMBOLS):
        errors.append(f"Latest file symbol set mismatch: {sorted(latest_map)}")
    expected_long_order = sorted(
        SYMBOLS,
        key=lambda s: (-int(computed_latest[s]["out"]["long_setup_score"]), s) if s in computed_latest else (0, s),
    )
    expected_down_order = sorted(
        SYMBOLS,
        key=lambda s: (-int(computed_latest[s]["out"]["downside_pressure_score"]), s) if s in computed_latest else (0, s),
    )
    expected_long_rank = {s: str(i + 1) for i, s in enumerate(expected_long_order)}
    expected_down_rank = {s: str(i + 1) for i, s in enumerate(expected_down_order)}
    for symbol, calc in computed_latest.items():
        latest = latest_map.get(symbol)
        if not latest:
            continue
        src = calc["src"]
        out = calc["out"]
        if latest["scanner_datetime"] != src["datetime"]:
            errors.append(f"{symbol}: latest row datetime mismatch")
        if latest["long_setup_score"] != out["long_setup_score"] or latest["downside_pressure_score"] != out["downside_pressure_score"]:
            errors.append(f"{symbol}: latest row scores mismatch")
        if latest["candidate_status"] != out["candidate_status"]:
            errors.append(f"{symbol}: latest candidate mismatch")
        if latest["long_rank"] != expected_long_rank[symbol] or latest["downside_rank"] != expected_down_rank[symbol]:
            errors.append(f"{symbol}: latest cross-sectional rank mismatch")

    summary_map = {r.get("symbol"): r for r in summary_rows}
    if set(summary_map) != set(SYMBOLS):
        errors.append(f"Summary symbol set mismatch: {sorted(summary_map)}")
    for symbol, expected in computed_summary.items():
        actual = summary_map.get(symbol)
        if not actual:
            continue
        for field, value in expected.items():
            if str(actual.get(field, "")) != str(value):
                errors.append(f"{symbol}: summary {field} mismatch: got={actual.get(field)!r}, expected={value!r}")

    # Validate score component arithmetic, row widths and readiness population.
    for row in output_rows:
        if row.get("scanner_ready") == "Y":
            for side, fields, total in (
                ("long", ["long_trend_points", "long_price_points", "long_slope_points", "long_momentum_points", "long_rsi_points", "long_volatility_points"], "long_setup_score"),
                ("downside", ["downside_trend_points", "downside_price_points", "downside_slope_points", "downside_momentum_points", "downside_rsi_points", "downside_volatility_points"], "downside_pressure_score"),
            ):
                try:
                    component_sum = sum(int(row[f]) for f in fields)
                    if component_sum != int(row[total]):
                        errors.append(f"{row['symbol']} {row['datetime']}: {side} component sum mismatch")
                    if not 0 <= component_sum <= 100:
                        errors.append(f"{row['symbol']} {row['datetime']}: {side} score outside 0..100")
                except Exception as exc:
                    errors.append(f"{row.get('symbol')} {row.get('datetime')}: invalid {side} components: {exc}")

    return len(input_rows), sum(1 for r in output_rows if r.get("scanner_ready") == "Y"), errors, category_counts


def self_test() -> None:
    assert independent_momentum(0.7, True) == 20
    assert independent_momentum(-0.7, False) == 20
    assert independent_rsi(55, True) == 15
    assert independent_rsi(40, False) == 15
    assert independent_volatility(50) == (10, "NORMAL")
    assert independent_volatility(99) == (0, "EXTREME")
    assert independent_candidate(85, 50) == "LONG_SETUP_WATCH"
    assert independent_candidate(40, 82) == "DOWNSIDE_PRESSURE_WATCH"
    # The scanner stores atr_pct_percentile_252 at six decimals.
    rounded = float(f"{51.19047619047619:.{PERCENTILE_DECIMALS}f}")
    assert rounded == 51.190476
    assert math.isclose(rounded, float("51.190476"), rel_tol=0.0, abs_tol=1e-12)
    assert not math.isclose(rounded, float("51.190470"), rel_tol=0.0, abs_tol=1e-12)
    print("SELF-TEST PASSED: independent scoring, labels, volatility states and six-decimal percentile serialization")
    print("No project data was read or modified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Independent PROJECT ALPHA Scanner QA v0.1.1")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--date-key", default="20260824_20261121")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    try:
        print("=" * 76)
        print("PROJECT ALPHA — MULTI-STOCK SCANNER QUALITY AUDIT v0.1.1")
        print("Dataset:", args.date_key)
        print("Mode: LOCAL READ ONLY / NO NETWORK / NO QUIK / NO ORDERS")
        print("=" * 76)
        input_count, ready_count, errors, _ = validate(args.date_key)
        print("Source rows:", input_count)
        print("Scanner-ready rows:", ready_count)
        print("Expected one-to-one row preservation:", input_count)
        print("Errors:", len(errors))
        if errors:
            print("\nFIRST ERRORS:")
            for error in errors[:30]:
                print("  ERROR:", error)
            print("STATUS: MULTI-STOCK SCANNER VALIDATION FAILED")
            return 1
        print("STATUS: MULTI-STOCK SCANNER VALIDATION PASSED")
        print("Scores independently recomputed; percentile comparison respects Scanner v0.1 six-decimal CSV serialization; no future rows used.")
        print("No QUIK. No orders.")
        print("=" * 76)
        return 0
    except Exception as exc:
        print("\nQUALITY AUDIT ERROR:", type(exc).__name__, str(exc))
        print("Source files were not modified. No trading operations were performed.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
