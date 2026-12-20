#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic QA for dynamic multi-stock scanner v0.2."""
from __future__ import annotations
import csv
import importlib.util
import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "alpha_moex_multistock_scanner_v02.py"
spec = importlib.util.spec_from_file_location("dynamic_scanner_v02", SCRIPT)
mod = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(mod)

FIELDS = [
    "datetime", "symbol", "interval", "open", "high", "low", "close", "volume", "value",
    "m1_count", "bar_quality", "session_date", "session_type", "session_phase", "phase_permission",
    "quality_flag", "decision_eligible", "eligible_sequence", "previous_eligible_datetime",
    "minutes_since_previous_eligible", "skipped_source_m5_bars", "indicator_context_flag",
    "ema20", "ema50", "rsi14", "atr14", "atr_pct", "momentum10", "indicator_ready",
    "indicator_status", "scanner_input_eligible",
]

with tempfile.TemporaryDirectory(prefix="alpha_scanner_v02_qa_") as td:
    root = Path(td)
    input_path = root / "indicators.csv"
    output_dir = root / "out"
    rows = []
    start = datetime(2026, 1, 5, 10, 0, 0)
    for symbol, direction in (("AAA", 1), ("BBB", -1), ("CCC", 1), ("OUTSIDE", -1)):
        previous = ""
        for i in range(260):
            stamp = start + timedelta(minutes=5 * i)
            base = 100.0 + direction * i * 0.03
            ema20 = base + direction * 0.10
            ema50 = base - direction * 0.10
            close = base + direction * 0.20
            row = {
                "datetime": stamp.strftime("%Y-%m-%d %H:%M:%S"), "symbol": symbol, "interval": "5",
                "open": f"{close - direction * 0.05:.5f}", "high": f"{close + 0.2:.5f}",
                "low": f"{close - 0.2:.5f}", "close": f"{close:.5f}", "volume": "10000", "value": "1000000",
                "m1_count": "5", "bar_quality": "COMPLETE_M1_5_OF_5", "session_date": stamp.date().isoformat(),
                "session_type": "STANDARD_EXTENDED", "session_phase": "MAIN_CONTINUOUS", "phase_permission": "Y",
                "quality_flag": "COMPLETE_CONTINUOUS_BAR", "decision_eligible": "Y", "eligible_sequence": str(i + 1),
                "previous_eligible_datetime": previous, "minutes_since_previous_eligible": "5" if previous else "",
                "skipped_source_m5_bars": "0", "indicator_context_flag": "READY", "ema20": f"{ema20:.5f}",
                "ema50": f"{ema50:.5f}", "rsi14": "58" if direction > 0 else "42", "atr14": "0.5",
                "atr_pct": f"{0.45 + (i % 7) * 0.01:.5f}", "momentum10": f"{direction * 0.35:.5f}",
                "indicator_ready": "Y", "indicator_status": "READY", "scanner_input_eligible": "Y",
            }
            rows.append(row)
            previous = row["datetime"]
    with input_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, delimiter=";")
        w.writeheader(); w.writerows(rows)

    # Verify watchlist file loading uses arbitrary SECIDs and no static five-ticker list.
    symbol_file = root / "watchlist.csv"
    with symbol_file.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["secid", "signal_scan_eligible"], delimiter=";")
        w.writeheader(); w.writerows(
            [{"secid": s, "signal_scan_eligible": "True"} for s in ("AAA", "BBB", "CCC")]
            + [{"secid": "SKIP", "signal_scan_eligible": "False"}]
        )
    symbols = mod.load_symbols_from_file(symbol_file)
    assert symbols == ["AAA", "BBB", "CCC"]
    result = mod.run(input_path, output_dir, symbols, "SYNTHETIC")
    assert result["meta"]["symbol_count"] == 3
    latest = mod.read_csv(output_dir / "alpha_multistock_scanner_latest_v02.csv")
    assert {r["symbol"] for r in latest} == {"AAA", "BBB", "CCC"}
    assert sorted(int(r["long_rank"]) for r in latest) == [1, 2, 3]
    assert all(r["scanner_ready_rows"] == "9" for r in mod.read_csv(output_dir / "alpha_multistock_scanner_summary_v02.csv"))
    meta = json.loads((output_dir / "alpha_multistock_scanner_meta_v02.json").read_text(encoding="utf-8"))
    assert meta["universe_mode"] == "DYNAMIC_SYMBOLS_FROM_RANKED_WATCHLIST_OR_EXPLICIT_LIST"
    assert meta["unselected_indicator_symbols"] == ["OUTSIDE"]
    assert meta["unselected_indicator_rows"] == 260

print("SELF-TEST PASSED: arbitrary dynamic symbol file, 3-symbol scan, cross-sectional ranking, readiness gate, safe subset selection from a larger indicator universe, output metadata, and no hard-coded ticker universe.")
print("Synthetic data only. No project data was read or modified.")
