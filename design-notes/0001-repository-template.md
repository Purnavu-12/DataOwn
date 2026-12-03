# 0001 — Repository Template

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

DataOwn starts from an empty workspace and must support a Python engine, CLI, local web Studio, MCP server, Agent Skill, portable reports, and eventually a desktop shell. The repository also needs durable agent context so work can resume without relying on chat history.

Remotion demonstrates strong runtime and protocol boundaries in a large monorepo. Graphify demonstrates a smaller Python-library-plus-Skill pipeline with persistent artifacts. DataOwn needs the useful boundaries without inheriting either project's scale or liabilities.

## Constraints

- Python is the analytical runtime.
- React/Vite is the browser runtime.
- Source files are always read-only.
- All run writes are contained in one timestamped generation.
- CLI, API, MCP, and UI must share application services.
- External graph and event formats require versioned schemas.
- User-facing skills and contributor instructions are different products.
- Windows is a first-class development and test platform.

## Decision

Use one repository with Python and web workspaces rather than many independently published packages at the start.

```text
DataOwn/
├── AGENT.md
├── AGENT.local.example.md
├── IDENTITY.md
├── USER.md
├── README.md
├── design-notes/
├── prior-art/
├── math/
├── memory/
├── src/dataown/
│   ├── domain/
│   ├── application/
│   ├── ingest/
│   ├── analytics/
│   ├── privacy/
│   ├── pipeline/
│   ├── lineage/
│   ├── reporting/
│   ├── storage/
│   ├── providers/
│   └── interfaces/
│       ├── cli/
│       ├── api/
│       └── mcp/
├── web/
│   └── src/
│       ├── app/
│       ├── features/
│       ├── contracts/
│       └── components/
├── skills/dataown/
│   ├── SKILL.md
│   ├── references/
│   └── scripts/
├── schemas/
├── templates/
├── tests/
│   ├── unit/
│   ├── pipeline/
│   ├── schema/
│   ├── cli/
│   ├── mcp/
│   ├── web/
│   └── packaging/
└── scripts/
```

### Python boundaries

- `domain`: framework-free data models and invariants.
- `application`: inspect, analyze, resume, query, verify, and render use cases.
- `ingest`: source discovery and normalized format adapters.
- `analytics`: authoritative deterministic computations.
- `privacy`: classification, redaction, and prompt-envelope enforcement.
- `pipeline`: scheduling, fan-in planning, retries, quarantine, and synthesis.
- `lineage`: directed multigraph, canonical serialization, and root hashing.
- `reporting`: findings, chart specifications, Markdown, and offline HTML.
- `storage`: sole owner of guarded writes and generation commits.
- `providers`: optional model implementations behind a small protocol.
- `interfaces`: transport-specific adapters with no domain logic.

### Web boundaries

- Browser code uses typed transport contracts and never reads the filesystem directly.
- The graph canvas, report viewer, and execution timeline are feature modules.
- Server events are append-only run events; the browser derives timeline state from them.
- Shared DTOs are generated from versioned schemas rather than manually duplicated.

### Template strategy

Begin with one repository template and two analysis examples, not a broad catalog:

1. `blank`: minimal configuration and sample input instructions.
2. `mixed-data-example`: small CSV, document, expected graph, and report.
3. `privacy-example`: seeded PII showing default redaction behavior.

A typed registry will later describe stable ID, compatibility, capabilities, source revision, and lifecycle state. Template downloads must be pinned to a release tag or digest.

### Agent documentation strategy

- `AGENT.md` contains stable team rules.
- `AGENT.local.md` is ignored and holds machine-specific overrides.
- `IDENTITY.md` and `USER.md` are tracked templates without secrets.
- `design-notes/` records decisions before large changes.
- `prior-art/` preserves external research by revision.
- `math/` preserves algorithms and proofs.
- `memory/CURRENT.md` is the resumable handoff and is updated after meaningful work.

## Consequences

### Benefits

- The project gets strong boundaries without premature package sprawl.
- Every interface can reuse the same behavior.
- Agents can recover project intent from tracked files.
- Schema evolution and privacy rules become first-class.

### Costs

- Python and TypeScript tooling coexist in one repository.
- Contract generation requires discipline.
- A future split into independently published packages will require migration work.

## Validation plan

When implementation begins:

- add import-boundary tests;
- generate and validate graph, event, and manifest schemas;
- run generated projects on Windows and Linux;
- install wheel and source distribution in clean environments;
- run one full mixed-data fixture through CLI, web, and MCP.

## References

- [Remotion repository](https://github.com/remotion-dev/remotion)
- [Graphify repository](https://github.com/Graphify-Labs/graphify)
- [`prior-art/remotion.md`](../prior-art/remotion.md)
- [`prior-art/graphify.md`](../prior-art/graphify.md)
