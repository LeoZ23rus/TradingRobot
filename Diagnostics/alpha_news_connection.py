"""One read-only HTTPS request per public feed. No dependency on QUIK or the robot."""

from __future__ import annotations

import http.client
import json
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from xml.etree import ElementTree as ET

MSK = timezone(timedelta(hours=3))
FEEDS = {
    "ISS": "https://iss.moex.com/iss/sitenews.json?iss.meta=off",
    "MOEX_RSS": "https://www.moex.com/export/news.aspx?cat=100",
    "CBR": "https://www.cbr.ru/rss/RssNews",
    "RBC": "https://rssexport.rbc.ru/rbcnews/news/30/full.rss",
}
LIMIT = 4_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class StageHandler(HTTPSHandler):
    """Keep the standard proxy handler, TLS checks and socket routing."""

    def __init__(self, info):
        super().__init__(context=ssl.create_default_context())
        self.info = info

    def https_open(self, req):
        info = self.info

        class Connection(http.client.HTTPSConnection):
            def connect(self):
                proxy = bool(self._tunnel_host)
                info["via_proxy"] = proxy
                original = self._create_connection

                def timed_connection(address, *args, **kwargs):
                    # Check the actual peer chosen by urllib, including an active
                    # proxy. Never save addresses or contact a separate resolver.
                    info["stage"] = "DNS"
                    started = time.monotonic()
                    result = socket.getaddrinfo(*address, type=socket.SOCK_STREAM)
                    info["lookup_ms"] = round((time.monotonic() - started) * 1000)
                    info["has_ipv4"] = any(r[0] == socket.AF_INET for r in result)
                    info["has_ipv6"] = any(r[0] == socket.AF_INET6 for r in result)
                    info["stage"] = "PROXY_CONNECT" if proxy else "CONNECT"
                    sock = original(address, *args, **kwargs)
                    info["stage"] = "PROXY_TLS" if proxy else "TLS"
                    return sock

                self._create_connection = timed_connection
                super().connect()
                info["stage"] = "RESPONSE"

        return self.do_open(Connection, req, context=self._context)


def parse_body(name, body, now):
    if not body or len(body) > LIMIT:
        return "BAD_SIZE", 0
    if name == "ISS":
        try:
            block = json.loads(body)["sitenews"]
            cols = [k.lower() for k in block["columns"]]
            if not {"title", "published_at", "id"} <= set(cols) or len(
                set(cols)
            ) != len(cols):
                return "BAD_FORMAT", 0
            dates = []
            for values in block["data"]:
                row = dict(zip(cols, values, strict=True))
                if (
                    not str(row["id"]).isdigit()
                    or not isinstance(row["title"], str)
                    or not row["title"].strip()
                ):
                    return "BAD_FORMAT", 0
                value = row["published_at"]
                if len(value) < 16:
                    return "BAD_FORMAT", 0
                dt = datetime.fromisoformat(value.replace("Z", "+00:00"))  # noqa: FURB162
                dates.append(dt if dt.tzinfo else dt.replace(tzinfo=MSK))
            if not dates:
                return "EMPTY", 0
            newest = max(dates)
            if newest > now:
                return "FUTURE", len(dates)
            if now - newest > timedelta(days=7):
                return "STALE", len(dates)
            return "OK", len(dates)
        except (
            ValueError,
            KeyError,
            IndexError,
            TypeError,
            AttributeError,
            OverflowError,
            RecursionError,
        ):
            return "BAD_FORMAT", 0
    text = body.replace(b"\0", b"").upper()
    if b"<!ENTITY" in text or b"<!DOCTYPE" in text:
        return "BAD_FORMAT", 0
    try:
        root = ET.fromstring(body)
        n = sum(
            node.tag.split("}")[-1].lower() in {"item", "entry"} for node in root.iter()
        )
        return ("OK" if n else "EMPTY"), n
    except (ET.ParseError, LookupError, ValueError):
        return "BAD_FORMAT", 0


