import argparse
import csv
import io
import json
import math
import re
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from statistics import mean

from gridcrosswalk.retrieval import Query, suggest
from gridcrosswalk.sources import digest, json_bytes, verified
from gridcrosswalk.storage import active_snapshot, open_snapshot


def check(root, report):
    manifest, path = active_snapshot(root)
    snapshot = manifest["snapshot"]
    if snapshot != report["snapshot"] or digest(path.read_bytes()) != report["database_sha256"]:
        raise ValueError("expected the published benchmark database")
    with closing(open_snapshot(path)) as db:
        rows = db.execute("SELECT id, normalized, csv_record FROM legacy_row ORDER BY id").fetchall()
    raw = {name: verified((root / "raw" / info["sha256"]).read_bytes(), info)
           for name, info in manifest["inputs"].items()}
    names = sorted({fact["name"] for facts in json.loads(raw["taxonomy"]).values() for fact in facts})
    vocabulary = {name: set(re.findall("[a-z]+", name.lower())) for name in names}
    source_rows = list(csv.DictReader(io.StringIO(raw["mapping"].decode("utf-8-sig"), newline="")))
    judgments = defaultdict(set)
    for row in source_rows:
        if row["row_type"] in ("reported_value", "calculated_value") and row["dbfonly"] != "True":
            gold = row["xbrl_factoid"].strip()
            if gold not in ("", "#N/A"):
                judgments[(row["sched_table_name"], int(row["report_year"]), int(row["row_number"]))].add(gold)
    split = json.loads((root / "partitions" / f"{snapshot}.json").read_text())["assignments"]
    config_path = Path(__file__).with_name("config.json")
    if digest(json_bytes(split)) != json.loads(config_path.read_text())["assignment_sha256"]:
        raise ValueError("unexpected evaluation split")
    ranks = {method: [] for method in ("exact", "jaccard", "bm25", "hybrid")}
    unique_literals = defaultdict(list)
    decisions = Counter()
    for item in rows:
        if split[item["id"]]["partition"] != "test":
            continue
        row = source_rows[item["csv_record"] - 2]
        coordinates = (row["sched_table_name"], int(row["report_year"]), int(row["row_number"]))
        gold_set = judgments[coordinates]
        if len(gold_set) != 1 or (gold := next(iter(gold_set))) not in vocabulary:
            continue
        schedule, year, number = coordinates
        for method in ranks:
            query = Query(row["row_literal"], schedule, year, snapshot, k=10, row_number=number, method=method)
            packet = suggest(root, query)
            returned = [candidate["name"] for candidate in packet["candidates"]]
            if method == "jaccard":
                terms = set(re.findall("[a-z]+", query.row_text.lower()))
                reference = sorted(names, key=lambda name: -len(terms & vocabulary[name]) /
                                   max(1, len(terms | vocabulary[name])))[:10]
                if returned != reference:
                    raise ValueError(f"Jaccard differs at CSV record {item['csv_record']}")
            rank = returned.index(gold) + 1 if gold in returned else None
            ranks[method].append(rank)
            if method == "hybrid":
                unique_literals[item["normalized"]].append(rank == 1)
                if packet["disposition"] == "suggest":
                    decisions["emitted"] += 1
                    decisions["correct"] += rank == 1
    results = {}
    for method, ranking in ranks.items():
        published = report["methods"][method]
        hits = {str(k): sum(rank is not None and rank <= k for rank in ranking) for k in (1, 3, 5, 10)}
        mrr = mean(1 / rank if rank else 0 for rank in ranking)
        ndcg = mean(1 / math.log2(rank + 1) if rank else 0 for rank in ranking)
        if (len(ranking) != published["queries"] or hits != published["hits"]
                or not math.isclose(mrr, published["mrr_at_depth"])
                or not math.isclose(ndcg, published["ndcg_at_depth"])):
            raise ValueError(f"published metrics differ for {method}")
        results[method] = hits
    for key in ("correct", "emitted"):
        if decisions[key] != report["default_operating_point"][key]:
            raise ValueError("default disposition counts differ")
    return {"judged_rows": len(ranks["hybrid"]), "method_hits": results, "suggestions": decisions,
            "distinct_judged_literals": len(unique_literals),
            "hybrid_top1_equal_weight_per_literal": mean(mean(hits) for hits in unique_literals.values())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()
    report_path = Path(__file__).with_name("results") / "quality.json"
    print(json.dumps(check(args.data_dir, json.loads(report_path.read_text())), indent=2))
