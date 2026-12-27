"""Point-in-time grid, constrained execution and isolation regressions."""

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from Python.alpha_paper import grid_challenge as challenge
from Python.alpha_paper import grid_lab as lab
from Python.alpha_paper import grid_replay as simulator
from Python.alpha_paper import grid_shadow as shadow
from Python.alpha_paper import grid_signals as signals
from Python.alpha_paper.forward import Comparisons
from Python.alpha_paper.model import config
from Python.alpha_paper.news import MSK
from Python.alpha_paper.reserve import reserve_config
from Tests.test_paper import NOW, quote
from Tests.test_paper_v144 import sample


def panel(n=70):
    series = np.full((n, 2), 100.0)
    return SimpleNamespace(
        symbols=pd.Index(["A", "SBMM"]),
        dates=pd.bdate_range("2026-07-06", periods=n),
        open=series.copy(),
        close=series.copy(),
        mark=series.copy(),
        adv=series * 1e7,
        scale_break=series < 0,
        intraday_break=series < 0,
    )


def test_whole_grid_and_locked_spec():
    assert len(set(signals.SPECS)) == 8192
    assert (
        signals.label(challenge.CHALLENGER) == "mom63/turnover/carry/eligible/2/0.1/1"
    )
    assert signals.label(0) == "sbmm93"


def test_mature_no_future_price():
    m = panel()
    with pytest.raises(ValueError):
        signals.training_return(m, 0, [0], 21)
    m.open[22, 0] = 110
    assert signals.training_return(m, 0, [0], 22)[0] == pytest.approx(0.1)
    m.open[22, 0] = np.nan
    assert signals.training_return(m, 0, [0], 22)[0] == -0.4
    m.open[1, 0] = np.nan
    assert signals.training_return(m, 0, [0], 22)[0] == 0


def test_replay_costs_entry_and_exit_separate():
    m = panel()
    plans = {1: np.array([[0, 0.93]])}
    run = simulator.replay(m, plans, config(), 1, "base", limited=True)
    assert run.nav[0, 0] == 1e6 and run.nav[1, 0] == pytest.approx(1e6 - 760)
    assert run.fills[0] == 10
    assert all(
        abs(qty * px) <= 1e5 and execution > decision
        for _, _, decision, execution, _, qty, px, _ in run.receipts
    )
    assert run.nav[-1, 0] == pytest.approx(1e6 - run.paid[0] - run.exit_cost[0])
    late = simulator.replay(m, plans, config(), 1, "delay", limited=True)
    assert late.nav[1, 0] == 1e6 and late.nav[2, 0] == run.nav[1, 0]
    double = simulator.replay(m, plans, config(), 1, "double", limited=True)
    assert double.nav[1, 0] == pytest.approx(1e6 - 1520)
    with pytest.raises(ValueError):
        simulator.replay(m, {1: np.array([[0.5, 0.93]])}, config(), 1, "base")


def test_no_sale_when_halted_then_writeoff():
    m = panel()
    m.open[3:25, 0] = np.nan
    run = simulator.replay(
        m,
        {1: np.array([[0.1, 0]]), 3: np.zeros((1, 2))},
        config(),
        1,
        "base",
        limited=True,
    )
    assert run.stale_days[0] == 19 and run.fills[0] == 1 and run.writeoffs[0] == 1
    assert run.nav[-1, 0] == pytest.approx(1e6 - 999 * 100 * 1.0038)
    m = panel()
    m.scale_break[3, 0] = True
    m.open[3, 0] = 10000
    run = simulator.replay(m, {1: np.array([[0.1, 0]])}, config(), 1, "base")
    assert run.writeoffs[0] and run.nav[-1, 0] < 9e5


def test_adaptive_selector_ignores_later_windfall_and_abstains():
    paths = np.array(
        [
            [100, 100, 100, 100],
            [101, 102, 103, 100],
            [102, 104, 105, 92],
            [104, 110, 115, 9999],
        ],
        float,
    )
    runs = {name: SimpleNamespace(nav=paths.copy()) for name in simulator.SCENARIOS}
    plans = {0: np.array([[0], [1], [1], [2]])}
    specs = [("p",), ("q",), ("r",)]
    assert simulator.select(runs, 0, 2, plans, 0, 2, specs)[:2] == (2, [2])
    runs["double"].nav[2, 1:] = 100
    assert simulator.select(runs, 0, 2, plans, 0, 2, specs)[1] == [0]
    assert lab.unique_paths(plans).tolist() == [0, 1, 1, 2]


def market():
    c = config()
    c["symbols"] = c["symbols"][:16]
    rng = np.random.default_rng(148)
    dates = pd.bdate_range("2020-01-02", "2025-03-31")
    assets = []
    for symbol in [*c["symbols"], "SBMM"]:
        changes = (
            rng.normal(0.001, 0.009, len(dates))
            if symbol != "SBMM"
            else np.full(len(dates), 0.00025)
        )
        close = 100 * np.cumprod(1 + changes)
        op = close * 1.0001
        assets.append(
            pd.DataFrame(
                {
                    "market_date": dates,
                    "symbol": symbol,
                    "open": op,
                    "close": close,
                    "high": close * 1.001,
                    "low": close * 0.999,
                    "value": rng.uniform(2e8, 5e8, len(dates)),
                }
            )
        )
    events = pd.DataFrame(
        {
            "day": pd.to_datetime(["2023-12-01", "2025-03-03"]),
            "symbol": ["AFKS", "AFKS"],
            "bits": [128, 3],
        }
    )
    return pd.concat(assets, ignore_index=True), events, c


