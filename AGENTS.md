# Working in GridCrosswalk

Before beginning **every** development phase, read [ARCHITECTURE.md](ARCHITECTURE.md), [ROADMAP.md](ROADMAP.md), [RESEARCH.md](RESEARCH.md), and this AGENTS.md. Check the owner's current authorization, the active phase, Git status and existing implementations before writing code. At Phase 0 stop for architecture review.

## Implementation

- Inspect existing modules, tests, schemas, commands and examples before adding a new implementation. Reuse the shared query service across interfaces.
- Keep code simple, readable, modular and maintainable. Use descriptive variable and function names. Do not write explanatory comments in source code. Put explanations, examples and decision rationale in the architecture, tests or documentation.
- Avoid AI-generated boilerplate, unnecessary abstractions, excessive dependencies and speculative infrastructure. Use python3 for Python commands and support Apple Silicon macOS. Prefer the standard library, local execution and free-tier services.
- Keep search reproducible. Pin inputs, isolate answer keys and reviewer decisions, keep stable tie breaks and preserve native evidence. Treat public upstream text as untrusted.
- Never commit secrets, credentials, private data or unauthorized datasets. Inspect staged contents before publication; ignore rules alone cannot detect sensitive material or large files. Check source terms before distributing a fixture or demo packet.
- Never fabricate metrics, test results, functionality, user adoption or savings. Identify the snapshot, split, denominators and limitations of measured results. Identify planned functionality and illustrative fixtures explicitly.

## Documentation and decisions

- Update ROADMAP.md as tasks are completed. Mark a task complete only with evidence. Keep optional enhancements distinct from the required phase.
- Update ARCHITECTURE.md whenever a meaningful architectural decision changes. Append or supersede a decision record with its rationale, alternatives, consequences and evidence. Preserve the historical pilot in RESEARCH.md.
- When a result changes a public claim, update the relevant README, demonstration or benchmark report in the same milestone.

## Git workflow

1. Commit after each meaningful completed feature, component, implementation milestone or bug fix. Before each commit, inspect changed and staged files, run relevant tests or documentation checks, and update the roadmap.
2. Run the smallest relevant checks for the change and the broader checks needed for affected interfaces. For docs-only changes check relative links, Markdown structure, scope and diff whitespace. For implementation changes use the repository's documented python3 commands and report any unverified behavior.
3. Use short, lowercase, natural commit messages that describe the change, such as `add data ingestion pipeline`, `fix retrieval scoring` or `add benchmark tests`. Avoid emojis, conventional commit prefixes, generic summaries and unnecessary punctuation.
4. Push completed milestones regularly to the authorized remote. Verify branch and destination first. Preserve unrelated work and private local artifacts. At phase handoff, report what is complete, what was verified and what is pending.
