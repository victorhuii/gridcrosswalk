# GridCrosswalk

GridCrosswalk is a local project for matching legacy electric utility filing rows to modern FERC Form 1 XBRL concepts.

**Phase 1 is complete.** The foundation fetches two pinned PUDL sources, creates a read-only SQLite snapshot, and records provenance for each retained row and concept location. Ranking, MCP and the held-out benchmark are later phases.

## Run locally

The project uses the standard library. The verified environment is CPython 3.14.2 with SQLite 3.50.4 on Apple Silicon macOS. Use a Python build with FTS5 and STRICT table support. A virtual environment is optional and there are no packages to download.

```shell
python3 -m gridcrosswalk doctor
python3 -m gridcrosswalk fetch
python3 -m gridcrosswalk build
python3 -m gridcrosswalk inspect
python3 -m unittest discover -s tests -v
```

Run from the repository root. Commands use `data/` by default. Pass `--data-dir /path/to/store` before the subcommand to use another store. Only `fetch` uses the network, and a verified cache hit skips downloading. Use `fetch --mapping-file /path/to/mapping.csv --taxonomy-file /path/to/taxonomy.json` to import local copies. Both have to match the lock.

`inspect` reports the active database path, schema version, observed input checksums and row counts. The read-only `gridcrosswalk.storage.open_snapshot` connection is the entry point for later retrieval. FTS5 row IDs match concept IDs, and native location records link through concept occurrences.

## Updates and recovery

A new data revision needs a reviewed lock with exact URLs, sizes, SHA-256 digests and source terms. Pass the same `--lock /path/to/lock.json` to `fetch` and `build`. The source cache reuses unchanged blobs. Each revision builds its own complete index. A successful build atomically switches the active manifest. Earlier manifests and indexes are retained locally.

Rerun `build` after an interrupted build. It verifies the cached inputs and can regenerate a corrupt SQLite artifact. For a damaged source cache entry, use `fetch` with a verified local copy or clear only the damaged blob and fetch it again. Review `data/quarantine/` for skipped records. Offline labels stay under `data/evaluation/`.

## Data and evidence

Credit Catalyst Cooperative and its Public Utility Data Liberation project for the DBF-to-XBRL crosswalk and taxonomy metadata. The crosswalk is available from the pinned upstream source tree under its MIT repository terms. Catalyst lists PUDL data and documentation under CC BY 4.0. This repository publishes the locks, transforms, aggregate counts and synthetic test fixtures. Upstream blobs, derived databases and answer files stay local. The input artifacts are schema metadata and curated mappings, with no filer-level financial statements or account credentials required. [PUDL licensing](https://github.com/catalyst-cooperative/pudl#licensing) · [Pinned crosswalk license](https://github.com/catalyst-cooperative/pudl/blob/9daa77ac88ebdc63dcf0193b4d75a506172b1a35/LICENSE.txt) · [Data access](https://docs.catalyst.coop/pudl/en/stable/data_access.html)

The pinned build retained 3,904 of 3,958 legacy rows across 100 schedules. It indexed 2,783 unique names, 3,731 native occurrences, 15,821 form locations and 121,209 trigram postings. The 15,917,056-byte index matched its first build on repeat. These are ingestion counts. See the original research for the separate feasibility pilot. [Research](RESEARCH.md) · [Architecture](ARCHITECTURE.md) · [Roadmap](ROADMAP.md) · [Contributor instructions](AGENTS.md)
