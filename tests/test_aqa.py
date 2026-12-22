import json
import unittest
from pathlib import Path

from engine.aqa import run_aqa
from engine.orchestration.pipeline import run_from_files

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "samples"


def sample_result():
    return run_from_files(
        str(SAMPLE / "market_snapshot_sample.json"),
        str(SAMPLE / "portfolio_sample.json"),
        str(SAMPLE / "proposed_trade_sample.json"),
    )


def minimal_result(**overrides):
    result = {
        "decision": {
            "decision": "HOLD",
            "data_gate": "PASS",
            "risk_gate": "PASS",
            "audit_gate": "PASS",
            "excluded_dimensions": [],
            "opportunities": [],
            "no_actionable_trade": True,
            "dimension_scores": {"macro": 0.1},
            "effective_weights": {"macro": 1.0},
            "coverage_adjusted_score": 0.1,
        },
        "reports": {},
        "markdown": "Decision HOLD. NO ACTIONABLE TRADE.",
        "aqa": {},
    }
    result["decision"].update(overrides)
    return result


class AQATests(unittest.TestCase):
    def test_valid_run_passes_technical_and_business_but_blocks_investment(self):
        summary = run_aqa(sample_result())
        self.assertEqual(summary["technical_validation"], "PASS")
        self.assertEqual(summary["business_validation"], "PASS")
        self.assertEqual(summary["investment_eligibility"], "BLOCKED")
        self.assertEqual(summary["status"], "FAIL")

    def test_risk_utilization_mismatch_fails(self):
        result = minimal_result()
        result["reports"]["risk"] = {
            "position_sizing": {
                "recommended_quantity": 36_000,
                "entry": 2.22,
                "stop_loss": 2.17,
                "notional": 79_920,
                "risk_amount": 1_800,
                "risk_budget_utilization": 1.0,
                "risk_budget": 1_800,
                "risk_per_trade": 0.0018,
                "maximum_risk_per_trade": 0.01,
            },
            "portfolio_exposure": {"capital": 1_000_000},
        }
        summary = run_aqa(result)
        self.assertEqual(summary["status"], "FAIL")
        self.assertIn("risk_arithmetic", summary["critical_issues"])

    def test_risk_utilization_correct_passes(self):
        result = minimal_result()
        result["reports"]["risk"] = {
            "position_sizing": {
                "recommended_quantity": 36_000,
                "entry": 2.22,
                "stop_loss": 2.17,
                "notional": 79_920,
                "risk_amount": 1_800,
                "risk_budget_utilization": 0.18,
                "risk_budget": 10_000,
                "risk_per_trade": 0.0018,
                "maximum_risk_per_trade": 0.01,
            },
            "portfolio_exposure": {"capital": 1_000_000},
        }
        summary = run_aqa(result)
        self.assertEqual(summary["status"], "PASS", summary)

    def test_gate_inconsistency_fails(self):
        result = minimal_result()
        result["decision"]["risk_gate"] = "INSUFFICIENT_DATA"
        result["decision"]["decision"] = "BUY"
        result["decision"]["opportunities"] = [{"asset": "X"}]
        result["decision"]["no_actionable_trade"] = False
        summary = run_aqa(result)
        self.assertIn("risk_gate_consistency", summary["critical_issues"])

    def test_missing_no_action_text_fails(self):
        result = minimal_result()
        result["markdown"] = "Decision HOLD."
        summary = run_aqa(result)
        self.assertIn("report_no_action", summary["critical_issues"])


if __name__ == "__main__":
    unittest.main()