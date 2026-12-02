import hashlib
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from .project import normalize, project_mapping, project_taxonomy, reason_counts
from .sources import atomic_write, digest, json_bytes, read_bounded, sync_directory, verified

SCHEMA = Path(__file__).with_name("migrations") / "001_initial.sql"
PROJECTION_VERSION = 1


def open_snapshot(path):
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def active_snapshot(root):
    manifest = json.loads((root / "active.json").read_text())
    checksum = manifest["database_sha256"]
    if not re.fullmatch(r"[a-f0-9]{64}", checksum):
        raise ValueError("invalid active database checksum")
    path = root / "snapshots" / f"{checksum}.sqlite"
    return manifest, path


def probe():
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.execute("CREATE VIRTUAL TABLE fts_probe USING fts5(text)")
        connection.execute("CREATE TABLE strict_probe (value TEXT) STRICT")
    return sqlite3.sqlite_version


def build_database(path, schema, sources, rows, occurrences, locations):
    names = sorted({item[0] for item in occurrences})
    concept_ids = {name: index for index, name in enumerate(names, 1)}
    occurrence_ids = {entry[3]: index for index, entry in enumerate(occurrences, 1)}
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(schema.decode())
        with db:
            db.executemany("INSERT INTO source VALUES (?, ?, ?, ?)", [
                (s["sha256"], s["url"], s["revision"], s["bytes"]) for s in sources.values()
            ])
            db.executemany("INSERT INTO legacy_row VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
            db.executemany("INSERT INTO concept VALUES (?, ?, ?)",
                           [(concept_ids[name], name, normalize(name)) for name in names])
            db.execute("INSERT INTO concept_fts(rowid, normalized) SELECT id, normalized FROM concept")
            for name in names:
                text = normalize(name)
                grams = sorted({text[index:index + 3] for index in range(len(text) - 2)})
                db.executemany("INSERT INTO concept_trigram VALUES (?, ?)",
                               [(gram, concept_ids[name]) for gram in grams])
            db.executemany("INSERT INTO concept_occurrence VALUES (?, ?, ?, ?, ?, ?)", [
                (occurrence_ids[pointer], concept_ids[name], sources["taxonomy"]["sha256"],
                 group, account, pointer)
                for name, group, account, pointer in occurrences
            ])
            db.executemany("INSERT INTO concept_location VALUES (?, ?, ?, ?, ?)", [
                (occurrence_ids[parent], pointer, form, schedule, fields)
                for parent, pointer, form, schedule, fields in locations
            ])
            db.execute("INSERT INTO concept_fts(concept_fts) VALUES ('integrity-check')")
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("SQLite integrity check failed")
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("SQLite foreign key check failed")
            counts = {}
            for table in ("source", "legacy_row", "concept", "concept_occurrence",
                          "concept_location", "concept_fts", "concept_trigram"):
                counts[table] = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            if counts["concept_fts"] != len(names) or counts["legacy_row"] != len(rows):
                raise ValueError("index count mismatch")
    return counts


def ingest(root, sources):
    inputs, receipts = {}, {}
    for name, source in sources.items():
        path = root / "raw" / source["sha256"]
        with path.open("rb") as stream:
            inputs[name] = verified(read_bounded(stream, source["bytes"]), source)
        receipts[name] = json.loads(path.with_suffix(".json").read_text())
        if receipts[name]["sha256"] != source["sha256"]:
            raise ValueError("cache receipt checksum mismatch")
    schema = SCHEMA.read_bytes()
    snapshot = digest(json_bytes({
        "sources": {name: s["sha256"] for name, s in sources.items()},
        "projection": PROJECTION_VERSION,
        "schema_sha256": digest(schema),
    }))
    rows, labels, row_rejects, mapping_count = project_mapping(inputs["mapping"], sources["mapping"]["sha256"])
    occurrences, locations, taxonomy_rejects = project_taxonomy(inputs["taxonomy"])
    artifacts = root / "snapshots"
    artifacts.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=artifacts) as directory:
        stage = Path(directory) / "index.sqlite"
        counts = build_database(stage, schema, sources, rows, occurrences, locations)
        with stage.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
            os.fsync(stream.fileno())
        index_path = artifacts / f"{checksum}.sqlite"
        exists_verified = False
        if index_path.exists():
            with index_path.open("rb") as stream:
                exists_verified = hashlib.file_digest(stream, "sha256").hexdigest() == checksum
        if not exists_verified:
            os.replace(stage, index_path)
            sync_directory(artifacts)

    report = {
        "snapshot": snapshot,
        "schema_version": 1,
        "projection_version": PROJECTION_VERSION,
        "database_sha256": checksum,
        "database_bytes": index_path.stat().st_size,
        "inputs": sources,
        "acquisition": receipts,
        "counts": counts,
        "mapping_records": mapping_count,
        "taxonomy_occurrences_input": len(occurrences) + sum(
            reason == "invalid_concept" for _, reason in taxonomy_rejects
        ),
        "taxonomy_locations_examined": len(locations) + sum(
            reason != "invalid_concept" for _, reason in taxonomy_rejects
        ),
        "mapping_reasons": reason_counts(row_rejects),
        "taxonomy_reasons": reason_counts(taxonomy_rejects),
    }
    atomic_write(root / "evaluation" / f"{snapshot}.json", json_bytes(labels))
    atomic_write(root / "quarantine" / f"{snapshot}.json",
                 json_bytes({"mapping": row_rejects, "taxonomy": taxonomy_rejects}))
    atomic_write(root / "manifests" / f"{snapshot}.json", json_bytes(report))
    atomic_write(root / "active.json", json_bytes(report))
    return report
