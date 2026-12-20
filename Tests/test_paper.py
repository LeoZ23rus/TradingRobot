import io
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from Python.alpha_paper.audit import inspect
from Python.alpha_paper.engine import Account, advance, initial
from Python.alpha_paper.feeds import candles, snapshot
from Python.alpha_paper.model import Signals, config, portfolio, wilders
from Python.alpha_paper.news import MSK, TICKERS, classify, parse_iss
from Python.alpha_paper.replay import replay
from Python.alpha_paper.review import review

NOW = int(datetime(2026, 12, 4, 11, tzinfo=MSK).timestamp())


def quote(at=None, depth=100):
    at = at or NOW
    return {
        "at": at,
        "connected": True,
        "index": 0,
        "books": {
            "SBER": {
                "bid": 99.95,
                "ask": 100.05,
                "lot": 10,
                "bid_lots": depth,
                "ask_lots": depth,
                "at": at,
            }
        },
    }


def data():
    s = {
        "asof": "2026-12-03",
        "defensive": False,
        "rows": {
            "SBER": {"weight": 0.08, "close": 100, "median_turnover": 1e8, "atr14": 2}
        },
    }
    n = {
        "asof": NOW,
        "events": [],
        "counts": {"ISS": 1, "CBR": 1, "CBR_PRESS": 1},
        "errors": {},
    }
    return s, n


