# Engineering audit

**December 1, 2026 · 80/100.** GridCrosswalk demonstrates reproducible retrieval, a real industry data contract and tested local tool integration. Its strongest result is a better first suggestion on a fixed release. Its largest evidence gap is performance on a new release, especially when no supported mapping exists.

Reviewed the Phase 5 release at `cb2a804`, then verified the fixes at `a7b1ab6` and `7df9126`. The score is an independent portfolio judgment for early-career SWE and AI infrastructure roles. Public references informed the review of design, test value, tool simplicity, and task-specific evaluation. The named companies have not evaluated this project. [Google code review guidance](https://google.github.io/eng-practices/review/reviewer/looking-for.html) · [Anthropic on tool design](https://www.anthropic.com/research/building-effective-agents) · [OpenAI on evaluation](https://developers.openai.com/api/docs/guides/evaluation-best-practices)

## Scorecard

| Dimension | Score | Evidence and deduction |
| --- | ---: | --- |
| Technical engineering depth | 17/20 | Immutable publication, native provenance, fallback retrieval, deterministic reranking, transport parity and concurrent read measurements. Most engineering is single-machine. |
| Originality and differentiation | 12/15 | The contribution is a row-level mapping reviewer and reproducible benchmark. The underlying crosswalk, judgments and matching primitives are existing work. |
| Real-world industry relevance | 13/15 | FERC schedule and taxonomy changes create a concrete maintenance problem. No observed curator use or time savings. |
| Alignment with SWE and AI infrastructure roles | 12/15 | Backend contracts, evaluation, data integrity, replay and a read-only tool boundary are demonstrable. Production operations and model-serving experience are outside the evidence. |
| Evaluation rigor and reproducibility | 8/10 | Locked inputs and development thresholds, four methods, ablations, source checks and a separate baseline implementation. Three scored families and no independent negative labels constrain generalization. |
| Systems design and scalability | 6/10 | Working snapshots, failure recovery and bounded local retrieval. Four workers lowered throughput. Full index rebuilds, one machine and a single dataset limit extrapolation. |
| Code quality and maintainability | 8/10 | Small shared service, parameterized queries, standard-library core and focused regression tests. SQL and Python scoring rules require joint review, and MCP transitive versions are not fully locked. |
| Demonstration and presentation | 4/5 | The public walkthrough reproduces real tool output and evidence. Arbitrary queries require the local runtime. |
| **Total** | **80/100** | **Strongest positioning: data infrastructure and retrieval engineering.** |

## Findings and disposition

| Severity | Finding | What changed or what remains |
| --- | --- | --- |
| Medium · fixed | Under a standard 022 umask a new review log had mode 0644. Other local accounts with directory access could read decisions, timestamps and receipt hashes. | New logs use 0600 at creation. The next write restricts an older database before appending. A fixture verifies both modes and preservation of the original rows. An untouched older log can be restricted with `chmod 600 /path/to/data/review.sqlite`. Use an operator-controlled data directory. [Fix](https://github.com/victorhuii/gridcrosswalk/commit/a7b1ab6) |
| Medium · fixed | A valid SQLite row edit passed the former `inspect` command and returned success with the old manifest checksum. SQLite's structural check cannot detect that content change. | `inspect` verifies SHA-256, structural integrity and the schema version. The same edit now returns failure. Rebuilding from the verified cache restores the original digest and a successful inspection. Keep the health check out of the serving hot path. [Fix and regression](https://github.com/victorhuii/gridcrosswalk/commit/7df9126) |
| Low · fixed | A malformed database hash in the active manifest could escape the structured retrieval error path. An invalid active snapshot identifier could enter a result. | Damaged identifiers now return `snapshot_unavailable`. A pinned intact manifest stays usable even when the active pointer is damaged. [Regression](tests/test_retrieval.py) |
| High · evaluation boundary | Positive-only, single-reference judgments provide no estimate of unsafe acceptance on unmappable rows. Among judged positives the system incorrectly suggested eight mappings. | Keep a human decision in the loop. A domain reviewer should label ambiguous and unmappable rows on a future release before anyone claims safe automatic mapping. |
| Medium · generalization | Balance-sheet schedules account for 316/360 eligible held-out rows. Multiple years repeat literals. The feasibility pilot already examined the same source release. | Preserve the frozen cohort, expose the equal-literal result below and reserve a new release for algorithm changes motivated by these failures. |
| Medium · operations boundary | The writable local directory and its manifests are trusted. Verification detects accidental drift against the manifest. A party who controls both files can replace their contents. Query receipts encode original text and can be reconstructed. | Use an owner-controlled path. Keep receipts local. A multi-user endpoint needs authentication, tenant isolation, admission limits and a provenance trust model before deployment. |
| Low · reproducibility and distribution | The SDK version is pinned but its transitive packages may change. Its Pydantic settings warning appeared during successful stdio initialization. There is no project-level software redistribution license in the audited tree. | Re-run integration when changing the dependency set. Add a resolved dependency lock for a release requiring repeatable dependency resolution. The owner would need to choose a license for unrestricted software redistribution. Upstream data terms are recorded separately. |

## Retrieval and leakage check

The [independent check](benchmark/crosscheck.py) reads native CSV judgments and the native taxonomy, verifies source bytes and the frozen partition, then runs the public suggestion service at depth ten. It does not call the offline evaluator's eligibility or metric functions. It sorts the full raw-name vocabulary with an independent token Jaccard calculation and checked all ten returned names for every eligible query. It recomputed hit counts, MRR, binary nDCG and the suggestion decision counts. It still shares the frozen partition, source locators and service implementation. [Cross-check output](benchmark/audit/crosscheck.json)

| Method | First | Top 3 | Top 5 | Top 10 |
| --- | ---: | ---: | ---: | ---: |
| Exact | 20 | 20 | 20 | 20 |
| Jaccard | 314 | 334 | 339 | 348 |
| BM25 | 313 | 331 | 336 | 347 |
| Hybrid | 328 | 344 | 345 | 348 |

Each denominator is 360. Dividing hybrid first hits by all judged rows gives 91.1%. Giving each of the **195 distinct normalized judged literals** equal weight, after averaging within literal, gives **88.2%**. Both are descriptive estimates from the same sample. The hybrid and Jaccard tied at ten. Of 254 suggestions, 246 were correct, or 96.9% conditional precision at 70.6% coverage. Removing trigrams lost seven first-place hits. Removing schedule evidence changed zero first-place hits. Keep both the simpler baselines and the unfavorable ablations visible.

The source projection places curated factoids, row types and DBF-only flags in the offline evaluator. Serving reads the taxonomy and a projection of legacy coordinates and text. Families and normalized duplicates are controlled across splits. All methods see the same eligible rows and same candidate universe. The hybrid additionally uses schedule/account context, so its gain measures the complete review workflow. The baselines isolate the practical value of extra signals only in combination with the ablations. The Phase 2 partition explicitly holds out two named families as well as hash-selected families. It is a designed family holdout on a previously studied release. [Projection](gridcrosswalk/project.py) · [Partition rule](gridcrosswalk/partitions.py) · [Eligibility and overlap checks](benchmark/dataset.py) · [Error examples](benchmark/FAILURES.md)

Before and after the fixes, the canonical evaluator output was byte-identical (SHA-256 `5db6e70e640194fc1170237a280451906f9b9c0c52314af25eb843bd68658c2e`). The published JSON contains the same values with different whitespace. The reproduced evaluator verified 360 legacy citations, 3,600 taxonomy occurrence citations and 3,379 emitted form locations. A verified locator can still identify the wrong mapping. No generated-answer faithfulness is measured.

## Systems, MCP and distribution

On arm64 macOS 15.7.3, CPython 3.14.2, SQLite 3.50.4 and MCP SDK 1.29.0, the audit reused the 64-query seed and three repetitions per persistent path. Hardware-detail sysctls were unavailable to this audit process. The original report contains machine details. Wall-clock variation includes process startup and OS caching. These local measurements do not establish an Internet service level. [Audit systems JSON](benchmark/audit/systems.json) · [Original conditions](benchmark/RESULTS.md)

| Path | Attempts | Original p95 | Audit p95 |
| --- | ---: | ---: | ---: |
| Local BM25 | 192 | 1.37 ms | 1.53 ms |
| Local hybrid, one worker | 192 | 6.55 ms | 6.61 ms |
| Local hybrid, four workers | 192 | 30.17 ms | 30.11 ms |
| Persistent MCP suggest | 192 | 8.18 ms | 8.56 ms |
| Persistent MCP explain | 192 | 8.09 ms | 8.60 ms |
| Fresh CLI process | 16 | 76.57 ms | 90.85 ms |

Every measured request returned its expected result. Audit hybrid throughput declined from 221 to 201 successful requests/s with four workers. Three full cached builds took 0.494–0.525 s each and yielded the same 15,917,056-byte database. The synthetic one-row edit rebuilt in 0.500–0.504 s. In one instrumented full build, `cProfile` attributed 350 ms to database construction and 234 ms to taxonomy projection within 690 ms of ingestion. In one profiled fresh CLI invocation, module loading took about 50 ms and the actual suggestion took 27 ms. Profiling changes elapsed times. Use a persistent process for repeated interactive queries. The present corpus gives little reason to add a cache, service queue or delta-indexing code.

The official SDK negotiated MCP protocol 2025-11-25 over stdio. Integration exercises resource discovery and reads, two tools, CLI parity, invalid inputs and unknown snapshots. Re-capturing the three public examples produced identical schemas, counts, requests, evidence and decisions across twelve suggestions and two explanations after omitting elapsed-time fields. Production delivered all six public assets byte-for-byte using curl over HTTPS. The root response included CSP, `nosniff`, anti-framing and referrer controls. The default Python urllib request received HTTP 403 in this environment while curl succeeded. Availability probes should use a client tested against the public endpoint. The static Pages walkthrough and live local server have different execution boundaries. [Deployment](DEPLOYMENT.md) · [Demo](https://gridcrosswalk.pages.dev/)

Untrusted source text is data. The browser uses text nodes for display, and the local retrieval path uses parameterized SQL, normalized FTS terms, a retrieval timeout and bounded responses. The server exposes read-only tools via local process pipes and performs no generation. Host applications that feed source text into an LLM must preserve the evidence boundary and independently authorize consequential actions. A timeout is cooperative and local OS access is the access-control boundary. Crash tests cover interrupted snapshot promotion and continued access by existing readers. The current build is designed for trusted, version-pinned upstream inputs. [Retrieval](gridcrosswalk/retrieval.py) · [Public bundle policy](demo/bundle.py) · [Recovery tests](tests/test_ingestion.py)

## Reproduce

After the [local installation and data build](DEPLOYMENT.md), activate the environment with MCP installed and run from the checkout. All 30 tests passed in the audit, including three new regression tests. JavaScript syntax validation and real-snapshot inspection also passed.

```sh
python3 -m gridcrosswalk.partitions
python3 -m gridcrosswalk inspect
python3 -m benchmark.crosscheck
python3 -m benchmark.quality evaluate --output artifacts/audit
python3 -m benchmark.systems --output artifacts/audit/systems.json
python3 -m unittest discover -s tests -v
node --check demo/app.js
```
