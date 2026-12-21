"""PAPER snapshots, sanctions context and independent feed checks."""

import json
from datetime import datetime, timedelta

import pytest

from Python.alpha_paper import __main__ as loop
from Python.alpha_paper import check_news, market_reason, news
from Python.alpha_paper.engine import initial, risk
from Python.alpha_paper.events import SANCTION_ACTION, classify
from Python.alpha_paper.model import config
from Python.alpha_paper.news_stream import NewsStream
from Tests.test_market_reason import portable_reader, run_reader
from Tests.test_paper import NOW, data, quote
from Tests.test_paper_v140 import ALL, batch, reply

PRIME = "Британия сохранила плановый срок введения санкций против российской нефти"
VTBR = "ВТБ начал прием заявок в рамках проведения допэмиссии"
PUBLISHED = datetime(2026, 12, 21, 16, 23, 30, tzinfo=news.MSK)
RECEIVED = PUBLISHED + timedelta(minutes=1, seconds=33)
EVENING = datetime(2026, 12, 21, 20, 20, 56, tzinfo=news.MSK)


@pytest.mark.parametrize(
    "title",
    [
        PRIME,
        "ЕС подтвердил прежнюю дату введения санкций против России",
        "США оставили без изменений срок вступления в силу санкций против РФ",
    ],
)
def test_timetable_differs_from_imposition_without_relaxing_protection(title):
    item = classify(title, source="PRIME")
    assert not SANCTION_ACTION.search(title.lower())
    assert item["review"] and "SANCTION_SCHEDULE" in item["review_reasons"]
    assert item["system"] and item["action"] == "MARKET_CAUTION"
    assert not item["market_halt"]


@pytest.mark.parametrize(
    "title",
    [
        "США ввели санкции против России",
        "Новые санкции против ВТБ",
        "Санкции против России введены США",
        PRIME + ", а США ввели санкции против ВТБ",
    ],
)
def test_actual_sanctions_not_suppressed_by_schedule(title):
    item = classify(title)
    assert item["system"] and "SANCTION_SCHEDULE" not in item["review_reasons"]


def test_does_not_turn_a_substring_into_a_new_measure():
    item = classify("Обновленный законопроект о санкциях против России")
    assert "VERIFY_SANCTIONS" in item["review_reasons"]
    assert item["system"]
    assert not classify("США не будут вводить санкции против России")["system"]


def test_window_and_market_gate_are_independent():
    feed = news.combine(
        [("PRIME", [("1", PRIME, PUBLISHED, "")], None)], None, RECEIVED
    )
    now = EVENING.timestamp()
    saved = {
        "clock": EVENING.isoformat(),
        "reason": "OUTSIDE_MAIN_SESSION",
        "news_review": feed["events"],
        "news_limits": news.effects(feed, now),
    }
    report = market_reason.explain(saved, now)
    assert report["reason"] == "OUTSIDE_MAIN_SESSION" and report["market"]
    driver = report["drivers"][0]
    assert driver["expires_msk"] == "22.12.2026 16:23:30"
    assert driver["received_msk"] == "21.12.2026 16:25:03"
    assert "Дополнительное ограничение" in " ".join(market_reason.lines(report))
    c = config()
    state = initial(c["capital"])
    assert risk(state, quote(now), None, feed, c, now)[1] == "OUTSIDE_MAIN_SESSION"
    end = (PUBLISHED + timedelta(days=1)).timestamp()
    assert (
        news.effects(feed, end - 1)["market"] and not news.effects(feed, end)["market"]
    )
    # Expiry is not permission. No current sources on that feed.
    signals = dict(data()[0], asof="2026-12-21")
    assert risk(state, quote(end), signals, feed, c, end)[1] == "NEWS_UNAVAILABLE"


def saved_state(feed):
    return {
        "reason": "OUTSIDE_MAIN_SESSION",
        "clock": datetime.fromtimestamp(NOW, news.MSK).isoformat(),
        "news_review": [e for e in feed["events"] if e["system"] or e["review"]],
        "news_limits": news.effects(feed, NOW),
        "news_counts": feed["counts"],
        "news_health": feed["health"],
        "news_errors": feed["errors"],
        "news_valid_until": feed["valid_until"],
    }


