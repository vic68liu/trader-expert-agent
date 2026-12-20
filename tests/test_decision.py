import unittest

from engine.config import EngineConfig
from engine.scoring.decision import (
    BUY,
    INSUFFICIENT,
    REJECT,
    WAIT,
    run_decision,
)
from engine.validation import GATE_FAIL, GATE_PASS, ValidationResult


def pass_validation() -> ValidationResult:
    return ValidationResult(status="verified", gate=GATE_PASS, completeness=1.0)


def base_reports(**overrides):
    reports = {
        "macro": {"economic_regime": "expansion", "macro_score": 0.6, "confidence": 0.8},
        "liquidity": {"liquidity_regime": "expanding", "liquidity_score": 0.5, "confidence": 0.8},
        "bond": {"duration_outlook": "favorable", "bond_score": 0.4, "confidence": 0.8},
        "equity": {"market_outlook": "positive", "fundamental_score": 0.5, "confidence": 0.8, "assets": []},
        "technical": {"trend": {"daily": "bullish"}, "technical_score": 0.5, "confidence": 0.8, "assets": []},
        "risk": {"risk_decision": "APPROVED", "risk_score": 0.5, "confidence": 0.8},
        "auditor": {"audit_result": "PASS", "signal_validation": {"signals_checked": 0}, "confidence": 0.8},
    }
    for key, value in overrides.items():
        reports[key].update(value)
    return reports


class DecisionTests(unittest.TestCase):
    def test_weighted_buy(self):
        result = run_decision(base_reports(), pass_validation(), EngineConfig())
        self.assertEqual(result["decision"], BUY)
        self.assertEqual(result["data_gate"], GATE_PASS)
        self.assertTrue(result["human_approval_required"])

    def test_data_gate_failure_is_insufficient(self):
        validation = ValidationResult(status="insufficient", gate=GATE_FAIL, completeness=0.2)
        result = run_decision(base_reports(), validation, EngineConfig())
        self.assertEqual(result["decision"], INSUFFICIENT)

    def test_risk_veto_rejects(self):
        reports = base_reports(risk={"risk_decision": "REJECTED", "risk_score": -1.0})
        result = run_decision(reports, pass_validation(), EngineConfig())
        self.assertEqual(result["risk_gate"], "BLOCKED")
        self.assertEqual(result["decision"], REJECT)

    def test_audit_failure_blocks_signals(self):
        reports = base_reports(auditor={"audit_result": "FAIL", "signal_validation": {"signals_checked": 2}})
        result = run_decision(reports, pass_validation(), EngineConfig())
        self.assertEqual(result["decision"], WAIT)

    def test_conflict_is_preserved(self):
        reports = base_reports(liquidity={"liquidity_regime": "contracting", "liquidity_score": -0.5})
        result = run_decision(reports, pass_validation(), EngineConfig())
        self.assertTrue(result["conflicts"])
        self.assertLessEqual(len(result["conflicts"]), len(result["layer_scores"]))

    def test_no_score_averaging_shortcut(self):
        reports = base_reports()
        result = run_decision(reports, pass_validation(), EngineConfig())
        self.assertAlmostEqual(sum(result["weights"].values()), 1.0)
        self.assertIn("layer_scores", result)


if __name__ == "__main__":
    unittest.main()