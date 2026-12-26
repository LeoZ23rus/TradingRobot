"""Screen regression, event-time alignment, isolation and learning tests."""

import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from Python.alpha_paper import cash_lab as cash
from Python.alpha_paper import event_features as features
from Python.alpha_paper import event_lab as lab
from Python.alpha_paper import iss_review as review
from Python.alpha_paper import news, news_monitor
from Python.alpha_paper.model import config
from Tests.test_paper_v144 import TEXT, TITLE, URL, card, download, legacy, page

CONTACT = (
    " В календаре (см. Торговый календарь - Московская Биржа | Рынки ). "
    "Контактная информация для СМИ +7 (495) 363-3232 PR@moex.com "
    "Контактная информация для клиентов +7 (495) 232-3363 Форма обратной связи"
)
MORTGAGE = (
    "В соответствии с Правилами листинга приостановить торги ценными бумагами. "
    'Наименование эмитента/организации акционерное общество "ДОМ.РФ Ипотечный агент" '
    "Наименование ценной бумаги неконвертируемые документарные процентные жилищные облигации "
    "с ипотечным покрытием на предъявителя с обязательным централизованным хранением "
    "Идентификационный/Регистрационный номер выпуска 4-03-00307-R-002P от 11.12.2017 "
    "Торговый код RU000A0ZYL89 ISIN код RU000A0ZYL89 Раздел Списка Первый уровень "
    "Основание принятия решения полное погашение номинала облигаций эмитентом."
    + CONTACT
)
DELIST = "Об исключении ценных бумаг из Списка ценных бумаг, допущенных к торгам, и о прекращении торгов ценными бумагами"
LEASING = (
    '1. Исключить с торгового дня 24.12.2026 Наименование эмитента/организации Общество с ограниченной ответственностью "СОБИ-ЛИЗИНГ" '
    "Наименование ценной бумаги Биржевые облигации процентные неконвертируемые бездокументарные серии 001Р-08 "
    "Идентификационный/Регистрационный номер выпуска 4B02-08-00632-R-001P от 27.10.2025 "
    "Торговый код RU000A10DK80 ISIN код RU000A10DK80 Раздел Списка Третий уровень "
    "Сектор / Сегмент Сектор компаний повышенного инвестиционного риска "
    "Основание принятия решения Снятие с обслуживания ценных бумаг Расчетным депозитарием "
    "2. Прекратить с торгового дня 24.12.2026 торги в ПАО Московская Биржа ценными бумагами, указанными в пункте 1."
    + CONTACT
)


@pytest.mark.parametrize(
    ("title", "body", "code"),
    [
        (TITLE, MORTGAGE, "RU000A0ZYL89"),
        (DELIST, LEASING, "RU000A10DK80"),
        (TITLE, TEXT + CONTACT, "RU000A107TB7"),
    ],
)
def test_examples_with_contact_footer(title, body, code):
    assert review.review_scope(title, body) == ([code], None)
    assert review.valid_isin(code)
    altered = code[:-1] + str((int(code[-1]) + 1) % 10)
    assert review.review_scope(title, body.replace(code, altered)) == ([], "ISIN")


@pytest.mark.parametrize(
    "extra",
    [
        " Приостановить торги паями SBMM.",
        " Торги остановлены на всех рынках",
        " T",
        " MOEX",
        " Паи фонда облигаций",
        " Торги акциями SBER остановлены",
        " Торговый код RU000A10DK80",
        " Наименование ценной бумаги неконвертируемые акции",
    ],
)
def test_footer_must_never_truncate_operative_scope(extra):
    assert not review.bond_codes(TITLE, MORTGAGE + extra)
    assert not review.bond_codes(
        TITLE,
        MORTGAGE.replace(
            "Контактная информация для СМИ", extra + " Контактная информация для СМИ"
        ),
    )


