# DataOwn Agent Guide

This file is the canonical team guide for humans and coding agents. Read it before planning or changing DataOwn. Personal instructions belong in `AGENT.local.md` and must not weaken the safety rules here.

## Mission

Build a local-first analysis engine that converts mixed files into deterministic facts, privacy-controlled interpretations, validated charts, and a traceable report graph. Preserve user ownership: inputs remain unchanged and outputs remain portable.

## Non-negotiable invariants

1. **Read-only inputs.** Never edit, rename, move, delete, or normalize a source file in place.
2. **Contained writes.** A run may write only inside its unique `Report-DataOwn/<timestamp>-<run-id>/` directory.
3. **Deterministic authority.** Counts, totals, ranges, and identities come from DuckDB, Polars, or explicit deterministic code. LLM output cannot overwrite measured facts.
4. **Privacy before prompting.** Build model prompts from allowlisted, redacted evidence packets. Never send an unrestricted file or raw table dump.
5. **Complete provenance.** Every finding and chart must resolve through directed lineage edges to facts and source locators.
6. **Visible uncertainty.** Label claims as `MEASURED`, `EXTRACTED`, `INFERRED`, `AMBIGUOUS`, or `FAILED`.
7. **Partial failure is explicit.** Quarantine failures, continue independent branches, and report lost coverage.
8. **Commit artifacts as one generation.** Persist canonical artifacts before marking the manifest successful.
9. **No hidden network behavior.** Provider calls and remote access require explicit configuration and auditable metadata.
10. **Irreversible actions need a human.** Only `actions/` adapters may write outside `Report-DataOwn/`, and only through `actions.service.execute` after policy, freshness and human confirmation (docs/AGENT-SYSTEM.md, section 01). Never add another path.

## Architecture

Python-first, with clear runtime boundaries rather than Remotion's package count. Layers marked (planned) do not exist yet; create them when the first slice needs them.

```text
src/dataown/
  domain/          # versioned models, canonical JSON, schema export
  application/     # use cases: inspect, analyze, verify, lineage queries, sub-agent hand-off
  ingest/          # read-only discovery, hashing, Windows long paths
  privacy/         # sensitivity rules and source aliases
  sandbox/         # isolated extraction worker: locked DuckDB, xlsx, pdf, docx, text
  analytics/       # checks applied to sandbox results before use
  pipeline/        # evidence packets, batching, analysts, synthesis
  lineage/         # directed graph, invariants, report root
  reporting/       # REPORT.md, SVG charts, portable report.html
  storage/         # guarded writes: runs, annex, memory
  actions/         # irreversible downstream adapters behind approval
  interfaces/
    cli/
    mcp/
    studio/        # local dashboard: stdlib server + static app (no build step)
skills/dataown/    # canonical user-facing Agent Skill + references/
docs/              # operator docs (AGENT-SYSTEM.md)
schemas/           # exported JSON Schemas (drift-tested)
tests/
```

Do not create a package merely to imitate a monorepo. Split code only for a real runtime, dependency, security, public API, or release boundary.

## Layer rules

- `domain` imports no framework, database, web, CLI, or provider code.
- `application` depends on domain interfaces, not FastAPI, Typer, or MCP transport details.
- Input adapters return typed normalized contracts.
- Only `storage` owns run-directory writes.
- Browser code cannot access the filesystem directly.
- The local server validates every path and serves only configured runs and source roots.
- CLI, API, MCP, and desktop wrappers call the same application services.
- Optional analysis failures cannot invalidate the canonical deterministic graph.

## Commands