def test_iss_recovery_alone_does_not_prove_cbr_or_media():
    jobs = batch(errors={k: "timeout" for k in ALL if k != "ISS"})
    one = NewsStream(config()).collect(jobs, None, NOW)
    result = market_reason.explain(saved_state(one), NOW)["feeds"]
    assert result["mandatory"]["ISS"] and not result["confirmed"]
    assert not result["media"]
    ok = NewsStream(config()).collect(batch(errors={"RBC": "timeout"}), None, NOW)
    saved = saved_state(ok)
    assert market_reason.explain(saved, NOW)["feeds"]["confirmed"]
    saved["news_valid_until"] = NOW - 1
    assert not market_reason.explain(saved, NOW)["feeds"]["confirmed"]


def test_seven_timeouts_never_report_clear_limits(tmp_path, monkeypatch, capsys):
    failed = NewsStream(config()).collect(
        batch(errors={k: "timeout" for k in ALL}), None, NOW
    )
    monkeypatch.setattr(NewsStream, "schedule", lambda *a, **k: {})
    monkeypatch.setattr(NewsStream, "collect", lambda *a: failed)
    assert check_news.run(report=tmp_path / "NEWS_REPORT.json") == 2
    out = capsys.readouterr().out
    assert "Ни одна лента" in out and "NEWS_UNAVAILABLE" in out
    assert '"market": false' not in out and "Только в разовой выборке" not in out


def test_standalone_with_older_snapshot_only_uses_matching_poll(tmp_path):
    jobs = batch()
    jobs["PRIME"] = reply("PRIME", NOW, title=PRIME)
    jobs["FINAM"] = reply("FINAM", NOW, title=VTBR)
    poll = NewsStream(config()).collect(jobs, None, NOW)
    path = tmp_path / "status.json"
    cache = tmp_path / "news.json"
    cache.write_text(json.dumps(poll))
    path.write_text(json.dumps(saved_state(poll)))
    reader = portable_reader(tmp_path / "Downloads")
    result = run_reader(reader, path)
    assert result.returncode == 0 and PRIME in result.stdout and VTBR in result.stdout
    assert "прежний срок" in result.stdout and "Запреты по отдельным" in result.stdout
    poll["health"]["FINAM"]["finished_at"] += 1
    cache.write_text(json.dumps(poll))
    result = run_reader(reader, path)
    assert PRIME in result.stdout and VTBR not in result.stdout
    assert "Нет подтверждённой расшифровки по VTBR" in result.stdout
    cache.write_text("{")
    assert PRIME in run_reader(reader, path).stdout


def test_paper_outside_window_includes_separate_evidence(tmp_path, monkeypatch, capsys):
    now = int(EVENING.timestamp())
    monkeypatch.setattr(news.time, "time", lambda: now + 0.1)
    monkeypatch.setattr(loop, "daily_input", lambda *a: (None, None))

    def download(url):
        if url == news.ISS:
            return json.dumps(
                {
                    "sitenews": {
                        "columns": ["id", "title", "published_at"],
                        "data": [[1, "Итоги торгов", "2026-12-21 18:00:00"]],
                    }
                }
            ).encode()
        title = {news.MEDIA["PRIME"]: PRIME, news.MEDIA["FINAM"]: VTBR}.get(
            url, "Итоги дня"
        )
        return f"<rss><channel><item><title>{title}</title><pubDate>Mon, 21 Dec 2026 13:23:30 GMT</pubDate></item></channel></rss>".encode()

    monkeypatch.setattr(news, "download", download)
    (tmp_path / "snapshot.txt").write_text(
        f"ALPHA_V0135;{now};1;21.12.2026;20:20:56;0.01\nSBER;{now};10;99.95;40;100.05;40\nEND\n"
    )
    loop.run(folder=tmp_path, once=True)
    out = capsys.readouterr().out
    saved = json.loads((tmp_path / "status.json").read_text())
    assert saved["reason"] == "OUTSIDE_MAIN_SESSION" and saved["broker_orders"] == 0
    assert saved["news_context_version"] == 142 and PRIME in out
    assert "Дополнительное ограничение" in out and "22.12.2026 16:23:30" in out
    (tmp_path / "news.json").unlink()
    report = market_reason.read_report(tmp_path)
    assert [r["title"] for r in report["issuer_drivers"]] == [VTBR]


def test_proxy_transfer_without_http_status_is_not_a_feed_body(monkeypatch):
    from Python.alpha_paper import transport
    from Tests.test_paper_v141 import curl_stub

    curl_stub(monkeypatch, status="000", rc=28, times="0.1 0 0.2")
    with transport.capture() as attempts, pytest.raises(OSError):
        news.download(news.ISS)
    assert attempts[-1]["status"] == "TIMEOUT_NO_HTTP_STATUS"
