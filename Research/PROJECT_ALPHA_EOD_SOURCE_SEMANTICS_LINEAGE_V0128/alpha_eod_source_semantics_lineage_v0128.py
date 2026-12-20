#!/usr/bin/env python3
"""PROJECT ALPHA — EOD source semantics and security-ID lineage QA v0.1.2.8.

Read-only research utility. It does not modify source D1 data and does not approve
any price/volume adjustment or security-price splice.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import logging
from pathlib import Path
import sys
from typing import Any

import pandas as pd

LOG = logging.getLogger("alpha_eod_source_semantics_lineage_v0128")
EXPECTED_SHA256 = "8e0f1531aaf99d5ff838cc249942cb4c89b79ccffeee673af3df6b304fe08ce0"
EXPECTED_ROWS = 149_517
EXPECTED_SYMBOLS = 39

SPLIT_ACTIONS = [
    {"symbol": "GMKN", "action_date": "2024-04-08", "before_shares": 1, "after_shares": 100,
     "source": "https://www.moex.com/n68799", "source_type": "MOEX_PRIMARY"},
    {"symbol": "PLZL", "action_date": "2025-03-27", "before_shares": 1, "after_shares": 10,
     "source": "https://polyus.com/en/media/press-releases/results-of-share-split-procedure/", "source_type": "ISSUER_PRIMARY"},
    {"symbol": "T", "action_date": "2026-04-17", "before_shares": 1, "after_shares": 10,
     "source": "https://www.moex.com/n99355", "source_type": "MOEX_PRIMARY"},
    {"symbol": "TRNFP", "action_date": "2024-02-21", "before_shares": 1, "after_shares": 100,
     "source": "https://www.moex.com/n67684", "source_type": "MOEX_PRIMARY"},
    {"symbol": "VTBR", "action_date": "2024-07-15", "before_shares": 5000, "after_shares": 1,
     "source": "https://www.moex.com/n71160", "source_type": "MOEX_PRIMARY"},
]

LINEAGE = [
    # event date, old secid, new secid, core39, issuer, class, old reg, old ISIN,
    # new reg, new ISIN, identity finding, evidence tier, evidence URLs, event detail
    ("2007-07-11", "SBER-001D", "SBER", "SBER", "Sberbank", "Common stock",
     "10201481B001D", "RU0009029540", "10301481B", "RU0009029540",
     "SAME_ISIN_SAME_CLASS_ALIAS_CANDIDATE", "OLD_SECONDARY_NEW_MOEX_PRIMARY",
     "https://www.finmarket.ru/database/fintool/?id=26627;https://www.moex.com/ru/issue.aspx?board=tqbr&code=sber",
     "Old additional issue and current SBER share show the same ISIN. No source-price splice approved."),
    ("2007-08-24", "MAGN-002D", "MAGN", "MAGN", "MMK / Magnitogorsk Iron & Steel Works", "Common stock",
     "1-03-00078-A-002D", "", "1-03-00078-A", "RU0009084396",
     "SAME_ISSUER_CLASS_OLD_ISIN_UNVERIFIED", "OLD_SECONDARY_NEW_SECONDARY",
     "https://finviewer.ru/mmk/shares/;https://mfd.ru/marketdata/ticker/?id=716",
     "MAGN here is MMK, not the Magnit retail issuer. Old record shows an additional common issue; old ISIN not established."),
    ("2007-09-17", "VTBR-001D", "VTBR", "VTBR", "VTB Bank", "Common stock",
     "10401000B001D", "RU000A0JP5V6", "10401000B", "RU000A0JP5V6",
     "SAME_ISIN_SAME_CLASS_ALIAS_CANDIDATE", "OLD_SECONDARY_NEW_MOEX_PRIMARY",
     "https://www.finmarket.ru/database/fintool/?id=27249;https://www.moex.com/en/stocks/vtbr",
     "Old additional issue and current VTBR share show the same ISIN; registration numbers differ."),
    ("2008-01-14", "RU14TRNF1015", "TRNFP", "TRNFP", "Transneft", "Preferred stock",
     "", "", "2-01-00206-A", "RU0009091573",
     "SAME_ISSUER_CLASS_POSSIBLE_100X_DENOMINATION_CHANGE_ISIN_UNVERIFIED", "OLD_SECONDARY_NEW_MOEX_PRIMARY",
     "https://vsluh.ru/novosti/tek/privilegirovannye-aktsii-oao-ak-transneft-vklyucheny-v-kotirovochnyy-list-mmvb-pervogo-urovnya_7940/;https://www.moex.com/en/stocks/trnfp",
     "Old source reports 1,554,875 preferred shares at nominal RUB 1; current MOEX TRNFP reports 155,487,500 at nominal RUB 0.01. This suggests 100x denomination/share-count change, but old ISIN/continuity is not proven."),
    ("2008-10-13", "MGNT-004D", "MGNT", "MGNT", "Magnit (retail group)", "Common stock",
     "1-01-60525-P-004D", "RU000A0JKQU8", "1-01-60525-P", "RU000A0JKQU8",
     "SAME_ISIN_OR_OFFERING_CLASS_ALIAS_DATE_MISMATCH", "ISSUER_PRIMARY_AND_MOEX_CURRENT",
     "https://www.magnit.com/ru/disclosure/issue-documents/;https://www.magnit.com/en/shareholders-and-investors/shares-and-gdrs/;https://www.moex.com/en/stocks/mgnt",
     "Issuer document list confirms annulment of 004D code in 2008; historic prospectus associates temporary code with new shares. Changeover action_date does not match issuer document date exactly; preserve both."),
    ("2008-12-11", "IRAO-001D", "IRAO", "IRAO", "Inter RAO", "Common stock",
     "1-02-33498-E-001D", "RU000A0JPNM1", "1-04-33498-E", "RU000A0JPNM1",
     "SAME_ISIN_SAME_CLASS_ALIAS_CANDIDATE", "MOEX_OLD_AND_NEW_SECURITY_PAGES",
     "https://www.moex.com/ru/stocks/irao-001d;https://www.moex.com/ru/stocks/irao",
     "MOEX old and current pages show common stock and same ISIN; registration numbers differ. No source-price splice approved."),
    ("2008-12-11", "IRAO-003D", "IRAO", "IRAO", "Inter RAO (target-code mapping only)", "UNVERIFIED_OLD_ISSUE_GENERATION",
     "", "", "1-04-33498-E", "RU000A0JPNM1",
     "SECID_LABEL_REUSED_ACROSS_ISSUE_GENERATIONS_OLD_2008_IDENTITY_UNRESOLVED", "MOEX_CHANGEOVER_PLUS_SECONDARY_ISSUE_CONTEXT",
     "https://www.moex.com/s842;https://reportcollection.inion.ru/reports/download/?reportId=3003#page=121",
     "Same visible SECID label also appears in the 2013 consolidation of separate 1-03 additional issues. Do not deduplicate by SECID string alone."),
    ("2008-12-11", "IRAO-004D", "IRAO", "IRAO", "Inter RAO (target-code mapping only)", "UNVERIFIED_OLD_ISSUE_GENERATION",
     "", "", "1-04-33498-E", "RU000A0JPNM1",
     "SECID_LABEL_REUSED_ACROSS_ISSUE_GENERATIONS_OLD_2008_IDENTITY_UNRESOLVED", "MOEX_CHANGEOVER_PLUS_SECONDARY_ISSUE_CONTEXT",
     "https://www.moex.com/s842;https://reportcollection.inion.ru/reports/download/?reportId=3003#page=121",
     "Same visible SECID label also appears in the 2013 consolidation of separate 1-03 additional issues. Do not deduplicate by SECID string alone."),
    ("2009-12-31", "VTBR-002D", "VTBR", "VTBR", "VTB Bank", "Common stock",
     "10401000B002D", "RU000A0JP5V6", "10401000B", "RU000A0JP5V6",
     "SAME_ISIN_SAME_CLASS_ALIAS_CANDIDATE", "OLD_SECONDARY_NEW_MOEX_PRIMARY",
     "https://preqveca.ru/placements/135/;https://www.moex.com/en/stocks/vtbr",
     "Old additional issue and current VTBR share show same ISIN in secondary old-issue record and current MOEX page."),
    ("2010-03-24", "MGNT-005D", "MGNT", "MGNT", "Magnit (retail group)", "Common stock",
     "1-01-60525-P-005D", "RU000A0JQGM3", "1-01-60525-P", "RU000A0JKQU8",
     "DIFFERENT_ISIN_ADDITIONAL_ISSUE_NO_FUNGIBLE_SPLICE", "ISSUER_PRIMARY_OLD_EVENT_AND_ISSUER_CURRENT",
     "https://www.magnit.com/en/media/press-releases/ojsc_magnit_announces_the_exclusion_of_its_securities_from_the_list_of_securities_admitted_to_tradin_14469/;https://preqveca.ru/placements/5/;https://www.magnit.com/en/shareholders-and-investors/shares-and-gdrs/",
     "Old issue ISIN differs from current MGNT. Issuer says code 005D annulled and trading ceased 21.04.2010; raw changeover action_date is 24.03.2010."),
    ("2012-04-23", "MGNT-006D", "MGNT", "MGNT", "Magnit (retail group)", "Common stock",
     "1-01-60525-P-006D", "", "1-01-60525-P", "RU000A0JKQU8",
     "MOEX_CONFIRMED_CONSOLIDATED_ADDITIONAL_COMMON_ISSUE_ISIN_OLD_UNRESOLVED", "MOEX_PRIMARY_NOTICE_AND_ISSUER_DOCS",
     "https://www.moex.com/n585?nt=104;https://www.magnit.com/ru/disclosure/issue-documents/;https://www.moex.com/en/stocks/mgnt",
     "MOEX states 006D common issue trading ceased 23.04.2012 due to consolidation/cancellation of individual code; do not infer an exact price conversion factor."),
    ("2013-02-08", "IRAO-003D", "IRAO", "IRAO", "Inter RAO", "Common stock additional issue",
     "1-03-33498-E-003D", "RU000A0AJT0B5", "1-03-33498-E / current IRAO", "RU000A0JPNM1",
     "MOEX_CONFIRMED_CONSOLIDATED_ADDITIONAL_COMMON_ISSUE", "MOEX_PRIMARY_NOTICE_AND_ISSUER_ANNUAL_REPORT",
     "https://www.moex.com/n2563?nt=104;https://reportcollection.inion.ru/reports/download/?reportId=3003#page=122",
     "MOEX confirms cessation from 08.02.2013 due to consolidation into principal issue; annual report lists issue-specific ISIN. Visible SECID label was reused in the 2008 changeover record."),
    ("2013-02-08", "IRAO-004D", "IRAO", "IRAO", "Inter RAO", "Common stock additional issue",
     "1-03-33498-E-004D", "RU000A0AJT0C3", "1-03-33498-E / current IRAO", "RU000A0JPNM1",
     "MOEX_CONFIRMED_CONSOLIDATED_ADDITIONAL_COMMON_ISSUE", "MOEX_PRIMARY_NOTICE_AND_ISSUER_ANNUAL_REPORT",
     "https://www.moex.com/n2563?nt=104;https://reportcollection.inion.ru/reports/download/?reportId=3003#page=122",
     "MOEX confirms cessation from 08.02.2013 due to consolidation into principal issue; annual report lists issue-specific ISIN. Visible SECID label was reused in the 2008 changeover record."),
    ("2013-02-08", "IRAO-005D", "IRAO", "IRAO", "Inter RAO", "Common stock additional issue",
     "1-03-33498-E-005D", "RU000A0AJT2S5", "1-03-33498-E / current IRAO", "RU000A0JPNM1",
     "MOEX_CONFIRMED_CONSOLIDATED_ADDITIONAL_COMMON_ISSUE", "MOEX_PRIMARY_NOTICE_AND_ISSUER_ANNUAL_REPORT",
     "https://www.moex.com/n2563?nt=104;https://reportcollection.inion.ru/reports/download/?reportId=3003#page=122",
     "MOEX confirms cessation from 08.02.2013 due to consolidation into principal issue; annual report lists issue-specific ISIN."),
    ("2013-02-08", "IRAO-006D", "IRAO", "IRAO", "Inter RAO", "Common stock additional issue",
     "1-03-33498-E-006D", "RU000A0AJT2T3", "1-03-33498-E / current IRAO", "RU000A0JPNM1",
     "MOEX_CONFIRMED_CONSOLIDATED_ADDITIONAL_COMMON_ISSUE", "MOEX_PRIMARY_NOTICE_AND_ISSUER_ANNUAL_REPORT",
     "https://www.moex.com/n2563?nt=104;https://reportcollection.inion.ru/reports/download/?reportId=3003#page=122",
     "MOEX confirms cessation from 08.02.2013 due to consolidation into principal issue; annual report lists issue-specific ISIN."),
    ("2013-03-21", "IRAO-007D", "IRAO", "IRAO", "Inter RAO", "Common stock additional issue",
     "1-03-33498-E-007D", "RU000A0AJT0D1", "1-03-33498-E / current IRAO", "RU000A0JPNM1",
     "MOEX_CONFIRMED_CONSOLIDATED_ADDITIONAL_COMMON_ISSUE", "MOEX_PRIMARY_NOTICE_AND_ISSUER_ANNUAL_REPORT",
     "https://www.moex.com/n2826?nt=104;https://reportcollection.inion.ru/reports/download/?reportId=3003#page=122",
     "MOEX confirms cessation from 21.03.2013 due to consolidation into principal issue; annual report lists issue-specific ISIN."),
    ("2013-03-21", "IRAO-008D", "IRAO", "IRAO", "Inter RAO", "Common stock additional issue",
     "1-03-33498-E-008D", "RU000A0AJT2U1", "1-03-33498-E / current IRAO", "RU000A0JPNM1",
     "MOEX_CONFIRMED_CONSOLIDATED_ADDITIONAL_COMMON_ISSUE", "MOEX_PRIMARY_NOTICE_AND_ISSUER_ANNUAL_REPORT",
     "https://www.moex.com/n2826?nt=104;https://reportcollection.inion.ru/reports/download/?reportId=3003#page=122",
     "MOEX confirms cessation from 21.03.2013 due to consolidation into principal issue; annual report lists issue-specific ISIN."),
]

LINEAGE_COLUMNS = ["moex_action_date", "old_secid", "new_secid", "core39_symbol", "issuer", "old_instrument_type",
                   "old_registration_number", "old_isin", "new_registration_number", "new_isin",
                   "identity_finding", "evidence_tier", "evidence_urls", "price_splice_eligible",
                   "price_splice_decision", "open_issue"]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_lineage() -> pd.DataFrame:
    out = []
    for row in LINEAGE:
        (date, old, new, sym, issuer, cls, old_reg, old_isin, new_reg, new_isin,
         finding, tier, urls, detail) = row
        open_issue = detail
        if old in ("IRAO-003D", "IRAO-004D") and date == "2008-12-11":
            open_issue += " 2008 and 2013 rows share the same code label but may be different issue generations; exact 2008 registration/ISIN unresolved."
        if old == "MGNT-004D":
            open_issue += " Issuer document date and MOEX action_date differ."
        if old == "MGNT-005D":
            open_issue += " Issuer's cessation date differs from MOEX action_date."
        if old == "MAGN-002D":
            open_issue += " No primary issuer/MOEX old-ISIN record found in this research pass."
        if old == "RU14TRNF1015":
            open_issue += " Need old issue ISIN or official conversion/redenomination notice."
        out.append({"moex_action_date": date, "old_secid": old, "new_secid": new, "core39_symbol": sym,
                    "issuer": issuer, "old_instrument_type": cls, "old_registration_number": old_reg,
                    "old_isin": old_isin, "new_registration_number": new_reg, "new_isin": new_isin,
                    "identity_finding": finding, "evidence_tier": tier, "evidence_urls": urls,
                    "price_splice_eligible": False,
                    "price_splice_decision": "DO_NOT_SPLICE_PENDING_PRICE_HISTORY_AND_RATIO_QA",
                    "open_issue": open_issue})
    return pd.DataFrame(out, columns=LINEAGE_COLUMNS)


def build_semantics(d1: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    required = {"symbol", "market_date", "open", "high", "low", "close", "volume", "value"}
    missing = required - set(d1.columns)
    if missing:
        raise ValueError(f"Input D1 missing required columns: {sorted(missing)}")
    x = d1.copy()
    x["market_date"] = pd.to_datetime(x["market_date"], errors="coerce")
    for c in ["open", "high", "low", "close", "volume", "value"]:
        x[c] = pd.to_numeric(x[c], errors="coerce")
    if x["market_date"].isna().any():
        raise ValueError("Input contains invalid market_date values")

    summaries, factors, bands = [], [], []
    for a in SPLIT_ACTIONS:
        sym, action = a["symbol"], pd.Timestamp(a["action_date"])
        q = x[x["symbol"] == sym].sort_values("market_date")
        pre = q[q["market_date"] < action]
        post = q[q["market_date"] >= action]
        if pre.empty or post.empty:
            raise ValueError(f"Missing pre/post action observations for {sym} {action.date()}")
        pre_band = pre.tail(6).copy()
        post_band = post.head(6).copy()
        expected = a["after_shares"] / a["before_shares"]
        prior = pre.iloc[-1]
        first_post = post.iloc[0]
        pre_ratio = (prior["value"] / prior["volume"]) / prior["close"]
        post_ratio = (first_post["value"] / first_post["volume"]) / first_post["close"]
        vwap_ratio_err = abs(pre_ratio / expected - 1.0)
        post_ratio_err = abs(post_ratio - 1.0)
        turn_norm_ratio = (prior["volume"] * expected) / (prior["value"] / prior["close"])
        turn_norm_err = abs(turn_norm_ratio - 1.0)
        pass_pre = vwap_ratio_err <= 0.03
        pass_post = post_ratio_err <= 0.03
        pass_volume = turn_norm_err <= 0.03
        summaries.append({
            "symbol": sym, "action_date": a["action_date"], "before_shares": a["before_shares"],
            "after_shares": a["after_shares"], "new_share_units_per_old_share": expected,
            "pre_observation_date": prior["market_date"].date().isoformat(), "pre_close": prior["close"],
            "pre_volume_native": int(prior["volume"]), "pre_value_rub": prior["value"],
            "pre_vwap_rub_per_old_share": prior["value"] / prior["volume"],
            "pre_vwap_to_close_ratio": pre_ratio, "expected_pre_vwap_to_close_ratio": expected,
            "pre_price_scale_test_error_pct": vwap_ratio_err * 100,
            "post_observation_date": first_post["market_date"].date().isoformat(), "post_close": first_post["close"],
            "post_volume_native": int(first_post["volume"]), "post_value_rub": first_post["value"],
            "post_vwap_to_close_ratio": post_ratio, "post_scale_test_error_pct": post_ratio_err * 100,
            "historical_volume_factor_to_post_action_share_units": expected,
            "pre_volume_adjusted_preview": prior["volume"] * expected,
            "turnover_implied_post_action_volume": prior["value"] / prior["close"],
            "adjusted_volume_to_turnover_implied_ratio": turn_norm_ratio,
            "price_scale_test": "PASS" if pass_pre and pass_post else "REVIEW",
            "volume_scale_test": "PASS" if pass_volume else "REVIEW",
            "source_endpoint": "iss.moex.com/iss/engines/stock/markets/shares/securities/{SECID}/candles.json?interval=24",
            "event_source": a["source"],
            "interpretation": "OHLC close uses post-action price scale before event; volume remains in pre-action share units; VALUE/volume confirms old-share VWAP; preserve VALUE; no OHLC re-adjustment; historical volume factor is provisional and applies only to verified event coverage.",
            "approval_status": "EMPIRICALLY_SUPPORTED_FOR_THIS_EVENT_ONLY_NOT_APPROVED_FOR_BACKTEST"
        })
        factors.append({
            "symbol": sym, "action_date": a["action_date"], "before_shares": a["before_shares"],
            "after_shares": a["after_shares"], "volume_factor_before_action": expected,
            "apply_to_rows": "market_date < action_date", "apply_to_event_day": False,
            "apply_to_price_ohlc": False, "apply_to_value_turnover": False,
            "coverage_status": "ONLY_THIS_VERIFIED_SPLIT_IN_CURRENT_REGISTER",
            "use_gate": "EXPERIMENTAL_ONLY_NOT_APPROVED_FOR_BACKTEST",
            "source": a["source"]
        })
        for label, frame in [("PRE", pre_band), ("POST", post_band)]:
            for _, r in frame.iterrows():
                f = expected if label == "PRE" else 1.0
                bands.append({"symbol": sym, "action_date": a["action_date"], "window": label,
                              "market_date": r["market_date"].date().isoformat(), "close": r["close"],
                              "volume_native": int(r["volume"]), "value_rub": r["value"],
                              "vwap_rub_per_native_share": r["value"] / r["volume"],
                              "vwap_to_close_ratio": (r["value"] / r["volume"]) / r["close"],
                              "volume_factor_preview": f,
                              "volume_post_action_equiv_preview": r["volume"] * f,
                              "turnover_implied_volume_at_close": r["value"] / r["close"],
                              "preview_volume_to_turnover_ratio": (r["volume"] * f) / (r["value"] / r["close"]),
                              "data_use_gate": "NOT_APPROVED_FOR_BACKTEST"})
    return pd.DataFrame(summaries), pd.DataFrame(factors), pd.DataFrame(bands)



def build_universe_scale_scan(d1: pd.DataFrame):
    """Scan VWAP/close scale mismatches across the full CORE39 source file.

    This is an extreme scale-discrepancy diagnostic, not a complete corporate-action
    detector. A threshold outside [0.5, 2.0] is intentionally broad.
    """
    x = d1.copy()
    for c in ["volume", "value", "close"]:
        x[c] = pd.to_numeric(x[c], errors="coerce")
    x["market_date"] = pd.to_datetime(x["market_date"], errors="coerce")
    valid = x[(x["volume"] > 0) & (x["value"] > 0) & (x["close"] > 0)].copy()
    valid["vwap_over_close"] = (valid["value"] / valid["volume"]) / valid["close"]
    outliers = valid[(valid["vwap_over_close"] < 0.5) | (valid["vwap_over_close"] > 2.0)].copy()

    action_by_symbol = {a["symbol"]: a for a in SPLIT_ACTIONS}
    rows = []
    for symbol, q in valid.groupby("symbol", sort=True):
        oq = outliers[outliers["symbol"] == symbol]
        action = action_by_symbol.get(symbol)
        action_date = action["action_date"] if action else ""
        all_pre = bool(len(oq) and action and (oq["market_date"] < pd.Timestamp(action_date)).all())
        rows.append({
            "symbol": symbol,
            "valid_bars": int(len(q)),
            "median_vwap_over_close": float(q["vwap_over_close"].median()),
            "q10_vwap_over_close": float(q["vwap_over_close"].quantile(0.10)),
            "q90_vwap_over_close": float(q["vwap_over_close"].quantile(0.90)),
            "min_vwap_over_close": float(q["vwap_over_close"].min()),
            "max_vwap_over_close": float(q["vwap_over_close"].max()),
            "extreme_outlier_bars": int(len(oq)),
            "first_extreme_outlier_date": oq["market_date"].min().date().isoformat() if len(oq) else "",
            "last_extreme_outlier_date": oq["market_date"].max().date().isoformat() if len(oq) else "",
            "known_split_action_date": action_date,
            "all_extreme_outliers_strictly_pre_action": all_pre if len(oq) and action else (False if len(oq) else ""),
        })
    by_symbol = pd.DataFrame(rows)

    grouped = []
    for symbol, q in outliers.groupby("symbol", sort=True):
        action = action_by_symbol.get(symbol)
        action_date = action["action_date"] if action else ""
        strictly_pre = bool(action and (q["market_date"] < pd.Timestamp(action_date)).all())
        grouped.append({
            "symbol": symbol,
            "extreme_outlier_bars": int(len(q)),
            "first_date": q["market_date"].min().date().isoformat(),
            "last_date": q["market_date"].max().date().isoformat(),
            "min_vwap_over_close": float(q["vwap_over_close"].min()),
            "max_vwap_over_close": float(q["vwap_over_close"].max()),
            "known_verified_split_action_date": action_date,
            "all_outlier_bars_strictly_before_verified_action": strictly_pre,
            "diagnostic_status": "MATCHES_PRE_ACTION_SCALE_MISMATCH" if strictly_pre else "UNEXPLAINED_OR_NOT_PRE_ACTION",
        })
    outlier_groups = pd.DataFrame(grouped)
    summary = {
        "valid_bars": int(len(valid)),
        "source_rows": int(len(d1)),
        "symbols": int(d1["symbol"].nunique()),
        "scale_ratio_definition": "(VALUE / VOLUME) / CLOSE",
        "extreme_outlier_rule": "ratio < 0.5 or ratio > 2.0",
        "extreme_outlier_bars": int(len(outliers)),
        "symbols_with_extreme_outliers": sorted(outliers["symbol"].unique().tolist()),
        "extreme_outlier_group_count": int(outliers["symbol"].nunique()),
        "outlier_rows_pre_action_for_all_five_known_split_symbols": bool(
            len(outliers) > 0 and set(outliers["symbol"].unique()) == set(action_by_symbol.keys())
            and all((outliers[outliers["symbol"] == sym]["market_date"] < pd.Timestamp(action_by_symbol[sym]["action_date"])).all()
                    for sym in action_by_symbol)
        ),
        "symbols_without_extreme_outliers": sorted(set(d1["symbol"].unique()) - set(outliers["symbol"].unique())),
        "interpretation_limit": "Scale-mismatch screen only. It cannot prove no corporate actions exist where OHLC and VOLUME were adjusted consistently, or where the chosen broad ratio threshold does not detect an event.",
        "approval": "DIAGNOSTIC_ONLY_NOT_A_COMPLETE_CORPORATE_ACTION_REGISTER_NOT_APPROVED_FOR_BACKTEST",
    }
    return by_symbol, outlier_groups, summary

def main() -> int:
    ap = argparse.ArgumentParser(description="Read-only EOD price/volume split semantics and 17 CORE39 ID lineage review")
    ap.add_argument("--input", required=True, help="Path to market_data_sources_v01/moex_iss_d1.csv")
    ap.add_argument("--output", required=True, help="Output directory")
    ap.add_argument("--allow-input-hash-mismatch", action="store_true", help="Do not fail if D1 input SHA differs from baseline")
    ap.add_argument("--write-experimental-volume-preview", action="store_true", help="Write a full experimental D1 copy with provisional historical-volume factors; NOT approved for backtests")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    inp, out = Path(args.input), Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    if not inp.is_file():
        raise FileNotFoundError(inp)
    input_hash = sha256(inp)
    LOG.info("input=%s sha256=%s", inp, input_hash)
    if input_hash != EXPECTED_SHA256 and not args.allow_input_hash_mismatch:
        raise ValueError("Input SHA-256 does not match v0.1.2.8 baseline. Use --allow-input-hash-mismatch only after reviewing the new input.")
    d1 = pd.read_csv(inp)
    if len(d1) != EXPECTED_ROWS or d1["symbol"].nunique() != EXPECTED_SYMBOLS:
        raise ValueError(f"Expected {EXPECTED_ROWS} rows / {EXPECTED_SYMBOLS} symbols, got {len(d1)} / {d1['symbol'].nunique()}")
    sem, factors, bands = build_semantics(d1)
    lineage = build_lineage()
    code_counts = lineage.groupby("old_secid").size().reset_index(name="event_rows")
    reuse = code_counts[code_counts["event_rows"] > 1].merge(
        lineage.groupby("old_secid")["moex_action_date"].agg(lambda v: ";".join(v)).reset_index(), on="old_secid")
    scale_by_symbol, scale_groups, scale_summary = build_universe_scale_scan(d1)
    sem.to_csv(out / "split_price_volume_semantics_v0128.csv", index=False)
    factors.to_csv(out / "historical_volume_factor_registry_v0128.csv", index=False)
    bands.to_csv(out / "split_price_volume_validation_bands_v0128.csv", index=False)
    lineage.to_csv(out / "security_id_lineage_enrichment_v0128.csv", index=False)
    reuse.to_csv(out / "security_id_code_reuse_audit_v0128.csv", index=False)
    scale_by_symbol.to_csv(out / "core39_all_symbol_price_volume_scale_scan_v0128.csv", index=False)
    scale_groups.to_csv(out / "core39_scale_outlier_event_groups_v0128.csv", index=False)
    (out / "core39_scale_scan_summary_v0128.json").write_text(json.dumps(scale_summary, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.write_experimental_volume_preview:
        x = d1.copy()
        x["market_date"] = pd.to_datetime(x["market_date"])
        x["volume_factor_experimental"] = 1.0
        for a in SPLIT_ACTIONS:
            mask = (x["symbol"] == a["symbol"]) & (x["market_date"] < pd.Timestamp(a["action_date"]))
            x.loc[mask, "volume_factor_experimental"] *= a["after_shares"] / a["before_shares"]
        x["volume_post_action_equiv_experimental"] = x["volume"] * x["volume_factor_experimental"]
        x["volume_adjustment_coverage"] = "PARTIAL_FIVE_VERIFIED_SPLIT_ACTIONS_ONLY"
        x["data_use_gate"] = "NOT_APPROVED_FOR_BACKTEST"
        x["source_input_sha256"] = input_hash
        x.to_csv(out / "moex_iss_d1_volume_adjustment_preview_NOT_APPROVED_v0128.csv", index=False)

    summary = {
        "package": "PROJECT_ALPHA_EOD_SOURCE_SEMANTICS_LINEAGE_V0128",
        "input_path": str(inp), "input_sha256": input_hash,
        "input_rows": len(d1), "symbols": int(d1["symbol"].nunique()),
        "market_dates": int(pd.to_datetime(d1["market_date"]).nunique()),
        "split_actions_checked": len(sem),
        "price_scale_tests_pass": int((sem["price_scale_test"] == "PASS").sum()),
        "volume_scale_tests_pass": int((sem["volume_scale_test"] == "PASS").sum()),
        "historical_volume_factor_rows": len(factors),
        "lineage_events": len(lineage),
        "unique_old_secid_labels": int(lineage["old_secid"].nunique()),
        "reused_old_secid_labels": reuse.to_dict(orient="records"),
        "price_splice_eligible_rows": int(lineage["price_splice_eligible"].sum()),
        "core39_scale_scan": scale_summary,
        "approval": "NO_PRICE_OR_VOLUME_ADJUSTMENT_APPROVED; FACTORS ARE EXPERIMENTAL AND PARTIAL",
        "key_finding": "For five verified split/consolidation events, D1 OHLC is already on post-action price scale before the event while VALUE/VOLUME implies the old-share VWAP. Pre-action volume factor to post-action share units equals after_shares/before_shares. This is a dataset-specific empirical finding, not a global guarantee for all 39 symbols or unregistered actions.",
        "input_mutated": False,
        "experimental_full_preview_written": bool(args.write_experimental_volume_preview),
    }
    (out / "source_semantics_summary_v0128.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "RUN_REPORT_SOURCE_SEMANTICS_LINEAGE_V0128.md").write_text(
        "# PROJECT ALPHA — Source semantics / SECID lineage run\n\n"
        f"- Input rows: {len(d1):,}\n- Symbols: {d1['symbol'].nunique()}\n- Input SHA-256: `{input_hash}`\n"
        f"- Split checks: {(sem['price_scale_test']=='PASS').sum()}/{len(sem)} price scale PASS; "
        f"{(sem['volume_scale_test']=='PASS').sum()}/{len(sem)} volume scale PASS\n"
        f"- SECID lineage rows: {len(lineage)}; unique old SECID labels: {lineage['old_secid'].nunique()}\n\n"
        f"- CORE39 scale scan: {scale_summary['valid_bars']:,} valid bars; {scale_summary['extreme_outlier_bars']:,} extreme VWAP/Close scale mismatches in {scale_summary['extreme_outlier_group_count']} symbols\n"
        f"- All detected extreme mismatches are strictly pre-action for the five known split symbols: {scale_summary['outlier_rows_pre_action_for_all_five_known_split_symbols']}\n\n"
        "## Data-use gate\n\n"
        "No source D1 rows were modified. The provisional historical volume factor registry covers only five independently verified corporate-action events. "
        "It does not establish complete split coverage for CORE39 and is NOT approved for backtest use. No price splice is approved for any of the 17 identifier edges. "
        "The universe-wide VWAP/Close scan is only a scale-mismatch diagnostic, not a complete corporate-action detector.\n",
        encoding="utf-8")
    LOG.info("COMPLETE price_scale=%s/%s volume_scale=%s/%s lineage=%s unique_old=%s scale_outliers=%s symbols=%s output=%s",
             int((sem["price_scale_test"] == "PASS").sum()), len(sem),
             int((sem["volume_scale_test"] == "PASS").sum()), len(sem),
             len(lineage), lineage["old_secid"].nunique(), scale_summary["extreme_outlier_bars"],
             scale_summary["extreme_outlier_group_count"], out)
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        LOG.exception("FAILED: %s", exc)
        raise SystemExit(2)