def test_multiple_issues_and_reg_number_not_ticker():
    assert review.bond_codes(TITLE, TEXT + MORTGAGE) == ["RU000A107TB7", "RU000A0ZYL89"]
    assert review.bond_codes(
        TITLE, MORTGAGE.replace("4-03-00307-R-002P", "4B02-06-00005-T-001P")
    ) == ["RU000A0ZYL89"]
    assert not review.bond_codes(
        TITLE, MORTGAGE.replace("жилищные облигации", "паи фонда облигаций")
    )


def test_verified_issue_not_cleared_without_operator_and_never_clears_sibling(
    tmp_path, monkeypatch
):
    old = legacy(tmp_path)
    legacy(tmp_path, "14")
    download(monkeypatch, {news.ISS: page(), URL: card(body=MORTGAGE)})
    report = review.run(tmp_path, confirm=lambda _: "")
    assert {r["status"] for r in report} == {"NOT_FOUND", "AWAITING_REVIEW"}
    assert len(news_monitor.review(tmp_path)) == 2
    review.run(tmp_path, confirm=lambda _: "12")
    current = news_monitor.reconcile_halts(tmp_path, {"events": [old]})
    assert (
        len(current["events"]) == 1
        and news.effects(current, old["received"] + 1)["market_halt"]
    )


def test_archive_dates_flags_and_dedup(tmp_path):
    file = tmp_path / "daily.csv"
    newsday = date(2024, 5, 6)
    stats = features.prepare(
        [
            (newsday, "smartlab_signals", "Сбербанк отчитался"),
            (newsday, "a", "Сбербанк объявил дивиденды"),
            (newsday, "b", "Сбербанк объявил дивиденды"),
            (newsday, "a", "У Сбербанка выросла выручка"),
            (newsday, "b", "Сбербанк и Газпром договорились"),
            (newsday, "c", "Сбербанк выпустил облигации"),
            (newsday, "d", "Банк России сохранил ставку"),
        ],
        file,
    )
    assert stats["raw"] == 7 and stats["kept"] == 2 and stats["symbol_days"] == 1
    frame, _ = lab.read_features(file)
    assert frame.symbol.tolist() == ["SBER"]
    flags = {v for n, v in enumerate(features.FIELDS) if frame.bits.iloc[0] & (1 << n)}
    assert {"report", "corporate", "dividend", "growth"} <= flags


