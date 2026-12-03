# Current Project State

- **Updated:** 2026-12-03
- **Phase:** Slice 1 (trust boundary) complete; slice 2 (deterministic profiling) next
- **Workspace:** `d:\DataOwn`

## Product direction

DataOwn is a local-first mixed-data analysis tool with deterministic facts, privacy-controlled model interpretation, hierarchical synthesis, charts, an execution timeline, and a Git-like lineage graph. It is used through the CLI, an Agent Skill, MCP, a local Studio, a portable HTML report and, later, a desktop shell.

## What works

- `dataown inspect <path> [--output-root DIR] [--json]` inventories files read-only and commits `Report-DataOwn/<ts>-<id>/` with `graph.json`, `REPORT.md`, `events.jsonl` and `run-manifest.json` (written last).
- `dataown verify <run> [--json]` recomputes the report root and re-hashes sources; exit 1 on any mismatch.
- Exported JSON Schemas in `schemas/` with a drift test.
- Canonical Agent Skill in `skills/dataown/SKILL.md`, validated by tests.
- 50 tests, ruff, mypy strict. CI on Windows, Linux and macOS, plus clean wheel and sdist installs.

## Validation evidence (2026-12-03, Windows, Python 3.12)

- `uv run pytest`: 50 passed, 1 skipped (symlink creation needs privileges locally; runs in CI).
- Disabling the containment guard fails 7 tests (mutation check).
- Built wheel and sdist both install into fresh venvs and run `inspect` and `verify`.
- CI has not run on GitHub yet: the workflow is committed but untested there.

## Key decisions

- See `design-notes/0002-run-generation.md` (layout, write ownership, manifest-last commit).
- See `math/report-root.md` (reproducible, tamper-evident root).
- See `design-notes/0003-project-review.md` (findings, open decisions, revised roadmap). MCP moved up to slice 3.

## Open decisions (owner)

- Root license (recommendation: Apache-2.0)
- PDF/DOCX parser libraries (recommendation: pypdf, python-docx)
- First model provider (recommendation: fake provider plus Ollama)

## Next action

Slice 2, deterministic profiling:

1. Add `duckdb` as a dependency and `src/dataown/analytics/`.
2. Write the first test: profiling a CSV fixture yields MEASURED column-profile nodes whose row and null counts match a hand-computed reference.
3. Put the DuckDB spill directory inside the run directory and set a memory limit.
4. Link profile nodes to their `SourceAsset` with `DERIVED_FROM` edges so the root covers them.
