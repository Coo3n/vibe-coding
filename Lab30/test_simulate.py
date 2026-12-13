import unittest
from unittest.mock import patch
from Lab30.simulate import run_simulation


class SimulationTests(unittest.TestCase):
    def test_explicit_no_network_twenty_scenarios(self):
        with patch("urllib.request.urlopen", side_effect=AssertionError("network forbidden")):
            report = run_simulation()
        self.assertEqual(report["mode"], "SIMULATION - FIXTURES, NOT REAL MODEL CALLS")
        self.assertEqual(len(report["online"]["requests"]), 20)
        self.assertEqual(report["offline"]["routes"], {"local": 20})
        self.assertEqual(report["actual_network_calls"], 0)
        self.assertNotIn("actual_cloud_tariff_usd", report["online"])
