import base64
import binascii
import json
import math
import re
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass

from .ranking import HYBRID, JACCARD, METHODS, baseline, hybrid, query_features
from .sources import json_bytes
from .storage import active_snapshot, open_snapshot

RANKER_VERSION = "ferc-lexical-v1"
QUERY_TIMEOUT = 2.0
MAX_RECEIPT = 8192
MAX_PACKET_BYTES = 24 * 1024
HASH_PATTERN = r"[a-f0-9]{64}"


class RetrievalError(ValueError):
    def __init__(self, code, message, hint):
        super().__init__(message)
        self.details = {"code": code, "message": message, "hint": hint}


def invalid(message):
    return RetrievalError("invalid_input", message, "Check the documented request fields.")


def unavailable():
    return RetrievalError("snapshot_unavailable", "Requested snapshot is unavailable.",
                          "Build the pinned snapshot and check its manifest.")


def unknown_candidate():
    return RetrievalError("unknown_candidate", "Candidate is outside the requested result or snapshot.",
                          "Use the candidate ID from the original suggestion.")


def invalid_receipt():
    return RetrievalError("incompatible_receipt", "Receipt does not match this snapshot, artifact or ranker.",
                          "Run suggest again and use the returned query_id.")


def bounded_text(value, field, maximum, optional=False):
    if value is None and optional:
        return
    if (not isinstance(value, str) or not 0 < len(value) <= maximum or not value.strip()
            or any(ord(character) < 32 or 0xD800 <= ord(character) <= 0xDFFF for character in value)):
        raise invalid(f"{field} must be nonblank text of at most {maximum} characters without control characters.")


