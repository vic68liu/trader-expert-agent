import unittest

from engine.backtesting.metrics import performance, trade_stats
from engine.backtesting.strategies import ma_crossover, simulate, verify_signal


class BacktestTests(unittest.TestCase):
    def test_total_return_and_positive_cagr(self):
        stats = performance([1.0, 1.1, 1.21])
        self.assertAlmostEqual(stats["total_return"], 0.21, places=6)
        self.assertGreater(stats["cagr"], 0)

    def test_trade_stats(self):
        stats = trade_stats([0.05, -0.02, 0.03, -0.01])
        self.assertEqual(stats["trades"], 4)
        self.assertAlmostEqual(stats["win_rate"], 0.5)
        self.assertGreater(stats["profit_factor"], 1.0)

    def test_simulate_acts_on_prior_bar(self):
        prices = [100.0, 110.0, 100.0]
        signals = [1, 1, 0]
        result = simulate(prices, signals, cost_bps=0)
        self.assertAlmostEqual(result["equity_curve"][1], 1.0, places=6)
        self.assertAlmostEqual(result["equity_curve"][2], 100.0 / 110.0, places=6)

    def test_ma_crossover_runs(self):
        prices = [100 + index * 0.5 for index in range(300)]
        result = ma_crossover(prices, fast=20, slow=50)
        self.assertIn("equity_curve", result)
        self.assertEqual(result["strategy"], "ma_crossover")

    def test_verify_signal_reproducible(self):
        prices = [100 + index * 0.5 for index in range(300)]
        verification = verify_signal("ma_crossover", prices, {"fast": 20, "slow": 50})
        self.assertIn(verification["derived_signal"], {"BUY", "SELL", "HOLD"})
        self.assertTrue(verification["reproducible"])

    def test_verify_signal_detects_mismatch(self):
        prices = [100 + index * 0.5 for index in range(300)]
        verification = verify_signal("ma_crossover", prices, {"fast": 20, "slow": 50}, claimed_signal="SELL")
        if verification["derived_signal"] != "SELL":
            self.assertFalse(verification["reproducible"])


if __name__ == "__main__":
    unittest.main()