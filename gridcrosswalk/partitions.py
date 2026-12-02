import argparse
import json
import re
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from .sources import atomic_write, digest, json_bytes
from .storage import active_snapshot, open_snapshot

FAMILIES = (
    ("f1_income_stmnt", "f1_incm_stmnt_2", "f1_reconrpt_netinc"),
    ("f1_bal_sheet_cr", "f1_comp_balance_db"),
    ("f1_elctrc_oper_rev", "f1_elc_oper_rev_nb"),
    ("f1_106_2009", "f1_106a_2009", "f1_106b_2009"),
)


def family(schedule):
    for group in FAMILIES:
        if schedule in group:
            return group[0]
    return re.sub(r"_(?:19|20)[0-9]{2}$|_(?:a|b|detail|notes|totals)$", "", schedule)


def partition(rows):
    assignments, inverted, tokens = {}, defaultdict(set), {}
    by_literal = defaultdict(set)
    for row in rows:
        row_id = row["id"]
        group = family(row["schedule"])
        bucket = int(digest(f"ferc-family-v1:{group}".encode())[:8], 16) % 5
        held_out = group in {"f1_bal_sheet_cr", "f1_elctrc_oper_rev"} or bucket == 0
        assignments[row_id] = {"family": group, "partition": "test" if held_out else "development"}
        by_literal[row["normalized"]].add(row_id)
        tokens[row_id] = set(row["normalized"].split())
        if len(tokens[row_id]) >= 3:
            for token in tokens[row_id]:
                inverted[token].add(row_id)
    development = {key for key, value in assignments.items() if value["partition"] == "development"}
    for row in rows:
        row_id = row["id"]
        if row_id in development:
            continue
        reason = None
        if by_literal[row["normalized"]] & development:
            reason = "exact_overlap"
        elif len(tokens[row_id]) >= 3:
            neighbors = set().union(*(inverted[token] for token in tokens[row_id])) & development
            for other in neighbors:
                if len(tokens[row_id] & tokens[other]) * 10 >= len(tokens[row_id] | tokens[other]) * 9:
                    reason = "near_overlap"
                    break
        if reason:
            assignments[row_id].update(partition="quarantine", reason=reason)
    return assignments


def freeze(root):
    manifest, path = active_snapshot(root)
    with closing(open_snapshot(path)) as db:
        rows = db.execute("SELECT id, schedule, normalized FROM legacy_row ORDER BY id").fetchall()
    assignments = partition(rows)
    retained_families = {item["family"]: item["partition"] for item in assignments.values()
                         if item["partition"] != "quarantine"}
    result = {
        "snapshot": manifest["snapshot"],
        "policy": "ferc-family-v1",
        "assignment_sha256": digest(json_bytes(assignments)),
        "counts": dict(Counter(item["partition"] for item in assignments.values())),
        "family_counts": dict(Counter(retained_families.values())),
        "quarantine_reasons": dict(Counter(item["reason"] for item in assignments.values() if "reason" in item)),
    }
    output = root / "partitions" / f"{manifest['snapshot']}.json"
    payload = json_bytes({"manifest": result, "assignments": assignments})
    if output.exists():
        if output.read_bytes() != payload:
            raise ValueError("partition already frozen with different assignments")
    else:
        atomic_write(output, payload)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    print(json.dumps(freeze(parser.parse_args().data_dir), sort_keys=True, indent=2))
