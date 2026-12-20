"""News feed faults, interpretation, risk scope and as-of constraints."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from Python.alpha_paper import adaptive_lab, news, news_lab, news_monitor, tone
from Python.alpha_paper.engine import advance, initial
from Python.alpha_paper.events import classify
from Python.alpha_paper.model import config
from Tests.test_paper import NOW, data, quote

WHEN = datetime.fromtimestamp(NOW, news.MSK)


def item(title, body="", source="MANUAL"):
    return {
        "uid": "x",
        "story": "s",
        "source": source,
        "title": title,
        "published": NOW - 5,
        "received": NOW,
        "expires": NOW + 100,
        **classify(title, body, source),
    }


def feeds(title="Публикация данных", body="", age=0):
    return [
        (s, [("101", title, WHEN - timedelta(seconds=age), body)], None)
        for s in (*news.REQUIRED, "INTERFAX")
    ]


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Торги акциями Газпром нефти приостановлены", ["SIBN"]),
        ("Газпромбанк объявил о погашении облигаций", []),
        ("Банк России сохранил ключевую ставку", []),
        ("Сбербанк России опубликовал отчётность", ["SBER", "SBERP"]),
        ("Дивиденды по акциям $SBERP", ["SBERP"]),
        ("МТС Банк отчитался за квартал", []),
        ("OZON Фармацевтика объявила дивиденды", []),
        ("Московская биржа приостановила торги акциями Лензолото", []),
        ("Делистинг ПИК с Мосбиржи и СПБ Биржи", []),
        ("Т-банк разместил облигации", ["T"]),
        ("Норильский никель опубликовал отчётность", ["GMKN"]),
        ("Дивиденды по акциям Мосбиржи", ["MOEX"]),
        ("Акции $T и $X5 на Мосбирже", ["T", "X5"]),
    ],
)
def test_entity(title, expected):
    assert classify(title)["symbols"] == expected


@pytest.mark.parametrize(
    ("title", "field", "value"),
    [
        ("США ввели санкции против ВТБ", "system", True),
        ("США отменили санкции против ВТБ", "claim", "EASING"),
        ("США могут ввести санкции против ВТБ", "claim", "POSSIBLE"),
        ("США не будут вводить санкции против ВТБ", "system", False),
        ("Сбербанк опроверг остановку торгов", "claim", "DENIED"),
        ("Мосбиржа не приостанавливала торги акциями Сбербанка", "market_halt", False),
        ("Российским гандболисткам дали шанс после санкций ЕС", "system", False),
        ("Банк России оставил ключевую ставку без изменений", "system", True),
        ("Возможно, ЦБ РФ снизит ключевую ставку", "system", False),
        ("У Газпрома выручка выросла, чистая прибыль упала", "fundamentals", "MIXED"),
        ("Сбербанк не будет платить дивиденды", "fundamentals", "DETERIORATION"),
        (
            "ВТБ опубликовал отчётность, чистая прибыль выросла",
            "fundamentals",
            "IMPROVEMENT",
        ),
        ("Торги акциями Сбербанка приостановлены", "action", "BLOCK_INSTRUMENT"),
        ("ВТБ возобновил торги", "review", True),
        ("Дефолт по облигациям ВТБ", "action", "BLOCK_ENTRY"),
        ("Мосбиржа приостановила все торги", "market_halt", True),
        ("Приостановка торгов облигациями Сбербанка", "risk_symbols", []),
        ("Авария на объекте Роснефти", "action", "BLOCK_ENTRY"),
        ("Срыв расчётов по инструменту", "system", True),
        ("Неизвестный формат 123", "tone", "UNKNOWN"),
    ],
)
def test_interpret(title, field, value):
    assert classify(title)[field] == value


def test_html_and_equity_isin():
    r = classify(
        "О приостановке торгов ценными бумагами",
        "<p>ПАО Сбербанк России</p> <b>ISIN&nbsp; RU0009029557</b>",
        "ISS",
    )
    assert r["symbols"] == ["SBERP"] and r["halt_symbols"] == ["SBERP"]
    assert r["identified_isins"] == ["RU0009029557"]


def test_mixed_fund_and_bond_notice():
    r = classify(
        "О прекращении торгов ценными бумагами",
        "Сбербанк России, биржевые облигации. Инвестиционные паи ЗПИФ",
        "ISS",
    )
    assert not r["risk_symbols"] and not r["market_halt"]


def test_tone_does_not_open_or_cancel_halt(monkeypatch):
    from Python.alpha_paper import events

    monkeypatch.setattr(events, "infer", lambda text: {"tone": "POSITIVE"})
    assert classify("Приостановка торгов SBER")["action"] == "BLOCK_INSTRUMENT"
    assert classify("Сбербанк открыл офис")["action"] == "MONITOR"
    assert tone.infer("123")["tone"] == "UNKNOWN"


def test_corrections_and_repeats():
    a = news.combine(feeds("Решение", "ВТБ отменил дивиденды"), None, WHEN)
    b = news.combine(
        feeds("Решение", "ВТБ отменил дивиденды"), a, WHEN + timedelta(seconds=30)
    )
    assert b["events"] == a["events"] and b["stories"] == 1
    c = news.combine(
        feeds("Решение", "ВТБ объявил дивиденды"), b, WHEN + timedelta(seconds=35)
    )
    assert len(c["events"]) == 8 and c["stories"] == 1
    assert {e["received"] for e in c["events"]} == {NOW, NOW + 35}


def test_quarantine_future():
    a = news.combine(feeds(age=-60), None, WHEN)
    assert a["errors"]["ISS"] == "Future news" and not a["events"]


def test_expire_without_permit():
    a = news.combine(feeds("Новые санкции против ВТБ"), None, WHEN)
    assert news.effects(a, NOW)["market"]
    assert not news.effects(a, NOW + 86400)["market"]
    b = news.combine(feeds(age=86400 * 20), a, WHEN + timedelta(days=2))
    assert b["errors"]["ISS"] == "Stale feed" and not b["events"]


def test_media_quorum():
    a = news.combine([*feeds(), ("RBC", [], "timeout")], None, WHEN)
    assert a["warnings"] == {"RBC": "timeout"} and not a["errors"]
    b = news.combine(feeds()[:-1], None, WHEN)
    assert "MEDIA" in b["errors"]


def test_required_failure_and_return():
    a = news.combine([("ISS", [], "HTTP 503"), *feeds()[1:]], None, WHEN)
    assert a["errors"]["ISS"]
    assert not news.combine(feeds(), a, WHEN)["errors"]


def test_bad_cache(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text('{"events":[{}]}')
    previous = news.read_cache(p)
    a = news.combine(feeds(), previous, WHEN)
    assert "CACHE" in a["errors"]
    assert not news.combine(feeds(), a, WHEN)["errors"]


def test_fetch_iss_detail(monkeypatch):
    def get(url):
        if "/123." in url:
            cols = ["body", "id"]
            values = ["Акции. Торговый код SBER", 123]
        else:
            cols = ["id", "title", "published_at"]
            values = [123, "О приостановке торгов", datetime.now(news.MSK).isoformat()]
        return json.dumps({"sitenews": {"columns": cols, "data": [values]}}).encode()

    monkeypatch.setattr(news, "download", get)
    name, items, err = news.fetch(("ISS", news.ISS))
    assert name == "ISS" and not err
    assert classify(items[0][1], items[0][3], "ISS")["halt_symbols"] == ["SBER"]


def test_iss_detail_failure_visible(monkeypatch):
    doc = json.dumps(
        {
            "sitenews": {
                "columns": ["id", "title", "published_at"],
                "data": [
                    [1, "Приостановка торгов", datetime.now(news.MSK).isoformat()]
                ],
            }
        }
    )
    monkeypatch.setattr(news, "download", lambda url: doc.encode())
    _, items, err = news.fetch(("ISS", news.ISS))
    assert items and err


def test_atom():
    doc = "<feed xmlns='urn:atom'><entry><id>1</id><title>Сообщение</title><published>2026-01-03T11:00:00Z</published><summary>Чистая прибыль Газпрома выросла</summary></entry></feed>"
    _, title, _, body = next(news.rss_items(doc.encode()))
    assert classify(title, body)["risk_symbols"] == ["GAZP"]


@pytest.mark.parametrize(
    "doc",
    [
        b"<!DOCTYPE xml><root/>",
        b"<rss><item><title>X</title></item></rss>",
        b"<rss><item><title>X</title><pubDate>2026-01-01</pubDate></item></rss>",
    ],
)
def test_bad_rss(doc):
    with pytest.raises(ValueError):
        list(news.rss_items(doc))


def test_halt_restart_and_review(tmp_path):
    a = news.combine(feeds("Приостановка торгов акциями SBER")[:1], None, WHEN)
    uid = a["events"][0]["uid"]
    news_monitor.reconcile_halts(tmp_path, a)
    b = news.combine(feeds("Возобновление торгов SBER"), None, WHEN + timedelta(days=3))
    news_monitor.reconcile_halts(tmp_path, b)
    assert news.effects(b, NOW + 86400 * 3)["halted"] == ["SBER"]
    with pytest.raises(ValueError):
        news_monitor.review(tmp_path, uid, None)
    assert not news_monitor.review(tmp_path, uid, "Биржа подтвердила 07.12.2026")
    assert not news_monitor.reconcile_halts(tmp_path, a)["events"]


def test_local_event_does_not_stop_unrelated_trade():
    c = config()
    s = initial(c["capital"])
    sig, n = data()
    n["events"] = [
        item("Отчётность ВТБ"),
        item("Неизвестная компания объявила дивиденды"),
    ]
    for i in range(4):
        advance(s, quote(NOW + i), sig, n, c, NOW + i)
    assert s["positions"]["SBER"] == 200


def test_cancel_pending_on_issuer_event():
    c = config()
    s = initial(c["capital"])
    sig, n = data()
    for i in range(3):
        advance(s, quote(NOW + i), sig, n, c, NOW + i)
    n["events"] = [item("Сбербанк объявил дивиденды")]
    advance(s, quote(NOW + 3), sig, n, c, NOW + 3)
    assert not s["positions"] and s["vetoes"]["SBER"] == "ISSUER_EVENT"
    assert next(iter(s["orders"].values()))["status"] == "CANCELLED"


@pytest.mark.parametrize(
    ("headline", "exited"),
    [
        ("Сбербанк объявил дивиденды", True),
        ("Мосбиржа приостановила торги акциями SBER", False),
        ("Мосбиржа приостановила все торги", False),
    ],
)
def test_reduce_only_and_halt(headline, exited):
    c = config()
    s = initial(c["capital"])
    sig, n = data()
    for i in range(8):
        advance(s, quote(NOW + i), sig, n, c, NOW + i)
    before = s["positions"]["SBER"]
    n["events"] = [item(headline)]
    s["drawdown_stop"] = True
    for i in range(8, 15):
        advance(s, quote(NOW + i), sig, n, c, NOW + i)
    assert (s["positions"].get("SBER", 0) < before) == exited


def test_learn_only_after_receipt_and_maturity(tmp_path):
    a = news.combine(feeds("Сбербанк объявил дивиденды", age=80000), None, WHEN)
    news_monitor.observe(tmp_path, a, config())
    news_monitor.observe(tmp_path, a, config())
    dates = pd.bdate_range("2026-12-04", periods=7)
    bars = pd.DataFrame(
        {
            "market_date": dates,
            "open": [1, 1, 100, 100, 100, 100, 100],
            "close": [1, 100, 100, 100, 100, 100, 110],
            "symbol": "SBER",
        }
    )
    r = news_monitor.evaluate(tmp_path, bars, dates[-1])
    assert r["pending"] == 2 and r["matured"] == 0
    r = news_monitor.evaluate(tmp_path, bars, dates[-1] + pd.Timedelta(days=1))
    assert r["invalid"] == 1 and r["matured"] == 1
    assert 9 < r["action"]["BLOCK_ENTRY"]["average_net_pct"] < 10


def test_no_same_date_signal():
    m = SimpleNamespace(
        symbols=["SBER"],
        dates=pd.bdate_range("2026-12-04", periods=3),
        eligible=np.ones((3, 1), bool),
    )
    frame = pd.DataFrame(
        [
            {
                "date": "2026-12-04",
                "risk_symbols": "SBER",
                "symbols": "SBER",
                "tone": "NEGATIVE",
                "action": "BLOCK_ENTRY",
            }
        ]
    )
    result = news_lab.masks(m, frame)
    assert result["issuer"].ravel().tolist() == [False, True, False]


def test_future_price_change_does_not_move_earlier_fit():
    rng = np.random.default_rng(42)
    shape = (940, 18)
    m = SimpleNamespace(
        symbols=range(18),
        dates=pd.bdate_range("2010-01-01", periods=shape[0]),
        eligible=np.ones(shape, bool),
        close=100 + rng.random(shape),
        open=100 + rng.random(shape),
        up=np.ones(shape, bool),
        ranks={k: rng.random(shape) for k in adaptive_lab.portfolio.FACTORS},
    )
    _, a, log = adaptive_lab.targets(m, m.dates[820])
    m.open[820:] *= 2
    m.close[820:] *= 0.5
    _, b, other = adaptive_lab.targets(m, m.dates[820])
    assert log[0] == other[0]
    for k in a:
        assert np.array_equal(a[k][819], b[k][819])


@pytest.mark.parametrize(
    ("title", "field", "value"),
    [
        ("Роснефтегаз перечислил дивиденды в бюджет", "symbols", []),
        ("США отказались отменять санкции против российской нефти", "claim", "DENIED"),
        ("Возможность снятия санкций обсуждается", "claim", "POSSIBLE"),
        ("Швеция ввела санкции против члена ЕС из-за России", "system", False),
        ("Отмена санкций против ВТБ", "claim", "EASING"),
        ("Мосбиржа прекратит торги облигациями Сбербанка", "halt_symbols", []),
        (
            "Торги акциями Сбербанка приостановлены из-за новых санкций против России",
            "halt_symbols",
            ["SBER", "SBERP"],
        ),
    ],
)
def test_reviewed_edges(title, field, value):
    assert classify(title)[field] == value


def test_research_refresh_is_isolated(tmp_path):
    rng = np.random.default_rng(123)
    dates = pd.bdate_range("2009-01-01", "2014-06-30")
    bars = pd.MultiIndex.from_product(
        [dates, [f"S{i}" for i in range(18)]], names=["market_date", "symbol"]
    ).to_frame(index=False)
    bars["open"] = bars["close"] = 100 + rng.random(len(bars))
    bars["low"] = 99
    bars["high"] = 102
    bars["value"] = 1e8
    adaptive_lab.update_challenger(bars, tmp_path)
    f = tmp_path / "ridge_research.json"
    doc = json.loads(f.read_text())
    assert doc["deployment_allowed"] is False
    assert (
        doc["previous"]["asof"]
        < doc["fit"]["asof"]
        <= doc["asof"]
        <= doc["history_end"]
    )
    assert sum(doc["research_weights"].values()) <= 0.60001
    assert list(tmp_path.iterdir()) == [f]
    before = f.stat().st_mtime_ns
    adaptive_lab.update_challenger(bars, tmp_path)
    assert before == f.stat().st_mtime_ns


def test_separate_ridge_signals_and_validation(tmp_path):
    from Python.alpha_paper.forward import Comparisons, ridge_shadow
    from Python.alpha_paper.reserve import reserve_config

    a = Comparisons(tmp_path, reserve_config(config()), True)
    base, n = data()
    base["rows"]["SBMM"] = {**base["rows"]["SBER"], "weight": 0.85}
    assert ridge_shadow(base) is None
    base["challenger"] = {
        "asof": "2026-11-25",
        "history_end": base["asof"],
        "research_weights": {"SBER": 0.05},
        "deployment_allowed": False,
    }
    v = ridge_shadow(base)
    assert v["rows"]["SBMM"]["weight"] == pytest.approx(0.88)
    assert base["rows"]["SBMM"]["weight"] == 0.85
    q = quote()
    q["books"]["SBMM"] = dict(q["books"]["SBER"])
    for i in range(5):
        q["at"] = NOW + i
        for b in q["books"].values():
            b["at"] = NOW + i
        state = a.process(q, base, n, NOW + i, False)
    assert len(state) == 4
    assert state["scaled_ridge_v137"]["positions"]["SBER"] > 0
    assert "SBER" not in state["scaled_passive"]["positions"]
    base["challenger"]["research_weights"]["SBER"] = 0.9
    assert ridge_shadow(base) is None


def test_missing_research_cannot_reuse_old_targets():
    from Python.alpha_paper.forward import ridge_shadow

    base, _ = data()
    base["challenger"] = {
        "asof": "2026-11-25",
        "history_end": "2026-12-01",
        "research_weights": {"SBER": 0.05},
        "deployment_allowed": False,
    }
    assert ridge_shadow(base) is None