class RiskTests(unittest.TestCase):
    def setUp(self):
        self.c = config()
        self.s = initial(self.c["capital"])
        self.signals, self.news = data()

    def step(self, i, **overrides):
        t = quote(NOW + i)
        t.update(overrides)
        return advance(self.s, t, self.signals, self.news, self.c, NOW + i)

    def test_startup_delay_fill_and_duplicate(self):
        self.step(0)
        self.assertEqual(self.s["mode"], "CAUTION")
        self.step(1)
        self.step(2)
        self.assertEqual(self.s["mode"], "NORMAL")
        self.assertFalse(self.s["positions"])
        self.assertEqual(len(self.step(3)), 1)
        self.assertEqual(self.s["positions"]["SBER"], 200)
        self.assertEqual(self.step(3), [])
        self.assertEqual(self.step(2), [])
        self.assertEqual(self.s["cash"], 1e6 - 200 * 100.05 * 1.0035)
        self.assertEqual(len(self.s["orders"]), 1)
        self.step(4, books=quote(NOW + 3)["books"])
        self.assertEqual(self.s["positions"]["SBER"], 200)

    def test_reduced_target_caps_partial_fill(self):
        for i in range(4):
            self.step(i)
        self.assertEqual(self.s["positions"]["SBER"], 200)
        self.signals["rows"]["SBER"]["weight"] = 0.0255
        self.step(4)
        self.assertEqual(self.s["positions"]["SBER"], 250)
        self.step(5)
        self.assertEqual(next(iter(self.s["orders"].values()))["status"], "CANCELLED")

    def test_stale_news_cancels_pending(self):
        self.news["asof"] = NOW - self.c["news_ttl_seconds"] + 2
        for i in range(4):
            self.step(i)
        self.assertEqual(self.s["reason"], "NEWS_UNAVAILABLE")
        self.assertFalse(self.s["positions"])
        self.assertEqual(next(iter(self.s["orders"].values()))["status"], "CANCELLED")

    def test_order_expiration_no_repeat(self):
        for i in range(3):
            self.step(i)
        for i in range(3, 35):
            self.step(i, books=quote(NOW + i, depth=1)["books"])
        self.assertEqual(len(self.s["orders"]), 1)
        self.assertEqual(next(iter(self.s["orders"].values()))["status"], "EXPIRED")
        self.assertEqual(self.s["cash"], 1e6)

    def test_news_unknown_then_risk(self):
        self.news["errors"]["ISS"] = "HTTP 503"
        self.step(0)
        self.assertEqual(self.s["mode"], "UNKNOWN")
        self.news["errors"].clear()
        self.news["events"] = [
            {
                "system": True,
                "review": False,
                "published": NOW,
                "received": NOW + 2,
                "expires": NOW + 7,
            }
        ]
        self.step(1)
        self.assertEqual(self.s["reason"], "RECOVERY")
        self.step(2)
        self.assertEqual(self.s["mode"], "CAUTION")
        self.step(7)
        self.assertEqual(self.s["reason"], "RECOVERY")

    def test_stale_and_index(self):
        self.step(21, at=NOW)
        self.assertEqual(self.s["mode"], "EMERGENCY")
        self.step(22, index=None)
        self.assertEqual(self.s["mode"], "UNKNOWN")
        self.step(23, index=-0.04)
        self.assertEqual(self.s["mode"], "CAUTION")
        self.step(24, index=-0.10)
        self.assertEqual(self.s["mode"], "EMERGENCY")

    def test_gaps_spread_liquidity(self):
        for i in range(3):
            b = quote(NOW + i)["books"]
            b["SBER"]["bid"] = 90
            self.step(i, books=b)
        self.assertEqual(self.s["vetoes"]["SBER"], "SPREAD")
        self.signals["rows"]["SBER"]["close"] = 120
        self.step(3)
        self.assertEqual(self.s["vetoes"]["SBER"], "GAP")
        self.signals["rows"]["SBER"].update(close=100, median_turnover=1000)
        self.step(4)
        self.assertEqual(self.s["vetoes"]["SBER"], "LOW_TURNOVER")
        self.assertFalse(self.s["orders"])

    def test_stale_data_or_incomplete_session(self):
        for day in ("2026-12-01", "2026-12-04", "2026-12-07"):
            self.signals["asof"] = day
            self.s["last"] = 0
            self.step(1)
            self.assertEqual(self.s["mode"], "UNKNOWN")

    def test_lost_connection_and_explicit_audit(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "x.sqlite"
            a = Account(db, self.c)
            for i in range(4):
                a.process(quote(NOW + i), self.signals, self.news, NOW + i)
            a.process({"at": NOW + 4, "connected": False}, None, None, NOW + 4)
            a.db.close()
            a = Account(db, self.c)
            s, _ = a.process(quote(NOW + 5), self.signals, self.news, NOW + 5)
            self.assertEqual(s["mode"], "EMERGENCY")
            self.assertEqual(s["positions"], {"SBER": 200})
            self.assertEqual(next(iter(s["orders"].values()))["status"], "UNKNOWN")
            s, _ = a.process(quote(NOW + 6), self.signals, self.news, NOW + 6, True)
            self.assertEqual(
                next(iter(s["orders"].values()))["status"], "CANCELLED_AFTER_AUDIT"
            )
            self.assertEqual(s["positions"], {"SBER": 200})
            with self.assertRaises(ValueError):
                a.audit(dict(s, cash=0))
            a.db.close()

    def test_sell_needs_new_snapshot(self):
        a = Account(":memory:", self.c)
        for i in range(8):
            s, _ = a.process(quote(NOW + i), self.signals, self.news, NOW + i)
        quantity = s["positions"]["SBER"]
        # Spread and fees reduce NAV below one million after the first fill.
        self.assertEqual(quantity, 790)
        self.assertEqual(quantity, int(s["equity"] * 0.08 / 1000) * 10)
        self.signals.update(asof="2026-12-04", defensive=True)
        self.signals["rows"]["SBER"]["weight"] = 0
        monday = NOW + 86400 * 3
        self.news["asof"] = monday
        s, f = a.process(quote(monday), self.signals, self.news, monday)
        self.assertFalse(f)
        self.assertEqual(s["positions"]["SBER"], quantity)
        s, f = a.process(quote(monday + 1), self.signals, self.news, monday + 1)
        self.assertEqual(f[0]["units"], -200)
        self.assertAlmostEqual(
            s["net_realized"], 200 * (99.95 * 0.9965 - 100.05 * 1.0035)
        )
        a.audit(s)
        a.db.close()

    def test_invalid_mode(self):
        self.c["mode"] = "LIVE"
        with self.assertRaises(ValueError):
            self.step(0)

    def test_small_drift_is_ignored_but_full_exit_is_allowed(self):
        self.s["positions"] = {"SBER": 790}
        self.s["basis"] = {"SBER": 79000}
        self.s["cash"] -= 79000
        for i in range(4):
            self.step(i)
        self.assertFalse(self.s["orders"])
        self.signals["rows"]["SBER"]["weight"] = 0
        self.step(5)
        self.assertEqual(next(iter(self.s["orders"].values()))["side"], "sell")

    def test_drawdown(self):
        self.s["peak"] = 2e6
        self.step(0)
        self.assertTrue(self.s["drawdown_stop"])
        self.assertEqual(self.s["reason"], "REDUCE_ONLY")

    def test_daily_loss_allows_only_controlled_exits(self):
        for i in range(8):
            self.step(i)
        self.s["session_start"] = 1_040_000
        self.assertFalse(self.step(8))
        self.assertEqual(self.s["reason"], "REDUCE_ONLY")
        self.assertLess(self.step(9)[0]["units"], 0)
        for i in range(10, 19):
            self.step(i)
        self.assertFalse(self.s["positions"])
        self.assertFalse(self.s["halt"])
        self.assertEqual(self.s["reason"], "REDUCE_ONLY")

    def test_heartbeat_gap_requires_audit(self):
        for i in range(4):
            self.step(i)
        self.step(25)
        self.assertTrue(self.s["halt"])
        self.assertEqual(self.s["positions"], {"SBER": 200})

    def test_invalid_book(self):
        for i in range(3):
            b = quote(NOW + i)["books"]
            b["SBER"]["bid"] = float("nan")
            self.step(i, books=b)
        self.assertEqual(self.s["reason"], "NO_FRESH_BOOKS")
        self.assertFalse(self.s["orders"])


class Inputs(unittest.TestCase):
    def test_replay_without_trades_and_false_balance(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bars.csv"
            out = Path(tmp) / "out"
            path.write_text(
                "market_date,symbol,open,high,low,close,volume,value\n"
                "2021-12-31,SBER,100,101,99,100,1000000,100000000\n"
                "2022-01-03,SBER,100,101,99,100,1000000,100000000\n"
            )
            replay(path, out)
            self.assertEqual(inspect(out, path)["receipts"], 0)
            self.assertEqual(review(out)["net_pct"], 0)
            days = pd.read_csv(out / "replay_days.csv")
            days["closing_equity"] += 100
            days.to_csv(out / "replay_days.csv", index=False)
            with self.assertRaises(ValueError):
                inspect(out, path)

    def test_iss_two_pages(self):
        def respond(url, timeout):
            dt = "2026-12-04" if "start=1" in url else "2026-12-03"
            doc = {
                "candles": {
                    "columns": [
                        "open",
                        "close",
                        "high",
                        "low",
                        "value",
                        "volume",
                        "begin",
                    ],
                    "data": [[100, 101, 102, 99, 1e8, 1e6, dt]],
                }
            }
            return io.BytesIO(json.dumps(doc).encode())

        data = candles("SBER", "2026-12-03", "2026-12-04", respond)
        self.assertEqual(len(data), 2)
        self.assertEqual(data.iloc[-1].symbol, "SBER")

    def test_iss(self):
        rows = list(
            parse_iss(
                {
                    "sitenews": {
                        "columns": ["TITLE", "id", "published_at"],
                        "data": [["Отчётность Сбербанка", 1, "2026-12-03 15:30:00"]],
                    }
                }
            )
        )
        self.assertEqual(rows[0][2].tzinfo, MSK)
        self.assertIn("REPORT", classify(rows[0][1])["flags"])
        with self.assertRaises(ValueError):
            list(parse_iss({"sitenews": {"columns": [], "data": []}}))

    def test_context(self):
        self.assertEqual(set(config()["symbols"]), TICKERS)
        self.assertNotIn(
            "SBER", classify("Банк России понизил ключевую ставку")["symbols"]
        )
        self.assertNotIn(
            "REGULATOR", classify("Сбербанк России сообщил о прибыли")["flags"]
        )
        self.assertIn("SBER", classify("СберЛизинг выпустил облигации")["symbols"])
        self.assertTrue(classify("СберЛизинг выпустил облигации")["review"])
        self.assertTrue(classify("Новые санкции против ВТБ")["system"])
        self.assertTrue(classify("Опубликована отчётность по МСФО")["review"])
        self.assertEqual(
            classify("Газпром нефть объявила дивиденды")["symbols"], ["SIBN"]
        )

    def test_wilder_reset(self):
        values = pd.DataFrame({"a": [1, 2, 3, 4, np.nan, 5, 6, 7]})
        y = wilders(values, 3).a
        self.assertAlmostEqual(y.iloc[2], 2)
        self.assertAlmostEqual(y.iloc[3], 8 / 3)
        self.assertTrue(np.isnan(y.iloc[6]))
        self.assertAlmostEqual(y.iloc[7], 6)

    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / "book"
            f.write_text(
                f"ALPHA_V0135;{NOW};1;04.12.2026;11:00:00;0.02\nSBER;{NOW};10;99;30;100;50\nEND\n"
            )
            self.assertEqual(snapshot(f, NOW)["books"]["SBER"]["ask_lots"], 50)
            f.write_text("partial")
            with self.assertRaises(ValueError):
                snapshot(f, NOW)

    def test_no_lookahead(self):
        c = config()
        dates = pd.bdate_range("2014-01-01", periods=300)
        data = []
        for i, sym in enumerate(c["symbols"][:20]):
            for t, d in enumerate(dates):
                price = 100 + t * (i + 1) * 0.01 + np.sin(t) * 2
                data.append((d, sym, price, price + 1, price - 1, price, 1e6, 1e8))
        d = pd.DataFrame(
            data,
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
        a = Signals(d, c).plan()
        d.loc[d.market_date > dates[235], ["open", "high", "low", "close"]] *= 0.01
        b = Signals(d, c).plan()
        self.assertTrue(a)
        for t in a:
            if t <= 235:
                np.testing.assert_equal(a[t], b[t])
                self.assertLessEqual(a[t].sum(), 0.600001)

    def test_non_symmetric_fees(self):
        cash, _, _ = portfolio.execute(
            0,
            np.array([2]),
            np.array([0]),
            np.array([100]),
            0.01,
            np.array([500]),
            1,
            0.02,
        )
        self.assertEqual(cash, 196)


if __name__ == "__main__":
    unittest.main()
