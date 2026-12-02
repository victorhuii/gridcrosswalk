# GridCrosswalk

GridCrosswalk is a local project for matching legacy electric utility filing rows to modern FERC Form 1 XBRL concepts.

**Phase 3 is complete.** On 360 judged family-held-out rows, hybrid Recall@1 was 91.1%, compared with 87.2% for token Jaccard and 86.9% for BM25. The report includes the test exclusions, score ablations, citation audit, and local MCP timings. [Benchmark results](benchmark/RESULTS.md) · [Reproduction commands](benchmark/README.md)

## Recorded review walkthrough

[Open the Cloudflare Pages demo](https://gridcrosswalk.pages.dev/) · [Install the local wheel and MCP server](DEPLOYMENT.md)

Compare methods on two actual FERC rows and inspect the source citations, score contributions and MCP exchange. [Run the walkthrough](demo/README.md) · [Desktop screenshot](docs/screenshots/review-desktop.png) · [Mobile screenshot](docs/screenshots/review-mobile.png)

## Run locally

Ingestion and retrieval use the standard library. The optional MCP adapter uses the official Python SDK. The verified environment is CPython 3.14.2 with SQLite 3.50.4 on Apple Silicon macOS. Use a Python build with FTS5 and STRICT table support. The CLI can ingest and search without installing packages.

```shell
python3 -m gridcrosswalk doctor
python3 -m gridcrosswalk fetch
python3 -m gridcrosswalk build
python3 -m gridcrosswalk inspect
python3 -m unittest discover -s tests -v
```

Run from the repository root. Commands use `data/` by default. Pass `--data-dir /path/to/store` before the subcommand to use another store. Only `fetch` uses the network, and a verified cache hit skips downloading. Use `fetch --mapping-file /path/to/mapping.csv --taxonomy-file /path/to/taxonomy.json` to import local copies. Both have to match the lock.

`inspect` reports the active database path, schema version, observed input checksums and row counts. The read-only `gridcrosswalk.storage.open_snapshot` connection is the entry point for snapshot readers. FTS5 row IDs match concept IDs, and native location records link through concept occurrences.

## Updates and recovery

A new data revision needs a reviewed lock with exact URLs, sizes, SHA-256 digests and source terms. Pass the same `--lock /path/to/lock.json` to `fetch` and `build`. The source cache reuses unchanged blobs. Each revision builds its own complete index. A successful build atomically switches the active manifest. Earlier manifests and indexes are retained locally.

Rerun `build` after an interrupted build. It verifies the cached inputs and can regenerate a corrupt SQLite artifact. For a damaged source cache entry, use `fetch` with a verified local copy or clear only the damaged blob and fetch it again. Review `data/quarantine/` for skipped records. Offline labels stay under `data/evaluation/`.

## Data and evidence

Credit Catalyst Cooperative and its Public Utility Data Liberation project for the DBF-to-XBRL crosswalk and taxonomy metadata. The crosswalk is available from the pinned upstream source tree under its MIT repository terms. Catalyst lists PUDL data and documentation under CC BY 4.0. This repository publishes the locks, transforms, aggregate counts and synthetic test fixtures. Upstream blobs, derived databases and answer files stay local. The input artifacts are schema metadata and curated mappings, with no filer-level financial statements or account credentials required. [PUDL licensing](https://github.com/catalyst-cooperative/pudl#licensing) · [Pinned crosswalk license](https://github.com/catalyst-cooperative/pudl/blob/9daa77ac88ebdc63dcf0193b4d75a506172b1a35/LICENSE.txt) · [Data access](https://docs.catalyst.coop/pudl/en/stable/data_access.html)

The pinned build retained 3,904 of 3,958 legacy rows across 100 schedules. It indexed 2,783 unique names, 3,731 native occurrences, 15,821 form locations and 121,209 trigram postings. The 15,917,056-byte index matched its first build on repeat. These are ingestion counts. See the original research for the separate feasibility pilot. [Research](RESEARCH.md) · [Architecture](ARCHITECTURE.md) · [Roadmap](ROADMAP.md) · [Contributor instructions](AGENTS.md)

## Search the pinned snapshot

Build the snapshot first. Provide the exact stored row literal and coordinates to obtain a legacy CSV citation. Free-text input also works.

```shell
python3 -m gridcrosswalk suggest 'Depreciation Expense (403)' --legacy-schedule f1_income_stmnt --year 1994 --row-number 6
python3 -m gridcrosswalk suggest 'Accumulated depreciation' -k 3
python3 -m gridcrosswalk explain "$QUERY_ID" "$CANDIDATE_ID" --snapshot "$SNAPSHOT"
python3 -m gridcrosswalk record-decision "$QUERY_ID" defer --snapshot "$SNAPSHOT"
```

Use the `query_id`, `candidate_id` and `snapshot` returned by suggest for replay. Receipts contain the original query in encoded form. Keep them private when the input is private. To review a specific candidate, choose `accept` or `reject` and supply `--candidate-id`. To correct a local decision against the same receipt, pass `--supersedes` with its decision ID. The log is in the local data directory.

Compare the reference paths with `--method exact`, `--method jaccard` or `--method bm25`. Use `--native-group` to limit every search lane to a known taxonomy group. `--min-score` and `--min-margin` change the hybrid review thresholds and are recorded in the receipt.

## MCP over stdio

Install the official SDK in a local environment and run the integration suite with that environment active.

```shell
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements-mcp.txt
python3 -m unittest discover -s tests -v
```

Configure a local MCP host with the environment's absolute Python path and a command like the following. The working directory should be the GridCrosswalk checkout.

```shell
python3 -m gridcrosswalk --data-dir /path/to/gridcrosswalk/data serve
```

The server exposes read-only `suggest` and `explain`. Its active manifest is at `ferc://active/manifest`. To pin evidence, use the result's snapshot and concept resource URI. Tools expose structured JSON and a text representation for clients that consume text blocks.

On the pinned PUDL snapshot, “Depreciation Expense (403)” from the 1994 income statement suggested `depreciation_expense`. The total electric plant in service row ranked `electric_plant_in_service` first and asked for review because the margin was small. An ad hoc “(407) Regulatory debits” query ranked `regulatory_debits` first and asked for review due to an account conflict. The CLI and SDK stdio client agreed on results and citations. These are examples of system behavior. Held-out metrics and limitations are in the [benchmark report](benchmark/RESULTS.md).
