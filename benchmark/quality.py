import argparse
import json
import math
import random
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from statistics import mean

from gridcrosswalk.ranking import baseline, hybrid, query_features
from gridcrosswalk.retrieval import disposition, suggest
from gridcrosswalk.sources import atomic_write, digest, json_bytes
from gridcrosswalk.storage import open_snapshot

from .dataset import CONFIG, citation_accuracy, load_citation_sources, load_dataset

ABLATIONS = ("without_trigrams", "without_account", "without_schedule")


def rank_of(ids, gold):
    return next((index for index, key in enumerate(ids, 1) if key == gold), None)


def rankings(db, query, method):
    text, account = query_features(query.row_text)
    if method in ("exact", "jaccard", "bm25"):
        source_text = query.row_text if method == "jaccard" else text
        return [{"candidate_id": key, "score": score} for key, score in
                baseline(db, source_text, method, limit=query.k)]
    return hybrid(db, text, None if method == "without_account" else account,
                  None if method == "without_schedule" else query.legacy_schedule,
                  None, use_trigrams=method != "without_trigrams")


def score_metrics(ranks, cutoffs):
    count = len(ranks)
    if count == 0:
        return {"queries": 0}
    hits = {str(k): sum(rank is not None and rank <= k for rank in ranks) for k in cutoffs}
    return {
        "queries": count,
        "hits": hits,
        "recall": {k: value / count for k, value in hits.items()},
        "precision": {k: value / (count * int(k)) for k, value in hits.items()},
        "mrr_at_depth": mean(1 / rank if rank else 0 for rank in ranks),
        "ndcg_at_depth": mean(1 / math.log2(rank + 1) if rank else 0 for rank in ranks),
    }


def operating_point(scored, minimum_score, minimum_margin):
    counts = Counter()
    for case, candidates in scored:
        query = replace(case.query, min_score=minimum_score, min_margin=minimum_margin)
        _, account = query_features(query.row_text)
        status, _ = disposition(query, candidates, account)
        if status == "suggest":
            counts["emitted"] += 1
            counts["correct"] += candidates[0]["candidate_id"] == case.gold
    return {"score": minimum_score, "margin": minimum_margin, "queries": len(scored),
            "emitted": counts["emitted"], "correct": counts["correct"],
            "precision": counts["correct"] / counts["emitted"] if counts["emitted"] else None,
            "coverage": counts["emitted"] / len(scored)}


def choose_threshold(scored, config):
    points = [operating_point(scored, score, margin) for score in config["score_grid"]
              for margin in config["margin_grid"]]
    eligible = [point for point in points if point["emitted"] >= config["minimum_development_suggestions"]
                and point["precision"] >= config["minimum_development_precision"]]
    best = max(eligible, key=lambda point: (point["emitted"], point["precision"],
                                          -point["score"], -point["margin"]), default=None)
    return {"selected": best, "grid": points, "configuration_sha256": digest(json_bytes(config))}


def paired_family_interval(families, seed, replicates):
    if len(families) < 3:
        return None
    rng = random.Random(seed)
    pairs = tuple(families.values())
    values = []
    for _ in range(replicates):
        draw = rng.choices(pairs, k=len(pairs))
        values.append(sum(delta for delta, _ in draw) / sum(count for _, count in draw))
    values.sort()
    return [values[int(replicates * 0.025)], values[min(replicates - 1, int(replicates * 0.975))]]


