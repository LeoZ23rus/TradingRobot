import io
import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from lab import select, stats
from news import measure
from portfolio import BENCH, CAPITAL, Market, execute, simulate
from sources import board_day, load


def bars(n=170):
    rows = []
    for t, day in enumerate(pd.bdate_range("2019-01-01", periods=n)):
        for j in range(20):
            price = 100 + (j + 1) * t * 0.01 + np.sin(t / 7)
            rows.append((day, f"S{j:02}", price, price + 1, price - 1, price, 1e6, 1e8))
    return pd.DataFrame(
        rows, columns=["market_date", "symbol", "open", "high", "low", "close", "volume", "value"]
    )


class Tests(unittest.TestCase):
    def test_targets_invariant_to_later_data_and_universe(self):
        src = bars()
        m = Market(src)
        before = m.targets()
        cutoff = m.dates[140]
        src.loc[src.market_date.gt(cutoff), ["open", "high", "low", "close"]] *= 12
        src = src[~(src.symbol.eq("S19") & src.market_date.gt(cutoff))]
        after = Market(src).targets()
        self.assertEqual(len(before), 24)
        for model in before:
            for t in (120, 140):
                np.testing.assert_equal(before[model][t], after[model][t])
                self.assertLessEqual(before[model][t].sum(), 1.000000001)
        self.assertEqual(before["mom120"][120][-1], 0.15)
        self.assertEqual(before["mom120"][120][0], 0.0)

    def test_missing_previous_bars_not_filled_for_ranking(self):
        data = bars()
        data = data[~(data.symbol.eq("S19") & (data.market_date <= data.market_date.unique()[20]))]
        m = Market(data)
        self.assertFalse(m.eligible[120, -1])
        self.assertTrue(m.eligible[160, -1])

    def test_next_open_costs_and_terminal_reserve(self):
        data = bars(125)
        data[["open", "high", "low", "close"]] = 100.0
        m = Market(data)
        weights = np.zeros(20)
        weights[0] = 0.1
        daily, trades, _ = simulate(m, {120: weights, 122: weights * 0}, 66, record=True)
        self.assertEqual(daily.equity.iloc[120], CAPITAL)
        self.assertEqual(trades["fill"].to_list(), [m.dates[121], m.dates[123]])
        self.assertEqual(trades.units.to_list(), [1000, -1000])
        self.assertAlmostEqual(daily.paid.sum(), 660.0)
        self.assertAlmostEqual(daily.equity.iloc[121], CAPITAL - 660.0)
        self.assertAlmostEqual(daily.equity.iloc[-1], CAPITAL - 660.0)

    def test_missing_buy_expires_sell_retries_and_loss_is_not_erased(self):
        m = Market(bars(130))
        m.open[121, 0] = np.nan
        m.open[123, 1] = np.nan
        w = np.zeros(20)
        w[:2] = 0.1
        _, fills, _ = simulate(m, {120: w, 122: w * 0}, 76, record=True)
        self.assertEqual(fills.symbol.tolist(), ["S01", "S01"])
        self.assertEqual(fills["fill"].iloc[-1], m.dates[124])

    def test_halt_and_scale_do_not_print_profit(self):
        m = Market(bars(145))
        w = np.zeros(20)
        w[:2] = 0.1
        m.open[123:, 0] = np.nan
        m.close[123:, 0] = np.nan
        m.mark[123:, 0] = m.mark[122, 0]
        m.scale_break[123, 1] = True
        m.open[123, 1] *= 100
        m.mark[123, 1] *= 100
        daily, fills, losses = simulate(m, {120: w}, 76, record=True)
        self.assertEqual(len(fills), 2)
        self.assertEqual(losses.reason.tolist(), ["SCALE", "STALE"])
        self.assertEqual(losses.date.tolist(), [m.dates[123], m.dates[142]])
        self.assertTrue(daily.equity.iloc[-1] < CAPITAL * 0.81)

    def test_frozen_holding_cannot_be_used_as_cash(self):
        m = Market(bars(150))
        m.open[122:145, 0] = np.nan
        m.close[122:145, 0] = np.nan
        m.mark[122:145, 0] = m.mark[121, 0]
        w = np.zeros(20)
        w[0] = 0.15
        daily, fills, losses = simulate(m, {120: w, 140: w * 0}, 76, stale_limit=None, record=True)
        self.assertEqual(len(losses), 0)
        self.assertEqual(daily.cash.iloc[121], daily.cash.iloc[144])
        self.assertEqual(fills["fill"].iloc[-1], m.dates[145])

    def test_same_open_fills_ignore_closing_prices(self):
        x = bars(130)
        y = x.copy()
        mask = y.market_date == x.market_date.unique()[121]
        y.loc[mask, ["high", "close"]] *= 1.25
        w = {120: np.full(20, 0.05)}
        expected = simulate(Market(x), w, 76, record=True)[1]
        actual = simulate(Market(y), w, 76, record=True)[1]
        pd.testing.assert_frame_equal(actual, expected)

    def test_cash_lot_capacity_and_missing_open(self):
        cash, delta, turnover = execute(
            101,
            np.zeros(3),
            np.full(3, 20.0),
            np.array([10, 10, np.nan]),
            0.01,
            np.full(3, 60.0),
            3,
        )
        np.testing.assert_equal(delta, [3, 3, 0])
        self.assertAlmostEqual(cash, 40.4)
        self.assertEqual(turnover, 60.0)

    def test_first_loss_in_drawdown(self):
        self.assertAlmostEqual(stats(pd.Series([80.0, 90.0]), 100)["max_dd"], -0.20)

    def test_selection_embargo(self):
        dates = pd.bdate_range("2018-01-01", periods=1200)
        f = pd.DataFrame(
            {"equity": CAPITAL + np.arange(len(dates)) * 500.0, "writeoff": 0.0}, index=dates
        )
        flat = f.assign(equity=CAPITAL)
        f.iloc[981:, 0] = 1.0
        chosen, log = select({BENCH: flat, "test": f}, dates, [120, 1000])
        self.assertEqual(chosen, {120: "cash", 1000: "test"})
        self.assertEqual(log.train_last.iloc[-1], dates[980])
        f.iloc[960, 1] = 1
        self.assertEqual(select({BENCH: flat, "test": f}, dates, [1000])[0][1000], "cash")

    def test_duplicates_rejected(self):
        with (
            self.assertRaisesRegex(ValueError, "duplicate"),
            patch("sources.pd.read_csv", return_value=pd.concat([bars(1)] * 2)),
            patch("sources.digest"),
        ):
            load("unused")

    @patch("sources.time.sleep")
    def test_historical_board_pagination(self, _):
        def response(index, rows):
            return io.BytesIO(
                json.dumps(
                    {
                        "history.cursor": {"columns": ["INDEX", "TOTAL"], "data": [[index, 2]]},
                        "history": {"columns": ["BOARDID", "TRADEDATE", "SECID"], "data": rows},
                    }
                ).encode()
            )

        def fetch(url, timeout):
            pos = 1 if "start=1" in url else 0
            return response(pos, [["TQBR", "2019-01-10", f"S{pos}"]])

        self.assertEqual(board_day("2019-01-10", fetch).symbol.tolist(), ["S0", "S1"])
        with self.assertRaises(ValueError):
            board_day("2019-01-10", lambda *a, **k: response(0, []))

    def test_news_after_publication_only(self):
        data = bars(10)
        times = data.market_date.unique()
        events = pd.DataFrame({"date": [times[1], times[-1]], "symbol": "S00", "category": "TEST"})
        summary = measure(events, data)
        self.assertEqual(summary.entry.tolist(), [times[2]])
        series = data[data.symbol == "S00"]
        self.assertAlmostEqual(
            summary.return_5.iloc[0], series.close.iloc[6] / series.open.iloc[2] - 1
        )


if __name__ == "__main__":
    unittest.main()
