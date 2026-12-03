# 0004 — Agent Capabilities: Approval, Sub-Agents, Memory, Context, MCP, Sandbox

- **Status:** Accepted, implemented in slice 2
- **Date:** 2026-12-03

This note fixes how DataOwn behaves as an agent system. Each section names the
code that implements it and the tests that prove it. `docs/AGENT-SYSTEM.md` is
the operator-facing summary.

## Decisions taken from the 0003 review

| Open question | Decision | Why |
|---|---|---|
| License | Apache-2.0 | Patent grant; compatible with DuckDB (MIT), MCP SDK (MIT), pydantic (MIT), typer (MIT). Reversible before first publication. |
| Agent access timing | MCP server ships in this slice | It is the product's main surface. |
| First model provider | None built in. External coding-agent sub-agents analyze sanitized batches over MCP; a deterministic analyst runs by default. | No API keys, no hidden network calls, and the host agent already is an LLM. |
| PDF/DOCX parsers | Deferred to the document slice | Not needed for this slice. |

## 01 Tool approval (compulsory)

DataOwn's core is report-only. The only irreversible actions are **downstream
actions**, executed by adapters in `src/dataown/actions/`:

| Action kind | Effect | Why irreversible |
|---|---|---|
| `export_csv` | Writes approved findings or rows to a CSV outside `Report-DataOwn/` | Leaves DataOwn's containment; others may consume it. Refuses to overwrite. |
| `sqlite_apply` | Inserts approved rows into a table of a user's SQLite database (stand-in for a production DB) | Mutates a system of record. A backup copy goes into the run annex first, but other readers may already have seen the change. |

Everything else DataOwn does writes only inside `Report-DataOwn/` and is not
treated as irreversible.

### Pause points

An action passes these gates in order. Any failure stops it and is recorded.

1. **Proposal** (`dataown propose` / MCP `propose_action`). Validated against the
   run: cited finding ids must exist, the run must verify. Stored as a pending,
   hash-chained annex entry. Nothing runs.
2. **Policy** (`~/.dataown/policy.toml`, read-only to DataOwn). Default is
   `report_only`: execution is refused. The owner must set `actions.enabled =
   true` and list allowed target paths. DataOwn never writes this file.
3. **Freshness.** Immediately before execution, `verify_run` re-runs; a changed
   report or source refuses the action as stale.
4. **Human confirmation: the exact pause.** After the preview (target, row
   count, columns) is shown and before `adapter.execute()` is called:
   - CLI `dataown approve`: requires an interactive terminal and the human must
     type the proposal's confirmation code. Without a TTY it refuses, so an agent
     running a shell cannot approve.
   - MCP `execute_action`: marked `destructiveHint`, so hosts ask for tool
     approval, then sends an `elicitation/create` form the client must show the
     human. A client without elicitation support is refused (fail closed).
     Decline or cancel records a rejection.
5. **Execution and record.** The result, an action root
   (`H(proposal ‖ result ‖ report_root)`) and the decision are appended to the
   annex and to memory.

## 02 Sub-agents

| Role | Runs as | Input | Hands back |
|---|---|---|---|
| Profiler | One sandboxed subprocess per structured source, in parallel | One file path, allowlisted | `SourceProfile` (MEASURED facts) or an error |
| Verifier | Parent process | Profiler output + an independent stdlib recount | Pass, or a quarantine reason |
| Batch analyst | Deterministic analyst by default; or an external coding-agent sub-agent over MCP | One sanitized batch of 5 or 10 evidence packets | `Finding`s citing evidence ids |
| Synthesizer | Parent process | 5 or 10 child analyses | Merged findings with totals recomputed from facts and `parent_root_ids` |

A failed profiler or analyst becomes an `Error` node; independent branches
continue. External analyses are validated: every claim must cite evidence ids
from its own batch, or it is rejected.

## 03 Memory

`Report-DataOwn/memory/` (append-only, beside the runs):

- `runs.jsonl`: run id, report root, source hashes, status.
- `profile-cache/<sha256>-<profiler version>-<policy version>.json`: verified
  profiles. The next run reuses them for unchanged files instead of running the
  sandbox, and records `cache.hit`. Entries carry their own hash; a corrupt entry is
  ignored and recomputed.
- `decisions.jsonl`: approved, rejected and executed proposals with their
  fingerprints. The next run marks a previously rejected identical proposal as
  rejected without asking again, and its report shows what changed since the
  previous run on the same source root (`PriorReportRoot` edge).

## 04 Context engineering

- No model ever receives a raw file. Profilers return aggregates only.
- Evidence packets are partitioned into batches of at most 5 or 10 and a token
  budget (estimated as `ceil(bytes / 4)`); oversize packets are split, never truncated.
- Every MCP and CLI read is bounded: `limit`, `cursor`, and a byte cap
  (`MAX_RESULT_BYTES`). Large artifacts come back as file references plus a
  summary, never inline.
- `events.jsonl` and logs are read as a bounded tail.
- The Skill uses progressive disclosure: a short `SKILL.md`, details in `references/`.

## 05 MCP tools and Skills

Server `dataown mcp` (stdio), restricted to `--root` folders. Tool list,
annotations and failure behavior are in `skills/dataown/references/mcp-tools.md`.
On any server failure the Skill falls back to `dataown ... --json` with the same
semantics. Tool errors are protocol errors (`isError: true`), never success text.

## 06 Sandboxed code execution

`src/dataown/sandbox/runner.py` runs `python -I -m dataown.sandbox.worker`:

- isolated interpreter (`-I`: no user site, no env-based imports), scrubbed environment;
- working directory inside the run; job on stdin, JSON result on stdout;
- wall-clock timeout, output size cap, process killed on overrun;
- DuckDB inside the worker: `allowed_paths` = the one source file,
  `allowed_directories` = the run's spill folder, `enable_external_access=false`,
  memory and thread limits, `lock_configuration=true`. No writes, network or
  extension installs are possible from SQL;
- only DataOwn's fixed, parameterized profiling SQL runs. Nothing an agent sends
  is executed.

**Checked before acting:** the parent validates the JSON against `SourceProfile`,
then checks invariants (null count ≤ rows, distinct ≤ non-null rows, min ≤ max,
top-value counts ≤ rows) and, for CSV/TSV, recounts rows with the standard
library. Only a passing profile enters the graph or the cache; any failure
quarantines the source.

Limits: this is process and engine isolation, not an OS security sandbox. On
Windows there is no memory rlimit; DuckDB's own `memory_limit` bounds the worker.
