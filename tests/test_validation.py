import copy
import json
import unittest
from pathlib import Path

from engine.validation import GATE_FAIL, GATE_PARTIAL, GATE_PASS, validate_snapshot

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "samples" / "market_snapshot_sample.json"


def load_sample():
    with SAMPLE.open("r", encoding="utf-8") as handle:
        return json.load(handle)


class ValidationTests(unittest.TestCase):
    def test_valid_sample_passes(self):
        result = validate_snapshot(load_sample())
        self.assertEqual(result.gate, GATE_PASS)
        self.assertEqual(result.completeness, 1.0)

    def test_missing_macro_is_partial(self):
        snapshot = copy.deepcopy(load_sample())
        snapshot["data"]["macro"].pop("us_cpi_yoy")
        result = validate_snapshot(snapshot)
        self.assertEqual(result.gate, GATE_PARTIAL)
        self.assertIn("data.macro.us_cpi_yoy", result.missing_fields)

    def test_stale_observation_flagged(self):
        snapshot = copy.deepcopy(load_sample())
        snapshot["data"]["macro"]["us_cpi_yoy"]["observation_date"] = "2020-01-01T00:00:00Z"
        result = validate_snapshot(snapshot)
        self.assertIn("data.macro.us_cpi_yoy", result.stale_fields)
        self.assertEqual(result.gate, GATE_PARTIAL)

    def test_future_observation_fails(self):
        snapshot = copy.deepcopy(load_sample())
        snapshot["data"]["macro"]["us_cpi_yoy"]["observation_date"] = "2030-01-01T00:00:00Z"
        result = validate_snapshot(snapshot)
        self.assertEqual(result.gate, GATE_FAIL)

    def test_zero_is_flagged(self):
        snapshot = copy.deepcopy(load_sample())
        snapshot["data"]["macro"]["fed_funds_rate"]["value"] = 0
        result = validate_snapshot(snapshot)
        codes = {issue.code for issue in result.issues}
        self.assertIn("suspicious_zero", codes)

    def test_missing_dataset_id_fails(self):
        snapshot = copy.deepcopy(load_sample())
        snapshot.pop("dataset_id")
        result = validate_snapshot(snapshot)
        self.assertEqual(result.gate, GATE_FAIL)


if __name__ == "__main__":
    unittest.main()