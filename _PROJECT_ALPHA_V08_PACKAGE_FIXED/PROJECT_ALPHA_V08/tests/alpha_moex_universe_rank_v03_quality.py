#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic self-test for dynamic MOEX universe rank v0.3."""
from datetime import date
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "alpha_moex_universe_rank_v03.py"
spec = importlib.util.spec_from_file_location("universe_rank_v03", SCRIPT)
mod = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(mod)

universe = [
    {"secid": "AAA", "shortname": "Alpha", "security_name": "Alpha PJSC", "isin": "RU1", "instrument_class": "COMMON_SHARE", "primary_boardid": "TQBR", "lot_size": "1"},
    {"secid": "BBB", "shortname": "Beta", "security_name": "Beta PJSC", "isin": "RU2", "instrument_class": "PREFERRED_SHARE", "primary_boardid": "TQBR", "lot_size": "10"},
    {"secid": "CCC", "shortname": "Fund", "security_name": "Fund", "isin": "RU3", "instrument_class": "FUND_UNIT_OR_ETF", "primary_boardid": "TQBR", "lot_size": "1"},
]
master = [
    {"secid": "AAA", "instrument_class_resolved": "COMMON_SHARE", "listing_boardid": "TQBR", "high_risk_flag": "N", "qualified_investor_flag": "N", "lot_size_official": "1", "join_status": "MATCHED_PRIMARY_BOARD", "type_crosscheck_status": "CONSISTENT", "listing_level": "1"},
    {"secid": "BBB", "instrument_class_resolved": "PREFERRED_SHARE", "listing_boardid": "TQBR", "high_risk_flag": "N", "qualified_investor_flag": "N", "lot_size_official": "10", "join_status": "MATCHED_PRIMARY_BOARD", "type_crosscheck_status": "CONSISTENT", "listing_level": "2"},
    {"secid": "CCC", "instrument_class_resolved": "FUND_UNIT_OR_ETF", "listing_boardid": "TQBR", "high_risk_flag": "N", "qualified_investor_flag": "N", "lot_size_official": "1", "join_status": "MATCHED_PRIMARY_BOARD", "type_crosscheck_status": "CONSISTENT", "listing_level": "1"},
]
liq = [
    {"secid": "AAA", "candle_coverage_pct": "100", "active_session_pct": "100", "p25_turnover_per_calendar_session_rub": "200000000", "median_turnover_per_calendar_session_rub": "150000000", "median_active_turnover_rub": "200000000", "latest_turnover_rub": "250000000", "latest_candle_date": "2026-11-20", "data_status_v02": "COMPLETE_CANDLE_COVERAGE", "activity_status_v02": "CANDLE_ON_LATEST_SESSION", "calendar_session_count": "87", "candle_count": "87"},
    {"secid": "BBB", "candle_coverage_pct": "100", "active_session_pct": "95", "p25_turnover_per_calendar_session_rub": "20000000", "median_turnover_per_calendar_session_rub": "18000000", "median_active_turnover_rub": "22000000", "latest_turnover_rub": "30000000", "latest_candle_date": "2026-11-20", "data_status_v02": "COMPLETE_CANDLE_COVERAGE", "activity_status_v02": "CANDLE_ON_LATEST_SESSION", "calendar_session_count": "87", "candle_count": "87"},
]
rows = mod.build_rows(universe, master, liq, [{"secid": "AAA"}], as_of=date(2026, 11, 20))
by = {r["secid"]: r for r in rows}
assert set(by) == {"AAA", "BBB", "CCC"}, "universe must remain dynamic and retain all discovered instruments"
assert by["AAA"]["signal_scan_eligible"] is True
assert by["AAA"]["orderbook_subscription_candidate"] is True
assert by["BBB"]["signal_scan_eligible"] is True
assert by["BBB"]["universe_tier"] == "EXPANDED_LIQUIDITY"
assert by["CCC"]["signal_scan_eligible"] is False
assert by["AAA"]["rank_scan_eligible"] == 1
print("SELF-TEST PASSED: multi-symbol universe join, common/preferred inclusion, non-equity exclusion, dynamic ranking, liquidity tiers, no hard-coded ticker list.")
print("Synthetic rows only. No network, QUIK connection, orders, or project data access.")
