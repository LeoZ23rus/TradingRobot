"""Test independent news scheduling and the path from an ISS outage to PAPER recovery."""

from __future__ import annotations

import io
import json
from concurrent.futures import Future
from datetime import datetime
from email.utils import formatdate
from urllib.error import HTTPError, URLError

import pytest

from Python.alpha_paper import __main__ as loop
from Python.alpha_paper import diagnose, news, news_stream
from Python.alpha_paper.engine import Account, advance, initial
from Python.alpha_paper.model import config
from Python.alpha_paper.news_stream import NewsStream
from Tests.test_paper import NOW, data, quote

ALL = tuple(news.endpoints(config()))


def reply(
    key, start, err=None, title="Торги проходят в штатном режиме", duration=0, retry=0
):
    future = Future()
    published = datetime.fromtimestamp(NOW - 10, news.MSK)
    rows = [] if err else [("101", title, published, "")]
    future.set_result(((key, rows, err), start, start + duration, retry))
    return future


def batch(now=NOW, errors=None):
    return {k: reply(k, now, (errors or {}).get(k)) for k in ALL}


class Pool:
    def __init__(self):
        self.calls = []
        self.jobs = {}

    def submit(self, fn, item):
        assert fn == news_stream.sample
        name, _url = item
        self.calls.append(name)
        self.jobs[name] = Future()
        return self.jobs[name]


def test_slow_rbc_does_not_block_or_duplicate_iss():
    stream = NewsStream(config())
    pool = Pool()
    assert stream.schedule(pool, NOW) == {}
    assert stream.schedule(pool, NOW + 1) == {}
    assert len(pool.calls) == len(ALL)
    for k, future in pool.jobs.items():
        if k != "RBC":
            future.set_result(reply(k, NOW, "timeout" if k == "ISS" else None).result())
    a = stream.collect(stream.schedule(pool, NOW + 2), None, NOW + 2)
    assert a["errors"] == {"ISS": "timeout"} and a["warnings"] == {"RBC": "WAITING"}
    assert stream.schedule(pool, NOW + 9) == {}
    stream.schedule(pool, NOW + 10)
    assert pool.calls == [*ALL, "ISS"] and set(stream.jobs) == {"ISS", "RBC"}
    pool.jobs["ISS"].set_result(reply("ISS", NOW + 10).result())
    b = stream.collect(stream.schedule(pool, NOW + 12), a, NOW + 12)
    assert b["warnings"] == {"RBC": "WAITING"} and not b["errors"]
    assert b["health"]["ISS"]["failures"] == 0
    assert b["health"]["CBR"]["checked_at"] == NOW
    assert b["valid_until"] == NOW + 300


def test_backoff_is_per_source_and_reset():
    stream = NewsStream(config())
    a = stream.collect(batch(errors={"ISS": "timeout", "RBC": "timeout"}), None, NOW)
    assert stream.due["RBC"] == NOW + 90
    for n, seconds in enumerate([10, 20, 40, 90, 90], 1):
        item = a["health"]["ISS"]
        assert (
            item["failures"] == n
            and item["next_check"] == item["finished_at"] + seconds
        )
        at = item["next_check"]
        a = stream.collect({"ISS": reply("ISS", at, "503")}, a, at)
    b = stream.collect({"ISS": reply("ISS", at + 4)}, a, at + 4)
    assert b["health"]["ISS"]["last_ok"] == at + 4
    assert stream.due["ISS"] == at + 4 + 90
    assert stream.failures["ISS"] == 0


@pytest.mark.parametrize("name", ["ISS", "CBR", "CBR_PRESS", "INTERFAX"])
def test_refresh_does_not_renew_other_required_source(name):
    c = config()
    stream = NewsStream(c)
    a = stream.collect(batch(), None, NOW)
    others = {
        k: reply(k, NOW + 290)
        for k in ALL
        if k != name and (name != "INTERFAX" or k not in news.MEDIA)
    }
    b = stream.collect(others, a, NOW + 290)
    assert b["asof"] == NOW + 290 and b["valid_until"] == NOW + 300
    state = initial(c["capital"])
    sig, _ = data()
    assert not advance(state, quote(NOW + 301), sig, b, c, NOW + 301)
    assert state["reason"] == "NEWS_UNAVAILABLE"


