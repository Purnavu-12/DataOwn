# Graphify Prior-Art Review

- **Repository:** [Graphify-Labs/graphify](https://github.com/Graphify-Labs/graphify)
- **Inspected revision:** [`9d5aaf128f36a4b58fdff617434b3fb114dbbd19`](https://github.com/Graphify-Labs/graphify/tree/9d5aaf128f36a4b58fdff617434b3fb114dbbd19)
- **Inspected branch/version:** `v8`, 0.9.125
- **Review date:** 2026-03-27

## Why it matters

Graphify is the closest functional precedent for DataOwn. It combines a Python library, CLI, Agent Skill, graph artifacts, cache, reports, watch behavior, and MCP access. DataOwn extends that shape with deterministic data analysis, privacy gates, hierarchical synthesis, charts, and execution lineage.

## Observed pipeline

Graphify documents a staged flow:

```text
detect -> extract -> build -> cluster -> analyze -> report -> export
```

Stages exchange serializable graph fragments and NetworkX graphs. Its outputs retain source provenance and confidence labels. Its canonical Skill uses progressive references rather than loading all instructions into every agent context.

Sources:

- [Architecture](https://github.com/Graphify-Labs/graphify/blob/v8/ARCHITECTURE.md)
- [Canonical Skill](https://github.com/Graphify-Labs/graphify/blob/v8/skills/graphify/SKILL.md)
- [Package configuration](https://github.com/Graphify-Labs/graphify/blob/v8/pyproject.toml)

## Patterns to adopt

### Explicit stages and serializable contracts

Detection, extraction, graph assembly, analysis, reporting, and export should remain separate. DataOwn will use typed models internally and versioned JSON schemas externally.

### Provenance and confidence

Every node and edge should carry source ownership, locator, confidence, schema version, and producer version. DataOwn adds measured/extracted/inferred/ambiguous/failed claim classes.

### Content-aware caching

Cache keys should include source content, parser and schema versions, analysis mode, privacy policy, and prompt fingerprint. Partial, hollow, or corrupt output must never become an authoritative cache hit.

### Last-known-good preservation

A failed source should retain its previous valid records and remain pending for retry. A partial run must not silently replace a valid graph with a smaller incomplete one.

### Atomic canonical persistence

Canonical graph writes occur atomically and manifest state advances only after successful persistence. DataOwn strengthens this into a complete generation transaction covering graph, report model, manifest, and event checkpoint.

### Structural invariance testing

Graphify tests equivalent results across checkout paths, line endings, unchanged rebuilds, and cache states. DataOwn should test graph invariants rather than exact whole-file JSON snapshots.

### Bounded MCP caches

The MCP server bounds graph size and caches project contexts with single-flight loading. DataOwn should retain those ideas while enforcing approved roots and consistent protocol-level failures.

## Patterns to adapt

- Use a typed directed multigraph as the canonical model; do not hide direction in private fields.
- Publish independent schemas for graph, events, manifest, findings, and chart specifications.
- Commit all required artifacts as one generation rather than updating sidecars independently.
- Keep Typer commands thin and move orchestration into application services.
- Journal pending work before execution and supervise workers so one timeout cannot terminate the whole service.
- Generate host-specific skill adapters from one canonical source, but never install or upgrade packages silently during skill execution.
- Constrain every MCP run or report identifier to approved roots.

## Patterns to reject

- An undirected canonical graph with hidden logical direction
- Arbitrary absolute MCP `project_path` values
- Unauthenticated non-loopback HTTP
- Returning unexpected MCP failures as successful text
- Hook-time package downloads and execution
- Whole-process exit on a worker timeout
- Direct sidecar overwrite outside an artifact transaction
- Broad exception swallowing without structured warnings
- Manifest success before canonical persistence

## Security observations

Graphify provides useful URL validation, DNS and redirect checks, path containment, response limits, and label sanitation. These are defense-in-depth patterns DataOwn should apply to future remote connectors. DataOwn's initial release should avoid remote ingestion and keep model network access explicit.

Sources:

- [Security helpers](https://github.com/Graphify-Labs/graphify/blob/v8/graphify/security.py)
- [MCP server](https://github.com/Graphify-Labs/graphify/blob/v8/graphify/serve.py)
- [Graph export and shrink protection](https://github.com/Graphify-Labs/graphify/blob/v8/graphify/export.py)

## DataOwn implications

1. Preserve Graphify's clear staged mental model but use smaller modules and typed boundaries.
2. Separate deterministic facts from semantic interpretations before graph assembly.
3. Use a generation directory as the transaction boundary.
4. Make partial coverage and quarantined failures visible graph nodes.
5. Keep Skill orchestration small and library behavior standalone.
6. Add Windows, real stdio MCP, clean-wheel, and offline-report tests from the start.
