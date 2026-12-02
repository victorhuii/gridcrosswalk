import csv
import io
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from gridcrosswalk.project import project_mapping, project_taxonomy
from gridcrosswalk.sources import cache_source, digest
from gridcrosswalk.storage import active_snapshot, ingest, open_snapshot, probe

HEADER = ["sched_table_name", "report_year", "row_number", "row_literal", "xbrl_factoid", "row_type", "dbfonly", "notes"]
ROW = ["legacy", "1994", "3", "(４１３) Plant—Lease", "answer_only", "reported_value", "", "private annotation"]
FORM_LOCATION = {"Form": "Form 1", "Schedule": "Plant", "Row": "3"}
TAXONOMY = {"group/~": [{"name": "plant_lease", "references": {
    "account": "413", "form_location": [FORM_LOCATION, FORM_LOCATION],
}}]}


def mapping(*rows):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(HEADER)
    writer.writerows(rows)
    return stream.getvalue().encode()


class ProjectionTests(unittest.TestCase):
    def test_mapping_projection_and_deduplication(self):
        conflict = ROW.copy()
        conflict[2] = "4"
        other = conflict.copy()
        other[3] = "Other literal"
        empty = ROW.copy()
        empty[2:4] = ["5", "---"]
        rows, labels, rejected, count = project_mapping(mapping(ROW, ROW, conflict, other, empty, ["short"]), "source")
        self.assertEqual(count, 6)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][-2:], (ROW[3], "413 plant lease"))
        self.assertEqual([item["target"] for item in labels], ["answer_only"] * 2)
        self.assertEqual(rejected, [(3, "duplicate_row"), (4, "conflicting_coordinate"),
                                   (5, "conflicting_coordinate"), (6, "empty_literal"),
                                   (7, "wrong_column_count")])

    def test_required_fields(self):
        with self.assertRaisesRegex(ValueError, "required fields"):
            project_mapping(b"row_literal\nexample\n", "source")
        with self.assertRaisesRegex(ValueError, "references"):
            project_taxonomy(b'{"group":[{"name":"missing_refs"}]}')
        with self.assertRaisesRegex(ValueError, "duplicate JSON"):
            project_taxonomy(b'{"group":[],"group":[]}')

    def test_taxonomy_pointers_and_deduplication(self):
        occurrences, locations, rejects = project_taxonomy(json.dumps(TAXONOMY).encode())
        self.assertEqual(occurrences, [("plant_lease", "group/~", "413", "/group~1~0/0")])
        self.assertEqual(len(locations), 1)
        self.assertEqual(locations[0][1], "/group~1~0/0/references/form_location/0")
        self.assertEqual(rejects, [("/group~1~0/0/references/form_location/1", "duplicate_location")])


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def cache(self, mapping_bytes, taxonomy_bytes=None):
        if taxonomy_bytes is None:
            taxonomy_bytes = json.dumps(TAXONOMY).encode()
        sources = {}
        for name, data in {"mapping": mapping_bytes, "taxonomy": taxonomy_bytes}.items():
            path = self.root / name
            path.write_bytes(data)
            source = {"sha256": digest(data), "bytes": len(data), "url": name, "revision": "test"}
            cache_source(self.root, source, path)
            sources[name] = source
        return sources

    def test_same_inputs_and_read_only_indexes(self):
        self.assertTrue(probe())
        source = self.cache(mapping(ROW))
        first = ingest(self.root, source)
        self.assertEqual(ingest(self.root, source), first)
        manifest, index = active_snapshot(self.root)
        self.assertEqual(manifest, first)
        label_path = self.root / "evaluation" / f"{first['snapshot']}.json"
        self.assertIn("answer_only", label_path.read_text())
        label_path.unlink()
        (self.root / "raw" / source["mapping"]["sha256"]).unlink()
        self.assertNotIn(b"answer_only", index.read_bytes())
        self.assertNotIn(b"private annotation", index.read_bytes())
        with closing(open_snapshot(index)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM concept_fts WHERE concept_fts MATCH ?", ("lease",)).fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM concept_trigram WHERE gram = ?", ("lea",)).fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT account FROM concept_occurrence").fetchone()[0], "413")
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM concept")

    def test_inspect_detects_modified_content_and_build_repairs_it(self):
        sources = self.cache(mapping(ROW))
        original = ingest(self.root, sources)
        _, path = active_snapshot(self.root)
        command = [sys.executable, "-m", "gridcrosswalk", "--data-dir", str(self.root), "inspect"]
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE legacy_row SET literal = 'changed fixture'")
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone(), ("ok",))
        inspected = subprocess.run(command, text=True, capture_output=True, timeout=10)
        self.assertNotEqual(inspected.returncode, 0)
        self.assertIn("checksum mismatch", inspected.stderr)
        self.assertEqual(ingest(self.root, sources), original)
        verified = subprocess.run(command, text=True, capture_output=True, check=True, timeout=10)
        self.assertEqual(json.loads(verified.stdout)["database_sha256"], original["database_sha256"])

    def test_bad_update_leaves_previous_active(self):
        first = ingest(self.root, self.cache(mapping(ROW)))
        broken = self.cache(mapping(ROW), b'{"group":[{"name":"missing_refs"}]}')
        with self.assertRaises(ValueError):
            ingest(self.root, broken)
        self.assertEqual(active_snapshot(self.root)[0], first)

    def test_interrupted_publication_then_success(self):
        old = ingest(self.root, self.cache(mapping(ROW)))
        _, old_index = active_snapshot(self.root)
        new_row = ROW.copy()
        new_row[3] = "Different literal"
        new_sources = self.cache(mapping(new_row))
        from gridcrosswalk.storage import atomic_write

        def fail_promotion(path, data):
            if path.name == "active.json":
                raise OSError("simulated interruption")
            atomic_write(path, data)

        with closing(open_snapshot(old_index)) as reader:
            with patch("gridcrosswalk.storage.atomic_write", side_effect=fail_promotion):
                with self.assertRaisesRegex(OSError, "simulated interruption"):
                    ingest(self.root, new_sources)
            self.assertEqual(active_snapshot(self.root)[0], old)
            new = ingest(self.root, new_sources)
            self.assertNotEqual(new["snapshot"], old["snapshot"])
            self.assertEqual(reader.execute("SELECT literal FROM legacy_row").fetchone()[0], ROW[3])
            with closing(open_snapshot(active_snapshot(self.root)[1])) as current:
                self.assertEqual(current.execute("SELECT literal FROM legacy_row").fetchone()[0], new_row[3])
