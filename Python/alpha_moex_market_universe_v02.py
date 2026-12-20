#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PROJECT ALPHA — MOEX Market Universe Discovery v0.2

Discovers all securities currently marked as trading on the MOEX stock/shares
market via the public ISS Security Finder endpoint.

Endpoint:
    GET https://iss.moex.com/iss/securities

Filters:
    engine=stock, market=shares, is_trading=1

Important:
- This is a DISCOVERY universe, not an approved trading list.
- Every record receives strategy_eligibility=NOT_APPROVED.
- Security types not explicitly recognized remain UNKNOWN_REQUIRES_REVIEW.
- Liquidity, spread, lot affordability, broker availability and strategy fit
  are not assessed here.
- TLS certificate and hostname verification are always enabled.
- No QUIK connection and no order placement.
- Output files are versioned and create-only; existing files are never replaced.

Python: 3.10+
Standard library only; certifi is used when installed.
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
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

VERSION = "0.2"
API_BASE = "https://iss.moex.com"
ENDPOINT = "/iss/securities.json"
ENGINE = "stock"
MARKET = "shares"
IS_TRADING = "1"
PAGE_LIMIT = 100
REQUEST_TIMEOUT = 25
REQUEST_DELAY_SECONDS = 0.25
MAX_RETRIES = 3
MAX_PAGES_DEFAULT = 100
USER_AGENT = "PROJECT-ALPHA-MOEX-MARKET-UNIVERSE/0.2 (read-only research)"

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "TradingRobotData"
OUTPUT_CSV = DATA_DIR / "alpha_moex_market_universe_v02.csv"
OUTPUT_META = DATA_DIR / "alpha_moex_market_universe_v02_meta.json"
KNOWN_REGISTRY = DATA_DIR / "alpha_moex_symbol_registry_v02.csv"

CSV_FIELDS = [
    "secid",
    "shortname",
    "security_name",
    "isin",
    "regnumber",
    "issuer_id",
    "issuer_title",
    "security_type",
    "security_group",
    "primary_boardid",
    "marketprice_boardid",
    "reported_is_traded",
    "lot_size",
    "currencyid",
    "decimals",
    "instrument_class",
    "universe_bucket",
    "source_engine",
    "source_market",
    "api_filter_is_trading",
    "strategy_eligibility",
    "raw_fields_json",
    "fetched_at_utc",
]

SECID_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,19}$")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def normalize_key(value: Any) -> str:
    return re.sub(r"[^A-Z0-9_]", "", str(value or "").upper())


def normalize_text(value: Any) -> str:
    text = str(value or "").strip().lower().replace("ё", "е")
    text = re.sub(r"\s+", " ", text)
    return text


def walk_find_block(node: Any, block_name: str) -> Any | None:
    wanted = block_name.lower()
    if isinstance(node, dict):
        for key, value in node.items():
            if str(key).lower() == wanted:
                return value
        for value in node.values():
            found = walk_find_block(value, block_name)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = walk_find_block(value, block_name)
            if found is not None:
                return found
    return None


def records_from_block(block: Any) -> list[dict[str, Any]]:
    if block is None:
        return []
    if isinstance(block, list):
        return [
            {normalize_key(k): v for k, v in row.items()}
            for row in block if isinstance(row, dict)
        ]
    if not isinstance(block, dict):
        return []
    columns = block.get("columns") or block.get("COLUMNS") or []
    data = block.get("data") or block.get("DATA") or []
    if not isinstance(data, list):
        return []
    normalized_columns = [normalize_key(x) for x in columns] if isinstance(columns, list) else []
    records: list[dict[str, Any]] = []
    for row in data:
        if isinstance(row, dict):
            records.append({normalize_key(k): v for k, v in row.items()})
        elif isinstance(row, (list, tuple)) and normalized_columns:
            records.append({normalized_columns[i]: row[i] for i in range(min(len(row), len(normalized_columns)))})
    return records


