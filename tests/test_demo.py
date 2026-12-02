import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DemoTests(unittest.TestCase):
    def test_published_benchmark_assets_match_recorded_results(self):
        recorded = json.loads((ROOT / "demo/recorded.json").read_text())
        for name in ("quality.json", "systems.json"):
            asset = (ROOT / "demo" / name).read_bytes()
            self.assertEqual(asset, (ROOT / "benchmark/results" / name).read_bytes())
            self.assertEqual(json.loads(asset)["snapshot"], recorded["snapshot"])

    def test_recorded_cases_cover_suggestion_deferral_and_empty(self):
        recorded = json.loads((ROOT / "demo/recorded.json").read_text())
        self.assertNotIn("query_id", recorded["examples"][0]["runs"]["hybrid"])
        self.assertEqual({tool["name"] for tool in recorded["tools"]}, {"suggest", "explain"})
        suggested, deferred, empty = [case["runs"]["hybrid"] for case in recorded["examples"]]
        self.assertEqual(suggested["disposition"], "suggest")
        self.assertEqual(suggested["explain"]["candidate"], suggested["candidates"][0])
        self.assertEqual(suggested["input"]["citation"]["csv_record"], 514)
        self.assertIn("close_candidates", deferred["reasons"])
        self.assertEqual(deferred["input"]["citation"]["csv_record"], 2935)
        self.assertEqual(empty["candidates"], [])
        self.assertIsNone(empty["input"]["citation"])