def test_journal_uses_first_receipt_without_refitting_tone(tmp_path, monkeypatch):
    when = datetime(2026, 12, 25, 16, tzinfo=news.MSK)
    feed = news.combine(
        [
            (
                "RBC",
                [("a", "Сбербанк объявил дивиденды", when - timedelta(hours=20), "")],
                None,
            )
        ],
        None,
        when,
    )
    for _ in range(2):
        news_monitor.observe(tmp_path, feed, config())
    f = tmp_path / "file.csv"
    f.write_text("day,symbol,bits\n2024-01-01,SBER,0\n")
    rows, count = lab.read_features(f, tmp_path)
    assert count == 1 and rows.day.iloc[-1] == pd.Timestamp("2026-12-25")
    with closing(sqlite3.connect(tmp_path / "news_study.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM features_v145").fetchone() == (1,)
    assert features.encode("Новые санкции против Сбербанка", "FINAM")[1] & 1


def market():
    days = pd.bdate_range("2021-01-01", "2024-09-30")
    names = sorted(features.TICKERS)[:22]
    rnd = np.random.default_rng(145)
    shape = (len(days), len(names))
    close = np.exp(rnd.normal(0.0005, 0.009, shape).cumsum(axis=0)) * 100
    df = pd.MultiIndex.from_product(
        [days, names], names=["market_date", "symbol"]
    ).to_frame(index=False)
    df["open"] = df["close"] = close.ravel()
    df["low"] = df.close * 0.995
    df["high"] = df.close * 1.005
    df["value"] = 1e9
    events = df.loc[df.market_date.dt.weekday == 4, ["market_date", "symbol"]].rename(
        columns={"market_date": "day"}
    )
    events["bits"] = rnd.integers(0, 1 << len(features.FIELDS), size=len(events))
    return df, events


def test_weekend_time_and_first_tradable_bar():
    bars, events = market()
    m = lab.portfolio.Market(bars)
    e = events.iloc[:1].copy()
    e["day"] = pd.Timestamp("2024-03-16")
    tape = lab.timeline(m, e)
    pos = m.dates.get_loc("2024-03-18")
    assert not tape[:pos].any() and tape[pos].any()
    assert lab.design(m, pos + 4, tape)[0].size == 1
    assert lab.design(m, pos + 5, tape)[0].size == 0
    with pytest.raises(ValueError):
        lab.outcome(m, pos, np.array([0]), pos + 5)


def test_predictions_prefix_invariant_and_outcome_embargo():
    bars, events = market()
    m = lab.portfolio.Market(bars)
    decisions, scores = lab.walk(m, events)
    assert scores
    cutoff = sorted(decisions)[-9]
    old = decisions[cutoff]
    assert old["trained_through"] <= str(m.dates[cutoff].date())
    assert old["n"] >= 200
    m.open[cutoff + 1 :] *= 2
    events.loc[events.day >= m.dates[cutoff], "bits"] = 0
    again, _ = lab.walk(m, events)
    for t, d in decisions.items():
        if t > cutoff:
            continue
        assert d["choice"] == again[t]["choice"]
        for k in d["pred"]:
            np.testing.assert_array_equal(d["pred"][k], again[t]["pred"][k])


def test_selector_must_beat_null_and_respect_news():
    same = dict.fromkeys((*lab.RULES, lab.ZERO), 1)
    assert lab.choose([same] * 26) == lab.ZERO
    better = {**same, "events": 0.2}
    assert lab.choose([better] * 11) == lab.ZERO
    assert lab.choose([better] * 12) == "events"
    d = {
        "ids": np.arange(6),
        "choice": "zero",
        "broad": True,
        "risk": np.array([True] + [False] * 5),
        "pred": {"events": np.array([9, 0.08, 0.07, 0.06, 0.05, 0.03])},
    }
    assert lab.targets(d, "events", 0.01, 0.04, []) == [1, 2, 3]
    assert not lab.targets(d, "selector", 0, 0, [])
    d["broad"] = False
    assert not lab.targets(d, "events", 0, 0, [])


def test_refresh_isolation_and_degradation(tmp_path):
    bars, events = market()
    fund = bars[bars.symbol == bars.symbol.iloc[0]].copy()
    fund["symbol"] = "SBMM"
    full = pd.concat([bars, fund])
    file = tmp_path / "test.csv"
    events.to_csv(file, index=False)
    old = config()
    end = bars.market_date.max().date()
    with pytest.raises(ValueError):
        lab.refresh(full, tmp_path, old, end, file)
    state = lab.refresh(full, tmp_path, old, end + timedelta(days=1), file)
    assert state["deployment_allowed"] is False and old == config()
    assert {p.name for p in tmp_path.iterdir()} == {"test.csv", "event_lab_v0145.json"}
    report = json.loads((tmp_path / "event_lab_v0145.json").read_text())
    assert report["predictions"]["observations"] > 0
    assert report["deployment_allowed"] is False
    assert report["scenarios"]["base"]["sbmm93"]["equity_decisions"] == 0
    assert lab.prediction_summary([])["state"] == "INSUFFICIENT_DATA"
    with pytest.raises(ValueError, match="Missing fund sessions"):
        lab.evaluate(
            full[
                ~(
                    (full.symbol == "SBMM")
                    & (full.market_date == pd.Timestamp("2024-05-06"))
                )
            ],
            events,
            old,
        )


def money_funds():
    dates = pd.bdate_range("2023-01-03", "2024-03-29")
    df = pd.MultiIndex.from_product(
        [dates, cash.SLEEVE], names=["market_date", "symbol"]
    ).to_frame(index=False)
    df["open"] = df["close"] = 100.0
    df["value"] = 1e9
    return df


def test_cash_universe_gaps_and_no_deployment():
    bars = money_funds()
    with pytest.raises(ValueError, match="Incomplete"):
        cash.prepare(bars.drop(index=125))
    with pytest.raises(ValueError, match="Missing or extra"):
        cash.prepare(bars[bars.symbol != "SBMM"])
    with pytest.raises(ValueError, match="PAPER only"):
        cash.evaluate(bars, {**config(), "mode": "LIVE"})
    c = config()
    report, nav, windows = cash.evaluate(bars, c)
    assert report["deployment_allowed"] is False and windows.empty
    assert report["after_archive"] is None
    assert nav["base_SBMM"].iloc[0] == pytest.approx(c["capital"] - 2 * 38 * 10)
    assert nav["delay_SBMM"].iloc[0] == c["capital"]
    assert nav["delay_SBMM"].iloc[1] == nav["base_SBMM"].iloc[0]
    assert nav["double_SBMM"].iloc[-1] < nav["base_SBMM"].iloc[-1]
    assert nav["base_shared_limit"].iloc[0] >= nav["base_SBMM"].iloc[0]
    assert (nav <= c["capital"]).all().all()


def test_cash_momentum_liquidity_hurdle_and_unchanged_prefix():
    _, cl, adv = cash.prepare(money_funds())
    start = cl.index.searchsorted("2024")
    cl.loc["2024-01-01":, "LQDT"] = 100.1
    cl.loc["2024-01-01":, "AKMM"] = 110.0
    adv.loc["2024-01-01":, "AKMM"] = 1
    original, _ = cash.plan(cl, adv, start, config())
    assert (original.loc["2024":, "SBMM"] == 0.93).all()
    cl.loc["2024-02-01":, "LQDT"] = 102.0
    actual, _ = cash.plan(cl, adv, start, config())
    pd.testing.assert_frame_equal(
        original.loc[:"2024-01-31"], actual.loc[:"2024-01-31"]
    )
    assert (actual.loc["2024-02-01":, "LQDT"] == 0.93).all()


def test_cash_later_start_and_rolling_windows():
    bars = money_funds()
    part = bars[bars.market_date.dt.year == 2023].copy()
    part["market_date"] += pd.Timedelta(days=364 * 3)
    bars = pd.concat([bars, part])
    report, _, windows = cash.evaluate(bars, config())
    assert report["after_archive"]["from"] == "2026-07-08"
    assert not windows.empty and set(windows.rule) == set(cash.RULES)
    assert (windows.edge_pp[windows.rule == "SBMM"] == 0).all()


def test_future_local_predictions_isolated():
    df, events = market()
    f = df[df.symbol == df.symbol.iloc[0]].copy()
    f["symbol"] = "SBMM"
    bars = pd.concat([df, f])
    events.attrs["archive_end"] = "2024-06-01"
    report, _, _ = lab.evaluate(bars, events, config())
    later = report["post_archive_predictions"]
    assert 0 < later["observations"] < report["predictions"]["observations"]
    assert later["first"] > "2024-06-07"


def test_missing_seed_cannot_enable_or_interrupt_paper(monkeypatch, tmp_path):
    from Python.alpha_paper import __main__ as app

    monkeypatch.setattr(
        app, "refresh_strategies", lambda *_: {"deployment_allowed": False}
    )

    def missing(*_):
        raise FileNotFoundError()

    monkeypatch.setattr(app, "refresh_events", missing)
    result = app.refresh_lab(None, tmp_path, config(), date(2026, 12, 26))
    assert result == {
        "deployment_allowed": False,
        "events": {"error": "FileNotFoundError", "deployment_allowed": False},
    }
