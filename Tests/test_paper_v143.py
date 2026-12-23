"""Regressions for ISS details, persistent halts and causal strategy choice."""

import json
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from Python.alpha_paper import check_news, market_reason, news, news_monitor
from Python.alpha_paper import strategy_lab as lab
from Python.alpha_paper.engine import initial, risk
from Python.alpha_paper.model import config
from Tests.test_paper import NOW, data, quote
from Tests.test_paper_v137 import WHEN, feeds

GENERIC = "О приостановке торгов ценными бумагами"
DEBT = "Приостановить торги облигациями выпуска 001Р-03"
STOCK = "Приостановить торги акциями SBER"


def card(key=12, text=DEBT, field="body", table="sitenews", title=GENERIC):
    return {table: {"columns": [field, "id", "title"], "data": [[text, key, title]]}}


def listing():
    stamp = datetime.now(news.MSK).isoformat()
    return {
        "sitenews": {
            "columns": ["id", "title", "published_at"],
            "data": [[12, GENERIC, stamp]],
        }
    }


@pytest.mark.parametrize(
    ("table", "field"), [("sitenews", "body"), ("news", "text"), ("content", "content")]
)
def test_detail_types(table, field):
    assert news.detail_text(card(field=field, table=table), "12", GENERIC) == DEBT


@pytest.mark.parametrize(
    "invalid",
    [
        card(key=13),
        card(title="Другое сообщение"),
        card(text="<p> </p>"),
        card(text=GENERIC),
        {"content": {"columns": ["body"], "data": [["Анкета"]]}},
    ],
)
def test_wrong_id_or_empty_detail_cannot_enable_risk(invalid):
    with pytest.raises(ValueError):
        news.detail_text(invalid, "12", GENERIC)


def test_canonical_retry_only_on_schema_error(monkeypatch):
    seen = []

    def fetch(url):
        seen.append(url)
        return json.dumps(card() if url.endswith("/12.json") else listing()).encode()

    monkeypatch.setattr(news, "download", fetch)
    _, rows, err = news.fetch(("ISS", news.ISS))
    assert len(seen) == 3 and seen[-1] == "https://iss.moex.com/iss/sitenews/12.json"
    assert not err and rows[0][-1] == DEBT


def test_identity_conflict_logged_and_not_retried(monkeypatch):
    seen = []

    def fetch(url):
        seen.append(url)
        return json.dumps(listing() if url == news.ISS else card(key=10)).encode()

    monkeypatch.setattr(news, "download", fetch)
    name, rows, err = news.fetch(("ISS", news.ISS))
    assert len(seen) == 2 and rows[0][-1] == "" and "12=ID_MISMATCH" in err
    feed = news.combine([(name, rows, err)], None, datetime.now(news.MSK))
    feed["health"]["ISS"].update(checked_at=NOW, finished_at=NOW + 1)
    report = check_news.report_data(feed)
    assert report["sources"]["ISS"]["details"] == {"12": "ID_MISMATCH"}
    assert GENERIC not in json.dumps(report, ensure_ascii=False)


def poll(folder, body, previous=None, key="12", dt=WHEN, at=WHEN):
    answers = feeds()[1:] + [
        (
            "ISS",
            [(key, GENERIC, dt, body)],
            None if body else "ISS details unavailable (1)",
        )
    ]
    feed = news.combine(answers, previous, at)
    return news_monitor.reconcile_halts(folder, feed)


def test_new_pending_survives_restart_and_only_same_document_resolves(tmp_path):
    a = poll(tmp_path, "")
    assert news.effects(a, NOW)["market_halt"] and "ISS" in a["errors"]
    assert (
        risk(initial(1e6), quote(NOW), data()[0], a, config(), NOW)[1]
        == "NEWS_UNAVAILABLE"
    )
    b = poll(tmp_path, DEBT, key="13")
    assert news.effects(b, NOW)["market_halt"]
    c = poll(tmp_path, DEBT, dt=WHEN - timedelta(minutes=3))
    assert news.effects(c, NOW)["market_halt"]
    ok = poll(tmp_path, DEBT)
    assert not news.effects(ok, NOW)["market_halt"]
    assert not news_monitor.review(tmp_path)


def test_identified_halt_persists_independently_of_new_details(tmp_path):
    a = poll(tmp_path, "")
    b = poll(tmp_path, STOCK, a)
    assert news.effects(b, NOW)["halted"] == ["SBER"]
    c = poll(tmp_path, DEBT)
    assert news.effects(c, NOW)["halted"] == ["SBER"]
    assert len(news_monitor.review(tmp_path)) == 1


def test_old_review_record_is_never_silently_released(tmp_path):
    saved = news.combine(
        [("ISS", [("12", GENERIC, WHEN, "")], "old error")], None, WHEN
    )
    event = saved["events"][0]
    del event["pending_detail"], event["iss_id"]
    event["review_reasons"] = []
    news_monitor.reconcile_halts(tmp_path, saved)
    original = news_monitor.review(tmp_path)
    poll(tmp_path, "")
    latest = poll(tmp_path, DEBT)
    assert news_monitor.review(tmp_path) == original
    assert news.effects(latest, NOW)["market_halt"]
    snap = {
        "clock": WHEN.isoformat(),
        "reason": "TRADING_HALT",
        "news_limits": news.effects(latest, NOW),
        "news_review": original,
    }
    assert "старая запись ISS" in " ".join(
        market_reason.lines(market_reason.explain(snap, NOW))
    )


