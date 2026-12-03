# DataOwn as an agent system

DataOwn implements all six capabilities below. Each section names the code and
the tests that prove it. Design rationale: `design-notes/0004-agent-capabilities.md`.

```text
 coding agent (Claude Code, Cursor, ...)
   │  Skill: skills/dataown/SKILL.md          ── 05
   │  MCP stdio: dataown mcp --root <ws>      ── 05, 04 (bounded results)
   ▼
 analyze ─► profiler sub-agents (sandboxed, parallel) ── 02, 06
        ─► result checks (schema, invariants, independent recount) ── 06
        ─► evidence packets ─► batches of 5/10 ── 04
        ─► batch analysts (deterministic, or your sub-agents) ── 02
        ─► synthesis to one root ─► commit (manifest last)
        ─► memory: runs, profile cache, decisions ── 03
 propose ─► policy ─► freshness ─► HUMAN CONFIRMATION ─► adapter ── 01
```

## 01 Tool approval (compulsory)

**Irreversible actions.** Only two, both downstream of a verified run:

| Action | Effect |
|---|---|
| `export_csv` | Creates a CSV of chosen findings outside `Report-DataOwn/`; refuses to overwrite |
| `sqlite_apply` | Inserts chosen findings into `escalations` in the user's SQLite database, after a backup into the run annex |

Everything else writes only inside `Report-DataOwn/`.

**The exact pause point.** After the preview is shown and before
`adapters.export_csv` / `adapters.sqlite_apply` is called
(`src/dataown/actions/service.py`, `execute`). Gates, in order:

1. Proposal recorded, nothing runs (`propose`).
2. Owner policy `~/.dataown/policy.toml` must enable actions and allow the target.
   Default: report-only. DataOwn never writes this file.
3. Run re-verified at execution time; stale runs are refused.
4. **Human confirmation of a random 8-character code** (new per approval, shown only to the human, one attempt, 10 minutes; the annex keeps only a salted hash):
   - CLI `dataown approve`: refuses without an interactive terminal, so an agent
     driving a shell through pipes cannot approve;
   - MCP `execute_action`: `destructiveHint` makes the host ask for tool approval,
     then an `elicitation/create` form asks the human for the code. Clients without
     elicitation are refused (fail closed). Decline records a rejection.
5. Result, `action_root` and decision appended to the hash-chained annex and to memory.
   A tampered annex fails `verify` and blocks execution.

Tests: `tests/test_approval.py` (11), `tests/test_mcp.py` (approval cases).

**Limit.** An agent with unrestricted shell access can bypass any software gate by
writing the target file itself. The gate controls what DataOwn does, and the host's
own tool approval controls the agent's shell.

## 02 Sub-agents

| Role | Runs as | Hands back |
|---|---|---|
| Extractor | Sandboxed subprocesses, up to 8 files each, up to 4 in parallel | `SourceProfile` per table or sheet (MEASURED), `DocumentProfile` (EXTRACTED), or a quarantine reason |
| Verifier | Parent process | Accept, or quarantine with the failed checks |
| Batch analyst | Deterministic analyst; optionally a local Ollama model (`--analyst`); or an external coding-agent sub-agent via `get_batch` / `submit_batch_analysis` | Findings citing packet ids of its own batch |
| Synthesizer | Parent process | Merged findings per 5 or 10 children, totals recomputed from facts, `parent_root_ids` |

A failing profiler becomes an `Error` node and the run continues. External
findings citing packets outside their batch are rejected, and can never be MEASURED.

Code: `application/analyze.py`, `sandbox/`, `pipeline/`, `application/external.py`.
Tests: `tests/test_analyze.py`, `tests/test_mcp.py::test_sub_agent_round_trip_accepts_only_cited_findings`.

## 03 Memory

`Report-DataOwn/memory/`, append-only, every entry self-hashed:

| File | Remembers | Effect on the next run |
|---|---|---|
| `runs.jsonl` | Run id, report root, source hashes, per source folder | Report shows added, modified and removed files; graph gets a `PriorReportRoot` edge |
| `profile-cache/` | Verified profiles keyed by content hash, profiler and privacy policy | Unchanged files skip the sandbox (`cache_hits`) |
| `decisions.jsonl` | Rejected and executed actions by fingerprint | A re-proposed rejected action is `previously_rejected`; MCP refuses to execute it |

