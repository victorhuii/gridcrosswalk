# GridCrosswalk · résumé bullet bank

Use the data engineering and information retrieval version for a general portfolio. Its two bullets show how the data survives a rebuild and whether the resulting index finds the right concept. Both claims have reproducible evidence. The other versions emphasize different parts of the same project.

## Data engineering and information retrieval · recommended

- Built a Python ingestion pipeline that turns historical utility filing metadata into a versioned SQLite index of 2,783 reporting concepts, with source citations and checksum-verified rebuilds. [Source lock](gridcrosswalk/sources.json) · [Snapshot builder](gridcrosswalk/storage.py) · [Verification](AUDIT.md)
- Ranked the reference concept first for 328 of 360 held-out filing rows, up from 314 with token Jaccard, by combining BM25, character trigrams and accounting metadata. [Ranker](gridcrosswalk/ranking.py) · [Baseline comparison](benchmark/RESULTS.md) · [Raw-judgment replay](benchmark/audit/crosscheck.json)

## Software engineering and systems engineering

- Built a Python and SQLite retrieval service with atomic snapshot publication, read-only queries and replayable results across CLI and MCP clients. [Storage](gridcrosswalk/storage.py) · [Recovery tests](tests/test_ingestion.py) · [Interface tests](tests/test_interfaces.py)
- Benchmarked hybrid search on an Apple M1 Pro at 6.55 ms p95 with one worker and 30.17 ms with four, guiding the decision to keep the local query path single-worker. [Workload and conditions](benchmark/RESULTS.md) · [Benchmark driver](benchmark/systems.py)

## AI/ML engineering and AI infrastructure

- Implemented a read-only Model Context Protocol server that returns ranked evidence with CSV and JSON citations and can replay a candidate explanation against the original snapshot. [MCP server](gridcrosswalk/mcp_server.py) · [Replay logic](gridcrosswalk/retrieval.py) · [SDK client check](scripts/smoke_installed.py)
- Evaluated a review threshold on 360 held-out rows with known mappings. The retriever issued 254 suggestions and matched the reference on 246, yielding 96.9% precision at 70.6% coverage. [Evaluation](benchmark/RESULTS.md) · [Independent counts](benchmark/audit/crosscheck.json)

## Attribution and claim boundaries

Catalyst Cooperative's PUDL project provides the historical crosswalk, reference answers and taxonomy metadata. SQLite implements FTS5 BM25, and the MCP SDK implements the transport. The project contribution covers source projection, snapshot publication, candidate fusion, explanation replay, the review contract and evaluation. The public demo replays recorded cases. Timing comes from a local benchmark. The held-out rows span three scored families within one release, and 316 come from balance sheets. Human review time, adoption and performance on unmappable rows are unmeasured. [Research and attribution](RESEARCH.md) · [Audit](AUDIT.md) · [Deployment](DEPLOYMENT.md)
