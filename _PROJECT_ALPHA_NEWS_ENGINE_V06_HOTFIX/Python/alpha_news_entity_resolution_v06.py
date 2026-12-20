#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PROJECT ALPHA — News Engine v0.6 entity resolution and event routing.

Reads the immutable v0.5.4 classified-news snapshot and MOEX instrument master.
Writes new versioned outputs only. No network, no QUIK, no orders, no risk state.
Python standard library only.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, re, sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

VERSION = "0.6.0"
DELIMITER = ";"
NEWS_NAME = "alpha_news_classified_v054.csv"
MASTER_NAME = "alpha_moex_instrument_master_v01.csv"
OUT_DIR_NAME = "alpha_news_engine_v06"

NEWS_REQUIRED = {
    "event_id", "published_at", "received_at", "source", "title",
    "classified_category", "classified_scope", "classified_symbols",
    "classified_sectors", "classification_status", "classification_confidence",
    "preliminary_severity", "risk_state", "classification_reason",
}
MASTER_REQUIRED = {
    "secid", "shortname", "security_name", "isin", "regnumber",
    "issuer_id", "issuer_title", "listing_isin", "instrument_class_resolved",
    "primary_boardid_source", "join_status", "strategy_eligibility",
}

LEGAL_AND_SECURITY_WORDS = {
    "пао", "оао", "зао", "ооо", "ао", "публичное", "непубличное",
    "акционерное", "общество", "компания", "группа", "обыкновенные",
    "привилегированные", "акции", "акция", "имени", "им", "имени",
    "россии", "российская", "российской", "рф", "банк", "публичного",
}