A corrupt or edited entry fails its hash and is ignored, then recomputed. It is never
trusted. Code: `storage/memory.py`. Tests: `test_memory_reuses_profiles_and_cites_the_previous_root`,
`test_changed_file_is_reprofiled_and_reported`, `test_corrupted_memory_is_ignored_not_trusted`,
`test_rejection_is_remembered_for_the_next_proposal`.

## 04 Context engineering

- **No raw files in context.** Profilers return aggregates. Sensitive columns
  (names, values, Luhn-valid cards, emails, phones, IPs) keep counts only. File names
  become aliases in every batch.
- **Batching.** Packets go into batches of at most 5 or 10 and at most about 2,000
  tokens (`ceil(bytes/4)`). An oversize packet gets its own flagged batch and is never
  truncated (property-tested).
- **Large tool results.** Every MCP result is capped at 24,000 bytes; lists shrink and
  say `truncated` with a paging hint. Findings and runs page with `limit` and `cursor`,
  reports with `offset` and `max_chars` (16,000 max), lineage with `max_depth` and a 60-node cap.
- **Deferred detail.** The Skill is short and loads `references/` only when needed.

Code: `pipeline/packets.py`, `privacy/classify.py`, `interfaces/mcp/server.py` (`_cap`).
Tests: `test_partition_never_exceeds_limits_or_drops_packets`,
`test_no_raw_sensitive_value_reaches_any_batch_or_report`, `test_results_never_exceed_the_byte_cap`.

## 05 MCP tools and Skills

| Component | Why it is needed | When it fails |
|---|---|---|
| `dataown` MCP server (stdio, root-confined) | Typed, bounded, approval-aware access for agents | Skill falls back to `dataown ... --json` |
| `skills/dataown/SKILL.md` + 4 references | Teaches the workflow, the sub-agent contract and the approval rules | Agent can still read the tool descriptions and server instructions |
| Host tool approval | Human gate on `execute_action` (destructive) | Elicitation is still required |
| Client elicitation | Human types the code | Execution is refused; human uses `dataown approve` |

Twelve tools; annotations and failure behavior per tool are in
`skills/dataown/references/mcp-tools.md`, which a test keeps identical to the served
tool list. Anticipated errors return `isError` with a reason. Crashes return a bare
`Error executing tool <name>` and never leak data.

Tests: `tests/test_mcp.py` (including a real stdio subprocess), `tests/test_skill.py`.

## 06 Sandboxed code execution

**What runs.** `python -I -m dataown.sandbox.worker`, up to 8 files per process, each with
its own locked DuckDB connection, executing DataOwn's fixed profiling SQL. Workbooks are
converted sheet by sheet to CSV inside the job's spill folder; PDF, DOCX, Markdown and text
are parsed there too, and text is redacted before it leaves. No agent-supplied code or SQL
is ever executed. The spill folder is deleted after extraction.

**Isolation.** Isolated interpreter, scrubbed environment, working directory inside the
run, JSON job on stdin, wall-clock timeout with kill, 4 MiB output cap. DuckDB is locked:
`allowed_paths` is the single file, `allowed_directories` is its spill folder,
`enable_external_access=false`, extension autoinstall off, memory and thread limits,
then `lock_configuration=true`. Reading another file, `COPY ... TO`, `INSTALL` and
re-enabling access are all refused (tested).

**Checked before acting.** The parent accepts a result only if it parses as
`SourceProfile`, describes the requested file and hash, satisfies invariants
(nulls ≤ rows, distinct ≤ non-null rows, top-value and histogram counts consistent,
quartiles ordered, no values or distributions for sensitive columns), and matches an
independent count where one exists: CSV/TSV rows via Python's `csv` module, XLSX rows per
sheet via openpyxl, Markdown/text words from the raw file. Document excerpts are re-scanned
and rejected if any identifier survived redaction. Otherwise the file is quarantined, and nothing enters the graph or cache.

**Limit.** This is process and engine isolation, not an OS security boundary. On Windows
there is no per-process memory rlimit; DuckDB's `memory_limit` bounds the worker.

Code: `sandbox/runner.py`, `sandbox/worker.py`, `analytics/verify_profile.py`.
Tests: `tests/test_sandbox.py` (10).

## Outputs for people

Every `analyze` run writes `report.html`: one offline file with charts, a lineage graph
where clicking a finding lights everything it rests on, and a timeline scrubber that
replays the run. Its Content-Security-Policy blocks all network access and any script
but its own pinned one. Files appear as aliases unless `--show-paths` is given, and even
then names that look personal stay hidden. Details: `design-notes/0005-reports-documents-scale.md`.
