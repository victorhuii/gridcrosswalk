# Implementation roadmap

Each unchecked task is planned. The current authorization ends at Phase 8. The four-week research estimate covers a focused MVP; optional extensions and presentation work may take longer. Every phase ends with the review, documentation, verification, commit and push steps in AGENTS.md.

## Phase 0 — Repository setup and architecture

Depends on the completed research report and the owner's authorization to publish the design.

- [x] Choose GridCrosswalk, create the matching Desktop folder and initialize Git on main.
- [x] Preserve the selected research, source links, pilot recipe, hashes and caveats.
- [x] Add ignore rules and a README describing the planning status.
- [x] Create the public remote with its description, assign topics and verify ownership.
- [x] Document the architecture, interfaces, evaluation, decisions and operating budget.
- [x] Record agent conventions, phase dependencies and acceptance criteria.
- [x] Review the publishable tree, Markdown links, diagrams and ignore behavior. Commit and push the planning milestone, then compare local and remote main.

**Deliverables:** README, research record, architecture, roadmap, agent conventions, ignore rules and public repository. **Acceptance:** matching main revisions, clean working tree, correct public metadata and documentation only. Stop for architecture review.

## Phase 1 — Foundation, database and data ingestion

**Depends on:** Phase 0 and owner review.

- [x] Pin the Python runtime and check SQLite FTS5 availability on Apple Silicon. Verified CPython 3.14.2 and SQLite 3.50.4 with FTS5 on arm64 macOS.
- [x] Pin both upstream objects, license terms and retrieval metadata. Verify SHA-256, size bounds and lock fields. Payload schema validation is part of the build below.
- [x] Implement immutable source caching, explicit serving-field allowlists and separate evaluator label export. Keep the raw crosswalk outside the serving path.
- [x] Preserve raw literals and locations, parse namespaced concept locations, retain account numbers and record quarantine reasons. Publish the normalized snapshot atomically.
- [x] Test malformed records, missing fields, repeated ingest, interrupted publication and answer-column isolation using tiny permitted fixtures.

**Deliverables:** reproducible manifest, SQLite schema, ingestion CLI and fixture tests. **Acceptance:** two ingests of identical inputs produce the same logical snapshot and counts; a failed replacement leaves the prior snapshot queryable. Report input, rejected and retained counts.

Verified locally with the public pinned inputs. The repeated build matched the logical snapshot, manifest and SQLite checksum. All stored row and taxonomy locators resolved. Nine automated tests passed, including interrupted promotion and read-only access without the crosswalk or evaluator file.

## Phase 2 — Retrieval and MCP

**Depends on:** Phase 1. Define splits before tuning retrieval choices.

- [x] Freeze evaluation partitions and feature allowlists before inspecting development errors. See the pinned split receipt and retrieval inputs in ARCHITECTURE.md.
- [x] Implement exact-name and Jaccard reference paths, global BM25, trigram fallback and a bounded candidate union. Retain a global search path when schedule evidence is missing.
- [x] Add separately attributable account and schedule features, deterministic ties and a configurable review threshold. Keep evidence anchors for both inputs.
- [x] Expose suggest and explain via the CLI and local read-only MCP. Resolve manifest and concept resources. Add local reviewer decisions through a separate CLI.
- [x] Test schema validation, stale or unknown IDs, ties, unavailable evidence, ambiguity, response bounds and parity through a real MCP client.

**Deliverables:** working local query service, CLI, MCP contract and reviewer decision log. **Acceptance:** the same pinned request produces equivalent rankings and source evidence at both interfaces; an ambiguous fixture yields a review flag. **Optional:** cache frequently repeated rankings after measuring a need.

Verified 19 tests, including CLI and official SDK stdio parity. Three real-data smoke queries matched across transports, and returned CSV and JSON locators were checked against the raw sources. The frozen split was regenerated without opening the evaluator labels. The optional ranking cache remains deferred.

## Phase 3 — Evaluation and performance benchmarks

**Depends on:** Phase 1 snapshots and Phase 2 baselines/service.

- [x] Audit split overlap and report family sizes, repeated literals, reference coverage and exclusions. Independently adjudicate a small no-match set or report it as unavailable.
- [x] Tune on development only and freeze the operating point, weights, and candidate caps.
- [x] Run and reproduce scoring on the locked test families.
- [x] Compare exact, Jaccard, BM25 and contextual ranking; ablate trigram, account and schedule features. Report Recall@1/3/5, MRR and precision versus suggestion coverage.
- [x] Measure warm and cold latency, candidate counts, ingest time, disk and peak RSS. Publish environment, repetitions, denominator definitions and failure cases.

**Deliverables:** offline benchmark entry point, split manifest, per-family report and failure examples. **Acceptance:** another run reproduces quality counts on pinned inputs. Report timing variability separately and retain the best simple baseline even if the proposed model loses. **Optional:** compatible Valentine comparison or a prospective release evaluation.