def test_prefix_invariance_shadow_identity_and_coverage():
    data, events, c = market()
    m, plans, training = signals.make_grid(data, events, c)
    cut = m.dates.get_loc("2025-03-03")
    after = data.market_date > m.dates[cut]
    data.loc[after, "close"] *= 0.9
    events.loc[1, "bits"] = 255  # Same-day headline is unavailable on this close.
    _, other, log = signals.make_grid(data, events, c)
    for t in plans:
        assert t <= cut and np.array_equal(other[t], plans[t])
        assert np.allclose(plans[t].sum(axis=1), 0.93)
    assert all(
        not r["trained_through"] or r["trained_through"] <= r["asof"] for r in training
    )
    assert log == training
    # Verify the online code without sharing the search implementation.
    for t in list(plans)[-5:]:
        w = plans[t][1603]
        at = data[data.market_date <= m.dates[t + 3]]
        live = shadow.monthly(at, reserve_config(c))
        assert set(live["symbols"]) == set(m.symbols[w > 0]) - {"SBMM"}
    with pytest.raises(ValueError):
        signals.make_grid(
            data[~((data.market_date == m.dates[cut]) & (data.symbol == "SBMM"))],
            events,
            c,
        )


def trial_data(i):
    tick, s, feed = sample(i)
    tick["books"].update(quote(NOW + i, depth=50000)["books"])
    s["rows"]["SBER"] = {**s["rows"]["SBMM"], "weight": 0.0}
    s["grid148"] = {"symbols": ["SBER"], "deployment_allowed": False, "asof": s["asof"]}
    return tick, s, feed


@pytest.mark.parametrize("blocked", [False, True])
def test_shadow_ledger_and_news_gate(tmp_path, blocked):
    group = Comparisons(tmp_path, reserve_config(config()), grid=True)
    for i in range(4):
        t, s, feed = trial_data(i)
        if blocked:
            feed["events"] = [
                {
                    "received": NOW,
                    "published": NOW,
                    "expires": NOW + 120,
                    "action": "BLOCK_ENTRY",
                    "risk_symbols": ["SBER"],
                    "system": False,
                }
            ]
        result = group.process(t, s, feed, NOW + i, False)
        assert group.process(t, s, feed, NOW + i, False) == result
    assert ("SBER" in result[shadow.TRIAL]["positions"]) == (not blocked)
    assert (
        "SBER" not in result[shadow.CONTROL]["positions"]
        and s["rows"]["SBER"]["weight"] == 0
    )
    assert "delta_rub" in result[shadow.TRIAL]
    assert all(a.audit(a.read()) >= 0 for a in group.items.values())
    result = group.process({"at": NOW + 4, "connected": False}, s, feed, NOW + 4, False)
    assert "delta_rub" not in result[shadow.TRIAL]
    for a in group.items.values():
        a.db.close()
    (tmp_path / (shadow.TRIAL + ".sqlite")).unlink()
    restarted = Comparisons(tmp_path, reserve_config(config()), grid=True)
    assert not restarted.grid_matched
    for a in restarted.items.values():
        a.db.close()


def test_live_handoff_and_immutable_record(tmp_path):
    seed = pd.DataFrame(
        {
            "symbol": "SBMM",
            "market_date": pd.bdate_range(end=challenge.CUT, periods=7),
            "close": 10,
        }
    )
    live = pd.concat(
        [seed, seed.tail(1).assign(market_date=challenge.CUT + timedelta(days=1))]
    )
    assert len(lab.join_fund(seed, live, live.market_date.max())) == 8
    with pytest.raises(ValueError):
        lab.join_fund(seed, live.assign(close=11), live.market_date.max())
    now = datetime(2026, 12, 28, 9, tzinfo=MSK)
    report = {
        "inputs": {},
        "deployment_allowed": False,
        "last_candidate": {},
        "locked_challenger": {},
        "through": "2026-12-25",
        "extension": {},
    }
    assert lab.log_first(tmp_path, report, now) == "RECORDED"
    assert lab.log_first(tmp_path, report, now) == "ALREADY_RECORDED"
    assert lab.log_first(tmp_path, report, now + timedelta(days=10)) == "STALE"
    with pytest.raises(ValueError):
        lab.log_first(tmp_path, report, now - timedelta(hours=1))


def test_post_archive_reference_and_lag():
    m = panel()
    prices = np.zeros((challenge.CHALLENGER + 1, 2))
    prices[:, 1] = 0.93
    final = {0: prices[:3]}
    ext, nav, trades = lab.post_archive(m, {0: prices}, final, config())
    assert ext["first_open"] == "2026-07-08" and ext["sessions"] == 68
    assert (nav.base_sbmm93 == nav.base_challenger).all()
    assert trades.execution.min() == pd.Timestamp("2026-07-08")
    assert ext["scenarios"]["base"]["challenger"]["edge_pp"] == 0
