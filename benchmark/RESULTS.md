# Phase 3 benchmark results

The deployed hybrid returned the PUDL reference first for **328 of 360 judged rows (91.1%)**, versus **314 (87.2%)** for Jaccard and **313 (86.9%)** for BM25. Hybrid and Jaccard both found **348 (96.7%)** by rank ten. The main gain was moving references up the list. [Recorded quality results](results/quality.json)

![Recall at ranks one and five for the baselines and ablations](results/retrieval.png)

| Method | Recall@1 | Recall@3 | Recall@5 | Recall@10 | Precision@5 | MRR@10 | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Exact name | 5.6% | 5.6% | 5.6% | 5.6% | 1.1% | 0.056 | 0.056 |
| Token Jaccard | 87.2% | 92.8% | 94.2% | 96.7% | 18.8% | 0.906 | 0.920 |
| FTS5 BM25 | 86.9% | 91.9% | 93.3% | 96.4% | 18.7% | 0.900 | 0.915 |
| Full hybrid | **91.1%** | **95.6%** | **95.8%** | **96.7%** | **19.2%** | **0.933** | **0.941** |
| Without trigrams | 89.2% | 92.2% | 94.2% | 96.1% | 18.8% | 0.915 | 0.926 |
| Without account | 90.8% | 95.3% | 95.8% | 96.7% | 19.2% | 0.931 | 0.940 |
| Without schedule | 91.1% | 95.6% | 95.8% | 96.7% | 19.2% | 0.933 | 0.941 |

Removing trigrams cost seven first-place hits and twelve top-three hits. Removing account evidence cost one first-place and one top-three hit. Disabling schedule evidence produced identical reported ranking metrics on this cohort. The hybrid candidate pool held the answer for **353/360 (98.1%)** and averaged **71.0 candidates**. Keep the schedule feature as an explainable signal whose benefit remains unverified. No production ranking changes followed this run.

## Denominators and review accuracy

The pinned crosswalk contained 3,958 source records, with 54 empty literals dropped at ingestion. The split contains 2,807 development rows, 665 test rows and 432 duplicate-related quarantines. The audit found zero shared families, exact normalized labels, or qualifying near matches between retained development and test data. The test set has 281 repeated normalized labels beyond the first occurrence of each distinct label, and the metrics count rows. Test exclusions were 286 blank/sentinel, seven DBF-only and twelve out-of-catalog records. The candidate catalog contained 360 of 372 test rows with a supported single explicit reference (**96.8%**). Six additional eligible positives were quarantined. [Frozen split](../PHASE2-PARTITION.json) · [Full inventory](results/quality.json)

| Scored test family | Judged rows | Hybrid top hits | Jaccard top hits | BM25 top hits |
| --- | ---: | ---: | ---: | ---: |
| Accumulated depreciation | 23 | 18 | 16 | 14 |
| Balance sheet | 316 | 290 | 279 | 280 |
| Electric operating revenue | 21 | 20 | 19 | 19 |

The balance-sheet family contributes 87.8% of scored rows. A paired family bootstrap gives descriptive 95% intervals for the hybrid's Recall@1 gain of 3.5 to 8.7 percentage points over Jaccard and 3.2 to 17.4 points over BM25. Only three scored families contribute to these intervals. Six other retained test families had no eligible references. The earlier pilot examined the broader corpus.

The development grid selected the existing default score of 0.42 and margin of 0.08. On development it emitted 364 of 613 suggestions, with 348 correct. On test it emitted **254 of 360 (70.6% coverage)** with **246 correct (96.9% suggestion precision)**. That precision is conditional on rows with a known in-catalog reference. Independently adjudicated no-match labels were unavailable, so false acceptance on that cohort remains unmeasured.

All **360 legacy row citations** and **3,600 taxonomy occurrence citations** resolved and matched the source. All **3,379 emitted form locations** matched as well. The other 221 candidate packets had no emitted form location. Citation fidelity measures traceability and applies even when a valid citation supports the wrong ranked concept. [Failure analysis](FAILURES.md)

## Systems performance

![Measured p50 and p95 response times on a log scale](results/latency.png)

| Path | Attempts | p50 | p95 | Successful requests/s |
| --- | ---: | ---: | ---: | ---: |
| Exact name, one local worker | 192 | 0.25 ms | 0.44 ms | 3,590 |
| BM25, one local worker | 192 | 0.82 ms | 1.37 ms | 1,126 |
| Jaccard, one local worker | 192 | 6.84 ms | 7.84 ms | 145 |
| Hybrid, one local worker | 192 | 4.39 ms | 6.55 ms | 225 |
| Hybrid, four local workers | 192 | 18.27 ms | 30.17 ms | 208 |
| MCP suggest over persistent stdio | 192 | 6.09 ms | 8.18 ms | — |
| MCP explain over persistent stdio | 192 | 5.94 ms | 8.09 ms | — |
| Fresh CLI subprocess | 16 | 71.61 ms | 76.57 ms | — |

Every timed request succeeded and matched its directly computed response. The MCP client negotiated protocol 2025-11-25 and took 307 ms to spawn the process and initialize. These are localhost stdio measurements on a MacBook Pro with an 8-core Apple M1 Pro, 16 GiB RAM, macOS 15.7.3, CPython 3.14.2, SQLite 3.50.4 and MCP SDK 1.29.0. Timings use 64 seeded development queries, three passes and k=3. The four-worker measurements time execution after a worker starts. Batch throughput includes executor setup and waiting. The fresh processes include interpreter startup and use the existing OS page cache. OS caches were not flushed. Approximate macOS memory readings include the Python process. [Raw systems output](results/systems.json)

The database, including tables and indexes, occupied **15,917,056 bytes**. The tested SQLite build did not expose page-level size accounting through `dbstat`. Three fresh index builds from verified cached files took **0.489–0.494 s**, with peak RSS of **87.4–89.8 MB**. A synthetic one-row mapping edit reused the unchanged taxonomy object and rebuilt a fresh snapshot in **0.494–0.504 s**, excluding about 9–10 ms for local cache preparation. The runner peaked at 121.1 MB including Python, SDK and workload state. Query cache hit rate is inapplicable because the service has no application query cache.

BM25 remains a faster baseline when its lower first-rank recall is acceptable. The hybrid improved ordering over both lexical baselines with lower p95 than the full-catalog Python Jaccard implementation. Four threads increased measured lag and reduced throughput on this workload. A persistent MCP connection avoids paying process startup for each query. The subsecond rebuild leaves little evidence for implementing row-level index updates at the tested scale.
