import json
import tempfile
import unittest
from pathlib import Path

from engine.orchestration.pipeline import run_analysis
from engine.reporting.dashboard import build_dashboard, write_dashboard

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"


def load(name):
    with (SAMPLE_DIR / name).open("r", encoding="utf-8") as handle:
        return json.load(handle)


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = run_analysis(
            load("market_snapshot_sample.json"),
            load("portfolio_sample.json"),
            load("proposed_trade_sample.json"),
        )

    def test_contains_decision_and_sections(self):
        page = build_dashboard(self.result)
        self.assertIn("<!doctype html>", page)
        self.assertIn(str(self.result["decision"]["decision"]), page)
        for heading in ("Layer scores", "Agent assessments", "Conflicts", "Trading opportunities", "Scenarios"):
            self.assertIn(heading, page)

    def test_escapes_untrusted_text(self):
        result = json.loads(json.dumps(self.result))
        result["decision"]["reasoning_summary"] = ["<script>alert(1)</script>"]
        page = build_dashboard(result)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)

    def test_write_dashboard(self):
        with tempfile.TemporaryDirectory() as directory:
            target = write_dashboard(self.result, Path(directory) / "dash.html")
            self.assertTrue(target.exists())
            self.assertGreater(target.stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()