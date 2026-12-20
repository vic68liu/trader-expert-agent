import json
import unittest
from pathlib import Path

from engine.orchestration.pipeline import run_analysis

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"


def load(name):
    with (SAMPLE_DIR / name).open("r", encoding="utf-8") as handle:
        return json.load(handle)


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = load("market_snapshot_sample.json")
        cls.portfolio = load("portfolio_sample.json")
        cls.trade = load("proposed_trade_sample.json")
        cls.result = run_analysis(cls.snapshot, cls.portfolio, cls.trade)

    def test_all_agents_report(self):
        for agent in ("macro", "liquidity", "bond", "equity", "technical", "risk", "auditor"):
            self.assertIn(agent, self.result["reports"])
            self.assertIn("status", self.result["reports"][agent])

    def test_decision_shape(self):
        decision = self.result["decision"]
        for key in (
            "market_regime",
            "data_gate",
            "risk_gate",
            "decision",
            "scenarios",
            "human_approval_required",
            "confidence",
        ):
            self.assertIn(key, decision)
        self.assertTrue(decision["human_approval_required"])
        self.assertIn("bull", decision["scenarios"])
        self.assertIn("base", decision["scenarios"])
        self.assertIn("bear", decision["scenarios"])

    def test_risk_sizes_proposed_trade(self):
        sizing = self.result["reports"]["risk"]["position_sizing"]
        self.assertIsNotNone(sizing["recommended_quantity"])
        self.assertGreater(sizing["recommended_quantity"], 0)

    def test_auditor_passes_reproducible_signals(self):
        self.assertEqual(self.result["reports"]["auditor"]["signal_audit"], "PASS")
        self.assertIn(self.result["reports"]["auditor"]["audit_result"], {"PASS", "CONDITIONAL_PASS"})

    def test_markdown_has_required_sections(self):
        markdown = self.result["markdown"]
        for section in (
            "Executive Summary",
            "Data Quality",
            "Risk Assessment",
            "Scenarios",
            "Final Recommendation",
        ):
            self.assertIn(section, markdown)

    def test_missing_macro_reduces_data_gate(self):
        snapshot = json.loads(json.dumps(self.snapshot))
        snapshot["data"]["macro"].pop("us_cpi_yoy")
        result = run_analysis(snapshot)
        self.assertIn(result["decision"]["data_gate"], {"CONDITIONAL", "FAIL"})


if __name__ == "__main__":
    unittest.main()