import copy
import json
import unittest
from pathlib import Path

from engine.agents import bond, liquidity, risk
from engine.orchestration.pipeline import run_analysis, run_from_files

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "samples"


def load(name):
    with (SAMPLE / name).open("r", encoding="utf-8") as handle:
        return json.load(handle)


class RiskBudgetTests(unittest.TestCase):
    def test_risk_budget_and_utilization_are_independent(self):
        snapshot = load("market_snapshot_sample.json")
        portfolio = {
            "capital": 1_000_000,
            "positions": [],
            "risk_limits": {"max_position_pct": 0.10, "risk_per_trade": 0.01},
        }
        trade = {"ticker": "X", "entry": 2.22, "stop_loss": 2.17, "risk_per_trade": 0.0018}
        report = risk.analyze(snapshot, portfolio, trade)
        sizing = report["position_sizing"]
        self.assertAlmostEqual(sizing["risk_budget"], 10_000)
        self.assertAlmostEqual(sizing["risk_budget_utilization"], 0.18)
        self.assertAlmostEqual(sizing["recommended_quantity"], 36_000)
        self.assertAlmostEqual(sizing["risk_amount"], 1_800)
        self.assertEqual(sizing["risk_budget_basis"], "capital * maximum_risk_per_trade")

    def test_missing_portfolio_blocks_approval(self):
        report = risk.analyze(load("market_snapshot_sample.json"))
        self.assertEqual(report["risk_decision"], "INSUFFICIENT_DATA")
        self.assertEqual(report["portfolio_risk"], "unknown")

    def test_concentration_unknown_without_holdings(self):
        snapshot = load("market_snapshot_sample.json")
        portfolio = {"capital": 1_000_000, "positions": []}
        report = risk.analyze(snapshot, portfolio, {"ticker": "X", "entry": 10, "stop_loss": 9})
        self.assertEqual(report["concentration_risk"], "unknown")
        self.assertEqual(report["portfolio_data_status"], "EMPTY")

    def test_assumed_capital_blocks_approval(self):
        snapshot = load("market_snapshot_sample.json")
        portfolio = {"capital": 1_000_000, "positions": [], "assumed": True}
        report = risk.analyze(snapshot, portfolio, {"ticker": "X", "entry": 10, "stop_loss": 9})
        self.assertEqual(report["risk_decision"], "INSUFFICIENT_DATA")
        self.assertEqual(report["concentration_risk"], "unknown")


class BondSpreadTests(unittest.TestCase):
    def test_bond_spread_change_matches_history(self):
        two_history = [4.99] + [4.81] * 55
        ten_history = [4.63] + [4.99] * 55
        snapshot = {
            "dataset_id": "bond_case",
            "timestamp": "2026-12-18T21:00:00Z",
            "data": {
                "bonds": {
                    "us_2y_yield": {"value": 4.81, "observation_date": "2026-12-18T00:00:00Z", "source": "FRED"},
                    "us_10y_yield": {"value": 4.99, "observation_date": "2026-12-18T00:00:00Z", "source": "FRED"},
                    "us_30y_yield": {"value": 5.38, "observation_date": "2026-12-18T00:00:00Z", "source": "FRED"},
                    "history": {"us_2y_yield": two_history, "us_10y_yield": ten_history},
                }
            },
        }
        report = bond.analyze(snapshot)
        curve = report["yield_curve"]
        self.assertAlmostEqual(curve["current_10y_2y_spread_pct"], 0.18)
        self.assertAlmostEqual(curve["prior_10y_2y_spread_pct"], -0.36)
        self.assertAlmostEqual(curve["spread_change_bps"], 54.0)
        self.assertEqual(curve["movement_classification"], "VERIFIED")
        self.assertTrue(curve["movement"].endswith("steepening"))
        self.assertLessEqual(report["confidence"], 0.90)


class LiquidityProvenanceTests(unittest.TestCase):
    def test_usd_series_is_broad_index_not_ice_dxy(self):
        report = liquidity.analyze(load("market_snapshot_sample.json"))
        self.assertEqual(report["usd_index"]["series"], "DTWEXBGS")
        self.assertFalse(report["usd_index"]["is_ice_dxy"])
        self.assertEqual(report["component_assessment"]["usd"]["indicator"], "usd_broad_index")

    def test_missing_observation_timestamp_is_insufficient(self):
        snapshot = {
            "dataset_id": "liq_case",
            "timestamp": "2026-12-18T21:00:00Z",
            "data": {
                "liquidity": {
                    "usd_broad_index": {"value": 125.0},
                    "history": {"usd_broad_index": [100.0 + index for index in range(30)]},
                }
            },
        }
        report = liquidity.analyze(snapshot)
        self.assertEqual(report["component_assessment"]["usd"]["calculation_status"], "INSUFFICIENT_DATA")


class CriticalQualityTests(unittest.TestCase):
    def test_critical_issues_block_eligibility(self):
        snapshot = copy.deepcopy(load("market_snapshot_sample.json"))
        snapshot["data"]["macro"]["us_gdp_growth"]["value"] = 8.04
        snapshot["data"].pop("fundamentals", None)
        result = run_analysis(
            snapshot,
            load("portfolio_sample.json"),
            load("proposed_trade_sample.json"),
        )
        decision = result["decision"]
        self.assertIn("MACRO_GDP_SERIES_IMPLAUSIBLE", decision["critical_issues"])
        self.assertIn("EQUITY_EVIDENCE_INSUFFICIENT", decision["critical_issues"])
        self.assertEqual(decision["critical_validation_status"], "FAIL")
        self.assertNotEqual(decision["decision_eligibility"], "FULL")
        self.assertLess(decision["evidence_completeness"], 0.8)


class AQASyncTests(unittest.TestCase):
    def test_markdown_and_json_aqa_match(self):
        result = run_from_files(
            str(SAMPLE / "market_snapshot_sample.json"),
            str(SAMPLE / "portfolio_sample.json"),
            str(SAMPLE / "proposed_trade_sample.json"),
        )
        self.assertIn("## 17. Agent Quality Assurance", result["markdown"])
        self.assertIn("**Status:** PASS", result["markdown"])
        self.assertEqual(result["report"]["aqa"]["status"], result["aqa"]["status"])


if __name__ == "__main__":
    unittest.main()