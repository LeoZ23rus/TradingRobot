#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic self-test for news-to-price event study v0.1."""
from datetime import datetime, timedelta, timezone
import csv
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "alpha_news_price_event_study_v01.py"
spec = importlib.util.spec_from_file_location("news_event_v01", SCRIPT)
mod = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(mod)
TZ = timezone(timedelta(hours=3), name="Europe/Moscow")

def mkbars(values):
    out = []
    for i, (op, close) in enumerate(values):
        out.append({"dt": datetime(2026, 11, 20, 10, i * 5, tzinfo=TZ), "open": op, "close": close, "volume": 1000 + i * 10})
    return out

bars = {"AAA": mkbars([(100,101),(101,102),(102,103),(103,104),(104,105),(105,106),(106,107),(107,108)]),
        "BBB": mkbars([(100,99),(99,98),(98,97),(97,96),(96,95),(95,94),(94,93),(93,92)]),
        "CCC": mkbars([(50,50),(50,51),(51,51),(51,52),(52,52),(52,53),(53,54),(54,55)])}
news = [
    {"event_id":"E1","published_at":"2026-11-20T07:00:00+00:00","classified_category":"FINANCIAL_REPORT","classified_scope":"SYMBOL","classified_symbols":"AAA","classification_status":"CLASSIFIED","operational_relevance":"PRODUCTION","preliminary_severity":"3","classification_confidence":"0.9","duplicate_count":"1","title":"Issuer results","source":"TEST"},
    {"event_id":"E2","published_at":"2026-11-20T07:05:00+00:00","classified_category":"MACROECONOMIC_STATISTICS","classified_scope":"UNRESOLVED","classified_symbols":"","classification_status":"CLASSIFIED","classification_reason":"MACRO_STATISTICS_TERM_OR_STEM|IMPACT_SCOPE_REQUIRES_REVIEW","operational_relevance":"PRODUCTION","preliminary_severity":"2","classification_confidence":"0.8","duplicate_count":"1","title":"Macro release","source":"TEST"},
    {"event_id":"E3","published_at":"2026-11-20T07:10:00+00:00","classified_category":"MARKET_SHOCK","classified_scope":"UNRESOLVED","classified_symbols":"","classification_status":"REVIEW","classification_reason":"TRADING_HALT_PHRASE|HALT_NOTICE_SCOPE_NOT_ESTABLISHED","operational_relevance":"PRODUCTION","preliminary_severity":"3","classification_confidence":"0.9","duplicate_count":"1","title":"Trading halt","source":"TEST"},
    {"event_id":"E4","published_at":"2026-11-20T07:15:00+00:00","classified_category":"CENTRAL_BANK","classified_scope":"UNRESOLVED","classified_symbols":"","classification_status":"CLASSIFIED","classification_reason":"CENTRAL_BANK_POLICY_DECISION","operational_relevance":"PRODUCTION","preliminary_severity":"2","classification_confidence":"0.8","duplicate_count":"1","title":"Фьючерс на ключевую ставку: как заработать на решениях ЦБ","source":"TEST"},
    {"event_id":"E5","published_at":"2026-11-20T07:20:00+00:00","classified_category":"CENTRAL_BANK","classified_scope":"UNRESOLVED","classified_symbols":"","classification_status":"CLASSIFIED","classification_reason":"CENTRAL_BANK_POLICY_DECISION","operational_relevance":"PRODUCTION","preliminary_severity":"3","classification_confidence":"0.95","duplicate_count":"1","title":"Банк России принял решение сохранить ключевую ставку","source":"TEST"},
]
reactions, audit = mod.build_event_rows(news, bars)
assert len(audit) == 9, len(audit)  # E1 -> AAA; E2/E5 -> 3 symbols each; E3/E4 remain unmapped
assert sum(x["mapping_status"] == "MAPPED_TO_M5" for x in audit) == 7
assert any(x["event_id"] == "E3" and x["mapping_status"] == "NOT_MAPPED" for x in audit)
assert any(x["event_id"] == "E4" and x["mapping_status"] == "NOT_MAPPED" for x in audit)
r1 = next(x for x in reactions if x["event_id"] == "E1" and x["horizon_bars"] == 1)
assert abs(r1["raw_return_pct"] - 1.0) < 1e-8
assert r1["entry_datetime_moscow"].startswith("2026-11-20T10:00:00")
assert r1["peer_count"] == 2
assert r1["peer_relative_return_pct"] is not None
r2 = next(x for x in reactions if x["event_id"] == "E2" and x["symbol"] == "BBB" and x["horizon_bars"] == 1)
assert abs(r2["raw_return_pct"] - ((98 / 99 - 1.0) * 100.0)) < 1e-8
assert mod.spearman([1,2,3],[1,2,3]) > 0.99
corr = mod.build_correlations(reactions)
assert any(x["event_kind"] == "MARKET_WIDE_PROXY" and x["n_unique_events"] == 1 for x in corr)

