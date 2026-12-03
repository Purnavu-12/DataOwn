# Current Project State

- **Updated:** 2026-12-03
- **Phase:** Slices 1-7 of the 0003 roadmap done (trust boundary, profiling, MCP, privacy
  screening, packets, interpretation hand-off, synthesis) plus tool approval. Next: report.html.
- **Workspace:** `d:\DataOwn`

## What works

- `dataown analyze|inspect|verify|propose|approve|mcp`, all with `--json` except `approve` (human only).
- Six agent capabilities, each with code and tests: `docs/AGENT-SYSTEM.md`.
- License Apache-2.0 (`LICENSE`, `NOTICE`); PyPI upload still blocked by the Private classifier.

## Validation evidence (2026-12-03, Windows, Python 3.11 venv)

- `uv run pytest`: 113 passed, 1 skipped (symlink test needs privileges locally).
- ruff and mypy strict clean on 41 source files.
- Real stdio MCP subprocess answers `list_runs`.
- Demo: `analyze` on a folder with a mixed-newline CSV, a Markdown file and a corrupt Parquet
  file completed, quarantined only the Parquet, withheld the email column, and on the second
  run reused the profile from memory and cited the first run's root.

## Bugs found and fixed this phase

- DuckDB's strict sniffer rejected a CSV with LF rows and a final CRLF row. The worker now
  retries tolerantly and the parent's independent row count must still agree (regression test).
- Parallel profilers resolving sibling sandbox folders on Windows raced; folders are now
  created serially before the pool starts.
- MCP SDK hides messages of non-`ToolError` exceptions; anticipated errors now subclass the
  SDK's `ToolError` so agents see the reason.

## Open decisions (owner)

- Publish to PyPI? Remove `Private :: Do Not Upload` from `pyproject.toml` when ready.
- Copyright holder name in `NOTICE`.

## Next action

Slice 8: charts and portable `report.html`.

1. Pick chart types deterministically from profiles (bar for low-cardinality top values,
   histogram needs binned counts from the sandbox, so add a binning query first).
2. Inline a pinned ECharts build and the sanitized report JSON; no network at view time.
3. Omit `source_root` and anything from sensitive columns.
4. Test: open under `file://` with networking disabled (Playwright), injection fixtures inert.
