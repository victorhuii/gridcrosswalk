# GridCrosswalk architecture

GridCrosswalk implements local ingestion, ranked evidence retrieval, replay, stdio MCP, offline benchmarks and a recorded review site. [Query walkthrough](WALKTHROUGH.md) · [Deployment](DEPLOYMENT.md) · [Roadmap](ROADMAP.md)

## Problem and user workflow

FERC Form 1 records the finances and operations of electric utilities. In legacy FoxPro tables a row number and abbreviated label can identify a quantity only within a particular schedule and reporting year. Modern XBRL expresses facts using named concepts. Carrying a mismatched value into a historical series can make two different expenses appear continuous.

A PUDL maintainer or energy-data curator selects a legacy row, inspects three plausible concepts and their native source locations, then accepts one or defers the row. A pipeline developer can replay that query against a pinned release. A downstream analyst can inspect how the mapping was suggested. A suggestion does not change an upstream crosswalk or a filing.

PUDL supplies integrated tables, existing mappings and data-access guidance. Valentine supplies general-purpose schema matchers. The project adds an independently runnable row-to-concept retrieval benchmark and a small review interface which explains exactly how the ranking was produced. Coverage starts with the published PUDL FERC-1 inputs. Other forms, arbitrary enterprise schemas and automated filing corrections are outside the MVP. [Prior work and evidence](RESEARCH.md)

## MCP, retrieval and RAG

The Model Context Protocol lets a host discover tools and read resources through a common contract. Here it gives a local assistant the same lookup and explanation capabilities as the CLI. The Python SDK handles the stdio message transport. The ranker can be run and tested independently of the protocol.

Retrieval-augmented generation supplies external evidence to a model before generation. GridCrosswalk provides the retrieval stage by returning exact schema metadata and citations. Each evidence packet can serve a human reviewer or an MCP host that composes an answer. The local service does not generate text or call an embedding service. Concept names, their character trigrams, account references and schedule locations carry the signals used for ranking. The frontend displays recorded exchanges and aggregate benchmark results. [Worked example](WALKTHROUGH.md)

## Components and trust boundaries

```mermaid
flowchart TD
    A["PUDL mapping CSV and taxonomy JSON"] --> B["Explicit fetch and checksum verification"]
    B --> C["Local raw cache"]
    C --> D["Project allowlisted fields"]
    D --> E["Stage and validate immutable SQLite index"]
    E --> F["Publish active manifest atomically"]
    F --> G["Shared local query service"]
    G --> H["CLI and read-only stdio MCP"]
    H --> I["Source evidence and review flag"]
    I --> J["Separate local reviewer CLI"]
    J --> K["Private decision log"]
    C --> L["Offline evaluator and answer key"]
    L --> M["Frozen benchmark report"]
    G --> M
    M --> N["Allowlisted static demo export"]
```

## Lookup sequence

```mermaid
sequenceDiagram
    participant Host as Local MCP host
    participant MCP as Stdio adapter
    participant Service as Retrieval service
    participant DB as Read-only SQLite snapshot
    Host->>MCP: suggest with row text and coordinates
    MCP->>Service: Validated Query
    Service->>DB: Select snapshot and query candidate indexes
    DB-->>Service: Concept IDs and native occurrences
    Service->>Service: Fuse scores and apply review rules
    Service->>DB: Resolve legacy and taxonomy locators
    DB-->>Service: Source references
    Service-->>MCP: Ranked evidence and replay receipt
    MCP-->>Host: Structured tool result
    Host->>MCP: explain with receipt and candidate ID
    MCP->>Service: Replay on the pinned snapshot
    Service-->>Host: Candidate-specific evidence via MCP
```

The hosted browser follows a separate data flow. The official SDK client records selected local calls, then the exporter projects them into public JSON. The browser renders that JSON and the stored benchmark tables from Pages. No browser request opens the dataset or executes a local tool. [Capture](demo/export.py) · [Renderer](demo/app.js)

## Ingestion and storage

1. An explicit fetch command resolves a pinned release or operator-supplied local file. A manifest records provider, exact source URL, retrieval time, hash, bytes, format, license and parser version. Input adapters have size/time limits. A checksum mismatch fails before promotion. The mapping URL is pinned by Git commit and the taxonomy by release. Both are also pinned by byte count and SHA-256.
2. Parse CSV and JSON using explicit field allowlists. Preserve raw row text, legacy schedule, row number and year with a stable source locator. Normalize Unicode, whitespace and punctuation for retrieval while preserving the original text and numeric account identifiers. Retain raw taxonomy names, native schedule references and account metadata with JSON paths. Track missing fields, duplicates and rejected records by reason.
3. Store raw blobs by SHA-256 outside Git. The importer has a separate offline label-export path. Curated target IDs from source rows, mapping notes, reviewer decisions and aliases learned from held-out mappings never enter the serving index. Taxonomy candidate IDs originate independently from taxonomy JSON. The serving package and tests should run with the raw CSV and answer database removed.
4. Build a new SQLite file under a staging name, create indexes in a transaction and verify counts, foreign keys, integrity and FTS availability. Close it, flush completed artifacts, then atomically replace the small active-manifest file on the same local filesystem. Derive snapshot identity from canonical input hashes, projection/schema version and index configuration. Existing readers retain their original immutable database. An interrupted build leaves the previous manifest valid. Keep previous snapshots until explicitly retired.

