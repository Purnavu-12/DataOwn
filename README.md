# DataOwn

DataOwn is a local-first data analysis tool built for coding agents. It reads your
files without modifying them, profiles them in a sandbox, turns the facts into
cited findings in batches of 5 or 10, and writes one verifiable report with a
lineage graph. Irreversible actions, such as exporting findings or writing them to
a database, always stop for a human.

## Status

Pre-alpha, Apache-2.0. Works today:

- `analyze`: sandboxed extraction of CSV, TSV, JSON, NDJSON, Parquet, Excel (every
  sheet), PDF, DOCX, Markdown and text; distributions, outliers, missing months,
  correlations; privacy screening; batching; findings; hierarchical synthesis
- `report.html`: one offline, shareable file with charts, a lineage graph you can click
  through, and a timeline that replays the run
- `inspect` and `verify`: inventory, integrity root, tamper and drift detection
- `watch`: re-analyze a folder when its files change
- memory across runs: extraction cache, change report, remembered decisions
- MCP server (stdio) with 12 bounded, root-confined tools, and an Agent Skill
- optional local model analyst (Ollama, loopback only)
- human-approved downstream actions: `export_csv`, `sqlite_apply`

Measured: 5 million rows (266 MB) in about 10 s under a 64 MB memory cap
([`docs/benchmarks.md`](docs/benchmarks.md)). Next: the local Studio server, OCR.

## Quickstart

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```shell
git clone https://github.com/Purnavu-12/DataOwn.git
cd DataOwn
uv sync
uv run dataown analyze path/to/data --output-root . --json
uv run dataown verify Report-DataOwn/<run-id>
uv run dataown watch path/to/data --output-root . --interval 60
```

Try it on generated demo data: `uv run python scripts/make_demo.py demo`, then open the
`report.html` path it prints.

Each run creates `Report-DataOwn/<UTC timestamp>-<id>/`:

| File | Contents |
|---|---|
| `report.html` | Shareable offline report: brief, findings, charts, lineage, timeline |
| `REPORT.md` | Findings, tables, documents, quarantined files, changes since the previous run (local: names real paths) |
| `findings.json` | Findings with confidence, severity and evidence ids |
| `graph.json` | Lineage: sources, facts, packets, batches, synthesis, root |
| `batches/` | Sanitized evidence batches (what a model may see) |
| `events.jsonl` | Ordered action history |
| `run-manifest.json` | Sources, hashes, status and report root, written last |
| `annex/` | Hash-chained log of later events: sub-agent analyses, proposals, approvals |

`Report-DataOwn/memory/` keeps what DataOwn remembers between runs.

## Use from a coding agent

1. Copy or link [`skills/dataown/`](skills/dataown/) into your agent's skills folder,
   for example `.claude/skills/dataown/`.
2. Register the MCP server, confined to your data workspace:

   ```shell
   claude mcp add dataown -- uv run --directory <DataOwn checkout> dataown mcp --root <workspace>
   ```

The agent then analyzes, reads bounded results, traces findings to sources and
hands evidence batches to its own sub-agents. It can propose an action but never
approve one.

## Irreversible actions need you

Actions are off by default. To allow them, create `~/.dataown/policy.toml`:

```toml
[actions]
enabled = true
allowed_targets = ["D:/exports", "D:/ops/escalations.db"]
```

Then approve each proposal yourself, in your own terminal:

```shell
uv run dataown approve Report-DataOwn/<run-id> act:<id>
```

or in your MCP client's approval form. Details: [`docs/AGENT-SYSTEM.md`](docs/AGENT-SYSTEM.md).

## Repository knowledge

1. [`AGENT.md`](AGENT.md): team conventions, architecture, commands
2. [`docs/AGENT-SYSTEM.md`](docs/AGENT-SYSTEM.md): approval, sub-agents, memory, context, MCP, sandbox
3. [`memory/CURRENT.md`](memory/CURRENT.md): latest state and next action
4. [`design-notes/`](design-notes/), [`prior-art/`](prior-art/), [`math/`](math/)
5. [`IDENTITY.md`](IDENTITY.md), [`USER.md`](USER.md): tracked persona and preference templates

## License

Apache-2.0. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).