# Session-aware filter: reject a complete opening-auction bar, retain only
# complete M5 bars marked decision_eligible=Y and COMPLETE_CONTINUOUS_BAR.
with TemporaryDirectory(prefix="alpha_news_event_qa_") as td:
    root = Path(td)
    m5_dir = root / "m5"; m5_dir.mkdir()
    source_rows = []
    overlay_rows = []
    for i, (quality, decision, flag, phase) in enumerate([
        ("COMPLETE_M1_5_OF_5", "N", "AUCTION_BAR_NOT_FOR_CONTINUOUS_SIGNAL", "OPENING_AUCTION"),
        ("COMPLETE_M1_5_OF_5", "Y", "COMPLETE_CONTINUOUS_BAR", "MAIN_CONTINUOUS_TRADING"),
        ("COMPLETE_M1_5_OF_5", "Y", "COMPLETE_CONTINUOUS_BAR", "MAIN_CONTINUOUS_TRADING"),
        ("COMPLETE_M1_5_OF_5", "Y", "COMPLETE_CONTINUOUS_BAR", "MAIN_CONTINUOUS_TRADING"),
        ("INCOMPLETE_M1_3_OF_5", "N", "PARTIAL_CONTINUOUS_BAR_NO_SIGNAL", "MAIN_CONTINUOUS_TRADING"),
    ]):
        stamp = f"2026-11-20 10:{i*5:02d}:00"
        source_rows.append({"datetime": stamp, "bar_quality": quality, "open": "100", "close": str(100+i), "volume": "1000"})
        overlay_rows.append({"symbol":"AAA", "datetime":stamp, "decision_eligible":decision, "quality_flag":flag, "session_phase":phase})
    with (m5_dir / "AAA_m5.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w=csv.DictWriter(f, fieldnames=list(source_rows[0]), delimiter=";"); w.writeheader(); w.writerows(source_rows)
    overlay_path = root / "overlay.csv"
    with overlay_path.open("w", newline="", encoding="utf-8-sig") as f:
        w=csv.DictWriter(f, fieldnames=list(overlay_rows[0]), delimiter=";"); w.writeheader(); w.writerows(overlay_rows)
    eligible_bars, load_audit = mod.load_m5_dir(m5_dir, overlay_path)
    assert len(eligible_bars["AAA"]) == 3
    assert load_audit["symbols"]["AAA"]["source_m5_rows"] == 5
    assert load_audit["symbols"]["AAA"]["complete_m5_rows"] == 4
    assert load_audit["symbols"]["AAA"]["decision_eligible_continuous_rows"] == 3

print("SELF-TEST PASSED: UTC-to-Moscow conversion, first eligible complete continuous bar alignment, explicit-symbol mapping, approved macro/policy headline mapping and rejection of futures commentary, session-overlay exclusion of auctions/partials, forward returns, and descriptive Spearman calculations.")
print("Synthetic data only. No project data was read or modified.")