def test_fresh_process_does_not_trade_on_disk_success(tmp_path):
    a = NewsStream(config()).collect(batch(), None, NOW)
    path = tmp_path / "news.json"
    path.write_text(json.dumps(a))
    b = NewsStream(config()).collect(
        {"CBR": reply("CBR", NOW + 2)}, news.read_cache(path), NOW + 2
    )
    assert b["errors"]["ISS"] == "WAITING" and not b["counts"]["ISS"]
    assert "MEDIA" in b["errors"] and b["valid_until"] == 0


def test_recovery_preserves_veto_and_current_position(tmp_path):
    c = config()
    stream = NewsStream(c)
    replies = batch()
    replies["PRIME"] = reply("PRIME", NOW, title="ВТБ объявил допэмиссию акций")
    ok = stream.collect(replies, None, NOW)
    signals, _ = data()
    db = tmp_path / "paper.sqlite"
    account = Account(db, c)
    for i in range(4):
        s, fills = account.process(quote(NOW + i), signals, ok, NOW + i)
    assert fills and s["positions"] == {"SBER": 200}
    held = s["positions"].copy()
    before = s["cash"]
    account.db.close()
    reopened = Account(db, c)
    paid = reopened.audit(reopened.read())
    assert paid == pytest.approx(fills[0]["cost"])
    bad = stream.collect(
        {
            "ISS": reply("ISS", NOW + 4, "<urlopen error timed out>"),
            "RBC": reply("RBC", NOW + 4, "timeout"),
        },
        ok,
        NOW + 4,
    )
    tick = quote(NOW + 5)
    tick["books"]["SBER"]["bid"] = 99.90
    s, no_fills = reopened.process(tick, signals, bad, NOW + 5)
    assert not no_fills and s["reason"] == "NEWS_UNAVAILABLE"
    assert s["positions"] == held and s["cash"] == before
    assert s["equity"] == before + 200 * 99.90
    assert all(o["status"] == "CANCELLED" for o in s["orders"].values())
    report = diagnose.paper_result(s, tick, c, NOW + 5, paid)
    assert report["gross"] == pytest.approx(-30.0)
    assert report["net"] == pytest.approx(-30 - paid)
    assert report["realized"] == 0 and report["open"] == report["net"]
    assert (
        report["current"]
        and not diagnose.paper_result(s, tick, c, NOW + 25, paid)["current"]
    )
    recovered = stream.collect({"ISS": reply("ISS", NOW + 14)}, bad, NOW + 14)
    assert not recovered["errors"] and recovered["warnings"] == {"RBC": "timeout"}
    assert "VTBR" in news.effects(recovered, NOW + 14)["blocked"]
    for i, reason in enumerate(["RECOVERY", "RECOVERY", "OK"], 14):
        s, fills = reopened.process(quote(NOW + i), signals, recovered, NOW + i)
        assert not fills and s["reason"] == reason
    assert s["positions"] == held and len(s["orders"]) == 1
    reopened.db.close()


def test_independent_outlet_quorum():
    stream = NewsStream(config())
    bad = stream.collect(batch(errors={k: "timeout" for k in news.MEDIA}), None, NOW)
    assert bad["errors"] == {"MEDIA": "No fresh independent source"}
    assert all(stream.due[name] == NOW + 10 for name in news.MEDIA)
    recovered = stream.collect({"FINAM": reply("FINAM", NOW + 10)}, bad, NOW + 10)
    assert not recovered["errors"] and len(recovered["warnings"]) == 3