def pick(row: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = row.get(normalize_key(key))
        if value is not None and str(value).strip() != "":
            return value
    return ""


def safe_text(value: Any, limit: int = 500) -> str:
    return re.sub(r"[\r\n\t]+", " ", str(value or "")).strip()[:limit]


def classify_instrument(security_type: Any, security_group: Any = "") -> tuple[str, str]:
    """Conservative, explainable classification. Unknown values are not guessed."""
    raw_type = normalize_text(security_type)
    raw_group = normalize_text(security_group)
    combined = f" {raw_type} {raw_group} "
    compact_type = re.sub(r"[^a-zа-я0-9]+", "_", raw_type).strip("_")

    common_tokens = {
        "common_share", "ordinary_share", "common_stock", "ordinary_stock",
        "акция_обыкновенная", "обыкновенная_акция",
    }
    preferred_tokens = {
        "preferred_share", "preference_share", "preferred_stock",
        "акция_привилегированная", "привилегированная_акция",
    }
    depositary_tokens = {
        "depositary_receipt", "depository_receipt", "adr", "gdr", "rdr",
        "депозитарная_расписка", "депозитарные_расписки",
    }
    fund_tokens = {
        "fund_share", "investment_unit", "mutual_fund", "etf", "bpif",
        "инвестиционный_пай", "пай_инвестиционного_фонда", "паи",
    }

    if compact_type in common_tokens or ("обыкнов" in raw_type and "акци" in raw_type):
        return "COMMON_SHARE", "EQUITY_CANDIDATE"
    if compact_type in preferred_tokens or ("привилег" in raw_type and "акци" in raw_type):
        return "PREFERRED_SHARE", "EQUITY_CANDIDATE"
    if compact_type in depositary_tokens or "депозитар" in raw_type or "depositary receipt" in raw_type or "depository receipt" in raw_type:
        return "DEPOSITARY_RECEIPT", "REVIEW_SEPARATELY"
    if compact_type in fund_tokens or "инвестиционн" in raw_type and "па" in raw_type or "etf" in combined:
        return "FUND_UNIT_OR_ETF", "NON_EQUITY_REVIEW"
    if "облигац" in raw_type or "bond" in raw_type:
        return "BOND", "NON_EQUITY_REVIEW"

    # Do not infer common/preferred shares from a broad market/group label.
    if raw_type or raw_group:
        return "UNKNOWN_REQUIRES_REVIEW", "UNCLASSIFIED_REVIEW"
    return "UNKNOWN_REQUIRES_REVIEW", "UNCLASSIFIED_REVIEW"


def build_ssl_context_candidates() -> list[tuple[str, ssl.SSLContext]]:
    candidates: list[tuple[str, ssl.SSLContext]] = []
    seen: set[str] = set()

    custom_bundle = os.environ.get("PROJECT_ALPHA_MOEX_CA_BUNDLE", "").strip()
    if custom_bundle:
        try:
            bundle = str(Path(custom_bundle).expanduser().resolve())
            if bundle not in seen:
                candidates.append((f"custom CA bundle: {bundle}", ssl.create_default_context(cafile=bundle)))
                seen.add(bundle)
        except (OSError, ssl.SSLError) as exc:
            print(f"TLS candidate unavailable: custom CA bundle: {type(exc).__name__}: {safe_text(exc, 160)}")

    try:
        import certifi  # type: ignore
        bundle = str(Path(certifi.where()).resolve())
        if bundle not in seen:
            candidates.append((f"certifi: {bundle}", ssl.create_default_context(cafile=bundle)))
            seen.add(bundle)
    except (ImportError, OSError, ssl.SSLError, AttributeError) as exc:
        print(f"TLS candidate unavailable: certifi: {type(exc).__name__}: {safe_text(exc, 160)}")

    try:
        candidates.append(("Python default verified CA store", ssl.create_default_context()))
    except (OSError, ssl.SSLError) as exc:
        print(f"TLS candidate unavailable: default store: {type(exc).__name__}: {safe_text(exc, 160)}")

    # Defensive invariant: never return a context with verification disabled.
    return [
        (name, context) for name, context in candidates
        if context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    ]


def is_certificate_verification_error(exc: BaseException) -> bool:
    current: Any = exc
    visited: set[int] = set()
    for _ in range(6):
        if current is None or id(current) in visited:
            break
        visited.add(id(current))
        if isinstance(current, ssl.SSLCertVerificationError):
            return True
        if "CERTIFICATE_VERIFY_FAILED" in str(current).upper():
            return True
        current = getattr(current, "reason", None) or getattr(current, "__cause__", None)
    return False


def make_page_url(start: int, limit: int = PAGE_LIMIT) -> str:
    params = {
        "engine": ENGINE,
        "market": MARKET,
        "is_trading": IS_TRADING,
        "limit": str(limit),
        "start": str(start),
        "lang": "ru",
        "iss.meta": "off",
        "iss.only": "securities",
        "iss.json": "compact",
    }
    return f"{API_BASE}{ENDPOINT}?{urllib.parse.urlencode(params)}"


def decode_iss_json(raw_bytes: bytes, *, http_status: int, content_type: str, final_url: str) -> dict[str, Any]:
    """Decode a compact or extended ISS JSON body, tolerating a UTF-8 BOM.

    MOEX documents JSON as a URL response format and may return text/plain as
    the Content-Type for JSON. Therefore body parsing, not MIME type alone,
    determines whether the response is valid JSON.
    """
    if not raw_bytes:
        raise ValueError(
            f"MOEX returned an empty body (HTTP {http_status}; "
            f"Content-Type={content_type or '<missing>'}; URL={final_url})"
        )

    try:
        text = raw_bytes.decode("utf-8-sig").strip()
    except UnicodeDecodeError as exc:
        preview = raw_bytes[:160].decode("utf-8", errors="replace")
        raise ValueError(
            f"MOEX body is not UTF-8 (HTTP {http_status}; "
            f"Content-Type={content_type or '<missing>'}; "
            f"bytes={len(raw_bytes)}; preview={safe_text(preview, 160)!r})"
        ) from exc

    if not text:
        raise ValueError(
            f"MOEX returned whitespace-only body (HTTP {http_status}; "
            f"Content-Type={content_type or '<missing>'}; URL={final_url})"
        )

    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        preview = safe_text(text[:240], 240)
        raise ValueError(
            f"MOEX returned non-JSON body (HTTP {http_status}; "
            f"Content-Type={content_type or '<missing>'}; bytes={len(raw_bytes)}; "
            f"URL={final_url}; preview={preview!r})"
        ) from exc

    # Compact ISS JSON is an object. Extended ISS JSON is commonly represented
    # as a list of named block objects; accept it defensively as well.
    if isinstance(payload, list):
        merged: dict[str, Any] = {}
        for item in payload:
            if isinstance(item, dict):
                merged.update(item)
        payload = merged

    if not isinstance(payload, dict):
        raise ValueError(
            f"MOEX JSON root must be an object or extended block list; "
            f"received {type(payload).__name__} (HTTP {http_status}; URL={final_url})"
        )
    return payload


def request_json(url: str, ssl_candidates: list[tuple[str, ssl.SSLContext]]) -> tuple[dict[str, Any], int, str]:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain;q=0.9, */*;q=0.8",
    })
    certificate_errors: list[str] = []
    last_error = ""
    if not ssl_candidates:
        raise RuntimeError("No verified TLS context is available")

    for context_name, context in ssl_candidates:
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT, context=context) as response:
                    status = int(getattr(response, "status", 200))
                    raw = response.read()
                    headers = getattr(response, "headers", None)
                    content_type = ""
                    if headers is not None:
                        try:
                            content_type = headers.get("Content-Type", "")
                        except Exception:
                            content_type = ""
                    final_url = ""
                    try:
                        final_url = response.geturl()
                    except Exception:
                        final_url = url
                    payload = decode_iss_json(
                        raw,
                        http_status=status,
                        content_type=content_type,
                        final_url=final_url,
                    )
                    return payload, status, context_name
            except urllib.error.HTTPError as exc:
                last_error = f"HTTP_{exc.code}: {safe_text(exc.reason, 180)}"
                if exc.code not in {408, 425, 429, 500, 502, 503, 504} or attempt == MAX_RETRIES:
                    raise RuntimeError(last_error) from exc
            except urllib.error.URLError as exc:
                if is_certificate_verification_error(exc):
                    certificate_errors.append(f"{context_name}: {safe_text(exc, 180)}")
                    break
                last_error = f"URLError ({context_name}): {safe_text(exc, 180)}"
                if attempt == MAX_RETRIES:
                    raise RuntimeError(last_error) from exc
            except (TimeoutError, ValueError, UnicodeDecodeError) as exc:
                last_error = f"{type(exc).__name__} ({context_name}): {safe_text(exc, 420)}"
                if attempt == MAX_RETRIES:
                    raise RuntimeError(last_error) from exc
            time.sleep(0.8 * attempt)

    if certificate_errors:
        raise RuntimeError("TLS_CERTIFICATE_VERIFICATION_FAILED: " + " || ".join(certificate_errors))
    raise RuntimeError(last_error or "UNKNOWN_MOEX_ISS_ERROR")


def parse_page(payload: dict[str, Any]) -> list[dict[str, Any]]:
    records = records_from_block(walk_find_block(payload, "securities"))
    return records


def normalize_security_row(row: dict[str, Any], fetched_at: str) -> dict[str, str]:
    secid = safe_text(pick(row, "secid"), 32).upper()
    if not SECID_RE.fullmatch(secid):
        raise ValueError(f"Invalid or missing SECID in MOEX response: {secid!r}")

    shortname = pick(row, "shortname", "short_name")
    secname = pick(row, "name", "secname", "security_name", "fullname")
    isin = pick(row, "isin")
    regnumber = pick(row, "regnumber", "reg_num", "registration_number")
    issuer_id = pick(row, "emitent_id", "issuer_id")
    issuer_title = pick(row, "emitent_title", "issuer_title", "issuer")
    security_type = pick(row, "type", "typename", "security_type", "sectype")
    security_group = pick(row, "group", "groupname", "security_group")
    primary_board = pick(row, "primary_boardid", "primary_board", "boardid")
    marketprice_board = pick(row, "marketprice_boardid", "market_price_boardid")
    reported_is_traded = pick(row, "is_traded", "is_trading")
    lot_size = pick(row, "lotsize", "lot_size")
    currencyid = pick(row, "currencyid", "currency")
    decimals = pick(row, "decimals")

    instrument_class, universe_bucket = classify_instrument(security_type, security_group)
    raw_fields_json = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    return {
        "secid": secid,
        "shortname": safe_text(shortname),
        "security_name": safe_text(secname),
        "isin": safe_text(isin, 32).upper(),
        "regnumber": safe_text(regnumber),
        "issuer_id": safe_text(issuer_id, 64),
        "issuer_title": safe_text(issuer_title),
        "security_type": safe_text(security_type),
        "security_group": safe_text(security_group),
        "primary_boardid": safe_text(primary_board, 32).upper(),
        "marketprice_boardid": safe_text(marketprice_board, 32).upper(),
        "reported_is_traded": safe_text(reported_is_traded, 16),
        "lot_size": safe_text(lot_size, 32),
        "currencyid": safe_text(currencyid, 16).upper(),
        "decimals": safe_text(decimals, 16),
        "instrument_class": instrument_class,
        "universe_bucket": universe_bucket,
        "source_engine": ENGINE,
        "source_market": MARKET,
        "api_filter_is_trading": IS_TRADING,
        "strategy_eligibility": "NOT_APPROVED",
        "raw_fields_json": raw_fields_json,
        "fetched_at_utc": fetched_at,
    }


def collect_universe(*, limit: int = PAGE_LIMIT, max_pages: int = MAX_PAGES_DEFAULT,
                     delay: float = REQUEST_DELAY_SECONDS) -> tuple[list[dict[str, str]], dict[str, Any]]:
    if not 1 <= limit <= 100:
        raise ValueError("MOEX page limit must be between 1 and 100")
    if max_pages < 1:
        raise ValueError("max_pages must be at least 1")
    ssl_candidates = build_ssl_context_candidates()
    if not ssl_candidates:
        raise RuntimeError("No verified TLS context available")

    fetched_at = utc_now_iso()
    all_raw_rows: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    seen_page_signatures: set[tuple[str, ...]] = set()
    start = 0
    completed = False

    for page_number in range(1, max_pages + 1):
        url = make_page_url(start, limit)
        payload, http_status, tls_context = request_json(url, ssl_candidates)
        page_rows = parse_page(payload)
        pages.append({
            "page": page_number,
            "start": start,
            "rows_received": len(page_rows),
            "http_status": http_status,
            "tls_context": tls_context,
        })

        if page_number == 1 and not page_rows:
            raise RuntimeError("MOEX returned zero securities for engine=stock, market=shares, is_trading=1")
        if not page_rows:
            completed = True
            break

        signature = tuple(str(row.get("SECID") or row.get("secid") or "").upper() for row in page_rows)
        if signature in seen_page_signatures:
            raise RuntimeError(
                "Pagination returned an identical SECID page twice; aborting to avoid an incomplete universe"
            )
        seen_page_signatures.add(signature)
        all_raw_rows.extend(page_rows)

        if len(page_rows) < limit:
            completed = True
            break

        start += len(page_rows)
        if page_number < max_pages and delay > 0:
            time.sleep(delay)

    if not completed:
        raise RuntimeError(
            f"Page limit reached ({max_pages}) before the end of the ISS result; "
            "no output files were written. Increase --max-pages and rerun."
        )

    normalized_by_secid: dict[str, dict[str, str]] = {}
    duplicate_counts: Counter[str] = Counter()
    invalid_rows = 0
    for raw in all_raw_rows:
        try:
            row = normalize_security_row(raw, fetched_at)
        except ValueError:
            invalid_rows += 1
            continue
        secid = row["secid"]
        if secid in normalized_by_secid:
            duplicate_counts[secid] += 1
            # Preserve the row with the most populated meaningful fields.
            old = normalized_by_secid[secid]
            score_old = sum(bool(old.get(key)) for key in ("isin", "security_type", "security_group", "primary_boardid", "issuer_title"))
            score_new = sum(bool(row.get(key)) for key in ("isin", "security_type", "security_group", "primary_boardid", "issuer_title"))
            if score_new > score_old:
                normalized_by_secid[secid] = row
        else:
            normalized_by_secid[secid] = row

    rows = [normalized_by_secid[key] for key in sorted(normalized_by_secid)]
    if not rows:
        raise RuntimeError("No valid SECID rows were parsed; no output files were written")

    meta: dict[str, Any] = {
        "schema_version": VERSION,
        "created_at_utc": fetched_at,
        "source": "MOEX ISS public securities finder",
        "endpoint": ENDPOINT,
        "response_format": "compact",
        "query": {
            "engine": ENGINE,
            "market": MARKET,
            "is_trading": IS_TRADING,
            "limit": limit,
            "pagination": "start += rows_received",
        },
        "tls_certificate_verification_required": True,
        "pages": pages,
        "page_count": len(pages),
        "raw_rows_received": len(all_raw_rows),
        "unique_secids": len(rows),
        "duplicate_secids": dict(sorted(duplicate_counts.items())),
        "invalid_rows_skipped": invalid_rows,
        "completed": True,
        "strategy_eligibility": "NOT_APPROVED",
        "known_news_registry_path": str(KNOWN_REGISTRY),
        "limitations": [
            "Current-trading filter is an exchange discovery filter, not a final investment eligibility test.",
            "Unknown security types remain in review; do not assume common shares.",
            "Liquidity, spread, turnover, lot affordability, broker access and risk are not evaluated.",
        ],
    }
    return rows, meta


def write_create_only(path: Path, writer) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"Output already exists and will not be overwritten: {path}")
    with path.open("x", encoding="utf-8-sig", newline="") as handle:
        writer(handle)


def write_outputs(rows: list[dict[str, str]], meta: dict[str, Any],
                  csv_path: Path = OUTPUT_CSV, meta_path: Path = OUTPUT_META) -> None:
    # Check both outputs before creating either one.
    existing = [str(p) for p in (csv_path, meta_path) if p.exists()]
    if existing:
        raise FileExistsError("Existing output(s) preserved; move or rename first: " + ", ".join(existing))

    def write_csv(handle) -> None:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    def write_meta(handle) -> None:
        json.dump(meta, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    write_create_only(csv_path, write_csv)
    try:
        write_create_only(meta_path, write_meta)
    except Exception:
        # Avoid leaving a misleading CSV without its required completion metadata.
        try:
            csv_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def parse_iss_fixture(payload: dict[str, Any]) -> list[dict[str, Any]]:
    return parse_page(payload)


def _test_decode_error(body: bytes, expected_text: str) -> bool:
    try:
        decode_iss_json(body, http_status=200, content_type="text/html", final_url="https://iss.moex.com/test")
    except ValueError as exc:
        return expected_text in str(exc)
    return False


def run_self_tests() -> int:
    global request_json
    fixture_compact = {
        "securities": {
            "columns": ["secid", "shortname", "name", "isin", "regnumber", "emitent_id", "emitent_title", "type", "group", "primary_boardid", "is_traded", "lotsize", "currencyid"],
            "data": [
                ["AAA", "Тест ао", "Тестовая компания", "RU0000000001", "1-01-00000-A", 123, "АО Тест", "common_share", "stock_shares", "TQBR", 1, 10, "RUB"],
                ["BBB", "Тест ап", "Тестовая компания ап", "RU0000000002", "1-02-00000-A", 123, "АО Тест", "preferred_share", "stock_shares", "TQBR", 1, 1, "RUB"],
            ],
        }
    }
    fixture_extended = {
        "securities": [
            {"secid": "CCC", "shortname": "Тест DR", "type": "depositary_receipt", "group": "stock_shares"}
        ]
    }
    parsed = parse_iss_fixture(fixture_compact)
    parsed_extended = parse_iss_fixture(fixture_extended)
    norm = [normalize_security_row(row, "2026-11-20T00:00:00Z") for row in parsed]
    # Exercise the actual paginator using a mocked ISS response; no network call.
    original_request_json = request_json
    requested_starts: list[int] = []
    mock_pages = {
        0: {"securities": {"columns": ["secid", "shortname", "type", "group"],
                           "data": [["AAA", "Тест ао", "common_share", "stock_shares"],
                                    ["BBB", "Тест ап", "preferred_share", "stock_shares"]]}},
        2: {"securities": {"columns": ["secid", "shortname", "type", "group"],
                           "data": [["CCC", "Тест DR", "depositary_receipt", "stock_shares"]]}},
    }
    def mocked_request_json(url: str, ssl_candidates: list[tuple[str, ssl.SSLContext]]):
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        requested_start = int(query.get("start", ["0"])[0])
        requested_starts.append(requested_start)
        return mock_pages[requested_start], 200, "mock verified TLS"
    request_json = mocked_request_json  # type: ignore[assignment]
    try:
        paged_rows, paged_meta = collect_universe(limit=2, max_pages=3, delay=0)
    finally:
        request_json = original_request_json  # type: ignore[assignment]

    # Verify request_json itself (including HTTP response decoding) using a local
    # fake response. This test does not access the network.
    class _FakeHeaders(dict):
        pass

    class _FakeResponse:
        status = 200
        headers = _FakeHeaders({"Content-Type": "text/plain; charset=utf-8"})

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return (b"\xef\xbb\xbf" + json.dumps(
                {"securities": {"columns": ["secid"], "data": [["ZZZ"]]}},
                ensure_ascii=False,
            ).encode("utf-8"))

        def geturl(self):
            return "https://iss.moex.com/iss/securities.json?test=1"

    original_urlopen = urllib.request.urlopen
    def _fake_urlopen(_request, timeout, context):
        return _FakeResponse()
    urllib.request.urlopen = _fake_urlopen  # type: ignore[assignment]
    try:
        request_payload, request_status, request_tls = request_json(
            make_page_url(0, 1), build_ssl_context_candidates()[:1]
        )
        request_json_bom_ok = (
            request_status == 200
            and request_tls.startswith("certifi:") or request_tls == "Python default verified CA store"
        ) and parse_page(request_payload)[0].get("SECID") == "ZZZ"
    except Exception:
        request_json_bom_ok = False
    finally:
        urllib.request.urlopen = original_urlopen  # type: ignore[assignment]

    tests = [
        ("COMPACT_ISS_BLOCK_PARSED", len(parsed) == 2),
        ("EXTENDED_ISS_BLOCK_PARSED", len(parsed_extended) == 1 and parsed_extended[0].get("SECID") == "CCC"),
        ("COMMON_SHARE_CLASSIFIED", norm[0]["instrument_class"] == "COMMON_SHARE" and norm[0]["universe_bucket"] == "EQUITY_CANDIDATE"),
        ("PREFERRED_SHARE_CLASSIFIED", norm[1]["instrument_class"] == "PREFERRED_SHARE" and norm[1]["universe_bucket"] == "EQUITY_CANDIDATE"),
        ("ISSUER_FIELDS_EXTRACTED", norm[0]["issuer_title"] == "АО Тест" and norm[0]["issuer_id"] == "123"),
        ("LOT_SIZE_EXTRACTED", norm[0]["lot_size"] == "10"),
        ("DEPOSITARY_RECEIPT_REQUIRES_SEPARATE_REVIEW", classify_instrument("depositary_receipt")[1] == "REVIEW_SEPARATELY"),
        ("FUND_UNIT_NOT_AUTO_INCLUDED", classify_instrument("fund_share")[1] == "NON_EQUITY_REVIEW"),
        ("UNKNOWN_TYPE_NOT_GUESSED", classify_instrument("share", "stock_shares")[0] == "UNKNOWN_REQUIRES_REVIEW"),
        ("SECID_VALIDATION", SECID_RE.fullmatch("SBER") is not None and SECID_RE.fullmatch("BAD TICKER") is None),
        ("URL_PAGINATION_PARAMETERS", "start=200" in make_page_url(200, 100) and "is_trading=1" in make_page_url(200, 100)),
        ("JSON_FORMAT_SUFFIX_PRESENT", urllib.parse.urlsplit(make_page_url(0, 100)).path.endswith("/iss/securities.json")),
        ("COMPACT_JSON_FORMAT_SELECTED", urllib.parse.parse_qs(urllib.parse.urlsplit(make_page_url(0, 100)).query).get("iss.json") == ["compact"]),
        ("UTF8_BOM_JSON_DECODED", decode_iss_json(b"\xef\xbb\xbf{\"securities\":{\"columns\":[],\"data\":[]}}", http_status=200, content_type="text/plain", final_url="https://iss.moex.com/iss/securities.json").get("securities") is not None),
        ("REQUEST_JSON_DECODES_BOM_RESPONSE", request_json_bom_ok),
        ("EXTENDED_JSON_ENVELOPE_ACCEPTED", decode_iss_json(b"[{\"securities\":{\"columns\":[],\"data\":[]}}]", http_status=200, content_type="text/plain", final_url="https://iss.moex.com/iss/securities.json").get("securities") is not None),
        ("EMPTY_BODY_HAS_DIAGNOSTIC", _test_decode_error(b"", "empty body")),
        ("HTML_BODY_HAS_DIAGNOSTIC", _test_decode_error(b"<html>gateway error</html>", "non-JSON body")),
        ("PAGINATION_START_ADVANCES_BY_RECEIVED_ROWS", requested_starts == [0, 2]),
        ("PAGINATION_ROWS_COMBINED_AND_UNIQUE", len(paged_rows) == 3 and paged_meta["unique_secids"] == 3 and paged_meta["completed"] is True),
        ("PAGINATION_META_RECORDS_HTTP_STATUS", paged_meta["page_count"] == 2 and all(p["http_status"] == 200 for p in paged_meta["pages"])),
        ("TLS_VERIFICATION_REQUIRED", bool(build_ssl_context_candidates()) and all(c.verify_mode == ssl.CERT_REQUIRED and c.check_hostname for _, c in build_ssl_context_candidates())),
    ]
    errors = 0
    print("=" * 72)
    print("PROJECT ALPHA — MOEX MARKET UNIVERSE SELF-TEST")
    print("=" * 72)
    for name, passed in tests:
        print(f"{name}: {'PASS' if passed else 'FAIL'}")
        if not passed:
            errors += 1
    print(f"Total tests: {len(tests)}")
    print(f"Total test errors: {errors}")
    print("STATUS: " + ("SELF-TEST PASSED" if errors == 0 else "SELF-TEST FAILED"))
    return 0 if errors == 0 else 1


def print_summary(rows: list[dict[str, str]], meta: dict[str, Any]) -> None:
    classes = Counter(row["instrument_class"] for row in rows)
    buckets = Counter(row["universe_bucket"] for row in rows)
    print("\n--- DISCOVERY SUMMARY ---")
    print(f"Raw ISS rows: {meta['raw_rows_received']}")
    print(f"Unique SECID: {len(rows)}")
    print(f"Pages: {meta['page_count']}")
    print(f"Duplicate SECIDs: {len(meta['duplicate_secids'])}")
    print(f"Invalid rows skipped: {meta['invalid_rows_skipped']}")
    print("\n--- INSTRUMENT CLASS COUNTS ---")
    for key, value in sorted(classes.items()):
        print(f"{key}: {value}")
    print("\n--- UNIVERSE BUCKET COUNTS ---")
    for key, value in sorted(buckets.items()):
        print(f"{key}: {value}")
    print("\nStrategy eligibility: NOT_APPROVED for every instrument")


def main() -> int:
    parser = argparse.ArgumentParser(description="Discover securities currently trading on the MOEX stock/shares market")
    parser.add_argument("--self-test", action="store_true", help="Run offline tests only")
    parser.add_argument("--probe", action="store_true", help="Request one ISS page and print sample rows; create no files")
    parser.add_argument("--limit", type=int, default=PAGE_LIMIT, help="Rows per API page (1..100; default 100)")
    parser.add_argument("--max-pages", type=int, default=MAX_PAGES_DEFAULT, help="Safety limit; abort without output if reached before completion")
    parser.add_argument("--delay", type=float, default=REQUEST_DELAY_SECONDS, help="Delay between pages in seconds")
    args = parser.parse_args()

    if args.self_test:
        return run_self_tests()

    print("=" * 72)
    print("PROJECT ALPHA — MOEX MARKET UNIVERSE DISCOVERY")
    print(f"Version: {VERSION}")
    print("Endpoint: /iss/securities")
    print(f"Filters: engine={ENGINE}; market={MARKET}; is_trading={IS_TRADING}")
    print("TLS: certificate verification REQUIRED; no insecure fallback")
    print("Mode: READ ONLY — no QUIK connection — no orders")
    print("=" * 72)

    try:
        tls_candidates = build_ssl_context_candidates()
        if not tls_candidates:
            raise RuntimeError("No verified TLS contexts are available")
        for name, _ in tls_candidates:
            print(f"TLS trust candidate: {name}")

        if args.probe:
            payload, status, tls_name = request_json(make_page_url(0, args.limit), tls_candidates)
            rows = parse_page(payload)
            print(f"HTTP status: {status}")
            print(f"TLS context: {tls_name}")
            print(f"Rows in first page: {len(rows)}")
            print("Sample SECIDs:")
            for row in rows[:10]:
                print(f"  {safe_text(pick(row, 'secid'), 20):<12} {safe_text(pick(row, 'shortname'), 60)}")
            print("No report files were created.")
            print("STATUS: MOEX UNIVERSE PROBE PASSED" if rows else "STATUS: MOEX UNIVERSE PROBE EMPTY")
            return 0 if rows else 1

        rows, meta = collect_universe(limit=args.limit, max_pages=args.max_pages, delay=args.delay)
        write_outputs(rows, meta)
        print_summary(rows, meta)
        print(f"\nCSV: {OUTPUT_CSV}")
        print(f"Metadata: {OUTPUT_META}")
        print("Previous registry and news files were not modified.")
        print("No QUIK connection. No orders were sent.")
        print("STATUS: MOEX UNIVERSE DISCOVERY COMPLETED — RUN QUALITY AUDIT")
        return 0
    except Exception as exc:
        print(f"\nERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        print("No output files were intentionally written before a complete result.", file=sys.stderr)
        print("No QUIK connection. No orders were sent.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
