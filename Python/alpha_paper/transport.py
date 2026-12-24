"""Read public HTTPS data. A second transport cannot replace a source or grant a permit."""

from __future__ import annotations

import errno
import os
import re
import socket
import ssl
import subprocess
import time
from contextlib import contextmanager
from contextvars import ContextVar
from http.client import RemoteDisconnected
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import getproxies

LIMIT = 4_000_000
AGENT = "ProjectAlphaPaper/1.41"
_trace = ContextVar("paper_http", default=None)
_RETRY = {"TIMEOUT", "DNS", "CONNECT", "RESET"}
_CURL_ERROR = {
    5: "PROXY_DNS",
    6: "DNS",
    7: "CONNECT",
    18: "PARTIAL",
    28: "TIMEOUT",
    35: "TLS",
    51: "TLS_CERTIFICATE",
    52: "EMPTY",
    55: "RESET",
    56: "RESET",
    60: "TLS_CERTIFICATE",
    63: "TOO_LARGE",
    77: "CA_STORE",
}
_TIMEOUTS = (
    "TIMEOUT_BEFORE_CONNECT",
    "TIMEOUT_BEFORE_TLS",
    "TIMEOUT_BEFORE_RESPONSE",
    "TIMEOUT_BODY",
    "TIMEOUT_NO_HTTP_STATUS",
)
_ISS = re.compile(
    r"https://iss\.moex\.com/iss/(?:sitenews(?:/[0-9]{1,14})?\.json\?iss\.meta=off(?:&start=[0-9]{1,4})?"
    r"|engines/stock/markets/shares/securities/[A-Z0-9-]{1,11}/candles\.json\?"
    r"interval=24&from=[0-9-]+&till=[0-9-]+&start=[0-9]+&iss\.meta=off)"
)
_OTHER = {
    "https://www.cbr.ru/rss/RssNews",
    "https://www.cbr.ru/rss/RssPress",
    "https://rssexport.rbc.ru/rbcnews/news/30/full.rss",
}


@contextmanager
def capture():
    """Isolate diagnostic data for parallel sources. Never capture URLs or bodies."""
    rows = []
    tok = _trace.set(rows)
    try:
        yield rows
    finally:
        _trace.reset(tok)


def record(method, status, start):
    rows = _trace.get()
    if rows is not None:
        rows.append(
            {
                "method": method,
                "status": status,
                "seconds": round(time.monotonic() - start, 3),
            }
        )


def failure(exc):
    if isinstance(exc, HTTPError):
        return f"HTTP {exc.code}"
    cause = getattr(exc, "reason", exc)
    if isinstance(cause, ssl.SSLCertVerificationError) or str(cause).startswith(
        "TLS_CERTIFICATE"
    ):
        return "TLS_CERTIFICATE"
    if isinstance(cause, ssl.SSLError):
        return "TLS"
    if isinstance(cause, socket.gaierror):
        return "DNS"
    if (
        isinstance(cause, TimeoutError)
        or isinstance(cause, str)
        and cause.lower() == "timed out"
    ):
        return "TIMEOUT"
    if isinstance(
        cause, (ConnectionResetError, RemoteDisconnected, ConnectionAbortedError)
    ):
        return "RESET"
    if isinstance(cause, ConnectionRefusedError) or getattr(cause, "errno", None) in (
        errno.ENETUNREACH,
        errno.EHOSTUNREACH,
        10051,
        10065,
        10061,
    ):
        return "CONNECT"
    return "ERROR"


def system_curl():
    if os.name == "nt":
        from ctypes import create_unicode_buffer, windll

        buf = create_unicode_buffer(32768)
        n = windll.kernel32.GetSystemDirectoryW(buf, len(buf))
        if not 0 < n < len(buf):
            return None
        path = Path(buf.value) / "curl.exe"
    else:
        path = Path("/usr/bin/curl")
    return str(path) if path.is_file() else None


def _curl(url, exe):
    """Use the same HTTPS proxy settings. No redirects, rc files, credentials in argv, or shell."""
    env = os.environ.copy()
    proxies = getproxies()
    if proxies.get("https"):
        env["https_proxy"] = proxies["https"]
    if proxies.get("no"):
        env["no_proxy"] = proxies["no"]
    with TemporaryDirectory(prefix="alpha-news-") as folder:
        body = Path(folder) / "body"
        headers = Path(folder) / "headers"
        cmd = [
            exe,
            "-q",
            "--silent",
            "--proto",
            "=https",
            "--ipv4",
            "--globoff",
            "--connect-timeout",
            "7",
            "--max-time",
            "15",
            "--max-filesize",
            str(LIMIT),
            "--user-agent",
            AGENT,
            "--header",
            "Cache-Control: no-cache",
            "--output",
            str(body),
            "--dump-header",
            str(headers),
            "--write-out",
            "%{http_code} %{time_connect} %{time_appconnect} %{time_starttransfer}",
            "--url",
            url,
        ]
        result = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            timeout=18,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        fields = result.stdout.split()
        if result.returncode:
            reason = _CURL_ERROR.get(result.returncode, "CURL_ERROR")
            if result.returncode == 28 and len(fields) == 4:
                # Timings indicate the last completed milestone, not the root cause.
                try:
                    reason = _TIMEOUTS[
                        max(
                            (i for i, v in enumerate(fields[1:], 1) if float(v) > 0),
                            default=0,
                        )
                    ]
                    # A proxy can start transferring its CONNECT response before
                    # TLS completes. Without a final HTTP status, the body
                    # of the news feed has not been established.
                    if reason == "TIMEOUT_BODY" and fields[0] == b"000":
                        reason = "TIMEOUT_NO_HTTP_STATUS"
                except ValueError:
                    pass
            raise OSError(reason)
        if not fields or not re.fullmatch(rb"[1-5][0-9]{2}", fields[0]):
            raise OSError("INVALID_HTTP")
        status = int(fields[0])
        if status != 200:
            retry = {}
            if headers.stat().st_size < 128_000:
                for line in headers.read_bytes().splitlines():
                    if line.lower().startswith(b"retry-after:"):
                        retry["Retry-After"] = (
                            line.split(b":", 1)[1]
                            .strip()
                            .decode("ascii", errors="replace")
                        )
            raise HTTPError(url, status, "HTTP", retry, None)
        with body.open("rb") as f:
            data = f.read(LIMIT + 1)
        if not data or len(data) > LIMIT:
            raise OSError("TOO_LARGE" if data else "EMPTY")
        return data


def read(url, primary):
    start = time.monotonic()
    try:
        data = primary(url)
    except (OSError, ValueError, RemoteDisconnected) as exc:
        code = failure(exc)
        record("python", code, start)
        if code not in _RETRY or not (url in _OTHER or _ISS.fullmatch(url)):
            raise
        exe = system_curl()
        if not exe:
            record("curl4", "NOT_INSTALLED", time.monotonic())
            raise
    else:
        record("python", "OK", start)
        return data
    start = time.monotonic()
    try:
        data = _curl(url, exe)
    except HTTPError as exc:
        record("curl4", f"HTTP {exc.code}", start)
        raise
    except (OSError, subprocess.TimeoutExpired) as exc:
        reason = "TIMEOUT" if isinstance(exc, subprocess.TimeoutExpired) else str(exc)
        if reason not in {
            *_CURL_ERROR.values(),
            *_TIMEOUTS,
            "CURL_ERROR",
            "INVALID_HTTP",
        }:
            reason = "EXEC_ERROR"
        record("curl4", reason, start)
        raise OSError(f"python {code} / curl4 {reason}") from exc
    record("curl4", "OK", start)
    return data
