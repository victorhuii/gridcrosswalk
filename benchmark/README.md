# GridCrosswalk benchmark

The benchmark uses legacy FERC Form 1 row literals as queries and Catalyst Cooperative's curated PUDL crosswalk as a single-reference judgment. The repository pins the mapping commit, taxonomy bytes, partition, and offline answer file hash. The actual rows and labels are built locally. A judged positive has exactly one non-sentinel target among reported or calculated values, is supported in the modern schema, and has an exact name in the pinned taxonomy. Blank, out-of-catalog, unsupported, DBF-only and conflicting labels are counted as exclusions. Independently adjudicated no-match judgments are unavailable. A blank does not show that no valid mapping exists.

The Phase 2 partition holds out entire legacy schedule families and quarantines test rows with exact or near normalized duplicates in development. The audit recomputes it and independently tests literal and token-set overlap. Repeated queries within a family remain in the primary row-weighted result. The source selection was previously used in a feasibility pilot, so this is a family-held-out study on a known release. A prospective release is needed to establish temporal generalization.

## Reproduce

Run from the repository root after the documented environment setup. The two fetches are pinned and checksum-verified. Subsequent commands run offline.

```shell
python3 -m gridcrosswalk fetch
python3 -m gridcrosswalk build
python3 -m gridcrosswalk.partitions
python3 -m benchmark.quality tune --output artifacts/reproduce
python3 -m benchmark.quality evaluate --output artifacts/reproduce
```

The tune command reads only development judgments for scoring. It compares the declared score and margin grid while retaining the account conflict and lexical floor rules. Choose maximum coverage with at least 20 emitted suggestions and at least 90% development precision. Break ties by precision, then lower cutoffs. Keep all grid results in the committed development lock. Report both the deployed operating point and the development-selected result. No held-out threshold selection.

The evaluator uses a single shared catalog and ranking depth of ten. Exact normalized name, whole-catalog Jaccard and FTS5 BM25 are compared with the deployed hybrid. Ablations drop the trigram candidate lane and similarity (renormalizing the remaining lexical weights), the account signal, or the schedule signal. Only the trigram ablation can change the candidate pool. Retain unreturned targets as zeroes. With one reference, Recall@k equals hit rate. Precision@k divides the hit count by k times the number of queries, including short result lists. MRR and binary nDCG are truncated at ten. Pool recall checks every hybrid candidate before truncation, which shares the same membership as the candidate union before reranking.

The paired family bootstrap resamples scored test families with replacement, weighting each sampled family by its number of eligible rows when computing the aggregate difference in Recall@1. Small numbers of families and family concentration limit the interpretation of the interval. Citation accuracy verifies returned anchors and fields against the raw CSV/JSON using an independent resolver. It measures source fidelity even if the referenced concept is an incorrect mapping. No generated answers are evaluated.

The evaluator writes aggregate results plus an ignored local file with individual failure rows. Credit Catalyst Cooperative and PUDL for source metadata and judgments. See the root README and pinned source lock for terms and acquisition URLs.

## Systems and charts

Activate the MCP environment described in the root README, then run the systems benchmark. The sample and repetitions are pinned in the config. The worker test opens independent read-only connections and measures response equality, elapsed time and batch throughput. The MCP test uses one real local stdio subprocess and verifies each response against the in-process path. The index build and synthetic one-row update use temporary data stores. The source data files and active snapshot stay in the original store.

```shell
python3 -m benchmark.systems --output artifacts/reproduce/systems.json
cp artifacts/reproduce/evaluate.json artifacts/reproduce/quality.json
```

Charts use Matplotlib 3.11.2, which is optional for running either evaluation. Run the chart module with that package available to plot the reproduced JSON.

```shell
python3 -m benchmark.charts --results artifacts/reproduce
```

Quality output should reproduce exactly on the pinned snapshot and runtime. Timings and RSS vary. Read the published tables and system conditions before comparing a new timing run. [Results and charts](RESULTS.md) · [Failure analysis](FAILURES.md)
