# DataOwn

DataOwn is a local-first, AI-native data analysis system. It reads mixed structured files and documents without modifying them, computes deterministic facts, optionally adds privacy-controlled LLM interpretation, and writes a timestamped report with charts, an execution timeline, and a verifiable lineage graph.

## Product surfaces

One shared engine will support:

- `dataown` CLI automation
- a local Studio-style web dashboard
- MCP over stdio and secured loopback Streamable HTTP
- an Agent Skill for compatible coding agents
- a portable offline `report.html`
- an optional desktop shell after the web surface stabilizes

## Safety boundary

The initial release is report-only:

- source files are opened read-only;
- every run writes only to `Report-DataOwn/<timestamp>-<run-id>/`;
- raw sensitive rows are denied to remote model prompts by default;
- measured facts come from deterministic computation, not model arithmetic;
- downstream production writes are outside the initial release.

## Repository knowledge

Start with these files before changing the project:

1. [`AGENT.md`](AGENT.md) — team conventions and architecture map
2. [`IDENTITY.md`](IDENTITY.md) — tracked agent-persona template
3. [`USER.md`](USER.md) — tracked user-preference template
4. [`design-notes/`](design-notes/) — decisions and reasoning before large changes
5. [`prior-art/`](prior-art/) — reviewed external references
6. [`math/`](math/) — algorithms, invariants, and derivations
7. [`memory/`](memory/) — resumable task and project state

Personal overrides belong in ignored `AGENT.local.md`, created from `AGENT.local.example.md`.

## Current state

The repository is in architecture and template setup. See [`memory/CURRENT.md`](memory/CURRENT.md) for the latest handoff.