"""Valida que o consolidado não mascara falhas, lacunas ou duplicatas."""
import unittest
from campaign_sprint3 import SCENARIOS, aggregate

class CampaignSummary(unittest.TestCase):
    def records(self):
        return [{"hypothesis": h, "repetition": n, "result": "PASS", "duration_ms": n}
                for h in SCENARIOS for n in range(1, 3)]

    def test_failure_is_counted(self):
        rows = self.records()
        rows[0]["result"] = "FAIL"
        result = aggregate(rows, 2)
        self.assertEqual((result[0]["passed"], result[0]["failed"]), (1, 1))
        self.assertEqual(sum(r["passed"] for r in result), 9)

    def test_missing_execution_is_rejected(self):
        with self.assertRaises(ValueError):
            aggregate(self.records()[:-1], 2)

    def test_duplicate_execution_is_rejected(self):
        rows = self.records()
        rows[-1] = dict(rows[0])
        with self.assertRaises(ValueError):
            aggregate(rows, 2)

if __name__ == "__main__":
    unittest.main(verbosity=2)