def probe(name):
    row = {"stage": "START", "via_proxy": None}
    start = time.monotonic()
    try:
        opener = build_opener(StageHandler(row), NoRedirect())
        request = Request(
            FEEDS[name],
            headers={
                "User-Agent": "ProjectAlphaPaper/1.41",
                "Cache-Control": "no-cache",
            },
        )
        with opener.open(request, timeout=10) as response:
            if response.status != 200:
                row.update(stage="HTTP", status=f"HTTP_{response.status}")
            else:
                row["stage"] = "BODY"
                data = response.read(LIMIT + 1)
                row["status"], row["items"] = parse_body(name, data, datetime.now(MSK))
                row["stage"] = "DONE" if row["status"] == "OK" else "CONTENT"
    except HTTPError as exc:
        row.update(stage="HTTP", status=f"HTTP_{exc.code}")
        exc.close()
    except (
        OSError,
        URLError,
        http.client.HTTPException,
        ValueError,
        UnicodeError,
    ) as exc:
        cause = getattr(exc, "reason", exc)
        if isinstance(cause, socket.gaierror):
            row.update(stage="DNS", status="DNS_FAILED")
        elif isinstance(cause, ssl.SSLCertVerificationError):
            row["status"] = "CERTIFICATE"
        elif isinstance(cause, ssl.SSLError):
            row["status"] = "TLS_FAILED"
        elif isinstance(cause, TimeoutError):
            row["status"] = "TIMEOUT"
        elif isinstance(cause, ConnectionRefusedError):
            row["status"] = "REFUSED"
        elif isinstance(cause, ConnectionResetError):
            row["status"] = "RESET"
        else:
            row["status"] = "UNAVAILABLE"
    row["seconds"] = round(time.monotonic() - start, 2)
    return row


def advice(rows):
    issue = rows["ISS"]
    stage = issue["stage"]
    if issue["status"] == "OK":
        return "ISS вернул список новостей. Дождитесь автоматического опроса робота и проверьте CHECK_NEWS.cmd. Важны также карточки событий и ленты ЦБ."
    if stage == "DNS":
        return "Сбой разрешения имени. Проверьте доступ к ISS в браузере. При использовании прокси ошибка может относиться к его имени."
    if stage in {"PROXY_CONNECT", "PROXY_TLS"}:
        return "Сбой при подключении через прокси. Сверьте сетевые настройки Python и браузера с администратором. Этот тест не меняет настройки сети."
    if stage == "HTTP":
        return "Получен HTTP-ответ с ошибкой. Учитывайте код ответа. При 429 или 503 дайте роботу дождаться следующей проверки."
    if stage == "TLS" or issue["status"] == "CERTIFICATE":
        return "Проверьте дату Windows и сообщение браузера о сертификате. Сохраните проверку TLS включённой."
    if stage == "CONTENT":
        return "Полученные данные не прошли проверку состава или времени. Не используйте их для допуска."
    if rows["CBR"]["status"] == "OK":
        return "Контрольная лента ЦБ доступна. Откройте ссылку ISS на этом компьютере и на телефоне через мобильный интернет. Сравните результаты, не меняя сеть QUIK."
    return "Проверьте доступ к сайтам ISS и ЦБ в браузере. Место сбоя можно уточнить по этапам в отчёте."


def main():
    print("PROJECT ALPHA | Проверка доступа к лентам | Без доступа к счёту", flush=True)
    print(FEEDS["ISS"], flush=True)
    with ThreadPoolExecutor(4) as pool:
        rows = dict(zip(FEEDS, pool.map(probe, FEEDS), strict=True))
    for name, row in rows.items():
        print(f"{name:10} {row['stage']:14} {row['status']:14} {row['seconds']:.2f} с")
    print(advice(rows))
    print("Проверка не разрешает сделки. Лента MOEX_RSS служит только для сравнения.")
    now = datetime.now(MSK)
    path = Path(__file__).resolve().parent / now.strftime(
        "ISS_CHECK_%Y%m%d_%H%M%S_%f.json"
    )
    try:
        with path.open("x", encoding="utf-8") as file:
            json.dump(
                {"clock_msk": now.isoformat(timespec="seconds"), "feeds": rows},
                file,
                ensure_ascii=False,
                indent=2,
            )
        print("Отчёт рядом с программой", path.name)
    except OSError:
        print("Не удалось записать отчёт. Сохраните результат из этого окна.")


if __name__ == "__main__":
    main()
