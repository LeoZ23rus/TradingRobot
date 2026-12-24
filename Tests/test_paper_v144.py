"""End-to-end regressions for the V0144 paper-only experiments and ISS review."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

import pandas as pd
import pytest

from Python.alpha_paper import fund_lab, iss_review, news, news_monitor, pace_lab
from Python.alpha_paper.diagnose import paper_result
from Python.alpha_paper.engine import advance, initial
from Python.alpha_paper.forward import PACED, SINGLE, Comparisons
from Python.alpha_paper.model import config
from Python.alpha_paper.reserve import reserve_config
from Tests.test_paper import NOW, data, quote

TITLE = "О приостановке торгов ценными бумагами"
WHEN = datetime(2026, 12, 22, 12, 19, 16, tzinfo=news.MSK)
TEXT = (
    "Приостановить торги ценными бумагами с торгового дня 23.12.2026 "
    "Наименование ценной бумаги биржевые облигации серии 001 "
    "Торговый код RU000A107TB7 ISIN код RU000A107TB7 Раздел Списка Третий уровень "
    "Основание принятия решения Досрочное погашение выпуска ценных бумаг."
)


def legacy(folder, key="12", when=WHEN, old=True):
    feed = news.combine(
        [("ISS", [(key, TITLE, when, "")], "detail missing")], None, when
    )
    row = feed["events"][0]
    if old:
        del row["pending_detail"], row["iss_id"]
    news_monitor.reconcile_halts(folder, feed)
    return row


def page(key="12", when=WHEN, start=0, count=1):
    return {
        "sitenews": {
            "columns": ["title", "published_at", "id"],
            "data": [[TITLE, when.isoformat(), key]],
        },
        "sitenews.cursor": {
            "columns": ["INDEX", "TOTAL", "PAGESIZE"],
            "data": [[start, count, 1]],
        },
    }


def download(monkeypatch, items):
    def fetch(url):
        result = items[url]
        if isinstance(result, Exception):
            raise result
        return json.dumps(result).encode()

    monkeypatch.setattr(news, "download", fetch)


def card(key="12", body=TEXT):
    return {
        "sitenews": {"columns": ["id", "title", "body"], "data": [[key, TITLE, body]]}
    }


URL = "https://iss.moex.com/iss/sitenews/12.json?iss.meta=off"


@pytest.mark.parametrize("old", [True, False])
def test_retrieve_off_page_document_review_backup_restart(tmp_path, monkeypatch, old):
    original = legacy(tmp_path, old=old)
    legacy(tmp_path, "23", WHEN + timedelta(seconds=1))
    download(
        monkeypatch,
        {
            news.ISS: page("14", WHEN + timedelta(hours=1), count=2),
            news.ISS + "&start=1": page(start=1, count=2),
            URL: card(),
        },
    )
    assert "AWAITING_REVIEW" in {r["status"] for r in iss_review.run(tmp_path)}
    assert len(news_monitor.review(tmp_path)) == 2
    iss_review.run(tmp_path, confirm=lambda _: "13")
    assert len(news_monitor.review(tmp_path)) == 2
    assert not list(tmp_path.glob("news_backup*"))
    iss_review.run(tmp_path, confirm=lambda _: "12")
    assert len(list(tmp_path.glob("news_backup*"))) == 1
    pending = news_monitor.reconcile_halts(tmp_path, {"events": [original]})
    assert (
        len(pending["events"]) == 1 and pending["events"][0]["uid"] != original["uid"]
    )
    assert news.effects(pending, WHEN.timestamp() + 120)["market_halt"]
    with closing(sqlite3.connect(next(tmp_path.glob("news_backup*")))) as db:
        assert db.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert (
            db.execute("SELECT COUNT(*) FROM halts WHERE verified IS NULL").fetchone()[
                0
            ]
            == 1 + old
        )


@pytest.mark.parametrize(
    "change",
    [
        {"id": "13"},
        {"time": WHEN + timedelta(seconds=1)},
        {"card": card("13")},
        {"card": card(body=TEXT + " Торги паями SBMM.")},
        {"card": card(body=TEXT + " " * 30001)},
    ],
)
def test_mismatch_cannot_offer_confirmation(tmp_path, monkeypatch, change):
    old = legacy(tmp_path)
    download(
        monkeypatch,
        {
            news.ISS: page(change.get("id", "12"), change.get("time", WHEN)),
            URL: change.get("card", card()),
        },
    )
    iss_review.run(tmp_path, confirm=lambda _: pytest.fail("unsafe confirmation"))
    assert news_monitor.review(tmp_path) == [old]


@pytest.mark.parametrize(
    "extra",
    [
        " акциями SBER",
        " паёв индексного фонда",
        " фьючерсами",
        " Торги на всех рынках",
        " ISIN код RU000A10CD64",
        " Торговый код SBER",
        " Остановка торгов всеми бумагами",
        " ...",
        " SBMM",
        " Наименование ценной бумаги расписки",
    ],
)
def test_no_inferred_release_for_mixed_or_unidentified_instruments(extra):
    assert iss_review.bond_codes(TITLE, TEXT) == ["RU000A107TB7"]
    assert not iss_review.bond_codes(TITLE, TEXT + extra)
    assert not iss_review.bond_codes(
        TITLE, TEXT.replace("RU000A107TB7", "RU000A10CD64", 1)
    )


def test_unavailable_network_or_concurrent_modification_keeps_restrictions(
    tmp_path, monkeypatch
):
    old = legacy(tmp_path)
    download(monkeypatch, {news.ISS: TimeoutError()})
    with pytest.raises(TimeoutError):
        iss_review.run(tmp_path)
    assert news_monitor.review(tmp_path) == [old]
    path = tmp_path / "news_study.sqlite"
    uid = old["uid"]
    table, raw, _ = iss_review.read_rows(path)[uid]
    with pytest.raises(ValueError, match="Journal changed"):
        iss_review.commit_reviews(
            path, [(uid, table, raw, {}), (uid, table, raw + " ", {})]
        )
    assert news_monitor.review(tmp_path) == [old]


def sample(offset, liquidity=1e9, depth=100000):
    signals, feed = data()
    feed["asof"] = NOW + offset
    tick = quote(NOW + offset, depth=depth)
    b = tick["books"].pop("SBER")
    tick["books"]["SBMM"] = {**b, "lot": 1, "bid": 99.99, "ask": 100}
    row = signals["rows"].pop("SBER")
    signals["rows"]["SBMM"] = {**row, "weight": 0.93, "median_turnover": liquidity}
    return tick, signals, feed


def account():
    c = {**reserve_config(config()), "_paced_v144": True}
    return initial(c["capital"]), c


def step(s, c, i, **kw):
    return advance(s, *sample(i, **kw), c, NOW + i)


def test_paced_cap_cooldown_distinct_ticks_and_cash_protection():
    s, c = account()
    for i in range(4):
        step(s, c, i)
    assert s["positions"] == {"SBMM": 1000}
    step(s, c, 302)
    assert len(s["orders"]) == 1
    step(s, c, 303)
    step(s, c, 303)
    assert len(s["orders"]) == 2 and s["positions"] == {"SBMM": 1000}
    for n in range(1, 13):
        step(s, c, 2 + n * 301)
        step(s, c, 3 + n * 301)
    assert len(s["orders"]) == 10 and s["cash"] > 0
    assert max(o["spent"] for o in s["orders"].values()) <= c["max_order_rub"]
    assert 0.92 < 100 * s["positions"]["SBMM"] / s["equity"] <= 0.95


def test_daily_adv_cap_across_all_clips_and_minimum_liquidity():
    for adv, amount in [(5e7, 250000), (4.99e7, 0)]:
        s, c = account()
        for i in [0, 1, 2, 3, 303, 304, 604, 605, 905, 906]:
            step(s, c, i, liquidity=adv)
        assert sum(o["spent"] for o in s["orders"].values()) == amount


@pytest.mark.parametrize("blocked", ["news", "halt", "spread", "disconnect", "partial"])
def test_paced_buy_does_not_resume_after_unconfirmed_or_cancelled_order(blocked):
    s, c = account()
    for i in range(3):
        step(s, c, i)
    tick, sig, feed = sample(3)
    if blocked == "news":
        feed["errors"] = {"ISS": "no details"}
    if blocked == "halt":
        feed["events"] = [
            {
                "system": True,
                "market_halt": True,
                "received": NOW,
                "published": NOW,
                "expires": NOW + 1000,
                "flags": [],
            }
        ]
    if blocked == "spread":
        tick["books"]["SBMM"]["bid"] = 98
    if blocked == "disconnect":
        tick["connected"] = False
    if blocked == "partial":
        tick["books"]["SBMM"]["ask_lots"] = 5
    advance(s, tick, sig, feed, c, NOW + 3)
    for i in range(310, 318):
        step(s, c, i)
    assert len(s["orders"]) == 1
    assert s["positions"].get("SBMM", 0) == (1 if blocked == "partial" else 0)


def test_unchanged_standard_paper_and_new_pair_restart(tmp_path):
    c = reserve_config(config())
    a = Comparisons(tmp_path, c, True, paired=True)
    for i in [0, 1, 2, 3, 303, 304]:
        view = a.process(*sample(i), NOW + i, False)
    assert view[SINGLE]["positions"] == view["passive"]["positions"] == {"SBMM": 1000}
    assert view[PACED]["positions"] == {"SBMM": 2000}
    assert view[PACED]["after_exit"] < view[PACED]["equity"]
    assert a.experiment["delta_rub"] < 0 and not a.experiment["deployment_allowed"]
    assert "_paced_v144" not in c
    for b in a.items.values():
        b.audit(b.read())
        b.db.close()
    a = Comparisons(tmp_path, c, True, paired=True)
    assert len(a.sample_history) == 1
    tick, sig, feed = sample(305)
    tick["connected"] = False
    view = a.process(tick, sig, feed, NOW + 305, False)
    assert view[PACED]["after_exit"] is None and not a.experiment["current"]
    for b in a.items.values():
        b.db.close()
    (tmp_path / f"{SINGLE}.sqlite").unlink()
    a = Comparisons(tmp_path, c, True, paired=True)
    a.process(*sample(310), NOW + 310, False)
    assert a.experiment["state"] == "UNMATCHED_ACCOUNTS"
    for b in a.items.values():
        b.db.close()


def test_forward_decline_recorded_without_promotion(tmp_path):
    a = Comparisons(tmp_path, reserve_config(config()), True, paired=True)
    rows = {
        n: {"after_exit": 1e6, "positions": {"SBMM": 1}, "halt": False, "working": 0}
        for n in (SINGLE, PACED)
    }
    for i in range(22):
        stamp = NOW + 86400 * i
        rows[PACED]["after_exit"] = 1e6 + 25 - i
        status = a.observe_pair(rows, {"at": stamp}, stamp)
    assert status["state"] == "REVIEW_DECLINE" and status["change_21_rub"] == -21
    assert not status["deployment_allowed"]
    for b in a.items.values():
        b.db.close()


def test_config_and_instruments_cannot_enable_pacing(tmp_path):
    s, c = account()
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({**config(), "_paced_v144": True}))
    with pytest.raises(ValueError):
        config(p)
    with pytest.raises(ValueError):
        advance(s, quote(), *data(), c, NOW)


def test_hypothetical_exit_is_separate_from_primary_result():
    s, c = account()
    for i in range(4):
        step(s, c, i)
    t = sample(3)[0]
    result = paper_result(s, t, c, NOW + 3, 350)
    assert result["net_if_exit"] == pytest.approx(result["net"] - 99990 * 0.0035)
    assert s["net_realized"] == 0
    assert paper_result(s, t, c, NOW + 25, 350)["net_if_exit"] is None


def synthetic_bars():
    rows = []
    for i, d in enumerate(pd.bdate_range("2023-01-01", "2024-04-30")):
        for j, sym in enumerate(fund_lab.FUNDS):
            px = 10 + i * 0.01 * (j + 1)
            rows.append([d, sym, px, px * 1.001, px * 0.999, px, 1e8, px * 1e8])
    return pd.DataFrame(
        rows,
        columns=[
            "market_date",
            "symbol",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "value",
        ],
    )


def test_prefix_invariance_research_and_order_inputs():
    bars = synthetic_bars()
    cutoff = pd.Timestamp("2024-03-01")
    c = config()
    _, full = fund_lab.evaluate(bars, c)
    _, earlier = fund_lab.evaluate(bars[bars.market_date <= cutoff], c)
    pd.testing.assert_frame_equal(full.loc[:cutoff], earlier)
    _, cl, adv = fund_lab.panels(bars)
    w = fund_lab.allocations(cl, adv, "trend_TGLD", c, 1)
    assert w.GOLD.max() == 0 and w.SBMX.max() == 0.1 and w.sum(axis=1).max() <= 0.930001
    original = pace_lab.make_days(bars)
    bars.loc[bars.market_date >= cutoff, "value"] = 1
    revised = pace_lab.make_days(bars)
    assert [r.adv for r in original if r.market_date <= cutoff] == [
        r.adv for r in revised if r.market_date <= cutoff
    ]
    assert full.filter(like="double_sbmm").iloc[-1, 0] < full["base_sbmm93"].iloc[-1]


def test_reject_stale_or_duplicate_input(tmp_path):
    bars = synthetic_bars()
    path = tmp_path / "history.csv"
    bars.iloc[:-1].to_csv(path, index=False)
    with pytest.raises(ValueError):
        fund_lab.read_inputs(path, WHEN.date())
    pd.concat([bars, bars.tail(1)]).to_csv(path, index=False)
    with pytest.raises(ValueError):
        fund_lab.read_inputs(path, WHEN.date())


@pytest.mark.parametrize(
    "extra", [" Паями SBMM", " на всех рынках", " " + ("я" * 11000)]
)
def test_complete_card_cannot_clear_mixed_or_clipped_halt(extra, tmp_path):
    legacy(tmp_path, old=False)
    feed = news.combine(
        [("ISS", [("12", TITLE, WHEN, TEXT + extra)], None)], None, WHEN
    )
    news_monitor.reconcile_halts(tmp_path, feed)
    assert news.effects(feed, WHEN.timestamp())["market_halt"]
    assert news_monitor.review(tmp_path)[0]["market_halt"]


def test_first_positive_and_extension_reset():
    import numpy as np

    assert pace_lab.first_positive(np.array([90, 100, 101, 91]), 100) == 3
    assert pace_lab.first_positive(np.array([98, 100, 99]), 100) is None
    days = pace_lab.make_days(synthetic_bars())
    assert pace_lab.after_archive(days, config()) is None
    extension = [
        day._replace(market_date=pd.Timestamp("2026-07-08"), signal_day="2026-07-07")
        for day in days[:1]
    ]
    check = pace_lab.after_archive(days + extension, config())
    assert check["sessions"] == 1 and check["paced_rub"] < check["single_rub"] < 0