```shell
uv sync                                   # create .venv from uv.lock
uv run pytest                             # full test suite
uv run ruff check . && uv run ruff format --check .
uv run mypy                               # strict typing for src/dataown
uv run python scripts/export_schemas.py   # after any change to domain/models.py
uv run dataown inspect <path> --output-root <dir> --json
uv run dataown verify <run-dir> --json
uv run dataown analyze <path> --output-root <dir> --json
uv run dataown mcp --root <dir>             # stdio MCP server
uv run dataown studio --root <dir> --open   # local dashboard
uv run python scripts/make_demo.py .scratch/demo   # realistic demo + report.html
uv run --with playwright python scripts/check_report_browser.py <report.html>
uv run --with playwright python scripts/check_studio_browser.py <workspace> [shots]
uv run python scripts/benchmark.py .scratch/bench  # scale evidence
```

CI (`.github/workflows/ci.yml`) runs the same checks on Windows, Linux and
macOS, then installs the built wheel and sdist into clean environments. A change
is not done until all of them pass.

Rules that tests enforce:

- layer imports: `tests/test_architecture.py`
- schema drift: `tests/test_schemas.py`
- write containment and source immutability: `tests/test_trust_boundary.py`
- Agent Skill format and documented commands: `tests/test_skill.py`
## Repository workflow

Before a substantial change:

1. Read `memory/CURRENT.md` and relevant prior-art notes.
2. Check `AGENT.local.md` if it exists.
3. Create or update a dated note under `design-notes/` describing the problem, options, decision, and consequences.
4. Put formulas, complexity analysis, and invariants under `math/`, not in transient chat.
5. Implement one vertical increment with a runnable demonstration.
6. Update tests that assert the changed requirement.
7. Update `memory/CURRENT.md` with status, decisions, evidence, and next actions.

## Test expectations

When application code exists, use test-driven increments:

- write the behavioral test first;
- implement the smallest coherent path;
- verify the public surface, not private call counts;
- use fake model providers in the default suite;
- keep tests independent of user home, credentials, and network;
- test Windows paths and line endings;
- compare graph structure and invariants instead of snapshotting entire generated JSON;
- build and inspect wheel and source distributions before release.

## Security expectations

- Resolve paths canonically and reject traversal, symlink escape, and alternate Windows-path forms.
- Use loopback-only HTTP by default, validate `Origin`, and require a per-launch token.
- Constrain MCP project IDs to configured roots; never accept arbitrary absolute paths.
- Cap file, graph, request, prompt, result, memory, thread, and spill sizes.
- Treat file contents, extracted text, and model responses as untrusted data.
- Keep secrets out of logs, manifests, reports, and test snapshots.
- Do not download or execute packages from hooks or ordinary analysis runs.

## Prior-art policy

Architectural ideas may be studied. Do not copy implementation or prose unless its exact license permits the intended use and attribution requirements are met.

- Remotion's repository has mixed and custom licensing. Use its separation and product patterns only as inspiration.
- Graphify provides useful pipeline and graph patterns, but DataOwn must keep its own typed schemas, privacy model, and artifact transaction design.

Research records and source links live in `prior-art/`.

## Documentation ownership

- `README.md`: product entry point
- `AGENT.md`: stable team rules
- `AGENT.local.md`: ignored local overrides
- `design-notes/`: decisions before implementation
- `prior-art/`: external findings with source revision
- `math/`: formulas and algorithmic invariants
- `memory/CURRENT.md`: current resumable state
- `IDENTITY.md`: tracked persona template
- `USER.md`: tracked preference template

Do not use `memory/` as a substitute for durable architecture documentation. Promote stable decisions into `AGENT.md`, `design-notes/`, or formal architecture records.
## Studio rules

- The Studio server is privileged (it can start an analysis). Keep its controls: loopback bind,
  token cookie, Host and Origin checks, paths confined to `--root`. Never add an endpoint that
  approves or executes an action.
- The page CSP forbids inline scripts and `style=""` attributes. Set positions through the
  CSSOM and use classes. `tests/test_studio.py` fails if either appears in the shipped files.
- Put anything non-trivial in `application/studio_view.py` (tested in Python), not in `app.js`.
- All dynamic text in `app.js` goes through `esc()`. Only server-built chart SVG is injected raw.
