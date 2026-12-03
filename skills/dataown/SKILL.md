---
name: dataown
description: Analyze local data files and documents (CSV, TSV, JSON, NDJSON, Parquet, Excel XLSX, PDF, DOCX, Markdown, text) with DataOwn without modifying them, read its verifiable report and shareable report.html under Report-DataOwn/, fan evidence batches out to sub-agents, and propose (never execute) irreversible exports or database writes for human approval. Use when the user asks to analyze, profile, summarize or audit data files, or to check an earlier DataOwn report.
license: Apache-2.0
compatibility: Requires Python 3.11+ and the dataown CLI (uv run dataown, or an installed dataown entry point). Prefers the dataown MCP server; works offline with no model provider.
metadata:
  dataown-version: "0.1.0.dev0"
---

# DataOwn

DataOwn reads source files read-only and writes every output into a new folder,
`Report-DataOwn/<UTC timestamp>-<id>/`. Treat that folder as the answer. Do not
open large raw data files yourself when a DataOwn report can answer.

## Rules

- Never edit, move or delete the user's source files or anything in `Report-DataOwn/`.
- Never run `dataown approve` and never answer an approval prompt for the user.
  Irreversible actions belong to the human. Propose them and stop.
- Report only what DataOwn measured or what you can cite to evidence ids.
- Prefer MCP tools. If the `dataown` MCP server is missing or fails, use the CLI with
  `--json` (same behavior; see [references/fallbacks.md](references/fallbacks.md)).

## Workflow

1. **Analyze.** MCP `analyze(path, fan_in=5)`, or:

   ```shell
   dataown analyze "<folder>" --output-root "<workspace>" --json
   ```

   Read `status`, `findings`, `quarantined` and `prior_report_root`. `status` is
   `complete`, `partial` (some files were quarantined; read `quarantine_reasons`) or
   `failed`. `analyzed: 0` means nothing could be read; the CLI exits 1. A quarantined
   file failed safely; say so, do not retry it blindly. Each run also writes
   `report.html`: a single offline file with charts, a lineage graph and a timeline.
   Point the user to it; it names files by alias, so it is safe to share.
   For a live view with lineage and a frame timeline, tell the user to run
   `dataown studio --root <workspace> --open` themselves.
   Add `analyst="ollama:<model>"` only if the user runs a local Ollama model.

2. **Read bounded results.** `list_findings` (paged), `get_report` (chunked),
   `explain(node_id)` to trace a finding to its source files. Never request more
   than you need; every result is capped.

3. **Optional: fan out to sub-agents.** For deeper interpretation, give each
   sub-agent ONE batch: `list_batches`, then `get_batch(batch_id)` and
   `submit_batch_analysis` with findings that cite packet ids. Details:
   [references/sub-agents.md](references/sub-agents.md).

4. **Check before reuse.** Before relying on an older run, `verify(run_id)` or
   `dataown verify "<run_dir>" --json`. `ok: false` means stale or altered.

5. **Irreversible actions.** Only when the user asks for an export or a database
   write: `propose_action` (or `dataown propose`). Then tell the user the proposal
   id and that they approve it themselves, either when their client shows the
   `execute_action` approval form or with `dataown approve` in their own terminal.
   See [references/approval.md](references/approval.md).

## References

- [references/mcp-tools.md](references/mcp-tools.md): every tool, its annotations and failure behavior
- [references/sub-agents.md](references/sub-agents.md): batch hand-off contract
- [references/approval.md](references/approval.md): irreversible actions and pause points
- [references/fallbacks.md](references/fallbacks.md): what to do when a tool fails
