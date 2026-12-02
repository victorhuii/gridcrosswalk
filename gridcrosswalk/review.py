import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from .retrieval import integer, invalid, replay, unknown_candidate
from .sources import digest


def record_decision(root, query_id, snapshot, action, candidate_id=None, supersedes=None):
    if action not in ("accept", "reject", "defer"):
        raise invalid("action must be accept, reject or defer.")
    if action != "defer" or candidate_id is not None:
        integer(candidate_id, "candidate_id", 1, 2**63 - 1)
    if supersedes is not None:
        integer(supersedes, "supersedes", 1, 2**63 - 1)
    packet = replay(root, query_id, snapshot)
    candidate = next((item for item in packet["candidates"]
                      if item["candidate_id"] == candidate_id), None)
    if candidate_id is not None and candidate is None:
        raise unknown_candidate()

    root.mkdir(parents=True, exist_ok=True)
    record = {
        "input_sha256": digest(query_id.encode()),
        "snapshot": snapshot,
        "ranker_version": packet["ranker_version"],
        "action": action,
        "candidate_id": candidate_id,
        "supersedes": supersedes,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    review_path = root / "review.sqlite"
    try:
        review_path.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        if review_path.is_symlink():
            raise invalid("The review database must be a local regular file.")
        review_path.chmod(0o600)
    with closing(sqlite3.connect(review_path, timeout=2.0)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("""CREATE TABLE IF NOT EXISTS decision (
            id INTEGER PRIMARY KEY,
            input_sha256 TEXT NOT NULL,
            snapshot TEXT NOT NULL,
            ranker_version TEXT NOT NULL,
            action TEXT NOT NULL CHECK (action IN ('accept', 'reject', 'defer')),
            candidate_id INTEGER,
            supersedes INTEGER UNIQUE REFERENCES decision(id),
            created_at TEXT NOT NULL,
            CHECK (action = 'defer' OR candidate_id IS NOT NULL)
        ) STRICT""")
        with db:
            db.execute("BEGIN IMMEDIATE")
            if supersedes is not None:
                previous = db.execute(
                    "SELECT input_sha256 FROM decision WHERE id = ?", (supersedes,),
                ).fetchone()
                if previous != (record["input_sha256"],):
                    raise invalid("supersedes must refer to a decision for the same receipt.")
                if db.execute("SELECT 1 FROM decision WHERE supersedes = ?", (supersedes,)).fetchone():
                    raise invalid("that decision already has a correction.")
            record["id"] = db.execute(
                """INSERT INTO decision (input_sha256, snapshot, ranker_version, action,
                   candidate_id, supersedes, created_at)
                   VALUES (:input_sha256, :snapshot, :ranker_version, :action,
                   :candidate_id, :supersedes, :created_at)""", record,
            ).lastrowid
    return record
