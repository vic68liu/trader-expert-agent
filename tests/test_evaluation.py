import unittest

from engine.evaluation import run_evaluation


class EvaluationHarnessTests(unittest.TestCase):
    def test_all_acceptance_scenarios_pass(self):
        summary = run_evaluation()
        failures = [result for result in summary["results"] if not result["passed"]]
        self.assertFalse(failures, failures)
        self.assertEqual(summary["passed"], summary["total"])
        self.assertGreaterEqual(summary["total"], 10)


if __name__ == "__main__":
    unittest.main()