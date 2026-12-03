# 0003 — Project Review: What DataOwn Needs Next

- **Status:** Accepted
- **Date:** 2026-12-03

## Where the project stands

DataOwn now has a working trust-boundary slice: `dataown inspect` and
`dataown verify`, typed contracts with exported JSON Schemas, a reproducible
report root, a canonical Agent Skill, 50 tests, strict type checking and CI on
Windows, Linux and macOS. Nothing analyzes data yet. Everything that does will
build on this slice.

## Findings from the review

### Plan corrections

1. **Batching is not an accuracy mechanism.** Batches of 5 or 10 limit context
   size. Accuracy comes from deterministic facts, citations and verification.
   `math/hierarchical-batching.md` shows that batching raw rows would need
   about `n/4` model calls; batches must hold summarized evidence packets.
2. **Agent access should arrive earlier.** The original plan put MCP at task 14
   of 16. Direct agent access is the product's main difference from Evidence or
   Datasette, and a read-only MCP server over `inspect`, `verify` and run
   artifacts is small. Move it to right after deterministic profiling.
3. **"Roots of past reports" now has a concrete form.** A run's `report_root`
   does not depend on the run id, time or location, so a later run can cite an
   earlier root as `PriorReportRoot` and `verify` can check that chain.
4. **The Studio timeline should replay `events.jsonl`.** Events are already
   ordered and append-only. The Studio scrubber can rebuild graph state from
   them and needs no second history store.

### Privacy findings

5. **File names are data.** A file such as `patient-jane-doe.pdf` leaks
   personal data through its path in `REPORT.md`, `graph.json` and any prompt.
   The privacy classifier must cover paths, sheet names and column headers, not
   only cell values.
6. **The manifest holds an absolute local path** (for example `C:\Users\<name>\...`).
   This is needed for local verification, but the portable `report.html` must
   omit it.

### Engineering risks

7. **Temporary-space pressure.** DuckDB spills to disk for larger-than-memory
   work. The spill directory must sit inside the run directory with a size cap,
   and a full disk must fail the run cleanly rather than leave a partial one.
8. **Windows path length.** Run folders sit under user-chosen output roots. A
   test checks the 260-character limit for the fixture; long-path handling
   needs a real fix before deep document extraction writes nested artifacts.
9. **Symlink containment is only proven in CI.** Creating symlinks on this
   Windows machine needs elevated rights, so the test skips locally and runs on
   Linux and macOS in CI.
10. **Domain models are the schema.** A model change without regenerating
    `schemas/` fails `test_committed_schemas_match_the_models`. Keep it that way.
    The web app should generate TypeScript types from these files and never
    redefine them by hand.

## Decisions still needed

| Decision | Blocks | Recommendation |
|---|---|---|
| Root license | Any publication, PyPI, templates | Apache-2.0 for its patent grant. The project owner decides. |
| PDF and DOCX parsers | Document extraction | `pypdf` (BSD) for text and pages, `python-docx` (MIT). Avoid AGPL parsers. |
| First model provider | Hybrid analysis | Start with a fake provider and one local provider (Ollama). Add hosted providers behind the privacy envelope. |
| Schema to TypeScript | Studio | `json-schema-to-typescript` in the web build, reading `schemas/`. |
| MCP SDK major version | MCP server | Pin one major version of `mcp` and test with a real stdio client. |

## Revised roadmap

Each slice is one vertical increment with its own acceptance test.

| # | Slice | Done when |
|---|---|---|
| 1 | Trust boundary: inspect, verify | **Done.** Containment, unchanged sources and a reproducible root are tested. |
| 2 | Deterministic profiling (DuckDB) **Done** | `dataown profile` adds MEASURED column-profile nodes for CSV, JSON and Parquet within a memory cap, and its counts match a reference computation. |
| 3 | MCP stdio server **Done** | A real MCP client lists runs, runs inspect and verify, and reads reports. Paths outside configured roots are refused. |
| 4 | Privacy firewall **Done for values, headers and file names in batches** | Seeded PII in values, headers and file names never appears in a prompt envelope or log. |
| 5 | Evidence packets and fan-in tree **Done** | The planner meets every invariant in `math/hierarchical-batching.md`, with property tests. |
| 6 | Interpretation via external sub-agents **Done** | The fake provider's claims carry evidence ids, and uncited claims are rejected. |
| 7 | Synthesis and verification **Done** | Wrong model arithmetic is replaced by recomputed totals, and coverage is reported. |
| 8 | Charts and portable `report.html` **Done** | The report opens offline under `file://` with networking disabled, and injection fixtures stay inert. |
| 9 | Studio | Selecting a finding highlights its ancestors, and the timeline replays `events.jsonl`. |
| 10 | Document extraction **Done (no OCR)** | PDF, DOCX and Markdown units carry stable page, heading or paragraph locators. |
| 11 | Desktop shell | Deferred until the Studio is stable. |

Document extraction (10) can run in parallel with 4 to 7 because it only adds
source units.

## Update 2026-12-03

Slices 2-7 and human-approved actions landed; see `design-notes/0004-agent-capabilities.md`
and `docs/AGENT-SYSTEM.md`. The license decision is Apache-2.0. Slice 6 uses the coding
agent's own sub-agents over MCP instead of a built-in provider, so no API key or hidden network
call exists.

## Update 2026-12-03 (second review)

Slices 8 and 10 landed with Excel, richer statistics, file-name privacy, a local model
analyst, `watch`, Windows long paths and benchmarks. See
`design-notes/0005-reports-documents-scale.md`. Slice 9 (Studio) remains: `report.html`
covers viewing, tracing and replay; the server adds editing and sharing.
