# 0002 — Run Generation and Trust Boundary

- **Status:** Accepted, implemented in `dataown inspect` and `dataown verify`
- **Date:** 2026-12-03

## Problem

Every later capability (profiling, model interpretation, charts, Studio, MCP)
writes artifacts. Unless one place owns writes and defines when a run counts as
finished, each capability will invent its own rules and the "never edit inputs,
write only inside the run" promise becomes unenforceable.

## Decision

### Layout

```text
<output-root>/Report-DataOwn/<YYYYMMDDTHHMMSS>Z-<8 hex>/
  graph.json          lineage graph (schemas/graph.schema.json)
  REPORT.md           agent-readable summary
  events.jsonl        append-only action history (schemas/event.schema.json)
  run-manifest.json   written LAST (schemas/run-manifest.schema.json)
```

- The run id sorts by time, is unique (8 random hex characters plus an exclusive
  `mkdir`), and contains no character Windows forbids.
- `--output-root` defaults to the current directory. Discovery skips folders
  named `Report-DataOwn`, so writing output inside the source folder never
  re-ingests earlier reports.

### Write ownership

`storage.run_store.RunStore` is the only writer. Artifact names must be plain
forward-slash relative paths: no drive, colon, backslash, `.` or `..` segment.
The resolved target must lie strictly inside the run directory, which also
defeats symbolic links planted inside the run. Files are written to a temporary
file in the same folder and moved into place with an atomic replace.

### Commit protocol

1. Create the run directory.
2. Discover and hash sources (read-only, streaming).
3. Write graph and report.
4. Re-hash the sources.
5. Write the manifest last, with `status` `complete`, or `failed` when a source
   changed during the run.

A directory without a manifest is an uncommitted run. `verify` reports it as
such and nothing may treat it as a result.

### Verification

`dataown verify <run>` is read-only. It validates the manifest and graph
schemas, checks graph invariants (unique ids, known endpoints, acyclic,
everything reachable from the root), recomputes the report root
(`math/report-root.md`) and re-hashes each source. Exit code 1 on any problem.

## Options rejected

- **Staging folder then rename.** An atomic directory rename is not reliable on
  Windows while other processes hold handles. Manifest-last gives the same
  guarantee for readers.
- **Timestamp-only run names.** Two runs in the same second would collide.
- **OS-level read-only enforcement.** Not portable. Inputs are opened in binary
  read mode and re-hashed instead, so any change is detected and reported.

## Consequences

- Every future command reuses `RunStore` and the manifest-last protocol.
- Absolute `source_root` is stored in the manifest so `verify` can re-hash
  locally. It contains the local user path, so the portable HTML report must
  omit it (see 0003, privacy findings).

## Validation

`tests/test_trust_boundary.py`, `tests/test_verify.py`, `tests/test_inspect.py`.
A mutation check that disabled the containment guard made 7 tests fail.
