# GridCrosswalk portfolio summary

GridCrosswalk helps review FERC Form 1 mappings between legacy utility filing rows and modern XBRL concepts. It combines indexed lexical retrieval, account and schedule features, source citations and a review flag for ambiguous candidates.

- **Engineering.** Verified ingestion, immutable SQLite snapshots, deterministic hybrid ranking, read-only stdio MCP and a separate local review log.
- **Evidence.** On 360 judged family-held-out rows, hybrid Recall@1 was 91.1% versus 87.2% for Jaccard and 86.9% for BM25. The hybrid and Jaccard tied at rank ten. The audit reproduced the hit counts.
- **Demo.** Inspect citations for an abbreviated lease expense and a close plant-total match. The public page replays captured MCP calls. Run the local tools for arbitrary input.
- **Boundary.** One schedule family supplies 316 judged rows. The benchmark lacks an independently labeled no-match set, and latency comes from one local environment.

[Public walkthrough](https://gridcrosswalk.pages.dev/) · [Desktop screenshot](screenshots/review-desktop.png) · [Architecture](../ARCHITECTURE.md) · [Benchmarks](../benchmark/RESULTS.md) · [Audit](../AUDIT.md)

[Role-specific résumé bullets](../RESUME.md) · [Interview questions and timed demo](../INTERVIEW.md)
