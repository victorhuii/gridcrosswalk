import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

from benchmark.dataset import audit_partition, label_status, resolve_pointer
from benchmark.quality import choose_threshold, rank_of, score_metrics
from benchmark.systems import summary
from gridcrosswalk.ranking import hybrid, query_features
from gridcrosswalk.storage import active_snapshot, open_snapshot
from gridcrosswalk.partitions import partition
from gridcrosswalk.retrieval import Query
from test_retrieval import fixture


class BenchmarkTests(unittest.TestCase):
    def test_reference_label_classes(self):
        good = {"target": "electric_plant", "dbf_only": "", "row_type": "reported_value"}
        catalog = {"electric_plant": 1}
        self.assertEqual(label_status([good, good], catalog), ("eligible", 1))
        self.assertEqual(label_status([good], {}), ("out_of_catalog", None))
        self.assertEqual(label_status([good | {"dbf_only": "True"}], catalog)[0], "dbf_only")
        self.assertEqual(label_status([good | {"target": "#N/A"}], catalog)[0], "blank_or_sentinel")
        self.assertEqual(label_status([good | {"row_type": "header"}], catalog)[0], "unsupported_row_type")
        self.assertEqual(label_status([good, good | {"target": "other"}], catalog)[0], "conflicting_labels")

    def test_ranking_metrics_count_misses_and_empty_lists(self):
        self.assertEqual(rank_of([4, 2], 2), 2)
        self.assertIsNone(rank_of([], 5))
        result = score_metrics([1, 2, None], [1, 3])
        self.assertEqual(result["hits"], {"1": 1, "3": 2})
        self.assertAlmostEqual(result["precision"]["3"], 2 / 9)
        self.assertAlmostEqual(result["recall"]["3"], 2 / 3)
        self.assertEqual(result["mrr_at_depth"], 0.5)
        self.assertEqual(score_metrics([], [1]), {"queries": 0})

    def test_threshold_selection_uses_coverage_after_precision(self):
        query = Query("electric plant")
        correct = SimpleNamespace(query=query, gold=1)
        wrong = SimpleNamespace(query=query, gold=2)
        candidates = [{"candidate_id": 1, "score": 0.9, "features": {"lexical": 0.9}}]
        weaker = [candidates[0] | {"score": 0.5}]
        config = {"score_grid": [0.42, 0.80, 0.95], "margin_grid": [0.08],
                  "minimum_development_suggestions": 1, "minimum_development_precision": 0.9}
        result = choose_threshold([(correct, candidates), (wrong, weaker)], config)
        self.assertEqual(result["selected"]["score"], 0.8)
        self.assertEqual(result["selected"]["coverage"], 0.5)

    def test_split_audit_rejects_drift_and_resolves_escaped_locator(self):
        rows = [{"id": "abc", "schedule": "f1_bal_sheet_cr", "normalized": "utility equipment"}]
        assignments = partition(rows)
        self.assertEqual(audit_partition(rows, assignments)["overlapping_families"], 0)
        assignments["abc"]["partition"] = "development"
        with self.assertRaisesRegex(ValueError, "frozen"):
            audit_partition(rows, assignments)
        self.assertEqual(resolve_pointer({"a/b~": ["value"]}, "/a~1b~0/0"), "value")


    def test_trigram_ablation_changes_candidate_generation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture(root)
            _, path = active_snapshot(root)
            text, account = query_features("Pllant Leese")
            with closing(open_snapshot(path)) as db:
                enabled = hybrid(db, text, account, None, None)
                disabled = hybrid(db, text, account, None, None, use_trigrams=False)
            self.assertTrue(enabled)
            self.assertEqual(disabled, [])

    def test_latency_summary_preserves_failures(self):
        result = summary([(0.001, True), (0.003, True), (0.004, False)], 0.01)
        self.assertEqual(result["attempted"], 3)
        self.assertEqual(result["successful"], 2)
        self.assertEqual(result["p50_ms"], 3)
        self.assertEqual(result["p95_ms"], 4)
        self.assertEqual(result["successful_per_second"], 200)
