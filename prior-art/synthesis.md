# Prior-Art Synthesis for DataOwn

## Combined product pattern

DataOwn should combine:

- Remotion's code-owned product, local Studio, typed UI/server boundary, templates, and agent-facing usage model;
- Graphify's standalone Python library, staged graph pipeline, provenance, cache safety, portable artifacts, and progressive Agent Skill.

It should not combine their complexity or liabilities.

## Resulting template

| Concern | DataOwn choice | Prior-art influence |
|---|---|---|
| Core | Typed Python domain and application services | Graphify's standalone library |
| Studio | React UI plus privileged loopback server | Remotion's Studio split |
| Contracts | Versioned schemas generating Python/TypeScript models | Remotion shared contracts, improved |
| Pipeline | Detect, ingest, profile, sanitize, packetize, analyze, synthesize, verify, report | Graphify stages, extended |
| Graph | Directed multigraph with explicit provenance | Graphify graph, corrected directionality |
| Artifacts | Immutable run generation and final root hash | Graphify atomic graph safety, strengthened |
| CLI | Thin Typer adapter | Both projects, with orchestration removed |
| Agents | Canonical progressive Skill plus MCP | Both projects |
| Templates | Small typed registry, pinned sources | Remotion scaffolder, reduced scope |
| Tests | Cross-platform vertical and structural invariance tests | Both projects |

## First implementation slice

The first executable increment should prove the trust boundary before adding AI:

1. `dataown inspect <path>` discovers supported sources read-only.
2. A unique run directory is created.
3. Source hashes and normalized metadata are recorded.
4. A deterministic graph connects the run to each source asset.
5. The graph, manifest, events, and Markdown summary commit as one generation.
6. A verification command proves source hashes and root integrity.

This slice exercises the CLI, application service, domain schema, guarded storage, generation transaction, lineage, and report model without depending on web UI or a model provider.

## Decision guardrails

- Do not begin with a visual editor mock disconnected from the engine.
- Do not begin with model prompts before the privacy envelope exists.
- Do not create multiple templates before one end-to-end generated project is tested.
- Do not introduce a generic plugin API before individual capability boundaries are understood.
- Do not add source-writing operations to emulate Remotion; DataOwn v1 is report-only.
