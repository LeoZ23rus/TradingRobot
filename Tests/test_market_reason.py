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


def portable_reader(folder):
    from Diagnostics.build_why_paused import build

    folder.mkdir(parents=True, exist_ok=True)
    reader = folder / "WHY_PAUSED_FIX.cmd"
    build(reader)
    return reader


def run_reader(reader, target=""):
    import subprocess
    import sys

    return subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-B",
            "-X",
            "utf8",
            "-x",
            str(reader),
            str(target),
        ],
        check=False,
        cwd=reader.parent,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        encoding="utf-8",
        timeout=10,
    )


def install_robot(root):
    folder = root / market_reason.RESERVE_REL
    folder.mkdir(parents=True)
    (root / "START_RESERVE.cmd").write_text("@echo off\necho ERROR>should-not-run\n")
    title, live, _ = incident()
    body = json.dumps(status(live), ensure_ascii=False).encode("utf-8-sig")
    (folder / "status.json").write_bytes(body)
    return folder, title, body


def test_explorer_separate_addon_without_project_or_site_packages(tmp_path):
    outer = tmp_path / "Новая папка" / "Project_Alpha_PAPER_V0137"
    reader = portable_reader(outer / "Project_Alpha_WHY_PAUSED")
    folder, title, body = install_robot(outer / outer.name)
    # The stocks account is also present. It must not be used as the reserve.
    (folder.parent / "status.json").write_text("{}")
    result = run_reader(reader)
    assert result.returncode == 0, result.stderr
    assert title in result.stdout and "VTBR" in result.stdout
    assert str(folder) in result.stdout and "PRIVATE" not in result.stdout
    assert (folder / "status.json").read_bytes() == body
    assert (folder / "MARKET_REASON.json").exists()
    assert not (folder.parent / "MARKET_REASON.json").exists()


def test_competing_installations_require_selection(tmp_path):
    reader = portable_reader(tmp_path / "Project_Alpha_WHY_PAUSED")
    a, _, _ = install_robot(tmp_path / "ProjectAlpha_PAPER_V0140")
    b, title, _ = install_robot(tmp_path / "Project_Alpha_PAPER_V0137")
    result = run_reader(reader)
    assert result.returncode == 1 and "несколько" in result.stdout
    assert not list(tmp_path.rglob("MARKET_REASON.json"))
    start = tmp_path / "Project_Alpha_PAPER_V0137" / "START_RESERVE.cmd"
    result = run_reader(reader, start)
    assert result.returncode == 0 and title in result.stdout
    assert not (a / "MARKET_REASON.json").exists()
    assert (b / "MARKET_REASON.json").exists()
    assert not list(tmp_path.rglob("should-not-run"))


def test_explicit_invalid_target_does_not_use_another_account(tmp_path):
    reader = portable_reader(tmp_path / "Project_Alpha_WHY_PAUSED")
    folder, _, _ = install_robot(tmp_path / "Project_Alpha_PAPER_V0137")
    result = run_reader(reader, tmp_path / "missing" / "START_RESERVE.cmd")
    assert result.returncode == 1 and "START_RESERVE.cmd" in result.stdout
    assert not (folder / "MARKET_REASON.json").exists()
    assert not result.stderr


def test_reader_from_downloads_and_corrupt_snapshot(tmp_path):
    reader = portable_reader(tmp_path / "Downloads")
    folder, title, _ = install_robot(tmp_path / "Мои файлы & PAPER")
    selected = folder / "status.json"
    assert run_reader(reader).returncode == 1
    result = run_reader(reader, selected)
    assert result.returncode == 0 and title in result.stdout
    path = folder / "MARKET_REASON.json"
    previous = path.read_bytes()
    selected.write_text("{")
    result = run_reader(reader, selected)
    assert result.returncode == 1 and not result.stderr
    assert "Не удалось прочитать" in result.stdout
    assert path.read_bytes() == previous


def test_portable_flags_match_trading_engine():
    from itertools import product

    _, live, _ = incident()
    sample = status(live)["news_review"][0]
    for system, review, legacy, halt in product([True, False], repeat=4):
        event = dict(sample, system=system, review=review, market_halt=halt)
        if legacy:
            event.pop("action")
        actual = news.effects({"events": [event]}, NOW)
        saved = status(live)
        saved["news_review"] = [event]
        for market_gate, halt_gate in product([True, False], repeat=2):
            saved["news_limits"].update(market=market_gate, market_halt=halt_gate)
            expected = (market_gate and actual["market"]) or (
                halt_gate and actual["market_halt"]
            )
            assert bool(market_reason.explain(saved, NOW)["drivers"]) == expected
