import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gridcrosswalk.retrieval import Query, RetrievalError, concept_resource, explain, manifest_resource, suggest
from gridcrosswalk.sources import cache_source, digest, json_bytes
from gridcrosswalk.storage import ingest
from test_ingestion import ROW, mapping

NATIVE_GROUP = "plant_service_324_duration"


def fixture(root):
    def concept(name, account, page):
        return {"name": name, "references": {"account": account, "form_location": [
            {"Form": "Form 1", "Schedule": f"{page} - Schedule", "Row": "3"},
        ]}}

    raw_taxonomy = {
        NATIVE_GROUP: [concept("plant_lease", "413", "324"), concept("plant_lease_cost", "411", "324"),
                       concept("depreciation_electric", None, "324")],
        "alternative": [concept("lease_plant", "499", "500")],
        "transmission": [concept("depreciation_transmission", None, "500")],
    }
    sources = {}
    for name, data in {"mapping": mapping(ROW), "taxonomy": json_bytes(raw_taxonomy)}.items():
        path = root / name
        path.write_bytes(data)
        source = {"sha256": digest(data), "bytes": len(data), "url": f"https://example.org/{name}",
                  "revision": "fixture"}
        cache_source(root, source, path)
        sources[name] = source
    return ingest(root, sources)["snapshot"]


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.snapshot = fixture(self.root)

    def test_shared_scores_replay_and_citations(self):
        query = Query("(413) Plant Lease", "f1_324_plant", snapshot=self.snapshot)
        result = suggest(self.root, query)
        first = result["candidates"][0]
        self.assertEqual(first["name"], "plant_lease")
        self.assertEqual(first["features"]["account"], 1.0)
        self.assertEqual(first["features"]["schedule"], 1.0)
        self.assertEqual(first["score"], 1.0)
        self.assertEqual(result["input"]["kind"], "user_supplied")
        self.assertEqual(result["disposition"], "suggest")
        self.assertEqual(explain(self.root, result["query_id"], first["candidate_id"], self.snapshot)["candidate"], first)
        citation = first["evidence"]["occurrences"][0]
        self.assertEqual(citation["json_pointer"], f"/{NATIVE_GROUP}/0")
        self.assertEqual(citation["location"]["fields"]["Schedule"], "324 - Schedule")
        target = concept_resource(self.root, self.snapshot, first["candidate_id"])
        self.assertEqual(target["evidence"]["occurrences"][0], citation)
        self.assertNotIn("acquisition", manifest_resource(self.root, self.snapshot))

    def test_indexed_row_provenance_is_available_without_labels(self):
        manifest = json.loads((self.root / "active.json").read_text())
        (self.root / "evaluation" / f"{self.snapshot}.json").unlink()
        (self.root / "raw" / manifest["inputs"]["mapping"]["sha256"]).unlink()
        result = suggest(self.root, Query(ROW[3], "legacy", 1994, row_number=3))
        self.assertEqual(result["input"]["citation"]["csv_record"], 2)
        result = suggest(self.root, Query("different", "legacy", 1994, row_number=3))
        self.assertEqual(result["input"]["evidence_status"], "row_not_found")
        self.assertIsNone(result["input"]["citation"])

    def test_baselines_and_filter(self):
        for method in ("exact", "jaccard", "bm25"):
            result = suggest(self.root, Query("Plant Lease", method=method, native_group=NATIVE_GROUP))
            self.assertEqual(result["candidates"][0]["name"], "plant_lease")
            self.assertEqual(result["disposition"], "needs_review")
        result = suggest(self.root, Query("Plant Lease", native_group="alternative"))
        self.assertEqual([r["name"] for r in result["candidates"]], ["lease_plant"])
        self.assertEqual(suggest(self.root, Query("Pllant Leese"))["candidates"][0]["name"], "plant_lease")
        with self.assertRaisesRegex(RetrievalError, "does not exist"):
            suggest(self.root, Query("lease", native_group="missing"))

    def test_abstention_and_stable_ties(self):
        ambiguous = suggest(self.root, Query("depreciation", k=1))
        full = suggest(self.root, Query("depreciation"))
        self.assertIn("close_candidates", ambiguous["reasons"])
        self.assertEqual(ambiguous["candidates"][0], full["candidates"][0])
        self.assertLess(full["candidates"][0]["candidate_id"], full["candidates"][1]["candidate_id"])
        conflict = suggest(self.root, Query("(777) Plant Lease", native_group=NATIVE_GROUP))
        self.assertIn("account_conflict", conflict["reasons"])
        empty = suggest(self.root, Query("!!!"))
        self.assertEqual(empty["reasons"], ["no_candidates"])

    def test_bad_input_unknown_snapshot_and_receipts(self):
        for values in ({"k": True}, {"k": 11}, {"min_margin": float("nan")},
                       {"snapshot": "../../outside"}, {"row_number": 1}, {"native_group": "\x00"}):
            with self.assertRaises(RetrievalError):
                Query("plant", **values)
        with self.assertRaises(RetrievalError) as error:
            suggest(self.root, Query("plant", snapshot="f" * 64))
        self.assertEqual(error.exception.details["code"], "snapshot_unavailable")
        packet = suggest(self.root, Query('lease" OR *', k=1))
        for receipt, key, snapshot, code in (
            (packet["query_id"], 999, self.snapshot, "unknown_candidate"),
            (packet["query_id"], 1, "f" * 64, "incompatible_receipt"),
            ("not_base64!", 1, self.snapshot, "incompatible_receipt"),
        ):
            with self.assertRaises(RetrievalError) as error:
                explain(self.root, receipt, key, snapshot)
            self.assertEqual(error.exception.details["code"], code)

    def test_damaged_active_manifest_reports_a_snapshot_error(self):
        path = self.root / "active.json"
        manifest = json.loads(path.read_text())
        for field in ("database_sha256", "snapshot"):
            with self.subTest(field=field):
                path.write_text(json.dumps(manifest | {field: "incomplete"}))
                with self.assertRaises(RetrievalError) as error:
                    suggest(self.root, Query("plant"))
                self.assertEqual(error.exception.details["code"], "snapshot_unavailable")
        self.assertEqual(suggest(self.root, Query("plant", snapshot=self.snapshot))["snapshot"], self.snapshot)

    def test_query_time_and_output_limits(self):
        with patch("gridcrosswalk.retrieval.QUERY_TIMEOUT", 0):
            with self.assertRaises(RetrievalError) as error:
                suggest(self.root, Query("Lease"))
        self.assertEqual(error.exception.details["code"], "query_timeout")
        with patch("gridcrosswalk.retrieval.MAX_PACKET_BYTES", 128):
            with self.assertRaises(RetrievalError) as error:
                suggest(self.root, Query("Lease"))
        self.assertEqual(error.exception.details["code"], "evidence_budget_exceeded")