def integer(value, field, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise invalid(f"{field} must be an integer between {minimum} and {maximum}.")


@dataclass(frozen=True)
class Query:
    row_text: str
    legacy_schedule: str | None = None
    year: int | None = None
    snapshot: str | None = None
    k: int = 3
    row_number: int | None = None
    native_group: str | None = None
    method: str = HYBRID
    min_score: float = 0.42
    min_margin: float = 0.08

    def __post_init__(self):
        bounded_text(self.row_text, "row_text", 512)
        bounded_text(self.legacy_schedule, "legacy_schedule", 96, optional=True)
        bounded_text(self.native_group, "native_group", 160, optional=True)
        if self.legacy_schedule is not None and not re.fullmatch(r"[a-zA-Z0-9_]+", self.legacy_schedule):
            raise invalid("legacy_schedule must be a DBF schedule identifier.")
        if self.year is not None:
            integer(self.year, "year", 1900, 2100)
        if self.snapshot is not None and (
            not isinstance(self.snapshot, str) or not re.fullmatch(HASH_PATTERN, self.snapshot)
        ):
            raise invalid("snapshot must be a lowercase SHA-256 identifier.")
        if self.row_number is not None:
            integer(self.row_number, "row_number", 0, 999999)
            if self.year is None or self.legacy_schedule is None:
                raise invalid("row_number requires both legacy_schedule and year.")
        integer(self.k, "k", 1, 10)
        if self.method not in METHODS:
            raise invalid("method must be exact, jaccard, bm25 or hybrid.")
        for value, name in ((self.min_score, "min_score"), (self.min_margin, "min_margin")):
            if type(value) not in (int, float) or not 0 <= value <= 1 or not math.isfinite(value):
                raise invalid(f"{name} must be a finite number between zero and one.")
        text, _ = query_features(self.row_text)
        if len(text) > 512 or len(text.split()) > 32:
            raise invalid("normalized row_text may contain at most 512 characters and 32 terms.")


def resolve_snapshot(root, snapshot):
    if snapshot is not None and (not isinstance(snapshot, str) or not re.fullmatch(HASH_PATTERN, snapshot)):
        raise invalid("snapshot must be a lowercase SHA-256 identifier.")
    try:
        if snapshot is None:
            manifest, path = active_snapshot(root)
        else:
            manifest = json.loads((root / "manifests" / f"{snapshot}.json").read_text())
            checksum = manifest["database_sha256"]
            if not re.fullmatch(HASH_PATTERN, checksum):
                raise unavailable()
            path = root / "snapshots" / f"{checksum}.sqlite"
        if not re.fullmatch(HASH_PATTERN, manifest["snapshot"]):
            raise unavailable()
        if (snapshot is not None and manifest["snapshot"] != snapshot) or not path.is_file():
            raise unavailable()
        if manifest["schema_version"] != 1:
            raise RetrievalError("snapshot_incompatible", "Snapshot schema is unsupported.", "Build a compatible snapshot.")
        return manifest, path
    except RetrievalError:
        raise
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise unavailable() from error


@contextmanager
def read_database(path):
    deadline = time.monotonic() + QUERY_TIMEOUT
    db = None
    try:
        db = open_snapshot(path)
        db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        yield db
        if time.monotonic() >= deadline:
            raise RetrievalError("query_timeout", "Snapshot query exceeded its budget.", "Try fewer terms or a native group.")
    except sqlite3.Error as error:
        if getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_INTERRUPT:
            raise RetrievalError("query_timeout", "Snapshot query exceeded its budget.",
                                 "Try fewer terms or a native group.") from error
        raise RetrievalError("snapshot_read_error", "SQLite could not read this snapshot.",
                             "Inspect or rebuild the index from the pinned inputs.") from error
    finally:
        if db is not None:
            db.close()


def bounded_packet(packet):
    if len(json_bytes(packet)) > MAX_PACKET_BYTES:
        raise RetrievalError("evidence_budget_exceeded", "Evidence exceeds the response budget.",
                             "Request fewer candidates or consult the local source manifest.")
    return packet


def cited_input(db, query):
    result = {"kind": "user_supplied", "citation": None, "evidence_status": "coordinates_missing"}
    if query.legacy_schedule is None or query.year is None:
        return result
    rows = db.execute(
        """SELECT r.id, r.row_number, r.csv_record, r.source_sha256, s.url, s.revision
           FROM legacy_row r JOIN source s ON r.source_sha256 = s.sha256
           WHERE r.schedule = ? AND r.report_year = ? AND r.literal = ?
             AND (? IS NULL OR r.row_number = ?) ORDER BY r.row_number LIMIT 2""",
        (query.legacy_schedule, query.year, query.row_text, query.row_number, query.row_number),
    ).fetchall()
    if len(rows) == 1:
        row = dict(rows[0])
        return {"kind": "indexed_row", "row_id": row.pop("id"), "row_number": row.pop("row_number"),
                "citation": row, "evidence_status": "verified"}
    result["evidence_status"] = "ambiguous_row" if rows else "row_not_found"
    return result


def compact(value, limit=200):
    if isinstance(value, str) and len(value) > limit:
        return value[:limit - 1] + "…"
    return value


def evidence(db, candidate, group=None, limit=2):
    count = db.execute(
        """SELECT COUNT(*) FROM concept_occurrence WHERE concept_id = ?
           AND (? IS NULL OR native_group = ?)""",
        (candidate["candidate_id"], group, group),
    ).fetchone()[0]
    rows = db.execute(
        """SELECT o.id, o.native_group, o.account, o.json_pointer, o.source_sha256, s.url, s.revision
           FROM concept_occurrence o JOIN source s ON s.sha256 = o.source_sha256
           WHERE o.concept_id = ? AND (? IS NULL OR o.native_group = ?)
           ORDER BY (o.id IS ?) DESC, o.id LIMIT ?""",
        (candidate["candidate_id"], group, group, candidate.get("occurrence_id"), limit),
    ).fetchall()
    cited = []
    for row in rows:
        location = db.execute(
            """SELECT json_pointer, fields FROM concept_location WHERE occurrence_id = ?
               ORDER BY COALESCE(form = 'Form 1' AND
                 substr(schedule, 1, instr(schedule, ' - ') - 1) = ?, 0) DESC,
                 COALESCE(form = 'Form 1', 0) DESC, json_pointer LIMIT 1""",
            (row["id"], candidate.get("native_page")),
        ).fetchone()
        entry = {key: row[key] for key in ("source_sha256", "url", "revision", "json_pointer")}
        entry.update(native_group=compact(row["native_group"]), account=compact(row["account"]), location=None)
        if location:
            keys = ("Form", "Schedule", "Row", "Column", "Period", "ValueType")
            fields = json.loads(location["fields"])
            entry["location"] = {"json_pointer": location["json_pointer"],
                                 "fields": {key: compact(fields[key]) for key in keys if key in fields}}
        cited.append(entry)
    return {"occurrences": cited, "omitted_occurrences": count - len(cited)}


def encode_receipt(query, manifest):
    payload = {"ranker": RANKER_VERSION, "database": manifest["database_sha256"],
               "query": asdict(query) | {"snapshot": manifest["snapshot"]}}
    return base64.urlsafe_b64encode(json_bytes(payload)).decode().rstrip("=")


def decode_receipt(query_id, snapshot):
    if not isinstance(query_id, str) or not 1 <= len(query_id) <= MAX_RECEIPT or not re.fullmatch(r"[A-Za-z0-9_-]+", query_id):
        raise invalid_receipt()
    try:
        raw = base64.b64decode(query_id + "=" * (-len(query_id) % 4), altchars=b"-_", validate=True)
        payload = json.loads(raw)
        query = Query(**payload["query"])
        if query.snapshot is None or snapshot != query.snapshot or payload["ranker"] != RANKER_VERSION:
            raise invalid_receipt()
        return query
    except (ValueError, TypeError, KeyError, binascii.Error, RecursionError) as error:
        raise invalid_receipt() from error


def disposition(query, candidates, account):
    if query.method != HYBRID:
        return "needs_review", ["reference_method"]
    if not candidates:
        return "needs_review", ["no_candidates"]
    best = candidates[0]
    reasons = []
    if best["score"] < query.min_score or best["features"]["lexical"] < 0.35:
        reasons.append("weak_lexical_evidence")
    if len(candidates) > 1 and best["score"] - candidates[1]["score"] + 1e-12 < query.min_margin:
        reasons.append("close_candidates")
    if account and best["has_account"] and not best["features"]["account"]:
        reasons.append("account_conflict")
    return ("needs_review", reasons) if reasons else ("suggest", [])


def suggest(root, query):
    manifest, path = resolve_snapshot(root, query.snapshot)
    text, account = query_features(query.row_text)
    with read_database(path) as db:
        if query.native_group and db.execute(
            "SELECT 1 FROM concept_occurrence WHERE native_group = ? LIMIT 1", (query.native_group,)
        ).fetchone() is None:
            raise invalid("native_group does not exist in this snapshot.")
        source_input = cited_input(db, query)
        if query.method == HYBRID:
            candidates = hybrid(db, text, account, query.legacy_schedule, query.native_group) if text else []
        else:
            baseline_text = query.row_text if query.method == JACCARD else text
            scores = baseline(db, baseline_text, query.method, query.native_group, query.k) if text else []
            candidates = []
            for key, score in scores:
                name = db.execute("SELECT name FROM concept WHERE id = ?", (key,)).fetchone()[0]
                candidates.append({"candidate_id": key, "name": name, "score": score,
                                   "features": {query.method: score}})
        status, reasons = disposition(query, candidates, account)
        results = []
        for candidate in candidates[:query.k]:
            gaps = []
            if query.method == HYBRID:
                if not account:
                    gaps.append("no_explicit_account_hint")
                elif not candidate["has_account"]:
                    gaps.append("no_native_account_reference")
                if not candidate["features"]["schedule"]:
                    gaps.append("no_schedule_evidence")
            results.append({
                "candidate_id": candidate["candidate_id"],
                "name": compact(candidate["name"], 512),
                "score": candidate["score"],
                "features": candidate["features"],
                "evidence_gaps": gaps,
                "resource_uri": f"ferc://snapshot/{manifest['snapshot']}/concept/{candidate['candidate_id']}",
                "evidence": evidence(db, candidate, query.native_group, limit=1),
            })
        return bounded_packet({
            "snapshot": manifest["snapshot"],
            "ranker_version": RANKER_VERSION,
            "method": query.method,
            "query_id": encode_receipt(query, manifest),
            "input": source_input | {"row_text": query.row_text, "legacy_schedule": query.legacy_schedule,
                                      "year": query.year, "account_hint": account},
            "disposition": status,
            "reasons": reasons,
            "candidates": results,
            "candidates_considered": len(candidates),
        })


def replay(root, query_id, snapshot):
    query = decode_receipt(query_id, snapshot)
    packet = suggest(root, query)
    if packet["query_id"] != query_id:
        raise invalid_receipt()
    return packet


def explain(root, query_id, candidate_id, snapshot):
    integer(candidate_id, "candidate_id", 1, 2**63 - 1)
    packet = replay(root, query_id, snapshot)
    for rank, candidate in enumerate(packet["candidates"], 1):
        if candidate["candidate_id"] == candidate_id:
            return {key: value for key, value in packet.items() if key != "candidates"} | {
                "rank": rank, "candidate": candidate,
            }
    raise unknown_candidate()


def manifest_resource(root, snapshot):
    manifest, _ = resolve_snapshot(root, snapshot)
    return bounded_packet({key: manifest[key] for key in (
        "snapshot", "schema_version", "projection_version", "database_sha256", "counts", "inputs"
    )})


def concept_resource(root, snapshot, candidate_id):
    integer(candidate_id, "candidate_id", 1, 2**63 - 1)
    manifest, path = resolve_snapshot(root, snapshot)
    with read_database(path) as db:
        row = db.execute("SELECT name FROM concept WHERE id = ?", (candidate_id,)).fetchone()
        if row is None:
            raise unknown_candidate()
        return bounded_packet({
            "snapshot": manifest["snapshot"], "candidate_id": candidate_id, "name": compact(row["name"], 512),
            "evidence": evidence(db, {"candidate_id": candidate_id}, limit=4),
        })