def test_decisions_only_see_completed_returns():
    frame = pd.DataFrame({k: np.ones(400) for k in (*lab.RULES, lab.REFERENCE)})
    assert lab.selection(frame, 251) == ([], {})
    assert not lab.selection(frame, 252)[0]
    frame["skip"] = np.linspace(1, 2, 400)
    answer = lab.selection(frame, 300)
    assert answer[0] == ["skip"]
    frame.iloc[301:] = 100
    assert lab.selection(frame, 300) == answer
    frame.loc[299:300, "skip"] = 1.10
    assert not lab.selection(frame, 300)[0]


def synthetic():
    rng = np.random.default_rng(143)
    dates = pd.bdate_range("2020-09-01", "2024-03-15")
    names = [f"S{i:02d}" for i in range(18)] + ["SBMM"]
    index = pd.MultiIndex.from_product([dates, names], names=["market_date", "symbol"])
    bars = index.to_frame(index=False)
    prices = 100 * np.exp(
        rng.normal(0.001, 0.009, (len(dates), len(names))).cumsum(axis=0)
    )
    prices[:, -1] = 10 + np.arange(len(dates)) * 0.003
    bars["close"] = bars["open"] = prices.ravel()
    bars["high"] = bars.close * 1.01
    bars["low"] = bars.close * 0.99
    bars["value"] = 1e9
    return bars


def test_plan_limits_and_future_prices_do_not_affect_history():
    bars = synthetic()
    c = config()
    panel, books, start = lab.generate(bars, c)
    j = panel.symbols.get_loc("SBMM")
    assert len(lab.RULES) == 23
    for k in lab.RULES:
        for w in books[k].values():
            stocks = np.delete(w, j)
            assert stocks.max() <= 0.10 and (stocks > 0).sum() <= 6
            assert w.sum() == pytest.approx(0.93) and w.min() >= 0
    bars.loc[bars.market_date > panel.dates[start], "close"] *= 2
    _, alternate, _ = lab.generate(bars, c)
    for k in lab.RULES:
        for t, w in books[k].items():
            if t <= start:
                np.testing.assert_array_equal(w, alternate[k][t])


def test_research_refresh_is_separate_and_no_incomplete_bars(tmp_path):
    bars = synthetic()
    today = bars.market_date.max().date()
    with pytest.raises(ValueError):
        lab.refresh(bars, tmp_path, config(), today)
    result = lab.refresh(bars, tmp_path, config(), today + timedelta(days=1))
    assert result["deployment_allowed"] is False
    path = tmp_path / "strategy_lab_v0143.json"
    assert list(tmp_path.iterdir()) == [path]
    report = json.loads(path.read_text())
    assert report["role"] == "RESEARCH_ONLY" and report["last_decision"]
    assert report["scenarios"]["double"]["metrics"]["sbmm93"]["paid_rub"] > 0


@pytest.mark.parametrize("fail", [False, True])
def test_foreground_runs_lab_once_without_authorizing_fills(
    tmp_path, monkeypatch, fail
):
    from concurrent.futures import Future

    from Python.alpha_paper import __main__ as loop
    from Python.alpha_paper.model import SETTINGS, SOURCE

    class Pool:
        def submit(self, func, *args):
            job = Future()
            try:
                job.set_result(func(*args))
            except ValueError as exc:
                job.set_exception(exc)
            return job

    calls = []

    def daily(*args):
        return {
            "asof": "2026-12-03",
            "rows": {"SBMM": {"weight": 0.93}},
            "defensive": False,
            "_lab_input": "frame",
        }, None

    def refresh(bars, folder, c, now):
        calls.append(bars)
        if fail:
            raise ValueError("test")
        return {"asof": "2026-12-03", "deployment_allowed": False}

    class EndTest(Exception):
        pass

    n = 0

    def pause(seconds):
        nonlocal n
        if seconds != 2:
            return
        n += 1
        if n >= 3:
            raise EndTest

    monkeypatch.setattr(loop, "daily_input", daily)
    monkeypatch.setattr(loop, "refresh_lab", refresh)
    monkeypatch.setattr(loop, "display", lambda s: None)
    monkeypatch.setattr(loop.NewsStream, "schedule", lambda *args, **kwargs: {})
    monkeypatch.setattr(loop.time, "sleep", pause)
    with pytest.raises(EndTest):
        loop.consume(
            SOURCE, tmp_path, SETTINGS, False, False, False, Pool(), True, True
        )
    state = json.loads((tmp_path / "reserve_v0136" / "status.json").read_text())
    assert calls == ["frame"]
    assert not state["broker_orders"] and not state["positions"]
    assert ("error" in state["strategy_lab"]) == fail
    assert not state["strategy_lab"].get("deployment_allowed")