def test_configured_issuer_required_even_on_partial_poll():
    stream = NewsStream(
        {**config(), "optional_issuer_rss": ["https://example.invalid/news"]}
    )
    a = stream.collect(batch(), None, NOW)
    assert a["errors"]["ISSUER_0"] == "WAITING"
    b = stream.collect({"ISSUER_0": reply("ISSUER_0", NOW + 2)}, a, NOW + 2)
    assert not b["errors"] and b["valid_until"] == NOW + 300


@pytest.mark.parametrize(
    ("code", "header", "delay"),
    [
        (429, None, 90),
        (503, "240", 240),
        (503, formatdate(NOW + 200, usegmt=True), 200),
        (503, "invalid", 10),
    ],
)
def test_http_backpressure(monkeypatch, code, header, delay):
    calls = []

    def response(*a, **kw):
        calls.append(kw["timeout"])
        raise HTTPError(
            news.ISS, code, "unavailable", {"Retry-After": header}, io.BytesIO()
        )

    monkeypatch.setattr(news, "urlopen", response)
    monkeypatch.setattr(news.time, "time", lambda: NOW)
    stream = NewsStream(config())
    replies = batch()
    job = Future()
    job.set_result(news_stream.sample(("ISS", news.ISS)))
    replies["ISS"] = job
    a = stream.collect(replies, None, NOW)
    assert calls == [8] and a["errors"] == {"ISS": f"HTTP {code}"}
    assert stream.due["ISS"] == NOW + delay


def test_no_future_release_by_other_poll(monkeypatch):
    monkeypatch.setattr(news.time, "time", lambda: NOW)

    def future(*args, **kwargs):
        return (
            "ISS",
            [
                (
                    "123",
                    "ВТБ временно остановил торги",
                    datetime.fromtimestamp(NOW + 2, news.MSK),
                    "",
                )
            ],
            None,
        )

    monkeypatch.setattr(news, "fetch", future)
    job = Future()
    job.set_result(news_stream.sample(("ISS", news.ISS)))
    stream = NewsStream(config())
    a = stream.collect({**batch(), "ISS": job}, None, NOW)
    b = stream.collect({"CBR": reply("CBR", NOW + 4)}, a, NOW + 4)
    assert b["errors"] == {"ISS": "Future news"}
    assert not any(r["source"] == "ISS" for r in b["events"])


def test_news_study_survives_restart_and_missing_iss(tmp_path, monkeypatch):
    monkeypatch.setattr(news.time, "time", lambda: NOW)
    replies = batch()
    replies["ISS"] = reply("ISS", NOW, title="Приостановка торгов акциями SBER")
    c = config()
    a = NewsStream(c).record(replies, None, tmp_path, c)
    assert "SBER" in news.effects(a, NOW)["halted"]
    b = NewsStream(c).record(batch(errors={"ISS": "timeout"}), None, tmp_path, c)
    assert b["errors"]["ISS"] and "SBER" in news.effects(b, NOW + 10)["halted"]


