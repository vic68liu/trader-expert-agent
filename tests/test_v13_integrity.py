import copy
import json
import unittest
from pathlib import Path

from engine.agents import bond, liquidity, technical
from engine.orchestration.pipeline import run_analysis, run_from_files

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "samples"


def load(name):
    with (SAMPLE / name).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def sample_result():
    return run_from_files(
        str(SAMPLE / "market_snapshot_sample.json"),
        str(SAMPLE / "portfolio_sample.json"),
        str(SAMPLE / "proposed_trade_sample.json"),
    )


class LiquidityEligibilityTests(unittest.TestCase):
    def test_stale_component_excluded_from_score(self):
        snapshot = copy.deepcopy(load("market_snapshot_sample.json"))
        snapshot["data"]["liquidity"]["usd_broad_index"]["observation_date"] = "2026-12-01T00:00:00Z"
        report = liquidity.analyze(snapshot)
        usd = report["component_assessment"]["usd"]
        self.assertFalse(usd["eligible"])
        self.assertEqual(usd["calculation_status"], "STALE")
        eligible = report["eligible_components"]
        recomputed = sum(
            item["contribution_to_score"] or 0.0
            for item in report["component_assessment"].values()
            if item["eligible"]
        )
        self.assertAlmostEqual(report["liquidity_score"], max(-1.0, min(1.0, recomputed)), places=3)
        self.assertNotIn("usd", eligible)

    def test_minimum_coverage_blocks_score(self):
        snapshot = copy.deepcopy(load("market_snapshot_sample.json"))
        history = snapshot["data"]["liquidity"]["history"]
        snapshot["data"]["liquidity"]["history"] = {
            "fed_balance_sheet": history["fed_balance_sheet"],
            "usd_broad_index": history["usd_broad_index"],
        }
        report = liquidity.analyze(snapshot)
        self.assertEqual(report["status"], "insufficient_data")
        self.assertIsNone(report["liquidity_score"])
        self.assertEqual(report["liquidity_regime"], "unknown")
        self.assertEqual(report["liquidity_calculation_status"], "INSUFFICIENT_DATA")


class DecisionIntegrityTests(unittest.TestCase):
    def test_blocked_decision_has_null_candidate(self):
        snapshot = copy.deepcopy(load("market_snapshot_sample.json"))
        snapshot["data"]["macro"]["us_gdp_growth"]["value"] = 8.04
        snapshot["data"].pop("fundamentals", None)
        result = run_analysis(snapshot, load("portfolio_sample.json"), load("proposed_trade_sample.json"))
        decision = result["decision"]
        self.assertEqual(decision["decision_eligibility"], "BLOCKED")
        self.assertEqual(decision["critical_validation_status"], "FAIL")
        self.assertIsNone(decision["candidate"])
        self.assertEqual(decision["candidate_status"], "NOT_AUTHORIZED")
        self.assertNotIn(decision["decision"], {"BUY", "STRONG_BUY", "SELL", "STRONG_SELL"})
        self.assertGreater(result["validation"]["completeness"], result["decision"]["evidence_completeness"])

    def test_aqa_business_failure_and_markdown_sync(self):
        snapshot = copy.deepcopy(load("market_snapshot_sample.json"))
        snapshot["data"]["macro"]["us_gdp_growth"]["value"] = 8.04
        snapshot["data"].pop("fundamentals", None)
        result = run_analysis(snapshot, load("portfolio_sample.json"), load("proposed_trade_sample.json"))
        aqa = result["aqa"]
        self.assertEqual(aqa["overall_status"], "FAIL")
        self.assertEqual(aqa["business_validation"], "FAIL")
        self.assertEqual(aqa["investment_eligibility"], "BLOCKED")
        self.assertIn("## 18. Agent Quality Assurance", result["markdown"])
        for check in aqa["checks"]:
            self.assertIn(check["check"], result["markdown"])


class BondTechnicalEvidenceTests(unittest.TestCase):
    def test_bond_movement_unverified_without_yield_history(self):
        snapshot = {
            "dataset_id": "bond_no_history",
            "timestamp": "2026-12-18T21:00:00Z",
            "data": {
                "bonds": {
                    "us_2y_yield": {"value": 4.81, "observation_date": "2026-12-18T00:00:00Z", "source": "FRED"},
                    "us_10y_yield": {"value": 4.99, "observation_date": "2026-12-18T00:00:00Z", "source": "FRED"},
                    "us_30y_yield": {"value": 5.38, "observation_date": "2026-12-18T00:00:00Z", "source": "FRED"},
                }
            },
        }
        report = bond.analyze(snapshot)
        self.assertEqual(report["yield_curve"]["movement_classification"], "UNVERIFIED")
        self.assertIsNone(report["yield_curve"]["prior_10y_yield"])
        self.assertIsNone(report["yield_curve"]["prior_2y_yield"])

    def test_technical_confidence_capped_without_adjustment(self):
        result = sample_result()
        report = result["reports"]["technical"]
        self.assertEqual(report["adjustment"], "unknown")
        self.assertLessEqual(report["confidence"], 0.80)
        self.assertIn("score_evidence", report)
        self.assertIn("indicator_params", report)


class ProvenanceReportTests(unittest.TestCase):
    def test_oil_and_usd_provenance_has_source_url(self):
        result = sample_result()
        provenance = result["report"]["data_provenance"]
        oil = next(item for item in provenance if item["field"] == "data.commodities.oil")
        self.assertEqual(oil["source"], "Market data")
        usd = next(item for item in provenance if item["field"] == "data.liquidity.usd_broad_index")
        self.assertTrue(usd["url"].endswith("/DTWEXBGS"))
        self.assertIn("usd_broad_trend", result["report"]["liquidity_outlook"])
        self.assertNotIn("dxy_trend", result["markdown"])


if __name__ == "__main__":
    unittest.main()