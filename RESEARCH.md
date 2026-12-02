# Research record: FERC Form 1 schema mapping

Extracted from the completed *Which retrieval project should Victor build?* study, December 1, 2026, pages 1, 3–5 and 14. This record preserves the first-ranked proposal and its evidence. GridCrosswalk is the repository name chosen during Phase 0.

## Decision and scope

The study ranked this proposal **first of ten, 93/100**. That score was an assessment of the proposal using a weighted rubric. The runner-up projects were reproducible satellite scene search (91) and transit trip reconciliation (88). For the selected project the case was unusually testable: real maintenance work, a public candidate universe and an existing crosswalk against which to compare suggestions.

Legacy FoxPro/DBF rows use schedule-local row numbers and abbreviated text. Locations change across years. For example, the source maps “(413) Exp. of Elec. Plt. Leas. to Others” to `expenses_of_electric_plant_leased_to_others`. Maintainers need to distinguish close alternatives, headings and concepts with no supported mapping. Downstream analysts need a defensible historical series. [FERC Form 1](https://data.ferc.gov/ferc-form-no.-1-annual-report-of-major-electric-utilities) · [PUDL maintenance workflow](https://docs.catalyst.coop/pudl/en/stable/dev/existing_data_updates.html)

PUDL already publishes integrated tables, source metadata and data-access guidance. Its crosswalk is prior work and supplies evaluation labels. Valentine provides schema-matching algorithms. The proposed contribution is a local reviewer for legacy **rows**, an evidence-bearing shortlist, and a benchmark that can surface hard cases for maintainers. Adoption and upstream interest have not been demonstrated. [PUDL](https://github.com/catalyst-cooperative/pudl) · [PUDL agent skills](https://github.com/catalyst-cooperative/agent-skills) · [Valentine](https://github.com/delftdata/valentine)

## Original feasibility pilot

| Input | Access used in the study | SHA-256 of retrieved bytes |
| --- | --- | --- |
| DBF-to-XBRL mapping CSV | [PUDL crosswalk](https://raw.githubusercontent.com/catalyst-cooperative/pudl/main/src/pudl/package_data/ferc1/dbf_to_xbrl.csv) | `6fde4039284a780023e2fe84cb465d919097b5ffbfb6fb9b254481f7a1ca9045` |
| FERC-1 XBRL taxonomy metadata JSON | [PUDL nightly JSON](https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/nightly/ferc1_xbrl_taxonomy_metadata.json) | `8c333c98c18cb941dc41592b22aaf8f871bc1054c7ac60b70c04d79e25bb0f32` |

Both URLs move. Check the bytes before comparing against these counts. A different release gets its own manifest, denominators and results. Review the license and attribution of each exact input before redistribution. [Versioned data access documentation](https://docs.catalyst.coop/pudl/en/v2026.6.0/data_access.html)

1. Parse the CSV as records. Collect the distinct `name` values across all groups of taxonomy facts. This produced **3,958 mapping records** and **2,783 candidate names**. Of the mapping records, **1,164** had a nonempty factoid field, including sentinels and local concepts.
2. Keep rows whose `row_type` is exactly `reported_value` or `calculated_value`, whose `dbfonly` differs from the literal `True`, whose stripped `row_literal` is nonempty, and whose `xbrl_factoid` occurs in the candidate universe. This left **979 records, 561 distinct reference names and 11 legacy schedules**.
3. Tokenize each literal and candidate name into a **set** of lowercase ASCII alphabetic runs using `[a-z]+`. Rank every candidate by descending intersection size divided by the larger of one and the union size. Break ties by ascending candidate name. The query contains only the row literal.
4. The recorded answer ranked first for **680/979 (69.5%)** and in the first five for **837/979 (85.5%)**. Rows, including repeats, were the unit of counting. These figures come from inspection of the full eligible sample. They do not measure held-out generalization, performance on excluded rows, latency or reviewer effort.

## Scope carried into the design

Support a local CLI and read-only stdio MCP over a shared deterministic retrieval service. Return three candidates by default, evidence on both sides, and an explicit review outcome. Compare exact normalized name, full-corpus Jaccard, BM25 and contextual retrieval on the same snapshot. Use a character-trigram fallback, explicit account and schedule evidence, a global fallback and auditable scoring components. Separate curator labels from serving data.

Evaluate by schedule family with duplicate controls, report candidate coverage before filtering, and grade reviewed no-match cases separately. Preserve errors and negative results. A future release with genuinely unseen cases is the strongest prospective test. The original budget estimate was **45–55 hours over four weeks**, on one MacBook with **$0 paid API use**. Metadata plus indexes under 1 GB was a planning estimate. Record actual disk usage and peak memory independently.
