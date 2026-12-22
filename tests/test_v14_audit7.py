import copy
import json
import unittest
from pathlib import Path

from engine.agents import auditor, liquidity, technical
from engine.orchestration.pipeline import run_analysis, run_from_files
from engine.validation import validate_snapshot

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


class MacroDerivationTests(unittest.TestCase):
    def test_sample_derivations_verified(self):
        result = validate_snapshot(load("market_snapshot_sample.json"))
        checks = {item["field"]: item for item in result.derivation_checks}
        self.assertEqual(checks["data.macro.us_gdp_growth"]["status"], "VERIFIED")
        self.assertEqual(checks["data.macro.us_cpi_yoy"]["status"], "VERIFIED")
        self.assertAlmostEqual(result.components["calculation"], 1.0)

    def test_missing_derivation_flagged(self):
        snapshot = copy.deepcopy(load("market_snapshot_sample.json"))
        snapshot["data"]["macro"]["us_gdp_growth"].pop("derivation", None)
        result = validate_snapshot(snapshot)
        codes = {issue.code for issue in result.issues}
        self.assertIn("derivation_unverified", codes)
        self.assertLess(result.components["calculation"], 1.0)


class AlignmentAndEligibilityTests(unittest.TestCase):
    def test_mixed_daily_dates_unverify_alignment(self):
        snapshot = copy.deepcopy(load("market_snapshot_sample.json"))
        snapshot["data"]["liquidity"]["usd_broad_index"]["observation_date"] = "2026-12-01T00:00:00Z"
        result = validate_snapshot(snapshot)
        self.assertEqual(result.timestamp_alignment_status, "UNVERIFIED")

    def test_investment_eligibility_blocked_by_audit(self):
        result = sample_result()
        decision = result["decision"]
        self.assertEqual(decision["investment_eligibility"], "BLOCKED")
        self.assertIn("AUDIT_NOT_PASS", decision["investment_blockers"])
        self.assertEqual(decision["candidate_status"], "ANALYTICAL_ONLY")
        self.assertIsNotNone(decision["candidate"])
        self.assertEqual(decision["timestamp_alignment_status"], "VERIFIED")

    def test_unverified_identity_makes_technical_diagnostic(self):
        snapshot = copy.deepcopy(load("market_snapshot_sample.json"))
        for entry in snapshot["data"]["equities"]:
            entry["identity_status"] = "UNVERIFIED"
        report = technical.analyze(snapshot)
        self.assertTrue(report["diagnostic_only"])
        self.assertEqual(report["analysis_scope"], "DIAGNOSTIC_ONLY")


class LiquidityPartialTests(unittest.TestCase):
    def test_partial_coverage_and_small_rrp_materiality(self):
        snapshot = copy.deepcopy(load("market_snapshot_sample.json"))
        snapshot["data"]["liquidity"]["usd_broad_index"]["observation_date"] = "2026-12-01T00:00:00Z"
        snapshot["data"]["liquidity"]["reverse_repo"]["value"] = 0.468
        snapshot["data"]["liquidity"]["reverse_repo"]["observation_date"] = "2026-12-18T00:00:00Z"
        snapshot["data"]["liquidity"]["history"]["reverse_repo"] = [0.405] * 20 + [0.405 + (0.063 * i / 20) for i in range(1, 21)]
        report = liquidity.analyze(snapshot)
        self.assertEqual(report["liquidity_calculation_status"], "PARTIAL_VALID")
        self.assertEqual(report["liquidity_eligibility"], "CONDITIONAL")
        self.assertEqual(report["component_assessment"]["reverse_repo"]["scale_materiality"], "low")


class AuditorSplitTests(unittest.TestCase):
    def test_lookahead_reported_separately_from_reproducibility(self):
        snapshot = copy.deepcopy(load("market_snapshot_sample.json"))
        snapshot["timestamp"] = "2026-12-01T21:00:00Z"
        report = auditor.analyze(snapshot)
        self.assertEqual(report["timestamp_validation"], "FAIL")
        self.assertIn("LOOKAHEAD_BIAS_DETECTED", report["failure_reasons"])
        self.assertEqual(report["signal_reproducibility"], "PASS")


class AQAExtendedTests(unittest.TestCase):
    def test_aqa_reports_macro_derivation_and_investment_block(self):
        result = sample_result()
        aqa = result["aqa"]
        names = {item["check"]: item for item in aqa["checks"]}
        self.assertEqual(names["macro_derivation"]["status"], "PASS")
        self.assertEqual(names["investment_eligibility_consistency"]["status"], "PASS")
        self.assertEqual(aqa["technical_validation"], "PASS")
        self.assertEqual(aqa["business_validation"], "PASS")
        self.assertEqual(aqa["investment_eligibility"], "BLOCKED")
        self.assertEqual(aqa["status"], "FAIL")


if __name__ == "__main__":
    unittest.main()