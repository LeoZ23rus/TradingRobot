"""Reproduce the reported Sunday session and maintain intraday fail-closed rules."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from Python.alpha_paper.clock import check_clock
from Python.alpha_paper.diagnose import describe, read_tick
from Python.alpha_paper.engine import Account, advance, initial
from Python.alpha_paper.model import config
from Python.alpha_paper.news import MSK
from Python.alpha_paper.reserve import ReserveSignals, reserve_config


def stamp(day=20, hour=21, minute=35):
    return int(datetime(2026, 12, day, hour, minute, tzinfo=MSK).timestamp())


def heartbeat(now, date="18.12.2026", time="21:35:00"):
    return {
        "connected": True,
        "at": now,
        "books": {},
        "index": 0.0,
        **check_clock(now, date, time),
    }


class ClockTests(unittest.TestCase):
    def setUp(self):
        self.c = config()
        self.s = initial(self.c["capital"])

    def test_sunday_date_diff_is_a_session_label(self):
        now = stamp()
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder)
            (f / "snapshot.txt").write_text(
                f"ALPHA_V0135;{now};1;18.12.2026;21:35:00;\nEND\n", encoding="ascii"
            )
            tick, problem = read_tick(f, now)
        self.assertIsNone(problem)
        info = describe(tick, now, self.c)
        self.assertTrue(info["connected"])
        self.assertEqual(info["skew_seconds"], 0)
        self.assertEqual(info["clock_error"], "TRADE_DATE_MISMATCH")
        self.assertEqual(info["link_status"], "OUTSIDE_MAIN_SESSION")
        self.assertFalse(advance(self.s, tick, None, None, self.c, now))
        self.assertEqual(self.s["reason"], "OUTSIDE_MAIN_SESSION")
        self.assertEqual(self.s["cash"], 1e6)

    def test_stale_heartbeat_never_hidden_on_sunday(self):
        advance(self.s, heartbeat(stamp()), None, None, self.c, stamp() + 60)
        self.assertEqual(self.s["reason"], "STALE_FEED")

    def test_clock_mismatch_during_main_session(self):
        now = stamp(21, 10, 5)
        for date, clock, reason in [
            ("18.12.2026", "10:05:00", "TRADE_DATE_MISMATCH"),
            ("21.12.2026", "10:04:49", "SERVER_TIME_MISMATCH"),
            ("", "", "QUIK_TIME_UNAVAILABLE"),
        ]:
            self.assertFalse(
                advance(self.s, heartbeat(now, date, clock), None, None, self.c, now)
            )
            self.assertEqual(self.s["reason"], reason)
            self.assertEqual(self.s["mode"], "EMERGENCY")
        self.assertFalse(self.s["orders"])

    def test_intraday_mismatch_prevents_reconcile(self):
        a = Account(":memory:", self.c)
        now = stamp(21, 11, 10)
        with self.assertRaises(ValueError):
            a.process(heartbeat(now), None, None, now, True)
        a.db.close()

    def test_late_snapshot_does_not_extend_session(self):
        now = stamp(21, 18, 35)
        tick = heartbeat(now - 2, "21.12.2026", "18:34:58")
        advance(self.s, tick, None, None, self.c, now)
        self.assertEqual(self.s["reason"], "OUTSIDE_MAIN_SESSION")

    def test_outside_session_no_repricing(self):
        self.s["positions"] = {"SBER": 10}
        self.s["cash"] -= 1000
        advance(self.s, heartbeat(stamp()), None, None, self.c, stamp())
        self.assertEqual(self.s["equity"], 1e6)
        self.assertEqual(self.s["reason"], "OUTSIDE_MAIN_SESSION")


class ReserveTests(unittest.TestCase):
    def setUp(self):
        self.c = reserve_config(config())

    def test_reserve_feed_is_mandatory(self):
        now = stamp(21, 11, 5)
        t = heartbeat(now, "21.12.2026", "11:05:00")
        t["books"]["SBER"] = {
            "at": now,
            "lot": 10,
            "bid": 100,
            "ask": 100.01,
            "bid_lots": 200,
            "ask_lots": 500,
        }
        s = initial(self.c["capital"])
        advance(s, t, {}, None, self.c, now)
        self.assertEqual(s["reason"], "NO_SBMM_BOOK")

    def test_signal_is_causal_and_limited(self):
        dates = pd.bdate_range("2023-01-01", periods=360)
        sample = []
        for j, sym in enumerate(self.c["symbols"][:18] + ["SBMM"]):
            for n, day in enumerate(dates):
                price = (
                    10 + n * 0.001
                    if sym == "SBMM"
                    else 100 + n * 0.13 + j + np.sin(n) * 1.1
                )
                sample.append(
                    (day, sym, price, price + 0.1, price - 0.1, price, 1e7, 1e8)
                )
        bars = pd.DataFrame(
            sample,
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
        a = ReserveSignals(bars, self.c)
        earlier = ReserveSignals(bars[bars.market_date <= dates[319]], self.c)
        np.testing.assert_allclose(a.weights[:320], earlier.weights)
        self.assertTrue((a.weights[:, :-1] > 0).any())
        self.assertLessEqual(a.weights[:, :-1].max(), 0.10)
        self.assertLessEqual(a.weights[:, :-1].sum(axis=1).max(), 0.600001)
        self.assertTrue(np.allclose(a.weights.sum(axis=1), 0.93))
        self.assertEqual(a.ranking().loc["SBMM", "weight"], a.weights[-1, -1])
        with self.assertRaises(ValueError):
            ReserveSignals(bars.iloc[:-1], self.c)

    def test_issuer_budget_enforced_on_each_partial(self):
        now = stamp(21, 11, 5)
        c = self.c
        c["max_exposure"] = 0.05
        s = initial(c["capital"])
        sig = {"asof": "2026-12-18", "defensive": False, "rows": {}}
        news = {
            "asof": now,
            "counts": {"ISS": 1, "CBR": 1, "CBR_PRESS": 1},
            "errors": {},
            "events": [],
        }
        for i in range(8):
            tick = heartbeat(now + i, "21.12.2026", f"11:05:0{i}")
            for sym in ["SBMM", "SBER", "MOEX"]:
                tick["books"][sym] = {
                    "at": now + i,
                    "bid": 100,
                    "ask": 100.01,
                    "bid_lots": 5000,
                    "ask_lots": 5000,
                    "lot": 1,
                }
                sig["rows"][sym] = {
                    "close": 100,
                    "atr14": 1,
                    "median_turnover": 1e9,
                    "weight": 0.1,
                }
            advance(s, tick, sig, news, c, now + i)
        equity = sum(s["positions"].get(x, 0) for x in ("SBER", "MOEX")) * 100
        self.assertGreater(equity, 0)
        self.assertLessEqual(equity, 50_000)
        self.assertGreater(s["positions"]["SBMM"], 0)
        self.assertGreater(s["cash"], 0)


class ShadowTests(unittest.TestCase):
    def test_shadow_liquidity_floor_is_scoped_and_ledger_persists(self):
        from Python.alpha_paper.forward import Comparisons

        now = stamp(21, 11, 5)
        c = reserve_config(config())
        sig = {
            "asof": "2026-12-18",
            "defensive": False,
            "rows": {
                sym: {"close": 100, "atr14": 1, "median_turnover": 4e6, "weight": 0.1}
                for sym in ("SBMM", "SBER")
            },
        }
        news = {
            "asof": now,
            "counts": {"ISS": 1, "CBR": 1, "CBR_PRESS": 1},
            "errors": {},
            "events": [],
        }
        with tempfile.TemporaryDirectory() as folder:
            shadow = Comparisons(Path(folder), c)
            for i in range(6):
                t = heartbeat(now + i, "21.12.2026", f"11:05:0{i}")
                t["books"] = {
                    sym: {
                        "at": now + i,
                        "bid": 100,
                        "ask": 100.01,
                        "bid_lots": 10000,
                        "ask_lots": 10000,
                        "lot": 1,
                    }
                    for sym in sig["rows"]
                }
                records = shadow.process(t, sig, news, now + i, False)
            self.assertFalse(records["passive"]["positions"])
            self.assertEqual(records["scaled_relative"]["positions"], {"SBMM": 199})
            self.assertEqual(records["scaled_passive"]["positions"], {"SBMM": 199})
            self.assertEqual(sig["rows"]["SBMM"]["weight"], 0.1)
            self.assertNotIn("_size_fund_only", c)
            for a in shadow.items.values():
                a.audit(a.read())
                a.db.close()
            again = Comparisons(Path(folder), c)
            self.assertEqual(
                again.items["scaled_relative"].read()["positions"], {"SBMM": 199}
            )
            for a in again.items.values():
                a.db.close()

    def test_driver_sunday_simulates_without_changing_cash(self):
        import json
        from unittest.mock import patch

        from Python.alpha_paper.__main__ import run

        now = stamp()
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / "snapshot.txt").write_text(
                f"ALPHA_V0135;{now};1;18.12.2026;21:35:00;\nEND\n", encoding="ascii"
            )
            with (
                patch(
                    "Python.alpha_paper.__main__.daily_input", return_value=(None, None)
                ),
                patch("Python.alpha_paper.__main__.time.time", return_value=now),
            ):
                run(folder=folder, once=True, offline=True, reserve=True)
            status = json.loads(
                (folder / "reserve_v0136" / "status.json").read_text(encoding="utf8")
            )
            self.assertEqual(status["reason"], "OUTSIDE_MAIN_SESSION")
            self.assertEqual(status["broker_orders"], 0)
            self.assertEqual(len(status["comparison"]), 3)
            self.assertTrue(
                all(v["cash"] == 1e6 for v in status["comparison"].values())
            )

    def test_quote_log_only_for_valid_snapshots(self):
        from Python.alpha_paper.forward import log_observation

        c = config()
        a = Account(":memory:", c)
        now = stamp(21, 11, 5)
        status = {
            k: None
            for k in (
                "model",
                "mode",
                "cash",
                "equity",
                "positions",
                "comparison",
                "d1",
                "vetoes",
            )
        }
        status["reason"] = "OK"
        for i in (0, 0, 1, 2, 3):
            t = heartbeat(now + i, "21.12.2026", f"11:05:0{i}")
            t["books"]["SBER"] = {
                "at": now + i,
                "bid": 100,
                "ask": 100.01,
                "bid_lots": 150,
                "ask_lots": 150,
                "lot": 1,
            }
            status["quik"] = describe(t, now + i, c)
            log_observation(a.db, t, status, now + i, i == 2, c)
        self.assertEqual(
            a.db.execute("SELECT COUNT(*) FROM observations").fetchone()[0], 2
        )
        a.db.close()