| Entity or index | Key and purpose |
| --- | --- |
| Snapshot manifest | Content-derived ID, source descriptors, schema and index versions, logical counts and database byte checksum |
| Source row | Row ID plus source hash and record locator. Store original and normalized literals, schedule, row number and year |
| Concept | Snapshot-local integer ID and exact PUDL name. Native group occurrences and form locations preserve context. The source supplies normalized PUDL names without canonical XBRL QNames |
| Concept location | Concept, native schedule/group, JSON path, account references and source hash. Multiple locations can support one candidate |
| Lexical and trigram indexes | SQLite FTS5 over searchable concept text; indexed (gram, concept) postings for abbreviated names; ordinary B-trees for account and schedule lookups |
| Evaluation store | Separate local JSON file with row-to-reference records and raw label classifications. Split assignments and adjudication belong to the evaluation phase |
| Decision log | Separate writable local SQLite file; append decision, candidate, snapshot, ranker/version, input hash and timestamp. A correction appends a superseding decision |

## Snapshot storage details

- Keep a SHA-256 raw cache and local acquisition receipts. Store the lock, receipts, integrity digest and counts in the active manifest. Only the fetch command attempts network access.
- Use logical CSV record numbers, counting the header as record 1, and RFC 6901 JSON pointers for taxonomy evidence. Keep a reason and source locator for each quarantined record. Serving rows retain original literals and a Unicode-normalized form with numbers intact.
- Group identical legacy coordinates with identical literals, preserving all associated labels offline. Quarantine a coordinate with conflicting literals. Use exact upstream taxonomy names as candidate identity and retain every native occurrence. Deduplicate identical projected form locations within each occurrence.
- Apply the versioned initial migration to a fresh database. The source hashes, SQL and projection version identify the logical snapshot. A content hash identifies the resulting SQLite bytes. A revised schema rebuilds from source. This keeps existing readers pinned to their original database and avoids in-place migrations.
- Refresh at the source-object level. Verified unchanged objects are reused, while the full index is rebuilt for this corpus size. Retain the prior active manifest on failure before promotion. Retained artifacts require manual disk management.

## Frozen evaluation inputs

The [partition receipt](PHASE2-PARTITION.json) identifies the frozen assignment for the pinned corpus. Recreate it with `python3 -m gridcrosswalk.partitions`. Entire schedule families stay together. Balance sheet and electric operating revenue were reserved to include documented crosswalk schedules. The remaining families use a deterministic SHA-256 bucket. A test row with an exact normalized-label overlap or token-set Jaccard of at least 0.9 with a development row is quarantined. The near-duplicate rule applies to sets of at least three tokens. The published counts cover serving rows. Eligibility is checked against offline labels. Prior pilot exposure still applies.

The initial retrieval features are normalized row text and canonical concept name, explicit parenthesized account prefix and native account reference, and legacy schedule tokens or page number compared with native group or Form 1 schedule metadata. Year and row number locate evidence. Explicit native group filtering uses the indexed native group. Raw mappings, labels, mapping notes and reviewer decisions are excluded from the ranker. The offline benchmark chooses and records the operating point on the development partition.

## Ranking and evidence retrieval

```mermaid
flowchart LR
    Q["Row label, schedule, year, snapshot"] --> P["Normalize and preserve account codes"]
    P --> B["Global BM25"]
    P --> T["Trigram fallback for weak lexical hits"]
    B --> U["Bounded candidate union"]
    T --> U
    U --> R["Rerank using lexical, account and schedule evidence"]
    R --> V["Apply frozen ambiguity rule"]
    V --> O["Ranked candidates, reasons and source locators"]
```

The hybrid ranker unions up to 48 candidates from each of exact-name lookup, global FTS5 BM25 and indexed character-trigram overlap. The optional native-group constraint filters every lane and its citations. Without an explicit filter, schedule evidence is a soft boost. Library entry points expose the independent exact, BM25 and original-style token-set Jaccard references.

