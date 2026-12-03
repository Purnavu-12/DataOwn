# DataOwn MCP tools

Server: `dataown mcp --root <folder>` over stdio. Every path must resolve inside a
`--root`; run ids must exist under `<root>/Report-DataOwn/`. Results larger than
24,000 bytes are trimmed and marked `truncated` with a hint to page or narrow.

| Tool | Annotation | Purpose | On failure |
|---|---|---|---|
| `list_runs(limit, cursor)` | read-only | Committed runs, newest first | Empty list if none |
| `inspect(path)` | writes report only | Inventory and hash files | Error if outside roots or missing |
| `analyze(path, fan_in, analyst)` | writes report only | Sandboxed extraction of tables, sheets and documents; batches; findings; report.html | Per-file failures are quarantined and the run status is `partial` (`complete` only when nothing was quarantined; `analyzed` counts files read); an unreachable local model is logged and skipped |
| `verify(run_id)` | read-only | Recompute root, re-hash sources, check annex | `ok: false` with problems |
| `get_report(run_id, offset, max_chars)` | read-only | REPORT.md in chunks of at most 16,000 chars | Error on unknown run |
| `list_findings(run_id, min_severity, limit, cursor)` | read-only | Findings with evidence ids | Error on unknown run |
| `explain(run_id, node_id, max_depth)` | read-only | Ancestors of a finding or node, and its source files | Error on unknown id; `complete: false` when capped at 60 nodes |
| `list_batches(run_id)` | read-only | Batches available to sub-agents | Empty list if none |
| `get_batch(run_id, batch_id)` | read-only | Sanitized packets of one batch | Error on unknown id |
| `submit_batch_analysis(...)` | writes run annex | Hand back sub-agent findings | Invalid findings listed in `rejected` |
| `propose_action(...)` | writes run annex | Record an irreversible action proposal | Error if run does not verify or ids are unknown |
| `execute_action(run_id, proposal_id)` | **destructive** | Ask the human (elicitation), then execute | Error if the client cannot elicit, policy forbids, run is stale, or the code is wrong |

Errors come back as `isError: true` with a plain message. Anticipated errors carry
the reason; an unexpected crash says only `Error executing tool <name>`. Do not
retry a crash more than once. Report it and fall back to the CLI.

## Client configuration

```json
{
  "mcpServers": {
    "dataown": {
      "command": "uv",
      "args": ["run", "--directory", "<path to DataOwn checkout>", "dataown", "mcp",
               "--root", "<your data workspace>"]
    }
  }
}
```

Claude Code: `claude mcp add dataown -- uv run --directory <checkout> dataown mcp --root <workspace>`.
