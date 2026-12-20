import unittest

from engine.portfolio.risk import (
    correlation,
    expected_shortfall,
    max_drawdown,
    position_size,
    stress_test,
    value_at_risk,
)


class RiskMathTests(unittest.TestCase):
    def test_position_size(self):
        result = position_size(50_000, 0.01, 100, 95)
        self.assertAlmostEqual(result["risk_amount"], 500)
        self.assertAlmostEqual(result["quantity"], 100)
        self.assertAlmostEqual(result["notional"], 10_000)
        self.assertAlmostEqual(result["portfolio_pct"], 0.2)

    def test_position_size_rejects_zero_stop_distance(self):
        result = position_size(50_000, 0.01, 100, 100)
        self.assertIsNone(result["quantity"])

    def test_max_drawdown(self):
        result = max_drawdown([1.0, 1.2, 0.6, 0.9])
        self.assertAlmostEqual(result["max_drawdown"], -0.5, places=6)

    def test_var_and_expected_shortfall(self):
        returns = [-0.10, -0.05, 0.00, 0.02, 0.03, -0.01, 0.01]
        var = value_at_risk(returns, 0.95, 100_000)
        es = expected_shortfall(returns, 0.95, 100_000)
        self.assertGreater(var["var_pct"], 0)
        self.assertGreaterEqual(es["expected_shortfall_pct"], var["var_pct"])

    def test_correlation_bounds(self):
        series = [0.01, -0.02, 0.03, 0.005, -0.01]
        self.assertAlmostEqual(correlation(series, series), 1.0)

    def test_stress_test_equity_decline(self):
        results = stress_test({"equity": 1.0})
        equity = next(item for item in results if item["scenario"] == "equity_decline")
        self.assertAlmostEqual(equity["impact_pct"], -0.20)

    def test_stress_test_diversified(self):
        results = stress_test({"equity": 0.5, "bond": 0.5})
        equity = next(item for item in results if item["scenario"] == "equity_decline")
        self.assertAlmostEqual(equity["impact_pct"], -0.10)


if __name__ == "__main__":
    unittest.main()