The lexical score is 1 for an exact normalized name. Otherwise it is 40% BM25 (negate SQLite's score, then divide by the strongest hit), 40% token Jaccard and 20% trigram Jaccard. The final score is 80% lexical, 12% exact account and 8% schedule. Schedule compatibility uses an explicit DBF page prefix matched to a native Form 1 page, or overlap between independently expanded legacy schedule tokens and native group words. The occurrence carrying the strongest metadata is cited first. Sort ties by ascending concept ID, which is assigned in canonical-name order.

The current review defaults are empirically checked heuristics, not probability estimates. A score below 0.42, lexical score below 0.35, margin under 0.08, missing candidates or an explicit conflicting account causes review. Margin is computed before trimming to the requested number of results. The score and margin cutoffs are request parameters and are part of the receipt. Reference methods always defer judgement.

One schema row or concept occurrence is the evidence unit. A suggestion carries one selected taxonomy occurrence and one form location per candidate, with omitted occurrence counts. Indexed legacy input gets a CSV citation only after an exact literal and unambiguous coordinate match. The MCP resource can provide up to four occurrences. These extractive evidence packets are the retrieval stage for a host doing RAG. They require no embeddings, vector index or text generator. The snapshot lifecycle from Phase 1 batches index refreshes. Caching remains optional until a workload demonstrates a need.

## Public interfaces

| Interface | Implemented contract |
| --- | --- |
| CLI | Commands for fetch, build, inspect, suggest, explain, serve and local record-decision. JSON output. Offline evaluation runs through the benchmark module. Network access confined to explicit acquisition |
| MCP tool suggest | Accept row_text plus optional legacy_schedule, year, row_number, snapshot, native_group, method, review thresholds and k (default 3, integer 1–10). Return a query receipt, ranked candidates, review flag, evidence summaries and component versions |
| MCP tool explain | Accept query_id, candidate_id and snapshot. Replay the pinned ranking and return candidate-specific feature contributions, native locators and missing evidence. Reject a candidate outside that result |
| MCP resources | `ferc://snapshot/{id}/manifest` returns public provenance; `ferc://snapshot/{id}/concept/{key}` returns a bounded concept record and source references. The active public manifest is also discoverable at `ferc://active/manifest` |
| Reviewer CLI | Explicit local write for accept/reject/defer. Record input hash and snapshot. Keep it outside the MCP capability set |
| Frontend | Static HTML, CSS and JavaScript display recorded SDK packets, input schemas and Phase 3 benchmark tables. Two cited filing rows and one illustrative empty query are selectable. Exported packets exclude query receipts and carry the original ranks, evidence and elapsed call times. [Frontend](demo/README.md) |

The CLI and MCP use the same Query validation and result builder. The pinned official Python SDK v1.29.0 supplies stdio transport, input schemas and tool annotations for the existing host ecosystem. Tools return JSON in both structured and text content. Domain tool errors carry a stable code and recovery hint. Transport/schema errors are handled by the SDK. Response packets cap serialized evidence at 24 KiB, and SQLite reads have a two-second progress-handler budget. The SDK integration suite exercises negotiation, schema validation, resource discovery and replay over a real subprocess.

The receipt is a bounded base64url encoding of the canonical request, ranker version, snapshot and database hash. Replay revalidates and recomputes the original query and checks receipt equality before returning a candidate. Receipts are unsigned and contain the input text. They are neither authorization nor proof that a particular human made a request. Prior snapshots can be replayed while their manifests and database artifacts remain available. The local reviewer log stores a receipt hash, decision, candidate, ranker, snapshot and timestamp. A correction atomically appends one successor to the referenced decision. On macOS and Linux, a new review database is created with owner-only permissions. Appending also restricts older databases to mode 0600. The data directory must be controlled by the operator.

## Evaluation protocol

- **Inventory before scoring.** Publish counts for all source rows, empty or unsupported labels, out-of-catalog references, eligible positives, independently reviewed negatives and rows removed or quarantined during splitting. A blank upstream field does not establish a negative. Distinguish candidate-universe coverage from retrieval recall.
- **Split before tuning.** Group records by schedule family. Detect exact and near-duplicate labels across partitions, keep each connected group on one side or quarantine conflicting examples. Version the grouping rules, split manifest and excluded counts. Development work uses only its partition. Test families may have been represented in the exploratory pilot; identify this exposure. Reserve genuinely unseen later data for prospective claims. Report sparse families separately.
- **Hold the problem fixed.** Same snapshot, candidate universe, queries and tie policy for exact normalized names, global token Jaccard, BM25, and the proposed retrieval and reranking. Report candidate recall before reranking; ablate lexical fallback, account and schedule evidence. Count an exact-baseline miss as unanswered. Use a separate declared run for a compatible Valentine matcher.
- **Report results with denominators.** For eligible positives, Recall@k is the fraction with an adjudicated target within ranks 1 through k (k = 1, 3, 5). MRR averages reciprocal rank, with zero for an unretrieved target and the ranking depth disclosed. For a frozen abstention threshold, suggestion precision is correct first suggestions divided by emitted first suggestions. Coverage is emitted suggestions divided by all scored review cases. Report reviewed no-match disposition separately. Publish each family and pooled totals; uncertainty resampling uses families when enough exist. Equivalent targets require documented adjudication.
- **Measure the system.** Record CPU, OS, runtime, snapshot/hash, query workload and sample count. Separate fresh process/open-index latency from warmed repeat queries; disclose OS cache handling. Record p50/p95, build duration, disk usage, peak RSS and errors. Retain failing examples and a simple baseline that wins. Human time saved requires an independent timed comparison.

The offline benchmark reads the evaluator labels and verifies the frozen split, input hashes and raw evidence separately from the serving path. It uses single-reference exact-name judgments and records exclusions, per-family results and paired uncertainty. The development grid chooses a review operating point without altering the ranker's weights or candidate cap. [Benchmark protocol](benchmark/README.md)

The measured quality lift comes primarily from lexical fusion and trigrams on the pinned cohort. The measured four-thread path increased p95 and did not increase throughput. The current single-request path, immutable whole-snapshot rebuild and query-cache policy remain appropriate for the measured local workload. An independent replay of raw judgments confirmed the held-out counts. Equal weighting of 195 distinct judged literals gave 88.2% hybrid first-rank accuracy. Independently judged no-match coverage and novel taxonomies are open evaluation questions. [Audit](AUDIT.md) [Benchmark results](benchmark/RESULTS.md)

## Security, reliability and deployment

Run on an Apple Silicon MacBook using python3, the standard library and SQLite. Install requirements-mcp.txt for the stdio adapter and protocol integration test. Probe FTS5 explicitly because Python builds vary. These handle a few thousand taxonomy names without a managed service. Use small deterministic fixtures for normal CI, plus one installed-wheel/real-client MCP contract test. Keep a manifest-driven release benchmark separate from fast checks. Do not run upstream downloads during normal offline tests.

Use read-only SQLite handles for serving, parameterized SQL and an allowlisted FTS expression builder with bounded tokens. Source text is untrusted data. No user-supplied URLs, SQL, filesystem paths, shell execution or background network fetches in the query interfaces. Use an HTTPS source allowlist for acquisition and check redirects; cap download and decompressed sizes. Public exports use an explicit field and file allowlist. Log timings, component versions and counts; keep raw requests, local notes and answers private. Retry transient acquisition failures with bounded backoff. Run the offline `inspect` command to verify the active database SHA-256, SQLite structure and schema version. Rebuild a failed artifact with `build` from the verified raw cache. The query path opens immutable files in an operator-controlled directory and avoids hashing the entire database on every request. Monitor unresolved locator and schema-drift counts before accepting a release.

The installable wheel and local stdio server perform live retrieval. The browser reads a fixed six-file allowlist on Cloudflare Pages, released through Wrangler and checked against the bundle. SQLite snapshots, raw source downloads and evaluator files are stored locally. Hosted dynamic search would require a separately scoped authenticated backend, publication policy, abuse limits and cost review. [Deployment](DEPLOYMENT.md)

## Decision record and trade-offs

| Decision | Rationale and condition for reconsideration |
| --- | --- |
| D1. SQLite plus local source cache | Portable build and predictable joins on one laptop. PostgreSQL or a managed search cluster would add operations; revisit only after profiling a larger corpus or concurrent users |
| D2. Lexical and contextual retrieval first | Source names, abbreviations, accounts and schedule evidence are inspectable. Revisit dense retrieval only for a measured residual error class against the best lexical baseline |
| D3. Read-only MCP and separate human review | One shared query contract avoids divergent answers. Human decisions remain attributable and cannot silently alter retrieval or benchmark labels |
| D4. Immutable snapshots and offline labels | Rebuilds, evaluations and explanations must agree on inputs. Added disk and staging cost is acceptable at the proposed scale |
| D5. Static public walkthrough, live local engine | Supports a no-key demo while limiting redistribution and hosting costs. Dynamic public deployment needs a demonstrated use case |
| D6. Evidence packets before generation | Fixed records permit direct grading, offline use and a bounded context budget. Add generation only if blinded reviewer outcomes justify it |

**Operating limits.** The public demo uses the existing Cloudflare Pages free tier. Retrieval and evaluation run on the user's machine with no paid service calls. The pinned SQLite artifact is 15,917,056 bytes. Each retained snapshot requires local disk space. DBF-only concepts, taxonomy splits and incomplete native references limit coverage. The benchmark has no independently adjudicated no-match set. [Deployment](DEPLOYMENT.md) · [Audit](AUDIT.md)