def evaluate(root, config, tuning):
    manifest, path, audit, inventory, cases = load_dataset(root, config, {"test", "quarantine"})
    test = cases["test"]
    if not test:
        raise ValueError("no eligible test cases")
    sources = load_citation_sources(root, manifest)
    methods = ("exact", "jaccard", "bm25", "hybrid", *ABLATIONS)
    by_method = {method: [] for method in methods}
    family_ranks = defaultdict(lambda: defaultdict(list))
    checked = Counter()
    full, failures = [], []
    with closing(open_snapshot(path)) as db:
        names = {r["id"]: r["name"] for r in db.execute("SELECT id, name FROM concept")}
        for case in test:
            result = {method: rankings(db, case.query, method) for method in methods}
            full.append((case, result["hybrid"]))
            ranks = {method: rank_of([item["candidate_id"] for item in value[:case.query.k]], case.gold)
                     for method, value in result.items()}
            for method, rank in ranks.items():
                by_method[method].append(rank)
                family_ranks[case.family][method].append(rank)
            packet = suggest(root, case.query)
            candidate_ids = [item["candidate_id"] for item in packet["candidates"]]
            if candidate_ids != [item["candidate_id"] for item in result["hybrid"][:case.query.k]]:
                raise ValueError("offline ranker differs from the serving path")
            checked.update(citation_accuracy(packet, case.query, sources, manifest))
            if ranks["hybrid"] != 1:
                failures.append({
                    "family": case.family, "csv_record": packet["input"]["citation"]["csv_record"],
                    "gold": names[case.gold], "literal": case.query.row_text, "ranks": ranks,
                    "candidate_pool_hit": rank_of([item["candidate_id"] for item in result["hybrid"]], case.gold) is not None,
                    "disposition": packet["disposition"], "reasons": packet["reasons"],
                    "first": packet["candidates"][0] if packet["candidates"] else None,
                })
    comparisons = {}
    for method in ("jaccard", "bm25"):
        deltas = {family: (sum(int(a == 1) - int(b == 1) for a, b in zip(
            values["hybrid"], values[method], strict=True)), len(values["hybrid"]))
            for family, values in sorted(family_ranks.items())}
        comparisons[method] = paired_family_interval(deltas, config["bootstrap_seed"], config["bootstrap_replicates"])
    chosen = tuning["selected"]
    return {
        "snapshot": manifest["snapshot"], "configuration_sha256": digest(json_bytes(config)),
        "database_sha256": manifest["database_sha256"], "depth": config["depth"],
        "ingest_exclusions": manifest["mapping_reasons"], "raw_mapping_rows": manifest["mapping_records"],
        "split_audit": audit, "test_and_quarantine_inventory": inventory,
        "independently_labeled_no_match_queries": 0,
        "methods": {method: score_metrics(ranks, config["cutoffs"]) for method, ranks in by_method.items()},
        "hybrid_candidate_pool_hits": sum(any(item["candidate_id"] == case.gold for item in candidates)
                                          for case, candidates in full),
        "hybrid_mean_candidate_count": mean(len(candidates) for _, candidates in full),
        "hybrid_r1_delta_interval_by_family": comparisons,
        "families": {family: {method: score_metrics(ranks, config["cutoffs"]) for method, ranks in values.items()}
                     for family, values in sorted(family_ranks.items())},
        "default_operating_point": operating_point(full, 0.42, 0.08),
        "development_selected_operating_point": operating_point(full, chosen["score"], chosen["margin"]) if chosen else None,
        "citations": checked,
        "hybrid_top1_failure_types": dict(Counter("candidate_missing" if not item["candidate_pool_hit"]
                                                 else "candidate_misranked" for item in failures)),
        "hybrid_top1_failures_with_baseline_hit": {
            method: sum(item["ranks"][method] == 1 for item in failures) for method in ("jaccard", "bm25")
        },
    }, failures


def tune(root, config):
    _, path, _, inventory, cases = load_dataset(root, config, {"development"})
    with closing(open_snapshot(path)) as db:
        scored = [(case, rankings(db, case.query, "hybrid")) for case in cases["development"]]
    return choose_threshold(scored, config) | {"development_inventory": inventory["development"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("tune", "evaluate"))
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--frozen", type=Path, default=Path(__file__).with_name("development.json"))
    options = parser.parse_args()
    config = json.loads(CONFIG.read_text())
    if options.stage == "tune":
        report = tune(options.data_dir, config)
    else:
        tuning = json.loads(options.frozen.read_text())
        if tuning["configuration_sha256"] != digest(json_bytes(config)):
            raise ValueError("development threshold lock does not match configuration")
        report, failures = evaluate(options.data_dir, config, tuning)
        atomic_write(options.output / "failures-local.json", json_bytes(failures))
    atomic_write(options.output / f"{options.stage}.json", json_bytes(report))


if __name__ == "__main__":
    main()
