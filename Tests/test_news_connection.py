"""Offline checks for the standalone four-feed diagnostics."""

from __future__ import annotations

import io
import json
import socket
import ssl
from datetime import datetime
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

import pytest

from Diagnostics import alpha_news_connection as check

NOW = datetime(2026, 12, 21, 17, 37, tzinfo=check.MSK)


@pytest.mark.parametrize(
    ("stamp", "status"),
    [
        ("2026-12-21 17:00:00", "OK"),
        ("2026-12-21T14:01:59Z", "OK"),
        ("2026-12-22 10:00:00", "FUTURE"),
        ("2026-12-01 10:00:00", "STALE"),
        ("2026-12-21", "BAD_FORMAT"),
    ],
)
def test_dates(stamp, status):
    doc = {
        "sitenews": {
            "columns": ["id", "title", "published_at"],
            "data": [[87, "Новости", stamp]],
        }
    }
    assert check.parse_body("ISS", json.dumps(doc).encode(), NOW)[0] == status


@pytest.mark.parametrize(
    "body",
    [
        b"{}",
        b"<html>Maintenance</html>",
        b'{"sitenews":{"columns":[],"data":[]}}',
        b"",
        b"x" * (check.LIMIT + 1),
    ],
    ids=["empty_json", "html", "columns", "empty", "oversized"],
)
def test_unusable_iss(body):
    assert check.parse_body("ISS", body, NOW)[0] != "OK"


def test_rss_is_not_iss():
    body = b"<rss><channel><item><title>a</title></item></channel></rss>"
    assert check.parse_body("MOEX_RSS", body, NOW) == ("OK", 1)
    assert check.parse_body("ISS", body, NOW)[0] != "OK"
    assert check.parse_body("MOEX_RSS", b"<!DOCTYPE x><x/>", NOW)[0] == "BAD_FORMAT"


@pytest.mark.parametrize(
    ("proxy", "dns", "expected"),
    [(False, False, "DNS"), (False, True, "CONNECT"), (True, True, "PROXY_CONNECT")],
)
def test_lookup_and_connect(monkeypatch, proxy, dns, expected):
    network = {"https": "http://proxy.invalid:8000"} if proxy else {}
    monkeypatch.setattr(
        check,
        "build_opener",
        lambda *handlers: build_opener(ProxyHandler(network), *handlers),
    )
    monkeypatch.setattr("urllib.request.proxy_bypass", lambda host: False)

    def addresses(*args, **kwargs):
        if not dns:
            raise socket.gaierror("PRIVATE")
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("192.0.2.1", 443))]

    def fail(*args, **kwargs):
        raise TimeoutError("PRIVATE")

    monkeypatch.setattr(socket, "getaddrinfo", addresses)
    monkeypatch.setattr(socket, "create_connection", fail)
    result = check.probe("ISS")
    assert result["via_proxy"] is proxy and result["stage"] == expected
    assert result["status"] == ("TIMEOUT" if dns else "DNS_FAILED")
    assert all(
        k not in json.dumps(result) for k in ("PRIVATE", "192.0.2.1", "proxy.invalid")
    )


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (
            HTTPError("https://example.invalid", 503, "PRIVATE", {}, io.BytesIO()),
            "HTTP_503",
        ),
        (ssl.SSLCertVerificationError("PRIVATE"), "CERTIFICATE"),
        (ConnectionResetError("PRIVATE"), "RESET"),
    ],
)
def test_no_error_details(monkeypatch, exc, expected):
    class Failed:
        def open(self, *args, **kwargs):
            raise exc

    monkeypatch.setattr(check, "build_opener", lambda *args: Failed())
    result = check.probe("ISS")
    assert result["status"] == expected and "PRIVATE" not in json.dumps(result)


def test_standalone_reports_are_isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(check, "__file__", str(tmp_path / "alpha_news_connection.py"))
    monkeypatch.setattr(
        check, "probe", lambda name: {"stage": "DONE", "status": "OK", "seconds": 1}
    )
    monkeypatch.chdir(tmp_path)
    check.main()
    check.main()
    reports = sorted(tmp_path.glob("ISS_CHECK_*.json"))
    assert len(reports) == 2
    assert set(json.loads(reports[0].read_text())["feeds"]) == set(check.FEEDS)
    assert set(reports) == set(tmp_path.iterdir())