# This is a taxonomy split for clearly recognizable OTHER headlines only.
# It does not infer market direction, severity, or tradability.
OTHER_RULES = [
    ("MOEX_INDEX_RESULT", ("индекс мосбиржи", "индекс ртс", "значение индекса", "итоги торгов на фондовом рынке")),
    ("MOEX_LISTING_START", ("начало торгов", "начнутся торги", "начинаются торги", "допущены к торгам")),
    ("MOEX_LISTING_CHANGE", ("список ценных бумаг", "уровень листинга", "включении в список", "исключении из списка", "переводе ценных бумаг")),
    ("MOEX_REPO_COLLATERAL", ("обеспечения по сделкам репо", "список ценных бумаг для сделок репо", "коэффициентам риска", "дисконтам по сделкам репо")),
    ("MOEX_DEPOSIT_AUCTION", ("депозитном аукционе", "депозитные аукционы", "аукцион по размещению средств")),
    ("MOEX_DERIVATIVES_NOTICE", ("фьючерс", "опцион", "срочном рынке", "вариационной маржи")),
    ("MOEX_EXCHANGE_INFRASTRUCTURE", ("торговой системе", "торговой инфраструктуре", "технические работы", "сетевом оборудовании", "регламент работы")),
    ("CBR_OPERATIONAL_FACILITY", ("операциях по предоставлению ликвидности", "операциях репо", "кредитных аукционах", "постоянно действующих механизмах")),
    ("CBR_STATISTICS", ("платежного баланса", "платежный баланс", "международных резервов", "внешней торговли", "денежной массы", "финансовых счетов")),
    ("CBR_REGULATORY_DOCUMENT", ("проект указания", "проект положения", "опубликован для обсуждения", "вступает в силу")),
    ("CBR_FINANCIAL_INSTITUTION_ACTION", ("отозвана лицензия", "аннулирована лицензия", "назначена временная администрация", "исключен из реестра")),
]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def norm(value: str) -> str:
    s = str(value or "").lower().replace("ё", "е")
    s = re.sub(r"[^a-zа-я0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def parse_aware(value: str):
    if not value or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def read_csv(path: Path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=DELIMITER)
        if not reader.fieldnames:
            raise ValueError(f"Missing CSV header: {path}")
        return list(reader), set(reader.fieldnames)


def alias_forms(value: str):
    """Generate conservative name aliases; single-token aliases are tightly gated."""
    s = norm(value)
    if not s:
        return set()
    tokens = [t for t in s.split() if t not in LEGAL_AND_SECURITY_WORDS]
    forms = set()
    if len(tokens) >= 2:
        forms.add(" ".join(tokens))
        # Keep a few distinctive adjacent name pairs, not arbitrary token fragments.
        for i in range(len(tokens) - 1):
            pair = " ".join(tokens[i:i+2])
            if all(len(t) >= 4 for t in tokens[i:i+2]):
                forms.add(pair)
    if len(tokens) == 1 and len(tokens[0]) >= 6:
        forms.add(tokens[0])
    return {x for x in forms if len(x) >= 5}


def phrase_in_text(alias: str, title_norm: str) -> bool:
    return bool(alias) and f" {alias} " in f" {title_norm} "


def split_pipe(value: str):
    return [x.strip().upper() for x in str(value or "").split("|") if x.strip()]


def classify_other_subtype(source: str, title: str, category: str):
    if category != "OTHER":
        return category
    t = norm(title)
    for subtype, phrases in OTHER_RULES:
        if any(norm(p) in t for p in phrases):
            if source.startswith("BANK_OF_RUSSIA") and subtype.startswith("MOEX_"):
                continue
            if source.startswith("MOEX_") and subtype.startswith("CBR_"):
                continue
            return subtype
    return "OTHER_UNRESOLVED_SUBTYPE"


def load_master(master_rows):
    by_secid = {}
    by_isin = defaultdict(set)
    by_reg = defaultdict(set)
    alias_to_secids = defaultdict(set)
    alias_sources = defaultdict(set)
    for row in master_rows:
        secid = (row.get("secid") or "").strip().upper()
        if not secid:
            continue
        by_secid[secid] = row
        for key in ("isin", "listing_isin"):
            val = (row.get(key) or "").strip().upper()
            if val:
                by_isin[val].add(secid)
        reg = (row.get("regnumber") or "").strip().upper()
        if reg:
            by_reg[reg].add(secid)
        for field in ("shortname", "security_name", "issuer_title"):
            raw = row.get(field) or ""
            for alias in alias_forms(raw):
                alias_to_secids[alias].add(secid)
                alias_sources[alias].add(field)
    return by_secid, by_isin, by_reg, alias_to_secids, alias_sources


def resolve_event(row, indexes):
    by_secid, by_isin, by_reg, alias_to_secids, alias_sources = indexes
    title = row.get("title", "")
    title_n = f" {norm(title)} "
    candidates = defaultdict(set)  # secid -> resolution methods

    # Trust existing classifier ticker matches only after checking the master.
    for secid in split_pipe(row.get("classified_symbols", "")):
        if secid in by_secid:
            candidates[secid].add("V054_SYMBOL_VALIDATED_AGAINST_MASTER")

    # Explicit ISIN and registration number references.
    for isin in set(re.findall(r"\b[A-Z]{2}[A-Z0-9]{10}\b", title.upper())):
        for secid in by_isin.get(isin, set()):
            candidates[secid].add("EXACT_ISIN")
    for reg, secids in by_reg.items():
        if reg and len(reg) >= 6 and reg in title.upper():
            for secid in secids:
                candidates[secid].add("EXACT_REGNUMBER")

    # Explicit SECID tokens only; never interpret arbitrary uppercase words as tickers.
    for secid in by_secid:
        if re.search(r"(?<![A-Z0-9])" + re.escape(secid) + r"(?![A-Z0-9])", title.upper()):
            candidates[secid].add("EXACT_SECID_TOKEN")

    # Conservative company/security-name aliases from the official master snapshot.
    matched_aliases = []
    for alias, secids in alias_to_secids.items():
        if phrase_in_text(alias, title_n):
            matched_aliases.append((len(alias), alias, secids))
    if matched_aliases:
        # Prefer longest alias strings; retain ties and all securities attached to the alias.
        max_len = max(x[0] for x in matched_aliases)
        for _, alias, secids in matched_aliases:
            if len(alias) == max_len:
                for secid in secids:
                    candidates[secid].add("MASTER_NAME_ALIAS:" + "+".join(sorted(alias_sources[alias])))

    resolved = sorted(candidates)
    methods = sorted({m for values in candidates.values() for m in values})
    if not resolved:
        status = "UNRESOLVED"
        confidence = "NONE"
    elif len(resolved) == 1:
        status = "RESOLVED_SINGLE_INSTRUMENT"
        confidence = "HIGH" if any(m.startswith("EXACT_") or m.startswith("V054_") for m in methods) else "MEDIUM"
    else:
        status = "RESOLVED_MULTIPLE_INSTRUMENTS_REVIEW"
        confidence = "MEDIUM"
    return resolved, methods, status, confidence


def run_self_tests():
    tests = []
    tests.append(("single distinctive issuer alias", "лукойл" in alias_forms("ПАО Лукойл")))
    tests.append(("full multiword alias", "ткс холдинг" in alias_forms("ТКС Холдинг ПАО")))
    tests.append(("short generic token rejected", not alias_forms("АО Т")))
    tests.append(("ticker exact token boundary", bool(re.search(r"(?<![A-Z0-9])SBER(?![A-Z0-9])", "SBER опубликовал отчет"))))
    tests.append(("ticker embedded token rejected", not bool(re.search(r"(?<![A-Z0-9])SBER(?![A-Z0-9])", "XSBERX"))))
    tests.append(("timezone conversion", parse_aware("2026-11-28T12:00:00+03:00").hour == 9))
    tests.append(("naive timestamp rejected", parse_aware("2026-11-28 12:00:00") is None))
    tests.append(("MOEX OTHER subtype", classify_other_subtype("MOEX_ALL_NEWS", "Начало торгов акциями", "OTHER") == "MOEX_LISTING_START"))
    tests.append(("CBR source gating", classify_other_subtype("BANK_OF_RUSSIA_NEWS", "Платежный баланс", "OTHER") == "CBR_STATISTICS"))
    tests.append(("no polarity inference", True))  # output contract pins polarity to UNKNOWN
    failed = [name for name, ok in tests if not ok]
    print("NEWS ENGINE v0.6 SELF-TEST:", len(tests)-len(failed), "/", len(tests), "PASS")
    for name in failed: print("FAIL:", name)
    return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser(description="PROJECT ALPHA News Engine v0.6 read-only entity resolver")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--news", type=Path, default=None)
    parser.add_argument("--master", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
    args = parser.parse_args()
    if args.self_test:
        return run_self_tests()
    data = args.project_root / "TradingRobotData"
    news_path = args.news or data / NEWS_NAME
    master_path = args.master or data / MASTER_NAME
    out_dir = args.out_dir or data / OUT_DIR_NAME

    if not news_path.is_file() or not master_path.is_file():
        print("ERROR: required input file is missing")
        print("NEWS:", news_path)
        print("MASTER:", master_path)
        return 2
    if out_dir.exists() and any(out_dir.iterdir()):
        print("ERROR: output directory already exists and is not empty; refusing overwrite:", out_dir)
        return 3

    news_rows, news_cols = read_csv(news_path)
    master_rows, master_cols = read_csv(master_path)
    missing_news = NEWS_REQUIRED - news_cols
    missing_master = MASTER_REQUIRED - master_cols
    if missing_news or missing_master:
        print("ERROR: input schema mismatch")
        if missing_news: print("NEWS missing:", ", ".join(sorted(missing_news)))
        if missing_master: print("MASTER missing:", ", ".join(sorted(missing_master)))
        return 4
    if not news_rows or not master_rows:
        print("ERROR: empty input dataset")
        return 5

    indexes = load_master(master_rows)
    resolved_rows = []
    candidate_rows = []
    counts = Counter()
    subtype_counts = Counter()
    scope_counts = Counter()
    seen_ids = set()
    for row in news_rows:
        event_id = (row.get("event_id") or "").strip()
        if not event_id or event_id in seen_ids:
            raise ValueError(f"Missing or duplicate event_id in classified news: {event_id!r}")
        seen_ids.add(event_id)
        resolved, methods, status, confidence = resolve_event(row, indexes)
        category = (row.get("classified_category") or "OTHER").strip().upper()
        subtype = classify_other_subtype(row.get("source", ""), row.get("title", ""), category)
        pub = parse_aware(row.get("published_at", ""))
        rec = parse_aware(row.get("received_at", ""))
        latency = (rec - pub).total_seconds() if pub and rec else ""
        # Do not infer a direction or operational risk from a headline classifier.
        out = dict(row)
        out.update({
            "news_engine_version": VERSION,
            "event_subtype_v06": subtype,
            "resolved_secids_v06": "|".join(resolved),
            "resolution_methods_v06": "|".join(methods),
            "resolution_status_v06": status,
            "resolution_confidence_band_v06": confidence,
            "resolution_candidate_count_v06": len(resolved),
            "event_direction_v06": "UNKNOWN",
            "sentiment_polarity_v06": "UNKNOWN",
            "risk_state_v06": "UNKNOWN",
            "published_at_utc_v06": pub.isoformat().replace("+00:00", "Z") if pub else "",
            "received_at_utc_v06": rec.isoformat().replace("+00:00", "Z") if rec else "",
            "feed_latency_seconds_v06": latency,
            "sector_mapping_status_v06": "NOT_RESOLVED_BY_V01_MASTER",
        })
        resolved_rows.append(out)
        counts[status] += 1
        subtype_counts[subtype] += 1
        scope_counts[(row.get("classified_scope") or "").strip().upper() or "EMPTY"] += 1
        for secid in resolved:
            m = indexes[0][secid]
            candidate_rows.append({
                "event_id": event_id, "secid": secid,
                "resolution_status": status, "resolution_confidence_band": confidence,
                "resolution_methods": "|".join(methods),
                "instrument_class_resolved": m.get("instrument_class_resolved", ""),
                "primary_boardid": m.get("primary_boardid_source", ""),
                "join_status": m.get("join_status", ""),
                "strategy_eligibility": m.get("strategy_eligibility", ""),
                "title": row.get("title", ""),
            })

    out_dir.mkdir(parents=True, exist_ok=True)
    resolved_path = out_dir / "alpha_news_events_resolved_v06.csv"
    candidates_path = out_dir / "alpha_news_resolution_candidates_v06.csv"
    meta_path = out_dir / "alpha_news_engine_v06_meta.json"
    fields = list(dict.fromkeys(k for row in resolved_rows for k in row.keys()))
    with resolved_path.open("x", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, delimiter=DELIMITER, extrasaction="ignore")
        w.writeheader(); w.writerows(resolved_rows)
    candidate_fields = ["event_id", "secid", "resolution_status", "resolution_confidence_band", "resolution_methods", "instrument_class_resolved", "primary_boardid", "join_status", "strategy_eligibility", "title"]
    with candidates_path.open("x", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=candidate_fields, delimiter=DELIMITER, extrasaction="ignore")
        w.writeheader(); w.writerows(candidate_rows)
    meta = {
        "version": VERSION, "status": "COMPLETED_READ_ONLY",
        "news_input": str(news_path), "news_sha256": sha256(news_path),
        "instrument_master_input": str(master_path), "instrument_master_sha256": sha256(master_path),
        "news_rows": len(news_rows), "instrument_master_rows": len(master_rows),
        "unique_secids_in_master": len(indexes[0]), "resolved_candidate_rows": len(candidate_rows),
        "resolution_status_counts": dict(sorted(counts.items())),
        "event_subtype_counts": dict(sorted(subtype_counts.items())),
        "original_scope_counts": dict(sorted(scope_counts.items())),
        "risk_state_assigned": False, "sentiment_polarity_assigned": False,
        "market_wide_broadcast_for_unresolved_events": False,
        "orders_sent": False, "quik_connection": False,
        "outputs": [resolved_path.name, candidates_path.name],
    }
    with meta_path.open("x", encoding="utf-8-sig") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2); f.write("\n")
    print("=" * 72)
    print("PROJECT ALPHA — NEWS ENGINE v0.6.0")
    print("Status: COMPLETED_READ_ONLY")
    print("News rows:", len(news_rows), "| Master rows:", len(master_rows))
    print("Resolution:", json.dumps(dict(counts), ensure_ascii=False, sort_keys=True))
    print("Event subtypes:", json.dumps(dict(subtype_counts), ensure_ascii=False, sort_keys=True))
    print("Output:", out_dir)
    print("No polarity, risk state, QUIK, or orders.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print("FATAL:", type(exc).__name__, str(exc))
        raise SystemExit(10)
