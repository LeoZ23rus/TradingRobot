"""Checks for the V0146 incident review, rotation, execution and forecast journal."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from itertools import pairwise

import numpy as np
import pandas as pd
import pytest

from Python.alpha_paper import __main__ as app
from Python.alpha_paper import forward_study as future
from Python.alpha_paper import iss_review, news, news_monitor, rate_lab
from Python.alpha_paper import recovery_lab as lab
from Python.alpha_paper.model import config
from Tests.test_paper_v144 import WHEN, card, legacy, page
from Tests.test_paper_v145 import DELIST, LEASING, MORTGAGE, market

FIRST = (
    LEASING.split("2. Прекратить")[0]
    .replace(
        "1. Исключить с торгового дня 24.12.2026",
        "приостановить торги ценными бумагами с 11:20 МСК 22.12.2026",
    )
    .replace(
        "Снятие с обслуживания ценных бумаг Расчетным депозитарием",
        "Наступление иных существенных событий, которые могут повлиять на проведение торгов ценными бумагами на Бирже",
    )
)


def notices(folder, monkeypatch):
    feed = news.combine(
        [
            (
                "ISS",
                [
                    (
                        "107449",
                        DELIST,
                        WHEN + timedelta(days=1, hours=3, minutes=36, seconds=24),
                        "",
                    )
                ],
                "missing",
            )
        ],
        None,
        WHEN + timedelta(days=1, hours=4),
    )
    last = feed["events"][0]
    last.pop("pending_detail")
    last.pop("iss_id")
    news_monitor.reconcile_halts(folder, feed)
    orig = legacy(folder, "107384")
    second = legacy(folder, "107401", WHEN + timedelta(hours=6, minutes=4, seconds=13))
    assert (
        second["uid"]
        == "d74b439d46196a6065ffa2e1b294855313b66b753bedae29b3f35f8898a21d24"
    )
    assert (
        orig["uid"]
        == "f382401a9a54f9409d107778a05ae2e03d47af1ee770e8f87ff61480568fb5dd"
    )
    assert (
        last["uid"]
        == "e935dca9dbee5804e383a7e8c91539cf5759a470a39a7fb0132f75aa2b82ee6d"
    )
    items = [
        (orig, "107384", FIRST),
        (second, "107401", MORTGAGE),
        (last, "107449", LEASING),
    ]
    listing = page()
    listing["sitenews"]["data"] = [
        [
            obj["title"],
            datetime.fromtimestamp(obj["published"], news.MSK).isoformat(),
            key,
        ]
        for obj, key, _ in reversed(items)
    ]
    listing["sitenews.cursor"]["data"] = [[0, 3, 3]]
    docs = {}
    for obj, key, body in items:
        doc = card(key, body)
        doc["sitenews"]["data"][0][1] = obj["title"]
        docs[key] = doc

    def get(url):
        body = listing if url == news.ISS else docs[url.split("/")[-1].split(".")[0]]
        if isinstance(body, Exception):
            raise body
        return json.dumps(body).encode()

    monkeypatch.setattr(news, "download", get)
    return docs


def test_read_only_scan_and_commit_individually(tmp_path, monkeypatch):
    notices(tmp_path, monkeypatch)
    before = (tmp_path / "news_study.sqlite").read_bytes()
    report = iss_review.run(tmp_path)
    assert (tmp_path / "news_study.sqlite").read_bytes() == before
    assert [r["id"] for r in report] == ["107384", "107401", "107449"]
    assert [r["codes"] for r in report] == [
        ["RU000A10DK80"],
        ["RU000A0ZYL89"],
        ["RU000A10DK80"],
    ]
    responses = iter(["107384", "", "107384"])

    def reply(prompt):
        assert (tmp_path / "ISS_REVIEW.json").exists()
        return next(responses)

    items = iss_review.run(tmp_path, confirm=reply)
    assert items[0]["status"] == "OPERATOR_CONFIRMED"
    assert len(news_monitor.review(tmp_path)) == 2
    assert len(list(tmp_path.glob("news_backup*"))) == 1
    assert len(iss_review.run(tmp_path)) == 2


def test_crash_after_commit_does_not_release_second_or_undo_first(
    tmp_path, monkeypatch
):
    notices(tmp_path, monkeypatch)

    def reply(prompt):
        if "107384" in prompt:
            return "107384"
        assert len(news_monitor.review(tmp_path)) == 2
        raise EOFError()

    with pytest.raises(EOFError):
        iss_review.run(tmp_path, confirm=reply)
    assert len(news_monitor.review(tmp_path)) == 2
    assert len(list(tmp_path.glob("news_backup*"))) == 1


@pytest.mark.parametrize("change", ["edit", "timeout", "preflight"])
def test_card_change_and_outage_fail_closed(tmp_path, monkeypatch, change):
    docs = notices(tmp_path, monkeypatch)
    if change == "preflight":
        docs["107401"] = TimeoutError()

    def reply(prompt):
        assert change != "preflight"
        if "107384" in prompt:
            docs["107384"] = (
                card("107384", FIRST + " Также акции Сбербанка.")
                if change == "edit"
                else TimeoutError()
            )
            return "107384"
        return ""

    report = iss_review.run(tmp_path, confirm=reply)
    assert len(news_monitor.review(tmp_path)) == 3
    assert not list(tmp_path.glob("news_backup*"))
    assert any(
        r["status"] in ("CARD_CHANGED", "RECHECK_FAILED", "UNAVAILABLE") for r in report
    )


def sample_market():
    dates = pd.bdate_range("2021-01-01", "2024-04-12")
    random = np.random.default_rng(146)
    names = [f"S{i:02d}" for i in range(20)]
    px = 100 * np.exp(
        random.normal(0.0001, 0.002, (len(dates), len(names))).cumsum(axis=0)
    )
    for i in range(150, len(dates) - 15, 54):
        px[i : i + 12] *= np.linspace(0.90, 0.82, 12)[:, None]
    bars = pd.MultiIndex.from_product(
        [dates, names], names=["market_date", "symbol"]
    ).to_frame(index=False)
    bars["open"] = bars["close"] = px.ravel()
    bars["low"] = bars.close * 0.999
    bars["high"] = bars.close * 1.001
    bars["value"] = 1e9
    fund = bars[bars.symbol == "S01"].copy()
    fund["symbol"] = "SBMM"
    fund["open"] = fund["close"] = fund["high"] = fund["low"] = 100.0
    return pd.concat([bars, fund], ignore_index=True)


def test_completed_training_no_lookahead_and_no_leverage():
    bars = sample_market()
    m, ref = lab.prepare(bars, config())
    decisions = lab.decisions(m, ref.to_numpy(), (38, 38))
    assert len(decisions) > 10
    assert all(b["t"] - a["t"] >= 25 for a, b in pairwise(decisions))
    cut = decisions[9]
    assert cut["matured_through"] < cut["date"] and cut["sample"] == 9
    with pytest.raises(ValueError, match="Unfinished"):
        lab.realised(m, cut["t"], lab.candidates(m)[cut["t"]], cut["t"] + 20)
    m.open[cut["t"] + 1 :] *= 4
    m.close[cut["t"] + 1 :] *= 0.1
    assert lab.decisions(m, ref.to_numpy(), (38, 38))[:10] == decisions[:10]
    weights = lab.allocations(config(), cut["baskets"]["liquid"])
    assert sum(weights.values()) == pytest.approx(0.93)
    assert len(weights) == 7 and weights["SBMM"] == pytest.approx(0.63)


def test_learning_thresholds():
    sample = [[0.04, 0.02, 0.011]] * 8
    for history, carry in [(sample[:7], 0.0), (sample, 0.05), (sample, np.nan)]:
        assert lab.learn(history, carry, (38, 38))[0] == lab.REFERENCE
    assert lab.learn(sample, 0.012, (38, 38))[0] == "liquid"
    assert lab.learn(sample, 0.012, (76, 76))[0] == lab.REFERENCE


def test_research_isolated_costs_and_lag():
    bars = sample_market()
    report, curves, trades = lab.evaluate(bars, config())
    assert not report["deployment_allowed"]
    assert curves["2024_delay_sbmm93"].dropna().iloc[0] == 1000000
    assert curves["2024_double_sbmm93"].iloc[-1] < curves["2024_base_sbmm93"].iloc[-1]
    assert (trades["signal"] < trades["fill"]).all()
    assert set(report["starts"]["2024-01-01"]["scenarios"]["base"]) == set(lab.ALL)
    with pytest.raises(ValueError):
        lab.evaluate(bars, {**config(), "mode": "REAL"})


def test_key_rate_strict_lag_stale_and_duplicate():
    dates = pd.bdate_range("2024-01-08", periods=3)
    text = "Ключевая ставка Банка России<tr><td>09.01.2024</td><td>20,00</td></tr><tr><td>08.01.2024</td><td>10,00</td></tr>"
    r = rate_lab.parse_cbr(text.encode())
    lag = rate_lab.lagged_rate(dates, r)
    assert np.isnan(lag.key_rate.iloc[0]) and list(lag.key_rate.iloc[1:]) == [
        10.0,
        20.0,
    ]
    assert rate_lab.lagged_rate(dates + pd.Timedelta(days=30), r).key_rate.isna().all()
    with pytest.raises(ValueError):
        rate_lab.lagged_rate(dates, pd.concat([r, r]))
    with pytest.raises(ValueError):
        rate_lab.parse_cbr(b"service error")


def test_macro_hikes_cuts_weak_trend_and_liquidity():
    dates = pd.bdate_range("2023-01-02", "2024-04-03")
    cl = pd.DataFrame(100.0, index=dates, columns=rate_lab.SYMBOLS)
    adv = cl * 1e7
    rates = pd.DataFrame({"date": dates, "key_rate": 10.0})
    rates.loc[rates.date >= "2023-12-05", "key_rate"] = 20.0
    rates.loc[rates.date >= "2024-01-31", "key_rate"] = 5.0
    plans, log = rate_lab.plans(cl, adv, rates, config())
    assert plans["rotation"].loc["2024-01-02", "TGLD"] == 0.1
    assert plans["confirmed"].loc["2024-01-02", "TGLD"] == 0
    assert plans["rotation"].loc["2024-02-01", "SBMX"] == 0.1
    assert all(d["rate_asof"] < d["date"] for d in log)
    adv.TGLD = 1
    other, _ = rate_lab.plans(cl, adv, rates, config())
    assert other["gold"].loc["2024-01-02", "SBMM"] == 0.93
    with pytest.raises(ValueError, match="key rate"):
        rate_lab.plans(cl, adv, rates.iloc[:50], config())


def test_locked_forecast_and_matured_score_survive_restarts(tmp_path):
    bars, events = market()
    events.attrs["archive_end"] = "2023-12-31"
    m = lab.portfolio.Market(bars)
    start = m.dates.searchsorted("2024-01-01") - 1 + 100

    def sliced(t):
        return lab.portfolio.Market(bars[bars.market_date <= m.dates[t]])

    snap = sliced(start)
    forecast = future.latest(snap, events)
    assert forecast and not future.latest(sliced(start + 1), events)

    def observe(t, forecast):
        now = (m.dates[t] + timedelta(days=1)).to_pydatetime().replace(tzinfo=news.MSK)
        return future.store(
            tmp_path,
            sliced(t),
            now,
            {
                "asof": str(m.dates[t].date()),
                "choice": "sbmm93",
                "deployment_allowed": False,
            },
            forecast,
        )

    assert observe(start, forecast)["pending"] == 1
    assert observe(start, {**forecast, "choice": "tampered"})["days"] == 1
    assert observe(start + 5, None)["pending"] == 1
    result = observe(start + 8, None)
    assert result["verified"] == len(forecast["symbols"]) and not result["pending"]
    with closing(sqlite3.connect(tmp_path / "forward_v0146.sqlite")) as db:
        record = json.loads(
            db.execute(
                "SELECT forecast FROM log WHERE forecast IS NOT NULL"
            ).fetchone()[0]
        )
        assert record["choice"] == forecast["choice"]
        score = json.loads(db.execute("SELECT result FROM scores").fetchone()[0])
        assert (
            score["entry"] > record["recorded"][:10]
            and score["outcome"] > score["entry"]
        )
    with pytest.raises(ValueError, match="rollback"):
        observe(start, None)
    assert not (tmp_path / "paper.sqlite").exists()


def test_failure_does_not_promote_or_change_engine(monkeypatch, tmp_path):
    monkeypatch.setattr(
        app, "refresh_strategies", lambda *_: {"deployment_allowed": False}
    )
    monkeypatch.setattr(app, "refresh_events", lambda *_: {"deployment_allowed": False})

    def fail(*_):
        raise OSError()

    monkeypatch.setattr(app, "record_study", fail)
    out = app.refresh_lab(1, tmp_path, config(), None)
    assert out["forward_v146"] == {"error": "OSError", "deployment_allowed": False}
    assert not list(tmp_path.iterdir())
