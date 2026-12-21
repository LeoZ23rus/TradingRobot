"""A fresh feed can be clear while an earlier market-wide veto is still in force."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from Python.alpha_paper import check_news, market_reason, news
from Python.alpha_paper.engine import advance, initial
from Python.alpha_paper.model import config
from Tests.test_paper import NOW, data, quote
from Tests.test_paper_v137 import WHEN, feeds

REASON = "MARKET_NEWS_OR_REVIEW"


def status(feed, at=NOW):
    return {
        "clock": datetime.fromtimestamp(at, news.MSK).isoformat(timespec="seconds"),
        "reason": REASON,
        "news_limits": news.effects(feed, at),
        "news_review": [e for e in feed["events"] if e["system"] or e["review"]],
        "positions": {"PRIVATE": 10},
        "cash": 100.00,
        "account": "PRIVATE",
    }


def incident():
    heading = "Банк России оставил ключевую ставку без изменений"
    previous = news.combine(
        [
            *feeds(age=7200),
            ("RBC", [("42", heading, WHEN - timedelta(hours=2), "")], None),
        ],
        None,
        WHEN - timedelta(hours=1),
    )
    now = [
        *feeds(),
        (
            "FINAM",
            [("43", "ВТБ начал прием заявок в рамках проведения допэмиссии", WHEN, "")],
            None,
        ),
        ("RBC", [], "timeout"),
    ]
    return heading, news.combine(now, previous, WHEN), news.combine(now, None, WHEN)


def test_live_decision_vs_single_check():
    title, live, fresh = incident()
    assert not fresh["errors"] and fresh["warnings"] == {"RBC": "timeout"}
    assert news.effects(fresh, NOW) == {
        "blocked": ["VTBR"],
        "halted": [],
        "market": False,
        "market_halt": False,
    }
    assert news.effects(live, NOW)["market"]
    c = config()
    s = initial(c["capital"])
    signals, _ = data()
    current = quote(NOW)
    current["index"] = -0.021
    assert advance(s, current, signals, live, c, NOW) == [] and s["reason"] == REASON
    report = market_reason.explain(status(live), NOW)
    assert len(report["drivers"]) == 1 and report["blocked_entries"] == ["VTBR"]
    row = report["drivers"][0]
    assert row["title"] == title and row["source"] == "RBC"
    assert row["expires_msk"] == market_reason.local_time(NOW + 22 * 3600)
    assert not row["verification_required"]
    assert "макроэкономика" in " ".join(market_reason.lines(report))


def test_old_and_new_reviews_are_different():
    _, live, _ = incident()
    e = status(live)["news_review"][0]
    new = {**e, "source": "ISS", "system": False, "action": "REVIEW", "review": True}
    old = {**new, "source": "OLD"}
    del old["action"]
    feed = {"events": [new, old]}
    r = market_reason.explain(status(feed), NOW)
    assert len(r["drivers"]) == 1 and r["drivers"][0]["source"] == "OLD"
    assert "LEGACY_REVIEW" in r["drivers"][0]["flags"]


def test_caution_is_not_auto_release_of_market_halt():
    feed = news.combine(
        feeds("Московская биржа приостановила торги на всех рынках")[:1], None, WHEN
    )
    report = market_reason.explain(status(feed), NOW)
    assert report["market_halt"]
    assert report["drivers"][0]["verification_required"]
    assert report["drivers"][0]["expires_msk"] is None
    assert "2099" not in str(report)


def test_fractional_received_and_no_future():
    _, live, _ = incident()
    event = status(live)["news_review"][0]
    feed = {
        "events": [
            {**event, "received": NOW + 0.45},
            {**event, "received": NOW + 1},
            {**event, "expires": NOW},
        ]
    }
    report = market_reason.explain(status(feed, NOW + 0.55), NOW + 0.7)
    assert len(report["drivers"]) == 1 and not report["stale"]


def test_individual_veto_does_not_explain_market_pause():
    _, _, fresh = incident()
    report = market_reason.explain(status(fresh), NOW + 30)
    assert not report["drivers"] and report["stale"]
    text = " ".join(market_reason.lines(report))
    assert "устарел" in text and "не подтверждена" in text


def test_report_only_uses_saved_status(tmp_path, monkeypatch, capsys):
    title, live, _ = incident()
    prior = status(live)
    body = json.dumps(prior, ensure_ascii=False).encode()
    path = tmp_path / "status.json"
    path.write_bytes(body)
    monkeypatch.setattr(
        news, "fetch", lambda *_: pytest.fail("unexpected network request")
    )
    assert not market_reason.show(tmp_path, True)
    summary = (tmp_path / "MARKET_REASON.json").read_text(encoding="utf-8")
    assert json.loads(summary)["drivers"][0]["title"] == title
    assert (
        "PRIVATE" not in summary
        and "cash" not in summary
        and "positions" not in summary
    )
    assert title in capsys.readouterr().out
    assert path.read_bytes() == body


def test_separate_probe_shows_local_reason(tmp_path, monkeypatch, capsys):
    title, live, fresh = incident()
    folder = tmp_path / "reserve_v0136"
    folder.mkdir()
    (folder / "status.json").write_text(json.dumps(status(live)), encoding="utf-8")

    class Stub:
        def __init__(self, *args):
            pass

        def schedule(self, *args, **kwargs):
            return {}

        def collect(self, *args):
            return fresh

    monkeypatch.setattr(check_news, "NewsStream", Stub)
    for row in fresh["health"].values():
        row.update(checked_at=NOW, finished_at=NOW)
    assert check_news.run(report=tmp_path / "NEWS_REPORT.json") == 0
    text = capsys.readouterr().out
    assert "Только в разовой выборке" in text and title in text and REASON in text
    assert title not in (tmp_path / "NEWS_REPORT.json").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "bad", ["", "{}", '{"clock":"bad"}', '{"clock":"2026-12-04T11:00:00"}']
)
def test_malformed_snapshots_are_not_a_permit(bad, tmp_path):
    (tmp_path / "status.json").write_text(bad)
    assert market_reason.show(tmp_path, True) == 1
    assert not (tmp_path / "MARKET_REASON.json").exists()
