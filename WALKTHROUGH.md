# How GridCrosswalk works

Start with the **Plant lease expense** example. A historical FERC Form 1 row reads `(413) Exp. of Elec. Plt. Leas. to Others`. A reviewer needs to find the modern taxonomy concept that describes the same expense. GridCrosswalk returns a shortlist with the native account, reporting location and a review flag. [Recorded example](https://gridcrosswalk.pages.dev/) · [Desktop screenshot](docs/screenshots/review-desktop.png)

**MCP**, the Model Context Protocol, defines how a host discovers and calls tools and reads resources. GridCrosswalk exposes two tools over the standard input and output streams of a local subprocess. **RAG**, retrieval-augmented generation, means giving a language model external evidence before it writes a response. GridCrosswalk implements the retrieval and evidence layer. An MCP host can read those results and choose how to use them. Its CLI produces the same JSON without a host or a language model. [System architecture](ARCHITECTURE.md#components-and-trust-boundaries)

## 1. Build the local snapshot

Run from the repository root. Use Python 3.14 with an SQLite build that supports FTS5 and STRICT tables.

```sh
python3 -m gridcrosswalk doctor
python3 -m gridcrosswalk fetch
python3 -m gridcrosswalk build
python3 -m gridcrosswalk inspect
```

`fetch` follows the exact URLs in the source lock and verifies byte counts and SHA-256 hashes. `build` reads those verified files. The CSV projector keeps the original row label, its schedule, year and locator in SQLite. It writes PUDL reference answers to offline evaluation storage. The JSON projector keeps concept names and native occurrences for matching and citation. The migration creates an FTS5 table for concept tokens and a postings table for three-character substrings. A build validates a staged database before publishing it. `inspect` hashes the active artifact and verifies its SQLite structure and schema version. [Source lock](gridcrosswalk/sources.json) · [Download and verify](gridcrosswalk/sources.py#L104) · [Project legacy rows](gridcrosswalk/project.py#L22) · [Project taxonomy](gridcrosswalk/project.py#L79) · [Migration](gridcrosswalk/migrations/001_initial.sql) · [Build and publish](gridcrosswalk/storage.py#L82)

## 2. Issue a cited query

```sh
python3 -m gridcrosswalk suggest '(413) Exp. of Elec. Plt. Leas. to Others' \
  --legacy-schedule f1_accumdepr_prvsn --year 1994 --row-number 4
```

The CLI constructs a validated `Query`. With no explicit snapshot, the service opens the database referenced by the active manifest. The row coordinates let it verify the supplied literal and return the legacy citation. This case resolves to CSV record **514**. A free-text request can use the same ranker and has a user-supplied input rather than an indexed-row citation. [CLI dispatch](gridcrosswalk/__main__.py#L17) · [Input contract](gridcrosswalk/retrieval.py#L61) · [Read-only snapshot](gridcrosswalk/retrieval.py#L100) · [Legacy citation lookup](gridcrosswalk/retrieval.py#L153)

## 3. Follow candidate generation and scoring

1. `query_features` extracts the leading **413** account marker and normalizes the remaining text to `exp of elec plt leas to others`.
2. The ranker unions up to 48 IDs from each of exact-name lookup, FTS5 BM25 and indexed trigrams. FTS5 favors informative token matches. Trigrams preserve partial overlaps such as `leas` with `leased`. The union considered **62** distinct concepts for this query.
3. Native occurrences provide account and schedule features. The best occurrence for each concept is selected deterministically. For the first result the lexical contribution has a score of about **0.5966**, account match is **1**, and schedule evidence is **0**.
4. The weighted sum `0.8 * 0.5966 + 0.12 * 1 + 0.08 * 0` gives about **0.5973**. The next candidate scores about **0.4269**. The result clears the minimum score **0.42** and minimum margin **0.08**. The lexical floor and account rule also pass, so the service emits `suggest`.

The margin check in `disposition` examines the first two candidates before the response is trimmed. Even a request for one result still takes the runner-up into account.

```python
if len(candidates) > 1 and best["score"] - candidates[1]["score"] + 1e-12 < query.min_margin:
    reasons.append("close_candidates")
```

Compare the independent token Jaccard or FTS5 baseline with the same query. Scores have different definitions across methods, so compare relative ranks and benchmark recall. [Preprocessing](gridcrosswalk/ranking.py#L21) · [Baseline](gridcrosswalk/ranking.py#L35) · [BM25](gridcrosswalk/ranking.py#L65) · [Trigram retrieval](gridcrosswalk/ranking.py#L79) · [Fusion and reranking](gridcrosswalk/ranking.py#L107) · [Deferral rules](gridcrosswalk/retrieval.py#L231)

```sh
python3 -m gridcrosswalk suggest '(413) Exp. of Elec. Plt. Leas. to Others' --method bm25
python3 -m gridcrosswalk suggest 'TOTAL Electric Plant in Service (Enter Total of lines 84 thru 87)' \
  --legacy-schedule f1_plant_in_srvce --year 1994 --row-number 88
```

For the plant total, the leading score is about **0.561** and the next about **0.524**. A gap of **0.037** triggers `needs_review`. Compare the proposed concepts and citations before advancing an ambiguous mapping. [Mobile screenshot](docs/screenshots/review-mobile.png)

## 4. Read and replay the evidence

A candidate packet carries feature values, its concept resource URI, an occurrence pointer and a compact selection of form-location fields. The lease example cites native schedule **219** and account **413**. A CSV record number identifies a logical CSV record, including the header. A JSON pointer identifies a value within the pinned taxonomy JSON. In the demo, open the source links and use the displayed locators to verify the records. [Evidence assembly](gridcrosswalk/retrieval.py#L178) · [Concept resource](gridcrosswalk/retrieval.py#L326)

For replay, copy the receipt, candidate ID and snapshot from the same `suggest` response into the three shell variables below. The receipt encodes the original input. Keep it private for private labels. A replay revalidates the request and reruns the same ranker against the pinned artifact. Accept, reject and defer are separate local CLI operations that append private review records. [Receipt encoding and decoding](gridcrosswalk/retrieval.py#L211) · [Replay](gridcrosswalk/retrieval.py#L300) · [Review log](gridcrosswalk/review.py#L9)

```sh
python3 -m gridcrosswalk explain "$QUERY_ID" "$CANDIDATE_ID" --snapshot "$SNAPSHOT"
```

## 5. Call the same service from an MCP client

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install '.[mcp]'
python3 scripts/smoke_installed.py --data-dir data
```

The client launches the service, negotiates protocol support, lists tools and invokes `suggest` and `explain`. It reads the manifest and concept resources and exercises an unknown snapshot. The FastMCP adapter handles protocol transport and calls the existing retrieval functions. The Pages walkthrough reads an exported projection of captured responses and schemas. The demo omits replay receipts, raw local files and labels. [Server adapter](gridcrosswalk/mcp_server.py#L40) · [Official-client smoke test](scripts/smoke_installed.py#L12) · [Client config](DEPLOYMENT.md#install-the-local-release) · [Recorder](demo/export.py#L30) · [Browser renderer](demo/app.js#L80)

## 6. Read the benchmark and test a change

The benchmark assigns schedule families to development and test, then quarantines shared or near-duplicate literals across those sides. It freezes the reviewed operating point on development data. Recall@1 is the fraction of eligible queries with the single PUDL reference at rank one. The hybrid got 328 of 360 at rank one. The strongest first-rank baseline, token Jaccard, got 314 and tied the hybrid at rank ten. Precision counts correct suggestions among emitted suggestions. Coverage counts emitted suggestions among eligible rows.

A failure illustrates why a recall gain alone is insufficient. CSV record **545** uses the abbreviation `TOTAL Deprec. Prov` and an instruction naming lines to sum. The hybrid returned an overhead-lines concept and deferred. The intended `depreciation_provision` was missing from the candidate pool. Changing only the reranker would have no chance to recover it. Inspect candidate coverage before adjusting ranking weights, and evaluate any fix against a new held-out cohort. [Failure record](benchmark/FAILURES.md) · [Partitioning](gridcrosswalk/partitions.py) · [Metrics](benchmark/quality.py#L36) · [Complete benchmark](benchmark/RESULTS.md) · [Independent replay](benchmark/crosscheck.py#L17)

```sh
python3 -m gridcrosswalk.partitions
python3 -m benchmark.quality evaluate --output artifacts/walkthrough
python3 -m benchmark.crosscheck
python3 -m unittest discover -s tests -v
```

- If `doctor` fails, use the tested interpreter and check FTS5 support. If `inspect` reports a checksum failure, rebuild from verified inputs.
- If a candidate is absent, inspect exact, BM25 and trigram retrieval. If it ranks poorly, inspect feature values and the native evidence for competing entries. A high ranking with a small margin still routes to review.
- For an extension, first add a fixture that isolates the behavior. Try a controlled mid-label account extractor or abbreviation lexicon on development examples. Record the decision and compare the same baseline on a new untouched source release before claiming a general improvement. [Retrieval tests](tests/test_retrieval.py) · [Benchmark tests](tests/test_benchmark.py) · [SDK interoperability tests](tests/test_interfaces.py#L66)
