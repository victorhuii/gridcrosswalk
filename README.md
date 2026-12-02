# GridCrosswalk

[Recorded demo](https://gridcrosswalk.pages.dev/) · [Walkthrough](WALKTHROUGH.md) · [Architecture](ARCHITECTURE.md) · [Benchmarks](benchmark/RESULTS.md) · [Audit](AUDIT.md) · [Deployment](DEPLOYMENT.md)

GridCrosswalk ranks modern XBRL concepts for legacy FERC Form 1 utility filing rows. A curator can compare mappings, inspect the sources and defer ambiguous matches. A pipeline developer can replay the same request against a pinned snapshot.

In legacy FoxPro DBF tables, a label such as `(413) Exp. of Elec. Plt. Leas. to Others` identifies a row within a reporting schedule and year. Modern XBRL describes financial concepts with machine-readable names. A wrong mapping can break comparisons across the two formats. PUDL maintains the crosswalk and publishes integrated tables. GridCrosswalk adds a row-level review workflow and grades its ranking against PUDL's mappings offline. [Research and prior work](RESEARCH.md)

![Recorded lease-expense query with ranked concepts, feature scores and source citations](docs/screenshots/review-desktop.png)

## Try the recorded demo

1. Open **Plant lease expense**. Account 413 and lexical matching put `expenses_of_electric_plant_leased_to_others` first.
2. Switch to FTS5 BM25 or token Jaccard to compare the same input against a baseline.
3. Open **Electric plant total** to see the review flag on a close result.
4. Expand the MCP section for recorded `suggest` and `explain` exchanges and the actual tool schemas.

Cloudflare Pages serves curated captures from the pinned SQLite snapshot. For arbitrary input, run the live local CLI or stdio MCP server. [Public walkthrough](https://gridcrosswalk.pages.dev/) · [Mobile screenshot](docs/screenshots/review-mobile.png) · [Demo capture](demo/README.md)

## System

```mermaid
flowchart LR
    A["Pinned PUDL CSV and taxonomy JSON"] --> I["Verified local ingestion"]
    I --> S["Read-only SQLite snapshot"]
    I --> E["Offline evaluator judgments"]
    S --> R["Shared retrieval service"]
    R --> C["Local CLI and stdio MCP"]
    R --> B["Held-out benchmark"]
    E --> B
    B --> P["Recorded Pages demo"]
    C --> P
```

```mermaid
flowchart LR
    Q["Legacy label and coordinates"] --> N["Normalize text and identify account"]
    N --> L["Exact name, BM25 and trigram lookup"]
    L --> U["Bounded candidate union"]
    U --> R["Rerank with lexical and native metadata"]
    R --> G["Score and margin check"]
    G --> O["Cited shortlist and review flag"]
```

- **Storage.** Python verifies source bytes, builds a SQLite file and atomically publishes its manifest. Prior readers retain their snapshots. The index serves legacy literals and taxonomy concepts. Reference mappings stay in offline evaluator files.
- **Ranking.** SQLite FTS5 and indexed character trigrams cover exact wording and partial spelling. A deterministic reranker uses account and schedule evidence. A score and margin rule routes weak, close or conflicting results to review.
- **Integration.** The CLI and read-only MCP tools call the same service. `suggest` returns ranked concepts and citations. `explain` replays a valid receipt on the pinned snapshot. Resources expose the manifest and concept evidence. Review decisions use a separate private local database. [Architecture and trade-offs](ARCHITECTURE.md)

The stack is CPython 3.14, SQLite FTS5, the official Python MCP SDK, plain HTML/CSS/JavaScript and Cloudflare Pages. Search and ingestion run with the standard library.

## Measured results

| Method | Recall@1 | Recall@5 | MRR@10 | Local p95 |
| --- | ---: | ---: | ---: | ---: |
| Exact name | 5.6% | 5.6% | 0.056 | 0.44 ms |
| Token Jaccard | 87.2% | 94.2% | 0.906 | 7.84 ms |
| FTS5 BM25 | 86.9% | 93.3% | 0.900 | 1.37 ms |
| Hybrid reranking | **91.1%** | **95.8%** | **0.933** | 6.55 ms |

![Recorded held-out recall at ranks one and five across baselines and ablations](benchmark/results/retrieval.png)

The benchmark judged 360 rows using one in-catalog reference per row. It held out schedule families and quarantined cross-split duplicates. The hybrid found 328 references at rank one and 348 at rank ten. It matched the reference on 246 of 254 suggestions, for 96.9% precision at 70.6% coverage on eligible rows. All 360 legacy and 3,600 taxonomy citations resolved. The audit reproduced the hit counts from the native source judgments.

Timing used 64 seeded development queries, three passes and three returned candidates on an Apple M1 Pro. The single-worker hybrid measured 6.55 ms p95. Persistent stdio `suggest` measured 8.18 ms p95. A cached full build took about 0.49 s. [Latency chart](benchmark/results/latency.png) · [Methodology and complete results](benchmark/RESULTS.md) · [Independent audit](AUDIT.md)

## Run locally

Use Python 3.14 with SQLite FTS5 and STRICT table support. The tested interpreter is pinned in `.python-version`.

```sh
git clone https://github.com/victorhuii/gridcrosswalk.git
cd gridcrosswalk
python3 -m gridcrosswalk doctor
python3 -m gridcrosswalk fetch
python3 -m gridcrosswalk build
python3 -m gridcrosswalk suggest '(413) Exp. of Elec. Plt. Leas. to Others' \
  --legacy-schedule f1_accumdepr_prvsn --year 1994 --row-number 4
```

Expect `suggest`, a top score near 0.597 and CSV record 514. For a close result, run `python3 -m gridcrosswalk suggest 'Accumulated depreciation' -k 3`. The local store defaults to `data/`. To choose another store, pass `--data-dir` before the subcommand. [Follow the query through the code](WALKTHROUGH.md)

### MCP client

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install '.[mcp]'
python3 scripts/smoke_installed.py --data-dir data
python3 -m unittest discover -s tests -v
```

Configure the host to launch `python3 -m gridcrosswalk --data-dir /absolute/path/to/data serve` using the virtual environment's absolute Python path. The smoke test invokes both tools, reads both resource types and checks the unknown-snapshot error. The release passed 30 automated tests, including transport and recovery checks. [Installable wheel and configuration template](DEPLOYMENT.md) · [CI](https://github.com/victorhuii/gridcrosswalk/actions)

## Repository

| Path | Contents |
| --- | --- |
| [gridcrosswalk/](gridcrosswalk/) | CLI, SQLite migration, ingestion, ranker, evidence assembly and MCP adapter |
| [benchmark/](benchmark/) | Frozen cohort, metrics, system trials, failure analysis and raw-judgment cross-check |
| [demo/](demo/) | Recorded walkthrough, capture and deployment bundle |
| [tests/](tests/) | Unit, transport, provenance, integrity and recovery tests |
| [docs/](docs/) | Portfolio summary and screenshots |

## Limits and attribution

Balance-sheet schedules account for 316 of 360 judged rows. Giving each of the 195 distinct judged literals equal weight reduced hybrid top-one accuracy to 88.2%. The source release appeared in earlier feasibility work, and the benchmark has no independently adjudicated no-match set. A new taxonomy release and curated unmappable rows would improve the evidence. An MCP host can use the extractive evidence for retrieval-augmented generation. GridCrosswalk's retrieval uses no language model or embedding API. [Audit and remaining risks](AUDIT.md) · [Failure examples](benchmark/FAILURES.md)

Source mappings and taxonomy metadata come from Catalyst Cooperative's Public Utility Data Liberation project. The pinned crosswalk has MIT repository terms, and PUDL lists data and documentation under CC BY 4.0. Raw sources, evaluator labels, review decisions and SQLite artifacts stay in the local data directory. [Source lock](gridcrosswalk/sources.json) · [PUDL licensing](https://github.com/catalyst-cooperative/pudl#licensing) · [Portfolio summary](docs/PORTFOLIO.md)
