# 0008 - Partial run status

- **Status:** Accepted, implemented (defaults chosen by the team lead; the owner may reverse them)
- **Date:** 2026-12-03
- **Responds to:** audit 0007, finding A08

## Context and problem

`RunStatus` had two values, `complete` and `failed`. `failed` meant only "a source changed during
the run". A run that quarantined 9 of 36 files, or analyzed nothing, still said `complete` and the
CLI exited 0. `analyze unknown.bin` printed `complete: 0 finding(s)`. AGENT.md invariant 7 says
lost coverage must be reported, so `complete` was not honest.

## Constraints

- Invariant 7 (partial failure is explicit) and invariant 8 (the manifest is the commit marker).
- Readers of `status`: `application/verify.py`, `storage/memory.py` (baseline for the next run),
  `interfaces/mcp/server.py`, `application/studio_view.py`, the Studio page, `interfaces/cli/main.py`.
- `status` is part of the exported run-manifest schema, so MCP clients and the Studio see the change.

## Options

1. Keep two values; add a `quarantined` count only. Smallest change, but every consumer still has
   to know to look at the count, and `status` keeps saying `complete`.
2. Add `partial` (this note).
3. Add `partial` and `empty`. A second value for "nothing analyzed" duplicates what the file count
   already says, and every reader would need a fourth branch.

## Decision

- `RunStatus.PARTIAL = "partial"`. The manifest says `partial` when at least one file was
  quarantined. `complete` is kept for zero quarantined files. `failed` is unchanged and wins when a
  source changed.
- A run where every extractable file was quarantined is also `partial`. The decided default only
  named "some quarantined and some analyzed"; calling the all-quarantined case `complete` would
  repeat the original bug, and `failed` is reserved for changed sources.
- Files that are merely unsupported (for example `unknown.bin`) are not quarantined, so a run of
  only such files stays `complete`. The CLI handles that case by the analyzed count, not the status.
- CLI `analyze`: prints `quarantined: K of N file(s)` and one `- path: reason` line per file for a
  partial run and exits 0. If no file was analyzed it prints `0 of N files could be analyzed` and
  exits 1. `failed` exits 1. `--json` gains `analyzed` and `quarantine_reasons`.
- `verify` accepts `complete` and `partial`. `MemoryStore.last_run` treats both as a baseline.
- MCP `analyze` returns `analyzed` and `quarantine_reasons`; `list_runs` passes the status through.
- The Studio run list paints `failed` red, `partial` amber, and does not paint `partial` as failed.

## Consequences

- Scripts that treated any status other than `complete` as an error now see `partial` with exit 0.
  Scripts should read `quarantined` or the new `analyzed` count.
- Old manifests stay valid (`complete`, `failed`).
- Not done here: a CLI flag to make `partial` exit non-zero (`--strict`); add it if CI use needs it.

## Validation

`tests/test_partial_status.py` covers the enum, the manifest value, `verify`, the memory baseline,
CLI text and JSON and both exit codes, MCP `analyze`/`list_runs`/`verify`, the Studio view and the
page's status class.
