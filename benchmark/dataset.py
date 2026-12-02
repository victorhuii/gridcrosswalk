import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from gridcrosswalk.partitions import partition
from gridcrosswalk.retrieval import Query, RANKER_VERSION
from gridcrosswalk.sources import digest, json_bytes, verified
from gridcrosswalk.storage import active_snapshot, open_snapshot

CONFIG = Path(__file__).with_name("config.json")
VALUE_TYPES = {"reported_value", "calculated_value"}


@dataclass(frozen=True)
class Case:
    row_id: str
    family: str
    query: Query
    gold: int


def resolve_pointer(source, pointer):
    current = source
    for token in pointer.split("/")[1:]:
        token = token.replace("~1", "/").replace("~0", "~")
        current = current[int(token)] if isinstance(current, list) else current[token]
    return current


def label_status(labels, catalog):
    targets = {item["target"] for item in labels
               if item["target"] not in {"", "#N/A"} and item["dbf_only"] != "True"
               and item["row_type"] in VALUE_TYPES}
    if len(targets) > 1:
        return "conflicting_labels", None
    if targets:
        target = next(iter(targets))
        return ("eligible", catalog[target]) if target in catalog else ("out_of_catalog", None)
    if any(item["dbf_only"] == "True" for item in labels):
        return "dbf_only", None
    if any(item["target"] not in {"", "#N/A"} for item in labels):
        return "unsupported_row_type", None
    return "blank_or_sentinel", None


def audit_partition(rows, assignments):
    if partition(rows) != assignments:
        raise ValueError("split assignments differ from the frozen partition policy")
    groups = defaultdict(list)
    for row in rows:
        membership = assignments[row["id"]]
        groups[membership["partition"]].append(row)
    development = groups["development"]
    test = groups["test"]
    left_families = {assignments[row["id"]]["family"] for row in development}
    right_families = {assignments[row["id"]]["family"] for row in test}
    left_labels = {row["normalized"] for row in development}
    right_labels = {row["normalized"] for row in test}
    left_tokens = [set(label.split()) for label in left_labels]
    left_tokens = [terms for terms in left_tokens if len(terms) >= 3]
    near = 0
    for label in right_labels:
        tokens = set(label.split())
        if len(tokens) < 3:
            continue
        near += any(10 * len(terms & tokens) >= 9 * len(terms | tokens) for terms in left_tokens)
    audit = {
        "overlapping_families": len(left_families & right_families),
        "overlapping_normalized_labels": len(left_labels & right_labels),
        "test_labels_with_near_overlap": near,
        "repeat_rows": {name: len(group) - len({row["normalized"] for row in group})
                        for name, group in sorted(groups.items())},
        "family_row_counts": {name: dict(sorted(Counter(assignments[row["id"]]["family"]
                                                         for row in group).items()))
                              for name, group in sorted(groups.items())},
    }
    if any(audit[key] for key in ("overlapping_families", "overlapping_normalized_labels",
                                  "test_labels_with_near_overlap")):
        raise ValueError("development and test overlap")
    return audit


def load_dataset(root, config, cohorts):
    manifest, path = active_snapshot(root)
    snapshot = manifest["snapshot"]
    if snapshot != config["snapshot"] or RANKER_VERSION != config["ranker_version"]:
        raise ValueError("snapshot or ranker differs from benchmark configuration")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != manifest["database_sha256"]:
            raise ValueError("snapshot database checksum mismatch")
    frozen = json.loads((root / "partitions" / f"{snapshot}.json").read_text())
    assignments = frozen["assignments"]
    if digest(json_bytes(assignments)) != config["assignment_sha256"]:
        raise ValueError("frozen assignment checksum mismatch")
    labels = (root / "evaluation" / f"{snapshot}.json").read_bytes()
    if digest(labels) != config["labels_sha256"]:
        raise ValueError("offline label checksum mismatch")

    with closing(open_snapshot(path)) as db:
        catalog = {r["name"]: r["id"] for r in db.execute("SELECT id, name FROM concept")}
        rows = db.execute("SELECT * FROM legacy_row ORDER BY id").fetchall()
    audit = audit_partition(rows, assignments)
    labels_by_row = defaultdict(list)
    for item in json.loads(labels):
        if assignments[item["row_id"]]["partition"] in cohorts:
            labels_by_row[item["row_id"]].append(item)

    cases = defaultdict(list)
    inventory = {cohort: Counter() for cohort in sorted(cohorts)}
    for row in rows:
        membership = assignments[row["id"]]
        cohort = membership["partition"]
        if cohort not in cohorts:
            continue
        status, gold = label_status(labels_by_row[row["id"]], catalog)
        inventory[cohort][status] += 1
        if gold is not None:
            query = Query(row["literal"], row["schedule"], row["report_year"], snapshot, k=config["depth"],
                          row_number=row["row_number"])
            cases[cohort].append(Case(row["id"], membership["family"], query, gold))
    return manifest, path, audit, inventory, cases


def load_citation_sources(root, manifest):
    mapping, taxonomy = (verified((root / "raw" / manifest["inputs"][key]["sha256"]).read_bytes(),
                                  manifest["inputs"][key]) for key in ("mapping", "taxonomy"))
    return list(csv.DictReader(io.StringIO(mapping.decode("utf-8-sig"), newline=""))), json.loads(taxonomy)


def citation_accuracy(packet, query, sources, manifest):
    mapping, taxonomy = sources
    citation = packet["input"]["citation"]
    legacy_ok = False
    if citation is not None and 2 <= citation["csv_record"] <= len(mapping) + 1:
        row = mapping[citation["csv_record"] - 2]
        source = manifest["inputs"]["mapping"]
        legacy_ok = (row["row_literal"] == query.row_text and row["sched_table_name"] == query.legacy_schedule
                     and int(row["report_year"]) == query.year and int(row["row_number"]) == query.row_number
                     and citation["source_sha256"] == source["sha256"] and citation["url"] == source["url"])
    totals = Counter(legacy_checked=1, legacy_correct=int(legacy_ok))
    for candidate in packet["candidates"]:
        occurrences = candidate["evidence"]["occurrences"]
        totals["taxonomy_checked"] += 1
        if not occurrences:
            continue
        entry = occurrences[0]
        try:
            fact = resolve_pointer(taxonomy, entry["json_pointer"])
            source = manifest["inputs"]["taxonomy"]
            matched = (fact["name"] == candidate["name"] and fact["references"]["account"] == entry["account"]
                       and entry["source_sha256"] == source["sha256"] and entry["url"] == source["url"])
            if location := entry["location"]:
                totals["locations_checked"] += 1
                parent = entry["json_pointer"] + "/references/form_location/"
                fields = resolve_pointer(taxonomy, location["json_pointer"])
                ok = location["json_pointer"].startswith(parent) and all(
                    fields.get(key) == value for key, value in location["fields"].items()
                )
                totals["locations_correct"] += int(ok)
                matched &= ok
            totals["taxonomy_correct"] += int(matched)
        except (KeyError, ValueError, IndexError, TypeError):
            continue
    return totals
