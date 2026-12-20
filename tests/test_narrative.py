import json
import unittest
from pathlib import Path

from engine.narrative import (
    NarrativeGuardrailError,
    build_prompt,
    deterministic_narrative,
    narrate,
    verify_narrative,
)
from engine.orchestration.pipeline import run_analysis

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"


def load(name):
    with (SAMPLE_DIR / name).open("r", encoding="utf-8") as handle:
        return json.load(handle)


class NarrativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = run_analysis(load("market_snapshot_sample.json"))
        cls.decision = cls.result["decision"]["decision"]

    def test_deterministic_narrative_passes_guardrail(self):
        text = deterministic_narrative(self.result)
        ok, reason = verify_narrative(text, self.decision)
        self.assertTrue(ok, reason)
        self.assertIn(self.decision, text)

    def test_guardrail_rejects_wrong_decision(self):
        ok, reason = verify_narrative("The committee decides to SELL everything.", "BUY")
        self.assertFalse(ok)

    def test_guardrail_rejects_empty(self):
        ok, _ = verify_narrative("   ", "BUY")
        self.assertFalse(ok)

    def test_guardrail_accepts_strong_buy_wording(self):
        ok, reason = verify_narrative("Decision: STRONG BUY on the index.", "STRONG_BUY")
        self.assertTrue(ok, reason)

    def test_narrate_with_good_external_narrator(self):
        result = narrate(self.result, narrator=lambda prompt: f"Engine decision: {self.decision}. Regime risk_on.")
        self.assertEqual(result["mode"], "external")
        self.assertTrue(result["guardrail_ok"])

    def test_narrate_rejects_narrator_that_changes_decision(self):
        with self.assertRaises(NarrativeGuardrailError):
            narrate(self.result, narrator=lambda prompt: "Decision: SELL.")

    def test_prompt_contains_decision(self):
        prompt = build_prompt(self.result)
        self.assertIn(self.decision, prompt)


if __name__ == "__main__":
    unittest.main()