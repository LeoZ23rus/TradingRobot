#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PROJECT ALPHA — MOEX Symbol Registry Audit v0.2

Reads symbol references from alpha_news_classified_v054.csv and verifies each
unique SECID against the public MOEX ISS security specification endpoint.

Read-only: this script does not modify source/classifier files, connect to QUIK,
or place orders. Output files are new, versioned CSV reports and are never
silently overwritten.

MOEX ISS references:
- https://iss.moex.com/iss/reference/193  (/iss/securities/[security])
- https://iss.moex.com/iss/reference/205  (/iss/securities)
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

VERSION = "0.2"
CLASSIFIER_VERSION = "0.5.4"
API_BASE = "https://iss.moex.com"
USER_AGENT = "PROJECT-ALPHA-MOEX-SYMBOL-AUDIT/0.2 (read-only research)"
REQUEST_TIMEOUT = 20
REQUEST_DELAY_SECONDS = 0.25
MAX_RETRIES = 3

# TLS verification is always enabled. The script tries explicitly configured CA
# bundles, certifi (when installed), then Python's default verified context.
# An insecure TLS context fallback is never created.

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "TradingRobotData"
INPUT_FILE = DATA_DIR / "alpha_news_classified_v054.csv"
OUTPUT_FILE = DATA_DIR / "alpha_moex_symbol_registry_v02.csv"
ISIN_OUTPUT_FILE = DATA_DIR / "alpha_moex_symbol_isin_v02.csv"

REGISTRY_FIELDS = [
    "secid",
    "news_group_count",
    "first_news_date",
    "last_news_date",
    "news_categories",
    "sample_titles",
    "security_shortname",
    "security_fullname",
    "issuer",
    "security_type",
    "security_group",
    "isin",
    "regnumber",
    "primary_board",
    "all_boards",
    "shares_market_boards",
    "active_shares_boards",
    "verification_status",
    "http_status",
    "error",
    "checked_at_utc",
]

ISIN_FIELDS = [
    "event_id",
    "published_at",
    "isin",
    "title",
    "url",
    "verification_status",
    "note",
]

ISIN_RE = re.compile(r"\bRU[0-9A-Z]{10}\b", re.IGNORECASE)


def _normalized_key(value: Any) -> str:
    return re.sub(r"[^A-Z0-9_]", "", str(value or "").upper())


def _walk_find_block(node: Any, block_name: str) -> Any | None:
    """Find an ISS block in compact or extended JSON response structures."""
    wanted = block_name.lower()
    if isinstance(node, dict):
        for key, value in node.items():
            if str(key).lower() == wanted:
                return value
        for value in node.values():
            found = _walk_find_block(value, block_name)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _walk_find_block(value, block_name)
            if found is not None:
                return found
    return None


def _records_from_block(block: Any) -> list[dict[str, Any]]:
    """Convert an ISS block to a list of dictionaries, supporting both formats."""
    if block is None:
        return []

    # Some endpoints / extended responses expose a list of dictionaries.
    if isinstance(block, list):
        result: list[dict[str, Any]] = []
        for row in block:
            if isinstance(row, dict):
                result.append({_normalized_key(k): v for k, v in row.items()})
        return result

    if not isinstance(block, dict):
        return []

    columns = block.get("columns") or block.get("COLUMNS") or []
    data = block.get("data") or block.get("DATA") or []
    if not isinstance(data, list):
        return []

    normalized_columns = [_normalized_key(c) for c in columns] if isinstance(columns, list) else []
    result = []
    for row in data:
        if isinstance(row, dict):
            result.append({_normalized_key(k): v for k, v in row.items()})
        elif isinstance(row, (list, tuple)) and normalized_columns:
            result.append({normalized_columns[i]: row[i] for i in range(min(len(normalized_columns), len(row)))} )
    return result


def _description_map(block: Any) -> dict[str, str]:
    """Description block commonly contains records {name,title,value}."""
    result: dict[str, str] = {}
    for row in _records_from_block(block):
        name = str(row.get("NAME") or row.get("ID") or "").strip().upper()
        value = row.get("VALUE")
        if name and value is not None:
            result[name] = str(value).strip()
    return result


def _as_bool(value: Any) -> bool | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "да", "y"}:
        return True
    if text in {"0", "false", "no", "нет", "n"}:
        return False
    return None


def _safe_text(value: Any, limit: int = 500) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\r", " ").replace("\n", " ").strip()
    return text[:limit]