def test_foreground_loop_iss_timeout_and_fresh_recovery(tmp_path, monkeypatch):
    monkeypatch.setattr(news.time, "time", lambda: NOW + 0.5)
    monkeypatch.setattr(loop, "daily_input", lambda *args: (data()[0], None))
    failed = {"ISS", "RBC"}

    def download(url):
        if url == news.ISS:
            if "ISS" in failed:
                raise URLError(TimeoutError("timed out"))
            return json.dumps(
                {
                    "sitenews": {
                        "columns": ["id", "title", "published_at"],
                        "data": [[25, "Итоги торгов", "2026-12-04 10:00:00"]],
                    }
                }
            ).encode()
        if url == news.MEDIA["RBC"]:
            raise URLError(TimeoutError("timed out"))
        return b"<rss><channel><item><title>Markets</title><pubDate>Fri, 04 Dec 2026 06:00:00 GMT</pubDate></item></channel></rss>"

    monkeypatch.setattr(news, "download", download)
    (tmp_path / "snapshot.txt").write_text(
        f"ALPHA_V0135;{NOW};1;04.12.2026;11:00:00;0.01\nSBER;{NOW};10;99.95;40;100.05;40\nEND\n"
    )
    loop.run(folder=tmp_path, once=True)
    a = json.loads((tmp_path / "status.json").read_text())
    assert a["reason"] == "NEWS_UNAVAILABLE" and a["broker_orders"] == 0
    assert "ISS" in a["news_errors"] and "RBC" in a["news_warnings"]
    failed.remove("ISS")
    monkeypatch.setattr(news.time, "time", lambda: NOW + 2.5)
    (tmp_path / "snapshot.txt").write_text(
        f"ALPHA_V0135;{NOW + 2};1;04.12.2026;11:00:02;0.01\nSBER;{NOW + 2};10;99.95;40;100.05;40\nEND\n"
    )
    loop.run(folder=tmp_path, once=True)
    b = json.loads((tmp_path / "status.json").read_text())
    assert b["reason"] == "RECOVERY" and b["news_counts"]["ISS"] == 1
    assert b["news_version"] == 140 and b["broker_orders"] == 0


def test_check_report_has_no_raw_errors_or_positions():
    from Python.alpha_paper.check_news import report_data

    a = NewsStream(config()).collect(
        batch(errors={"ISS": "timed out", "RBC": "https://broker.invalid/personal"}),
        None,
        NOW,
    )
    report = report_data(a)
    assert report["blocked_by"] == ["ISS"]
    assert report["sources"]["ISS"]["status"] == "TIMEOUT"
    assert report["sources"]["RBC"]["status"] == "SOURCE_ERROR"
    assert not any(
        s in json.dumps(report)
        for s in ("broker.invalid", "positions", "events", "cash", "received")
    )


def test_iss_details_throttled_keeps_stop_and_backoff(monkeypatch):
    def receive(url):
        if url == news.ISS:
            dt = datetime.now(news.MSK)
            return json.dumps(
                {
                    "sitenews": {
                        "columns": ["id", "title", "published_at"],
                        "data": [
                            [11, "Приостановка торгов акциями SBER", dt.isoformat()]
                        ],
                    }
                }
            ).encode()
        raise HTTPError(url, 429, "rate", {"Retry-After": "120"}, io.BytesIO())

    monkeypatch.setattr(news, "download", receive)
    info = {}
    name, rows, error = news.fetch(("ISS", news.ISS), backoff=info)
    assert info == {"seconds": 120} and error == "HTTP 429"
    assert rows[0][1] == "Приостановка торгов акциями SBER" and name == "ISS"


def test_response_past_deadline_and_stale_article_are_not_successes():
    c = config()
    stream = NewsStream(c)
    old = batch()
    old["ISS"] = reply("ISS", NOW - 301, duration=301)
    a = stream.collect(old, None, NOW)
    assert a["errors"]["ISS"] == "STALE_CHECK"
    later = NOW + 200 * 3600
    b = stream.collect(batch(later), a, later)
    assert b["errors"]["ISS"] == "Stale feed" and b["valid_until"] == 0


def test_validity_does_not_clear_unverified_halt(tmp_path, monkeypatch):
    monkeypatch.setattr(news.time, "time", lambda: NOW)
    c = config()
    stream = NewsStream(c)
    first = batch()
    first["ISS"] = reply("ISS", NOW, title="Приостановка торгов акциями SBER")
    a = stream.record(first, None, tmp_path, c)
    monkeypatch.setattr(news.time, "time", lambda: NOW + 10)
    b = stream.record(
        {"ISS": reply("ISS", NOW + 10, title="Возобновление торгов SBER")},
        a,
        tmp_path,
        c,
    )
    assert not b["errors"]
    assert "SBER" in news.effects(b, NOW + 10)["halted"]
