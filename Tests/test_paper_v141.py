"""Timeout recovery, HTTPS safeguards, reporting and PAPER cost attribution."""

from __future__ import annotations

import io
import json
import socket
import ssl
import subprocess
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

from Python.alpha_paper import check_news, diagnose, feeds, news, news_stream, transport
from Python.alpha_paper.engine import apply_fill, fill_rate, initial
from Python.alpha_paper.model import config
from Tests.test_paper import NOW, quote
from Tests.test_paper_v140 import batch


def timeout(*args, **kwargs):
    raise URLError(TimeoutError("timed out"))


def curl_stub(monkeypatch, body=b"bytes", status=200, rc=0, times="0.01 0.03 0.05"):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        assert cmd[:2] == ["fake-curl", "-q"]
        assert cmd[cmd.index("--proto") + 1] == "=https"
        assert "--ipv4" in cmd and "--insecure" not in cmd and "--location" not in cmd
        assert (
            "--globoff" in cmd and not kwargs.get("shell") and kwargs["timeout"] <= 20
        )
        Path(cmd[cmd.index("--output") + 1]).write_bytes(body)
        Path(cmd[cmd.index("--dump-header") + 1]).write_bytes(b"Retry-After: 155\r\n")
        return subprocess.CompletedProcess(cmd, rc, f"{status} {times}".encode())

    monkeypatch.setattr(transport, "system_curl", lambda: "fake-curl")
    monkeypatch.setattr(transport.subprocess, "run", run)
    monkeypatch.setattr(news, "urlopen", timeout)
    return calls


def test_real_parser_and_required_quorum_with_iss_fallback(monkeypatch):
    monkeypatch.setattr(news.time, "time", lambda: NOW)
    doc = {
        "sitenews": {
            "columns": ["id", "published_at", "title", "body"],
            "data": [
                [
                    12,
                    datetime.fromtimestamp(NOW - 20, news.MSK).isoformat(),
                    "ВТБ объявил допэмиссию акций",
                    "Корпоративные новости",
                ]
            ],
        }
    }
    calls = curl_stub(monkeypatch, json.dumps(doc).encode())
    items = batch()
    job = Future()
    job.set_result(news_stream.sample(("ISS", news.ISS)))
    items["ISS"] = job
    a = news_stream.NewsStream(config()).collect(items, None, NOW)
    assert len(calls) == 1 and calls[0][-1] == news.ISS
    assert not a["errors"] and a["counts"]["ISS"] == 1
    assert [r["status"] for r in a["health"]["ISS"]["attempts"]] == ["TIMEOUT", "OK"]
    assert "VTBR" in news.effects(a, NOW)["blocked"]


@pytest.mark.parametrize("code", [301, 403, 429, 503])
def test_http_response_is_not_retried(code, monkeypatch):
    calls = curl_stub(monkeypatch)

    def failed(*a, **kw):
        raise HTTPError(news.ISS, code, "offline", {}, io.BytesIO())

    monkeypatch.setattr(news, "urlopen", failed)
    assert news.fetch(("ISS", news.ISS))[2] == f"HTTP {code}"
    assert calls == []


def test_no_transport_bypass_on_tls_or_unlisted_host(monkeypatch):
    calls = curl_stub(monkeypatch)
    for url in (
        news.ISS + ".evil",
        "https://example.invalid",
        "https://iss.moex.com@other.invalid/",
        "https://iss.moex.com/iss/sitenews/1.json?iss.meta=off&x=1",
    ):
        with pytest.raises(URLError):
            news.download(url)

    def rejected(*args, **kw):
        raise URLError(ssl.SSLCertVerificationError("invalid certificate"))

    monkeypatch.setattr(news, "urlopen", rejected)
    with pytest.raises(ValueError, match="TLS_CERTIFICATE"):
        news.download(news.ISS)
    assert not calls


@pytest.mark.parametrize(
    ("code", "timings", "reason"),
    [
        (28, "0 0 0", "TIMEOUT_BEFORE_CONNECT"),
        (28, "0.1 0 0", "TIMEOUT_BEFORE_TLS"),
        (28, "0.1 0.2 0", "TIMEOUT_BEFORE_RESPONSE"),
        (28, "0.1 0.2 0.3", "TIMEOUT_BODY"),
        (60, "0 0 0", "TLS_CERTIFICATE"),
        (6, "0 0 0", "DNS"),
        (7, "0 0 0", "CONNECT"),
        (18, "0 0 0", "PARTIAL"),
    ],
)
def test_failure_location(monkeypatch, code, timings, reason):
    curl_stub(monkeypatch, rc=code, times=timings)
    with transport.capture() as attempts, pytest.raises(OSError):
        news.download(news.ISS)
    assert attempts[-1]["status"] == reason


