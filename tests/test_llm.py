import json
import sys
import unittest
from pathlib import Path

from engine.narrative import (
    NarrativeGuardrailError,
    command_narrator,
    http_narrator,
    narrate,
    narrator_from_env,
)
from engine.orchestration.pipeline import run_analysis

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"


def load(name):
    with (SAMPLE_DIR / name).open("r", encoding="utf-8") as handle:
        return json.load(handle)


class CommandNarratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = run_analysis(load("market_snapshot_sample.json"))
        cls.decision = cls.result["decision"]["decision"]

    def test_command_narrator_passes(self):
        script = f"print('Engine decision: {self.decision}. Regime risk_on.')"
        narrator = command_narrator([sys.executable, "-c", script])
        narrative = narrate(self.result, narrator)
        self.assertEqual(narrative["mode"], "external")
        self.assertTrue(narrative["guardrail_ok"])

    def test_command_failure_raises(self):
        narrator = command_narrator([sys.executable, "-c", "raise SystemExit(2)"])
        with self.assertRaises(RuntimeError):
            narrator("prompt")

    def test_command_guardrail_rejects(self):
        narrator = command_narrator([sys.executable, "-c", "print('Decision: SELL')"])
        with self.assertRaises(NarrativeGuardrailError):
            narrate(self.result, narrator)


class HttpNarratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = run_analysis(load("market_snapshot_sample.json"))
        cls.decision = cls.result["decision"]["decision"]

    def test_http_narrator(self):
        captured = {}

        def transport(url, headers, payload):
            captured["url"] = url
            captured["headers"] = headers
            captured["payload"] = payload
            return {"choices": [{"message": {"content": f"Decision: {self.decision}"}}]}

        narrator = http_narrator("https://example.test/v1/chat/completions", "test-model", "secret", transport=transport)
        narrative = narrate(self.result, narrator)
        self.assertEqual(captured["headers"]["Authorization"], "Bearer secret")
        self.assertEqual(captured["payload"]["model"], "test-model")
        self.assertTrue(narrative["guardrail_ok"])

    def test_http_bad_shape(self):
        narrator = http_narrator("https://example.test", "m", transport=lambda url, headers, payload: {})
        with self.assertRaises(RuntimeError):
            narrator("prompt")


class EnvNarratorTests(unittest.TestCase):
    def test_env_command(self):
        narrator = narrator_from_env({"FTEA_NARRATOR_CMD": "python -c \"print('x')\""})
        self.assertTrue(callable(narrator))

    def test_env_http(self):
        narrator = narrator_from_env({"FTEA_LLM_URL": "https://example.test", "FTEA_LLM_MODEL": "m"})
        self.assertTrue(callable(narrator))

    def test_env_none(self):
        self.assertIsNone(narrator_from_env({}))


if __name__ == "__main__":
    unittest.main()