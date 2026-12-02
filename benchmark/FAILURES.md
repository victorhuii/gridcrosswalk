# Held-out failure analysis

There were 32 top-ranked misses across 360 judged rows. The reference concept was in the hybrid candidate union on 25 of those 32. Seven misses started at candidate generation, and five additional references were in the union below rank ten. Eight of the 32 errors were emitted as suggestions. The remaining 24 went to review. These are row-level counts, including repeated literals.

The record numbers below count the CSV header as record 1. Follow the pinned crosswalk to inspect the exact row and reference. In a reproduced run, the local failure log contains all 32 rows with score components, reference ranks and citations. [Pinned crosswalk](https://raw.githubusercontent.com/catalyst-cooperative/pudl/9daa77ac88ebdc63dcf0193b4d75a506172b1a35/src/pudl/package_data/ferc1/dbf_to_xbrl.csv)

| CSV record | Reference and outcome | What the result shows |
| --- | --- | --- |
| 545 | `depreciation_provision` absent from the pool. The first result was `maintenance_of_overhead_lines`, with a review flag. | The row abbreviates the relevant nouns and includes a line-number instruction. The first result shares the incidental word “lines.” |
| 1314 | BM25 put `derivative_instrument_assets_hedges_long_term` first. The hybrid ranked it second and deferred. | Its first result describes liabilities. Long phrase overlap outweighed the direction of the underlying accounting category. |
| 869 | The hybrid suggested `derivative_instrument_liabilities_hedges`. The reference `derivatives_instrument_liabilities` was second. | The selected concept adds the hedge qualifier. The source's trailing account marker is outside the prefix-based account parser. |
| 1257 | The hybrid returned `nuclear_fuel_assemblies_in_reactor_major_only` at rank four and deferred. | The general concept shares more of the row's wording. The qualifier “major only” comes from reporting context that surface similarity cannot reliably infer. |

These examples point to distinct failure classes. Removing filing instructions could improve candidate generation. Preserving important modifiers and verifying account-marker syntax could help reranking or deferral. Any change motivated by these examples needs a new prospective check before the resulting quality can be treated as independent. The Phase 3 benchmark preserves the original production ranker and thresholds.