def test_secondary_retry_after_and_no_fabricated_data(monkeypatch):
    curl_stub(monkeypatch, status=503)
    backoff = {}
    assert news.fetch(("ISS", news.ISS), backoff=backoff) == ("ISS", [], "HTTP 503")
    assert backoff == {"seconds": 155}


@pytest.mark.parametrize(
    "body",
    [b"", b"not-json", b'{"sitenews":{}}', b"X" * (transport.LIMIT + 1)],
    ids=["empty", "html", "wrong_schema", "oversize"],
)
def test_invalid_fallback_is_not_news(monkeypatch, body):
    curl_stub(monkeypatch, body)
    _, rows, error = news.fetch(("ISS", news.ISS))
    assert not rows and error


def test_unavailable_curl_preserves_error(monkeypatch):
    monkeypatch.setattr(transport, "system_curl", lambda: None)
    with transport.capture() as rows, pytest.raises(URLError):
        transport.read(news.REQUIRED["CBR"], timeout)
    assert [r["status"] for r in rows] == ["TIMEOUT", "NOT_INSTALLED"]


def test_verified_daily_candles_with_second_transport(monkeypatch):
    doc = {
        "candles": {
            "columns": ["open", "close", "high", "low", "value", "volume", "begin"],
            "data": [[100, 101, 102, 99, 1e8, 1e6, "2026-12-18"]],
        }
    }
    calls = curl_stub(monkeypatch, json.dumps(doc).encode())
    result = feeds.candles("SBER", "2026-12-17", "2026-12-18")
    assert result.close.iloc[0] == 101 and "SBER/candles.json?" in calls[0][-1]
    with pytest.raises(ValueError, match="Wrong date range"):
        feeds.candles("SBER", "2026-12-15", "2026-12-16")


def test_parallel_traces_isolated(monkeypatch):
    def primary(url):
        if url == news.ISS:
            raise URLError(socket.gaierror())
        return b"data"

    monkeypatch.setattr(transport, "system_curl", lambda: "fake")
    monkeypatch.setattr(transport, "_curl", lambda *args: b"data")

    def read(url):
        with transport.capture() as rows:
            transport.read(url, primary)
        return [r["status"] for r in rows]

    with ThreadPoolExecutor(3) as pool:
        assert list(pool.map(read, news.REQUIRED.values())) == [
            ["DNS", "OK"],
            ["OK"],
            ["OK"],
        ]


def test_comparison_summary_keeps_private_data_out(tmp_path):
    folder = tmp_path / "reserve_v0136"
    folder.mkdir()
    status = {
        "clock": "2026-12-21T17:27:00+03:00",
        "account": "PRIVATE",
        "positions": {"ABC": 20},
        "news_health": {
            "CBR": {
                "finished_at": 100,
                "error": "PRIVATE",
                "attempts": [{"method": "curl4", "url": "PRIVATE"}],
            }
        },
    }
    (folder / "status.json").write_text(json.dumps(status))
    report = check_news.paper_source_summary(tmp_path)
    assert report["sources"]["CBR"] == {"checked": 100, "error": True, "fallback": True}
    assert "PRIVATE" not in json.dumps(report) and "positions" not in report
    (folder / "status.json").write_text("{")
    assert check_news.paper_source_summary(tmp_path) is None


def test_open_position_threshold_after_partial_sale():
    c = config()
    c["sell"]["half_spread_bps"] = 500
    s = initial(c["capital"])
    t = quote(NOW, depth=1000)
    b = t["books"]["SBER"]

    def order(side, n, limit):
        return {
            "id": "X",
            "symbol": "SBER",
            "side": side,
            "remaining": n,
            "limit": limit,
            "lot": b["lot"],
            "spent": 0,
            "budget": 1e5,
            "atr_fraction": 0.02,
        }

    buy = apply_fill(s, order("buy", 100, b["ask"]), b, c, NOW, 0, 100, 1e5)
    partial = apply_fill(s, order("sell", 30, b["bid"]), b, c, NOW, 1e5, 70, 1e5)
    s["equity"] = s["cash"] + 70 * b["bid"]
    s["last"] = NOW
    assert fill_rate(c, "sell") == 0.0035
    amount = buy["cost"] + partial["cost"]
    row = diagnose.paper_result(s, t, c, NOW, amount)["thresholds"]["SBER"]
    assert row["break_even_bid"] == pytest.approx(b["ask"] * 1.0035 / 0.9965)
    stale = diagnose.paper_result(s, t, c, NOW + 16, amount)["thresholds"]["SBER"]
    assert stale["bid"] is None and stale["gap"] is None
    b["bid"] = b["ask"] = row["break_even_bid"]
    sale = apply_fill(s, order("sell", 70, b["bid"]), b, c, NOW + 1, 1e5, 0, 1e5)
    assert sale["net_realized"] == pytest.approx(0, abs=1e-7)