def load_classified_symbols(path: Path) -> tuple[dict[str, dict[str, Any]], list[dict[str, str]]]:
    if not path.exists():
        raise FileNotFoundError(
            f"Не найден входной файл: {path}\n"
            "Сначала запустите alpha_news_classify_v054.py."
        )

    symbols: dict[str, dict[str, Any]] = {}
    isin_rows: list[dict[str, str]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        required = {"event_id", "published_at", "title", "classified_category", "classified_symbols", "classifier_version"}
        missing = required.difference(reader.fieldnames or [])
        if missing:
            raise ValueError(f"В классифицированном CSV отсутствуют столбцы: {', '.join(sorted(missing))}")

        for row in reader:
            row_version = (row.get("classifier_version") or "").strip()
            if row_version and row_version != CLASSIFIER_VERSION:
                raise ValueError(
                    f"Ожидалась версия классификатора {CLASSIFIER_VERSION}, обнаружена {row_version}. "
                    "Не подавайте в этот аудит CSV другой версии."
                )
            category = (row.get("classified_category") or "").strip()
            secids = [x.strip().upper() for x in (row.get("classified_symbols") or "").split("|") if x.strip()]
            for secid in secids:
                if not re.fullmatch(r"[A-Z0-9]{1,12}", secid):
                    continue
                item = symbols.setdefault(secid, {
                    "news_group_count": 0,
                    "dates": [],
                    "categories": set(),
                    "titles": [],
                })
                item["news_group_count"] += 1
                item["categories"].add(category)
                published = (row.get("published_at") or "").strip()
                if published:
                    item["dates"].append(published)
                title = (row.get("title") or "").strip()
                if title and title not in item["titles"] and len(item["titles"]) < 3:
                    item["titles"].append(title)

            reason = (row.get("classification_reason") or "").upper()
            if "SECURITY_CODE_NOT_EXTRACTED" in reason:
                title = row.get("title") or ""
                found_isin = ISIN_RE.findall(title)
                for isin in sorted(set(x.upper() for x in found_isin)):
                    isin_rows.append({
                        "event_id": (row.get("event_id") or "").strip(),
                        "published_at": (row.get("published_at") or "").strip(),
                        "isin": isin,
                        "title": title,
                        "url": (row.get("url") or "").strip(),
                        "verification_status": "ISIN_ONLY_NOT_TREATED_AS_TICKER",
                        "note": "Не подставляется в список SECID акций; требует отдельного поиска по ISIN и определения типа инструмента.",
                    })

    return symbols, isin_rows


def build_ssl_context_candidates() -> list[tuple[str, ssl.SSLContext]]:
    """Build verified TLS contexts from available CA sources; never disable verification."""
    candidates: list[tuple[str, ssl.SSLContext]] = []
    seen: set[str] = set()

    # Optional enterprise / antivirus inspection root supplied by the user.
    custom_bundle = os.environ.get("PROJECT_ALPHA_MOEX_CA_BUNDLE", "").strip()
    if custom_bundle:
        bundle_path = Path(custom_bundle).expanduser()
        try:
            resolved = str(bundle_path.resolve())
            if resolved not in seen:
                context = ssl.create_default_context(cafile=resolved)
                candidates.append((f"custom CA bundle: {resolved}", context))
                seen.add(resolved)
        except (OSError, ssl.SSLError) as exc:
            candidates.append((f"custom CA bundle unavailable: {type(exc).__name__}: {_safe_text(exc, 120)}", None))  # type: ignore[arg-type]

    # certifi was installed earlier for the project's RSS/news work. It is not
    # mandatory: the default Python trust store remains a second verified option.
    try:
        import certifi  # type: ignore
        certifi_path = str(Path(certifi.where()).resolve())
        if certifi_path not in seen:
            context = ssl.create_default_context(cafile=certifi_path)
            candidates.append((f"certifi: {certifi_path}", context))
            seen.add(certifi_path)
    except (ImportError, OSError, ssl.SSLError, AttributeError) as exc:
        candidates.append((f"certifi unavailable: {type(exc).__name__}: {_safe_text(exc, 120)}", None))  # type: ignore[arg-type]

    try:
        default_context = ssl.create_default_context()
        candidates.append(("Python default verified CA store", default_context))
    except (OSError, ssl.SSLError) as exc:
        candidates.append((f"default CA store unavailable: {type(exc).__name__}: {_safe_text(exc, 120)}", None))  # type: ignore[arg-type]

    return [(name, context) for name, context in candidates if context is not None]


def _is_certificate_verification_error(exc: BaseException) -> bool:
    """Recognize certificate failures wrapped by urllib.error.URLError."""
    current: Any = exc
    seen_ids: set[int] = set()
    for _ in range(5):
        if current is None or id(current) in seen_ids:
            break
        seen_ids.add(id(current))
        if isinstance(current, ssl.SSLCertVerificationError):
            return True
        message = str(current).upper()
        if "CERTIFICATE_VERIFY_FAILED" in message or "CERTIFICATE VERIFY FAILED" in message:
            return True
        current = getattr(current, "reason", None) or getattr(current, "__cause__", None)
    return False


def fetch_iss_security(secid: str) -> tuple[dict[str, Any] | None, int | None, str]:
    """Fetch description + boards with verified TLS and safe CA-store fallback."""
    path = f"/iss/securities/{urllib.parse.quote(secid, safe='')}.json"
    query = urllib.parse.urlencode({
        "iss.meta": "off",
        "iss.only": "description,boards",
        "iss.json": "extended",
        "lang": "ru",
    })
    url = f"{API_BASE}{path}?{query}"
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    })

    ssl_candidates = build_ssl_context_candidates()
    if not ssl_candidates:
        return None, None, "TLS_ERROR: no verified SSL context could be created"

    certificate_errors: list[str] = []
    last_error = ""
    for context_name, context in ssl_candidates:
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT, context=context) as response:
                    status = int(getattr(response, "status", 200))
                    raw = response.read().decode("utf-8")
                    payload = json.loads(raw)
                    description_block = _walk_find_block(payload, "description")
                    boards_block = _walk_find_block(payload, "boards")
                    description = _description_map(description_block)
                    boards = _records_from_block(boards_block)
                    return {"description": description, "boards": boards}, status, ""
            except urllib.error.HTTPError as exc:
                last_error = f"HTTP_{exc.code}: {_safe_text(exc.reason, 160)}"
                if exc.code not in {408, 425, 429, 500, 502, 503, 504} or attempt == MAX_RETRIES:
                    return None, exc.code, last_error
            except urllib.error.URLError as exc:
                if _is_certificate_verification_error(exc):
                    certificate_errors.append(f"{context_name}: {_safe_text(exc, 180)}")
                    # A retry cannot repair a trust-chain problem. Try the next
                    # verified CA source instead of wasting retries on this one.
                    break
                last_error = f"URLError ({context_name}): {_safe_text(exc, 180)}"
                if attempt == MAX_RETRIES:
                    return None, None, last_error
            except (TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
                last_error = f"{type(exc).__name__} ({context_name}): {_safe_text(exc, 180)}"
                if attempt == MAX_RETRIES:
                    return None, None, last_error
            except Exception as exc:  # Defensive: report a row-level error, keep processing the rest.
                return None, None, f"{type(exc).__name__} ({context_name}): {_safe_text(exc, 180)}"
            time.sleep(0.8 * attempt)

    if certificate_errors:
        return None, None, "TLS_CERTIFICATE_VERIFICATION_FAILED: " + " || ".join(certificate_errors)
    return None, None, last_error or "UNKNOWN_API_ERROR"


def _board_value(board: dict[str, Any], *names: str) -> Any:
    for name in names:
        key = _normalized_key(name)
        if key in board:
            return board[key]
    return None


def summarize_instrument(secid: str, source: dict[str, Any], api_result: dict[str, Any] | None,
                         http_status: int | None, error: str) -> dict[str, str]:
    meta = source
    if api_result is None:
        return {
            "secid": secid,
            "news_group_count": str(meta["news_group_count"]),
            "first_news_date": min(meta["dates"]) if meta["dates"] else "",
            "last_news_date": max(meta["dates"]) if meta["dates"] else "",
            "news_categories": "|".join(sorted(meta["categories"])),
            "sample_titles": " || ".join(meta["titles"]),
            "security_shortname": "", "security_fullname": "", "issuer": "",
            "security_type": "", "security_group": "", "isin": "", "regnumber": "",
            "primary_board": "", "all_boards": "", "shares_market_boards": "",
            "active_shares_boards": "", "verification_status": "API_ERROR",
            "http_status": str(http_status or ""), "error": _safe_text(error),
            "checked_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        }

    desc: dict[str, str] = api_result["description"]
    boards: list[dict[str, Any]] = api_result["boards"]

    # Keep instrument classification descriptive. Do not assume all securities
    # appearing in news are ordinary shares or eligible for trading strategy.
    shortname = desc.get("SHORTNAME") or desc.get("SECNAME") or desc.get("NAME") or ""
    fullname = desc.get("FULLNAME") or desc.get("SECNAME") or desc.get("LATNAME") or ""
    issuer = desc.get("EMITENT_TITLE") or desc.get("ISSUER") or desc.get("EMITENT") or ""
    security_type = desc.get("TYPENAME") or desc.get("TYPE") or desc.get("SEC_TYPE") or ""
    security_group = desc.get("GROUPNAME") or desc.get("GROUP") or desc.get("SECURITY_GROUP") or ""

    share_boards: list[str] = []
    active_share_boards: list[str] = []
    primary_boards: list[str] = []
    board_summaries: list[str] = []
    share_board_statuses: list[bool | None] = []

    for board in boards:
        engine = str(_board_value(board, "engine", "trade_engine") or "").strip().lower()
        market = str(_board_value(board, "market", "market_id") or "").strip().lower()
        boardid = str(_board_value(board, "boardid", "board_id") or "").strip().upper()
        is_primary = _as_bool(_board_value(board, "is_primary", "primary"))
        is_traded = _as_bool(_board_value(board, "is_traded", "is_trading", "traded"))
        if boardid:
            board_summaries.append(
                f"{engine or '?'}:{market or '?'}:{boardid}:primary={is_primary}:traded={is_traded}"
            )
        if engine == "stock" and market == "shares":
            if boardid:
                share_boards.append(boardid)
                share_board_statuses.append(is_traded)
                if is_primary is True:
                    primary_boards.append(boardid)
                if is_traded is True:
                    active_share_boards.append(boardid)

    if not desc and not boards:
        verification_status = "MOEX_NO_RECORDS"
    elif active_share_boards:
        verification_status = "ACTIVE_SHARES_MARKET_BOARD"
    elif share_boards and any(status is False for status in share_board_statuses):
        verification_status = "SHARES_BOARD_NOT_CURRENTLY_TRADED"
    elif share_boards:
        verification_status = "SHARES_BOARD_STATUS_UNKNOWN"
    elif boards:
        verification_status = "NOT_IN_SHARES_MARKET"
    else:
        verification_status = "INSUFFICIENT_ISS_DATA"

    return {
        "secid": secid,
        "news_group_count": str(meta["news_group_count"]),
        "first_news_date": min(meta["dates"]) if meta["dates"] else "",
        "last_news_date": max(meta["dates"]) if meta["dates"] else "",
        "news_categories": "|".join(sorted(meta["categories"])),
        "sample_titles": " || ".join(meta["titles"]),
        "security_shortname": _safe_text(shortname),
        "security_fullname": _safe_text(fullname),
        "issuer": _safe_text(issuer),
        "security_type": _safe_text(security_type),
        "security_group": _safe_text(security_group),
        "isin": _safe_text(desc.get("ISIN", "")),
        "regnumber": _safe_text(desc.get("REGNUMBER", "")),
        "primary_board": "|".join(sorted(set(primary_boards))),
        "all_boards": "|".join(sorted(set(board_summaries))),
        "shares_market_boards": "|".join(sorted(set(share_boards))),
        "active_shares_boards": "|".join(sorted(set(active_share_boards))),
        "verification_status": verification_status,
        "http_status": str(http_status or ""),
        "error": _safe_text(error),
        "checked_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    }


def write_csv_create_only(path: Path, fieldnames: list[str], rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(
            f"Файл уже существует: {path}\n"
            "Он не будет перезаписан. Переименуйте старый отчёт или переместите его в Archive."
        )
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def parse_iss_fixture(payload: Any) -> tuple[dict[str, str], list[dict[str, Any]]]:
    return _description_map(_walk_find_block(payload, "description")), _records_from_block(_walk_find_block(payload, "boards"))


def run_self_tests() -> int:
    print("=" * 72)
    print("PROJECT ALPHA — MOEX SYMBOL REGISTRY SELF-TEST")
    print("=" * 72)
    fixture = {
        "description": {
            "columns": ["name", "title", "value"],
            "data": [
                ["SHORTNAME", "Краткое наименование", "Тестовая акция"],
                ["SECNAME", "Полное наименование", "ПАО Тест"],
                ["TYPENAME", "Тип инструмента", "Акция"],
                ["GROUPNAME", "Группа инструментов", "Акции"],
                ["ISIN", "ISIN", "RU0000000000"],
            ],
        },
        "boards": {
            "columns": ["secid", "boardid", "title", "engine", "market", "is_primary", "is_traded"],
            "data": [
                ["TEST", "TQBR", "Т+: Акции и ДР - безадресные", "stock", "shares", 1, 1],
                ["TEST", "TQTF", "Фонды", "stock", "shares", 0, 0],
            ],
        },
    }
    desc, boards = parse_iss_fixture(fixture)
    tests = [
        ("DESCRIPTION_SHORTNAME", desc.get("SHORTNAME") == "Тестовая акция"),
        ("DESCRIPTION_ISIN", desc.get("ISIN") == "RU0000000000"),
        ("BOARD_ROWS_PARSED", len(boards) == 2),
        ("BOARD_ENGINE_MARKET", boards[0].get("ENGINE") == "stock" and boards[0].get("MARKET") == "shares"),
        ("BOOLEAN_TRUE", _as_bool("1") is True),
        ("BOOLEAN_FALSE", _as_bool("0") is False),
        ("BOOLEAN_UNKNOWN", _as_bool("n/a") is None),
    ]
    mock_source = {"news_group_count": 2, "dates": ["2026-11-01", "2026-11-02"],
                   "categories": {"EXCHANGE_RESTRICTION"}, "titles": ["Test title"]}
    summary = summarize_instrument("TEST", mock_source, {"description": desc, "boards": boards}, 200, "")
    tests.extend([
        ("ACTIVE_SHARES_BOARD_DETECTED", summary["verification_status"] == "ACTIVE_SHARES_MARKET_BOARD"),
        ("PRIMARY_BOARD_DETECTED", summary["primary_board"] == "TQBR"),
        ("ACTIVE_BOARD_ONLY_TQBR", summary["active_shares_boards"] == "TQBR"),
    ])
    bad_summary = summarize_instrument("BAD", mock_source, None, None, "network error")
    tests.append(("API_ERROR_RECORDED", bad_summary["verification_status"] == "API_ERROR"))

    contexts = build_ssl_context_candidates()
    tests.append(("VERIFIED_TLS_CONTEXT_AVAILABLE", len(contexts) >= 1))
    tests.append(("TLS_CERTIFICATE_VERIFICATION_REQUIRED", bool(contexts) and all(
        context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
        for _, context in contexts
    )))
    cert_error = ssl.SSLCertVerificationError(1, "CERTIFICATE_VERIFY_FAILED")
    tests.append(("TLS_CERTIFICATE_ERROR_DETECTED", _is_certificate_verification_error(cert_error)))
    wrapped_cert_error = urllib.error.URLError(cert_error)
    tests.append(("WRAPPED_TLS_CERTIFICATE_ERROR_DETECTED", _is_certificate_verification_error(wrapped_cert_error)))

    errors = 0
    for name, passed in tests:
        print(f"{name}: {'PASS' if passed else 'FAIL'}")
        if not passed:
            errors += 1
    print(f"Total tests: {len(tests)}")
    print(f"Total test errors: {errors}")
    print("STATUS: " + ("SELF-TEST PASSED" if errors == 0 else "SELF-TEST FAILED"))
    return 0 if errors == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only MOEX ISS validation for symbols detected by News Engine v0.5.4")
    parser.add_argument("--self-test", action="store_true", help="Run offline parser and status tests; no network access")
    parser.add_argument("--input", type=Path, default=INPUT_FILE, help="Classified v0.5.4 CSV file")
    parser.add_argument("--delay", type=float, default=REQUEST_DELAY_SECONDS, help="Delay between MOEX requests in seconds")
    parser.add_argument("--probe", action="store_true", help="Test one MOEX ISS HTTPS request only; do not write output files")
    parser.add_argument("--probe-secid", default="SBER", help="SECID to use with --probe (default: SBER)")
    args = parser.parse_args()

    if args.self_test:
        return run_self_tests()

    print("=" * 72)
    print("PROJECT ALPHA — MOEX SYMBOL REGISTRY AUDIT")
    print(f"Version: {VERSION}")
    print(f"Classifier input expected: {CLASSIFIER_VERSION}")
    print("Mode: READ ONLY — no QUIK connection — no orders")
    print("=" * 72)

    try:
        symbols, isin_rows = load_classified_symbols(args.input)
    except Exception as exc:
        print(f"INPUT ERROR: {exc}", file=sys.stderr)
        return 2

    if not symbols:
        print("No SECID symbols found in the classified file. Nothing to query.")
        return 2

    print(f"Input: {args.input}")
    print(f"Unique SECID values to verify: {len(symbols)}")
    print(f"ISIN-only references kept separate: {len(isin_rows)}")
    print("MOEX ISS endpoint: /iss/securities/[security] (description + boards)")
    print("TLS: certificate verification REQUIRED; no insecure fallback")
    for context_name, _ in build_ssl_context_candidates():
        print(f"  Trust candidate: {context_name}")

    if args.probe:
        probe_secid = args.probe_secid.strip().upper()
        if probe_secid not in symbols:
            print(f"PROBE ERROR: {probe_secid} is not present in the classified input SECID list")
            return 2
        print(f"\nSingle-request connectivity probe: {probe_secid}")
        result, http_status, error = fetch_iss_security(probe_secid)
        row = summarize_instrument(probe_secid, symbols[probe_secid], result, http_status, error)
        print(f"SECID: {probe_secid}")
        print(f"HTTP status: {http_status if http_status is not None else 'n/a'}")
        print(f"Verification status: {row['verification_status']}")
        print(f"Name: {row['security_shortname'] or 'n/a'}")
        print(f"Error: {row['error'] or 'none'}")
        print("No report files were created.")
        print("No QUIK connection. No orders were sent.")
        if result is None:
            print("STATUS: HTTPS PROBE FAILED")
            return 1
        print("STATUS: HTTPS PROBE PASSED")
        return 0

    print("Starting sequential read-only queries...\n")

    output_rows: list[dict[str, str]] = []
    counts: dict[str, int] = defaultdict(int)
    for index, (secid, source) in enumerate(sorted(symbols.items()), start=1):
        result, http_status, error = fetch_iss_security(secid)
        row = summarize_instrument(secid, source, result, http_status, error)
        output_rows.append(row)
        counts[row["verification_status"]] += 1
        detail = row["security_shortname"] or row["security_type"] or row["error"] or ""
        print(f"[{index:02d}/{len(symbols):02d}] {secid:<8} {row['verification_status']:<36} {_safe_text(detail, 72)}")
        if index < len(symbols):
            time.sleep(max(0.0, args.delay))

    try:
        existing_outputs = [str(path) for path in (OUTPUT_FILE, ISIN_OUTPUT_FILE) if path.exists()]
        if existing_outputs:
            raise FileExistsError(
                "Отчёты уже существуют и не будут перезаписаны: " + ", ".join(existing_outputs)
                + ". Переместите предыдущие отчёты в Archive перед повторным запуском."
            )
        write_csv_create_only(OUTPUT_FILE, REGISTRY_FIELDS, output_rows)
        write_csv_create_only(ISIN_OUTPUT_FILE, ISIN_FIELDS, isin_rows)
    except Exception as exc:
        print(f"OUTPUT ERROR: {exc}", file=sys.stderr)
        return 3

    print("\n--- VERIFICATION SUMMARY ---")
    for status, count in sorted(counts.items()):
        print(f"{status}: {count}")
    print(f"ISIN-only references preserved: {len(isin_rows)}")
    print(f"Registry CSV: {OUTPUT_FILE}")
    print(f"ISIN report: {ISIN_OUTPUT_FILE}")
    print("\nNo source files were modified.")
    print("No QUIK connection.")
    print("No orders were sent.")
    if counts.get("API_ERROR") or counts.get("INSUFFICIENT_ISS_DATA") or counts.get("SHARES_BOARD_STATUS_UNKNOWN"):
        if counts.get("API_ERROR") == len(symbols) and counts.get("API_ERROR"):
            print("STATUS: MOEX HTTPS UNAVAILABLE — all instruments remain unverified; inspect TLS/network configuration")
        else:
            print("STATUS: REGISTRY CREATED WITH UNVERIFIED ITEMS — run quality audit and investigate warnings")
        return 1
    print("STATUS: MOEX LOOKUP COMPLETED — run the separate quality audit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
