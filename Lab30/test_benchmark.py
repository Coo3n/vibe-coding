import unittest
from Lab30.benchmark import CASES, summarize


class BenchmarkTests(unittest.TestCase):
    def test_twenty_mixed_synthetic_cases(self):
        self.assertEqual(len(CASES), 20)
        self.assertTrue(any(c["private"] for c in CASES))
        self.assertTrue(any(c["complex"] and not c["private"] for c in CASES))

    def test_real_usage_cost_and_no_content_retention(self):
        rows = [{"route": "local", "private": True, "local_usage": {"input": 100, "output": 20},
                 "cloud_usage": {}, "cloud_attempted": False, "cloud_exposure": "not_attempted",
                 "cloud_attempted_prompt_bytes": 0, "prompt_bytes": 80,
                 "answer": "must not retain"},
                {"route": "cloud", "private": False, "local_usage": {"input": 50, "output": 10},
                 "cloud_usage": {"input": 200, "output": 40}, "cloud_attempted": True,
                 "cloud_exposure": "confirmed", "cloud_attempted_prompt_bytes": 100,
                 "prompt_bytes": 100, "answer": "must not retain"}]
        result = summarize(rows, 1, 2)
        self.assertAlmostEqual(result["actual_cloud_tariff_usd"], .00028)
        self.assertAlmostEqual(result["theoretical_allcloud_tariff_usd"], .00042)
        self.assertEqual(result["cloud_attempted_prompt_bytes"], 100)
        self.assertNotIn("answer", result["requests"][0])

    def test_unknown_cost_not_reported_as_complete_or_local_substitution(self):
        row = {"route": "error", "private": False, "local_usage": {"input": 100, "output": 20},
               "cloud_usage": {}, "cloud_attempted": True, "cloud_exposure": "unknown",
               "cloud_attempted_prompt_bytes": 80, "prompt_bytes": 80}
        result = summarize([row], 1, 2)
        self.assertIsNone(result["actual_cloud_tariff_usd"])
        self.assertIsNone(result["theoretical_allcloud_tariff_usd"])
        self.assertEqual(result["unknown_cost_attempts"], 1)
        self.assertEqual(result["confirmed_local_only_prompt_bytes"], 0)
        self.assertEqual(result["unknown_provider_exposure_prompt_bytes"], 80)
