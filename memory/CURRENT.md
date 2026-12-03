# Current Project State

- **Updated:** 2026-03-27
- **Phase:** Repository knowledge and architecture template
- **Workspace:** `d:\DataOwn`

## Product direction

DataOwn is a local-first mixed-data analysis tool with deterministic facts, privacy-controlled model interpretation, hierarchical synthesis, charts, an execution timeline, and a Git-like lineage graph. It is accessible through CLI, local Studio, MCP, Agent Skill, portable HTML, and later an optional desktop shell.

## Confirmed constraints

- Initial release is strict report-only.
- Every run uses a unique `Report-DataOwn/<timestamp>-<run-id>/` directory.
- Inputs are never modified.
- Batch fan-in is 5 or 10 evidence nodes, subject to token limits.
- Large structured files are summarized deterministically before LLM processing.
- Portable reports are sanitized; exact raw evidence is revealed only locally and explicitly.

## Completed in this phase

- Researched Remotion at commit `a23faf756b3590df3b29873d214965d9dfc11b7f`.
- Researched Graphify at commit `9d5aaf128f36a4b58fdff617434b3fb114dbbd19`.
- Recorded detailed reviews in `prior-art/`.
- Accepted the initial repository template in `design-notes/0001-repository-template.md`.
- Added stable agent, local override, identity, user preference, math, and memory conventions.
- Added a license-decision gate before publication.

## Key decisions

- Use one Python package and one React/Vite workspace initially.
- Keep domain and application services independent of CLI, FastAPI, MCP, and UI.
- Use versioned external schemas and a directed multigraph.
- Commit graph, report model, manifest, and event checkpoint as one generation.
- Keep a canonical progressive Agent Skill; do not silently install packages from it.
- Study Remotion's patterns without copying its custom-licensed implementation or UI.

## Open decisions

- Root project license
- Exact PDF and DOCX parser libraries
- Initial optional model-provider adapters
- Schema generation tool between Python and TypeScript
- Whether desktop packaging belongs in the first public release or the next milestone

## Next implementation action

Begin the first vertical slice from `prior-art/synthesis.md`:

1. Scaffold Python packaging and typed domain contracts.
2. Add `dataown inspect <path>`.
3. Implement guarded run-directory creation and source hashing.
4. Persist manifest, event log, deterministic source graph, and Markdown summary as one generation.
5. Add verification tests proving source immutability, path containment, and root integrity.

Do not start LLM integration or the Studio before this trust-boundary slice works end to end.
