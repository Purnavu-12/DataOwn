# DataOwn

DataOwn is a local-first, AI-native data analysis system. It reads mixed structured files and documents without modifying them, computes deterministic facts, optionally adds privacy-controlled LLM interpretation, and writes a timestamped report with charts, an execution timeline, and a verifiable lineage graph.

## Status

Pre-alpha. The trust boundary works today: DataOwn inventories files read-only, commits a verifiable run, and detects later changes to the report or its sources. Profiling, charts, model interpretation, MCP and the Studio are next. See the roadmap in [`design-notes/0003-project-review.md`](design-notes/0003-project-review.md).

## Quickstart

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```shell
git clone https://github.com/Purnavu-12/DataOwn.git
cd DataOwn
uv sync
uv run dataown inspect path/to/data --output-root . --json
uv run dataown verify Report-DataOwn/<run-id>
```

`inspect` creates `Report-DataOwn/<UTC timestamp>-<id>/` containing:

| File | Contents |
|---|---|
| `REPORT.md` | Readable summary for people and agents |
| `graph.json` | Lineage graph: nodes, directed edges, root |
| `events.jsonl` | Ordered, append-only action history |
| `run-manifest.json` | Sources, content hashes, status and report root, written last |

`verify` recomputes the report root and re-hashes every source. It exits with code 1 if the report was edited or a source changed.

## Use from a coding agent

Copy or link [`skills/dataown/`](skills/dataown/) into your agent's skills folder (for example `.claude/skills/dataown/`). The Skill tells the agent to call the CLI with `--json` and to read the report instead of raw files. A read-only MCP server is planned next.

## Product surfaces

One shared engine will support:

- `dataown` CLI automation (available)
- an Agent Skill for compatible coding agents (available)
- MCP over stdio and secured loopback Streamable HTTP
- a local Studio-style web dashboard
- a portable offline `report.html`
- an optional desktop shell after the web surface stabilizes

## Safety boundary

The initial release is report-only:

- source files are opened read-only and re-hashed after every run;
- every run writes only inside its own `Report-DataOwn/<timestamp>-<run-id>/` folder;
- raw sensitive rows are denied to remote model prompts by default;
- measured facts come from deterministic computation, not model arithmetic;
- downstream production writes are outside the initial release.

## Repository knowledge

Start with these files before changing the project:

1. [`AGENT.md`](AGENT.md): team conventions, architecture, commands
2. [`memory/CURRENT.md`](memory/CURRENT.md): latest state and next action
3. [`design-notes/`](design-notes/): decisions and reasoning before large changes
4. [`prior-art/`](prior-art/): reviewed external references (Remotion, Graphify)
5. [`math/`](math/): algorithms, invariants and derivations
6. [`IDENTITY.md`](IDENTITY.md) and [`USER.md`](USER.md): tracked persona and preference templates

Personal overrides belong in ignored `AGENT.local.md`, created from `AGENT.local.example.md`.

## License

Not yet selected. See [`LICENSE-DECISION.md`](LICENSE-DECISION.md). Do not redistribute until a license is added.