Reproduced the canonical held-out quality output byte for byte between runs. The published JSON is formatted for reading. Published all baseline and ablation results, per-family counts, failure examples, citation checks, local and MCP timings, and the synthetic refresh trial. The report documents the unavailable no-match judgments and the concentration of judged rows. [Results](benchmark/RESULTS.md)

## Phase 4 — Frontend and visual demonstrations

**Depends on:** Phase 2 query contract and Phase 3 recorded evidence.

- [x] Build a small static review walkthrough using approved exported packets, candidate evidence, component scores and source links.
- [x] Show an abbreviation and an ambiguous or misleading match. Mark fixtures, recorded results and missing evidence explicitly.
- [x] Check keyboard navigation, mobile layout and error/empty states. Capture actual screenshots.

**Deliverables:** static demo and two traceable examples. **Acceptance:** a reader can explain one ranking and one deferral using linked source evidence. The demo labels its snapshot and scope. **Optional:** local live UI sharing the same service if readers need arbitrary input.

Chrome verification covered the two real review cases, all ranking choices, keyboard disclosure controls, citations, the benchmark table, MCP schemas, empty results and a failed asset load. [Local walkthrough and screenshots](demo/README.md)

## Phase 5 — Deployment and integration

**Depends on:** Phases 2–4 and redistribution clearance for public artifacts.

- [x] Package and install the local Python CLI/stdio server in a fresh virtual environment.
- [x] Run a client smoke test against an installed release, including resource reads and error handling.
- [x] Publish the static walkthrough on Cloudflare Pages when authorized for deployment. Inspect the upload allowlist and verify public links and source hashes.

**Deliverables:** install instructions, client configuration example, static site and verification record. **Acceptance:** clean local setup can reproduce a suggestion; public demo serves only approved static material. **Optional:** remote API only after a new architecture decision on auth, abuse limits, storage and cost.

Verified a clean installed wheel using public pinned inputs, official stdio MCP calls and both resource types. Cloudflare Pages serves the six allowlisted assets over HTTPS with checked response headers. [Deployment and client configuration](DEPLOYMENT.md) · [Public demo](https://gridcrosswalk.pages.dev/)

## Phase 6 — Engineering audit and improvements

**Depends on:** a runnable release candidate and benchmark.

- [x] Audit data leakage, untrusted inputs, SQL parameterization, query limits, local permissions, source anchors and snapshot recovery.
- [x] Profile the slowest workload and compare any optimization against the same correctness oracle and reference corpus.
- [x] Resolve material issues, add regression fixtures and record trade-offs. Document remaining limitations.

An independent raw-CSV replay confirmed the held-out baselines and the conditional suggestion precision. Equal weighting across 195 distinct judged literals gave 88.2% hybrid top-one accuracy. The audit profiled full ingestion and a fresh CLI query, verified the public bundle and reran the systems workload. [Engineering audit](AUDIT.md)

The review log now uses owner-only permissions for new files and restores them on an existing log before appending. The operator integrity check verifies content hashes. A regression covers a valid SQLite edit followed by a rebuild from the original cache.

**Deliverables:** dated audit, fixes with tests and updated benchmark where affected. **Acceptance:** published evidence matches the release; every unresolved material risk has a documented consequence and disposition. **Optional:** inspect larger releases if the local budget permits.

## Phase 7 — GitHub presentation and educational documentation

**Depends on:** Phases 3–6.

- [x] Add verified quickstart, demo and architecture links, sample output and a short explanation of DBF-to-XBRL mapping.
- [x] Explain fusion, data leakage, abstention and the strongest baseline using one real failure. Credit PUDL, source terms and any reused work.
- [x] Verify commands on a clean checkout, public links, screenshot labels and repository metadata.

**Deliverables:** release README, evidence figures and concise portfolio page. **Acceptance:** a new reader can reproduce a result and identify its source, denominator and limitations. **Optional:** prepare a focused upstream fixture or issue for owner review.

Verified install, live suggestions and explanation, MCP connector, and deterministic evaluation from a fresh clone. All 30 tests passed. The production HTML matched the published walkthrough, and GitHub metadata points to the verified live URL. [Walkthrough](WALKTHROUGH.md) · [Portfolio summary](docs/PORTFOLIO.md)

## Phase 8 — Resume and interview preparation

**Depends on:** Phase 7 and measured outcomes from Phase 3.

- [x] Write one backend and one retrieval/data-engineering bullet, with a release reference for every number.
- [x] Prepare a two-minute demo, an architecture walkthrough and answers about the baseline, a failure, and a decision to defer a match.
- [x] Identify the repository implementation and distinguish it from upstream data, reference labels and library functionality.

**Deliverables:** evidence-linked bullet bank and interview notes. **Acceptance:** every claim is reproducible or explicitly qualitative. **Optional:** add reviewer-time or adoption evidence only after independent use is observed.

Published three role-specific [résumé variants](RESUME.md) and an [interview guide](INTERVIEW.md) with a timed demonstration, replay commands, checked evidence and limitations.
