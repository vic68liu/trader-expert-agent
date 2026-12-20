import json
import tempfile
import unittest
from pathlib import Path

from engine.orchestration.pipeline import run_analysis
from engine.reporting.full import build_full_report, write_full_report

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"


def load(name):
    with (SAMPLE_DIR / name).open("r", encoding="utf-8") as handle:
        return json.load(handle)


class FullReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = load("market_snapshot_sample.json")
        cls.result = run_analysis(
            cls.snapshot,
            load("portfolio_sample.json"),
            load("proposed_trade_sample.json"),
        )

    def test_contains_all_sections(self):
        page = build_full_report(self.result, self.snapshot, ledger=[])
        self.assertIn("<!doctype html>", page)
        self.assertIn(str(self.result["decision"]["decision"]), page)
        for section in ("Data quality", "Layer scores", "Snapshot data", "Macro agent", "Risk agent", "Auditor agent", "Full result JSON"):
            self.assertIn(section, page)

    def test_escapes_untrusted_content(self):
        result = json.loads(json.dumps(self.result))
        result["reports"]["macro"]["findings"] = ["<script>alert(1)</script>"]
        page = build_full_report(result, self.snapshot)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)

    def test_includes_ledger(self):
        ledger = [{"rec_id": "REC-1", "ticker": "SPY", "direction": "BUY", "status": "open", "outcome": None}]
        page = build_full_report(self.result, self.snapshot, ledger=ledger)
        self.assertIn("REC-1", page)

    def test_write(self):
        with tempfile.TemporaryDirectory() as directory:
            target = write_full_report(self.result, Path(directory) / "full.html", self.snapshot)
            self.assertTrue(target.exists())
            self.assertGreater(target.stat().st_size, 5000)


if __name__ == "__main__":
    unittest.main()