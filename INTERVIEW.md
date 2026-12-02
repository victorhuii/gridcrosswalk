# Interviewing with GridCrosswalk

## 30 seconds

“A utility analyst comparing filing years can encounter an old row like ‘Exp. of Elec. Plt. Leas. to Others.’ Which modern reporting concept does it mean? GridCrosswalk searches a pinned taxonomy, shows the source on each side, and flags close calls for review. It put the reference first for 328 of 360 held-out rows. Token Jaccard, the strongest simple baseline at rank one, got 314.” [Example](WALKTHROUGH.md) · [Results](benchmark/RESULTS.md)

## Two-minute recruiter explanation

**First 30 seconds.** Open the public demo and select the plant lease expense. Explain the practical error an analyst wants to avoid. Two labels can share almost every word and still describe different assets, liabilities or expenses. A wrong mapping can silently change what a historical series measures. The target user is a data maintainer reviewing those mappings. [Public demo](https://gridcrosswalk.pages.dev/) · [Problem and source](RESEARCH.md)

**Next 45 seconds.** Expand the leading candidate. Point to the legacy CSV record, native account 413 and taxonomy location. PUDL supplies the source records and the reference mappings. The project adds reproducible ingestion, a way to search the entire taxonomy and a way to replay the evidence for a particular answer. The browser shows recorded examples. A local CLI or MCP client accepts a new row. [Worked query](WALKTHROUGH.md) · [Client and deployment](DEPLOYMENT.md)

**Final 45 seconds.** Switch to the plant-total example. The first two scores differ by about 0.037, below the 0.08 margin for issuing a suggestion. The reviewer can inspect either candidate. Across the held-out positive rows, the service issued 254 suggestions and eight were wrong. That is why a reviewer still owns the mapping decision. A useful next evaluation would ask a domain expert to judge unmappable rows from a later release. [Deferral logic](gridcrosswalk/retrieval.py#L231) · [Failure analysis](benchmark/FAILURES.md)

## Five-minute technical walkthrough

Run from the checkout after the documented install and data build. Activate the environment with the MCP extra installed. [Setup](DEPLOYMENT.md)

1. **0:00–1:00 · Trace the inputs.** Run the inspection command below. Show the source lock and migration. Explain the separate evaluator export and why a query must work with the answer file removed. [Projection](gridcrosswalk/project.py) · [Schema](gridcrosswalk/migrations/001_initial.sql) · [Isolation and recovery tests](tests/test_ingestion.py)
2. **1:00–2:00 · Trace a real lookup.** Run the lease query below. Locate CSV record 514, the concept `expenses_of_electric_plant_leased_to_others` and account 413. Explain why a character overlap can retrieve “leased” from “Leas.” and why a global candidate lane matters when the legacy schedule is missing. [Candidate generation and ranking](gridcrosswalk/ranking.py#L107) · [Score arithmetic](WALKTHROUGH.md)
3. **2:00–3:00 · Reproduce a client call.** Run the installed-client smoke test. It launches a server, discovers the tools, calls suggest and explain, reads two resource types and checks an unknown snapshot. Explain that replay requires both the original artifact and the matching ranker version. [Real client](scripts/smoke_installed.py) · [Replay validation](gridcrosswalk/retrieval.py#L300)
4. **3:00–4:00 · Defend one result.** Open the benchmark table and compare first versus tenth rank. Jaccard and the hybrid each found 348 references by rank ten. Show the ablation that removes trigrams, then the schedule ablation with unchanged ranking metrics. [Metrics](benchmark/quality.py) · [Full comparison](benchmark/RESULTS.md)
5. **4:00–5:00 · Diagnose a miss.** Open failure record 545. The word “lines” in a summation instruction retrieved an overhead-lines candidate. The reference was absent from the candidate pool. Reranking the same pool cannot recover it. Explain how you would test instruction removal on development examples and preserve a later release for evaluation. [Error record](benchmark/FAILURES.md) · [Split implementation](gridcrosswalk/partitions.py)

```sh
source .venv/bin/activate
python3 -m gridcrosswalk inspect
python3 -m gridcrosswalk suggest '(413) Exp. of Elec. Plt. Leas. to Others' \
  --legacy-schedule f1_accumdepr_prvsn --year 1994 --row-number 4
python3 scripts/smoke_installed.py --data-dir data
```

## Questions worth practicing

**What does this add to PUDL?** PUDL maintains the published crosswalk. GridCrosswalk uses it as an offline reference to test a reviewer workflow. Given a row and its coordinates, the reviewer gets plausible concepts, the evidence for each and a reason when the system defers. No upstream adoption or time savings have been measured. [Prior work](RESEARCH.md) · [Query service](gridcrosswalk/retrieval.py)

**Where do MCP and RAG fit?** MCP gives a host a standard way to discover tools and read resources. Here a local subprocess exposes suggest and explain plus snapshot and concept resources. A RAG host can pass the retrieved evidence into a model. Retrieval works on its own, and citation checks can test it directly without generating an answer. [MCP adapter](gridcrosswalk/mcp_server.py) · [Protocol tests](tests/test_interfaces.py) · [Citation results](AUDIT.md)

**Why SQLite and immutable snapshots?** The locked inputs fit on one laptop. The builder stages rows, concepts, occurrences, FTS5 entries and trigram postings, then publishes a completed snapshot. Readers use read-only handles. Inspection verifies the published database against its checksum. A failed build leaves the active snapshot available. [Build and promotion](gridcrosswalk/storage.py) · [Schema](gridcrosswalk/migrations/001_initial.sql) · [Recovery evidence](tests/test_ingestion.py)

**How does hybrid search work?** Exact lookup, BM25 token matches and trigram overlap each contribute up to 48 candidates. Reranking combines lexical similarity with native account and schedule evidence. A schedule acts as a soft signal unless the caller supplies an explicit native group filter. Sorting by concept ID breaks ties deterministically. The system defers on weak evidence, close scores or a conflicting account. [Algorithms](gridcrosswalk/ranking.py) · [Review rules](gridcrosswalk/retrieval.py#L231) · [Ablations](benchmark/RESULTS.md)

**What evidence supports the accuracy claim?** The evaluator holds out schedule families, quarantines cross-partition duplicates and uses PUDL's single recorded reference. Threshold selection happens on development data. An independent raw-input replay recomputed the held-out counts. Row-weighted Recall@1 was 91.1%, falling to 88.2% when each distinct normalized literal had equal weight. This is one previously studied release with three scored families and no independently judged unmappable cohort. [Dataset](benchmark/dataset.py) · [Independent checker](benchmark/crosscheck.py) · [Cohort limits](AUDIT.md)

**What accuracy and latency trade-off would you offer?** On the original warm local workload, BM25 had 1.37 ms p95 and 86.9% Recall@1. The single-worker hybrid had 6.55 ms p95 and 91.1% Recall@1. Throughput fell when testing four workers, so adding worker threads would need a different workload and new measurements. For repeated interactive queries the persistent MCP process avoids repeated interpreter startup. [Timing driver](benchmark/systems.py) · [Original and repeat timings](AUDIT.md)

**Which alternatives did you reject or defer?** Full-catalog Jaccard is a strong transparent reference and ties the hybrid at rank ten. Embeddings might help abbreviation or semantic misses, but they add model and index maintenance. Test them against the frozen lexical baselines on new cases before choosing them. Cached-input rebuilds take about half a second at this scale, making a delta index hard to justify today. [Decisions](ARCHITECTURE.md#decision-record-and-trade-offs) · [Systems trials](benchmark/RESULTS.md)

**How do you protect the reviewer and recover from corruption?** Inputs and result sizes are bounded, FTS terms normalized and SQL parameterized. The read-only server cannot record a human decision. Local review writes restrict the log to owner-only access. The audit caught a structurally valid database edit that only a content hash detected. Inspecting and rebuilding from verified sources restored the artifact. Receipts encode user text and belong inside the local trust boundary. [Review writes](gridcrosswalk/review.py) · [Input and replay handling](gridcrosswalk/retrieval.py) · [Audit findings](AUDIT.md)

**What would a shared production deployment require?** First collect expected corpus size, request mix and concurrency. Test retrieval latency under that load, then evaluate process-level concurrency or a shared search service if the single-machine design misses the target. Introduce authentication, tenant-separated data and logs, rate limits, trusted release manifests, monitoring, restore drills and a rollback policy before accepting private submissions. The current public site serves allowlisted static assets. The local engine runs live queries. [Release boundaries](DEPLOYMENT.md) · [Local scale measurements](benchmark/RESULTS.md) · [Operational risks](AUDIT.md)

**What would you improve first?** Obtain a later release and independent judgments for ambiguous and unmappable cases. Measure incorrect suggestions separately on those negatives. Then evaluate a targeted candidate-generation fix for instructions and abbreviations. The current evidence establishes held-out positive-row ranking and precision among emitted suggestions. It leaves automated acceptance safety unresolved. [Failures](benchmark/FAILURES.md) · [Evaluation contract](benchmark/README.md)
