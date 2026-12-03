# Current Project State

- **Updated:** 2026-12-03
- **Phase:** Roadmap slices 1-8 and 10 done, plus Excel, watch, local model and long paths.
  Remaining: slice 9 (Studio server), OCR, desktop shell.
- **Workspace:** `d:\DataOwn`

## What works

- `dataown analyze|inspect|verify|watch|propose|approve|mcp` (`approve` is human only).
- Extraction in the sandbox: CSV, TSV, JSON, NDJSON, Parquet, XLSX (per sheet), PDF, DOCX,
  Markdown, text. `.xls` is quarantined with a clear reason.
- Profiles: quartiles, stddev, outliers, histograms, monthly counts, correlations.
- `report.html`: offline, CSP-pinned script, SVG charts, clickable lineage, timeline replay,
  aliases by default (`--show-paths` hides names that look personal).
- Optional `--analyst ollama:<model>` (loopback only, validated, never MEASURED).
- Six agent capabilities: `docs/AGENT-SYSTEM.md`. This round: `design-notes/0005-reports-documents-scale.md`.

## Validation evidence (2026-12-03, Windows, Python 3.11 venv)

- `uv run pytest`: 211 passed, 1 skipped (symlink test needs privileges locally).
- ruff and mypy strict clean on 46 source files.
- Real browser (`scripts/check_report_browser.py`, Edge, network blocked): no console errors
  in light or dark, a finding lights 3 ancestor nodes, frame 1 hides 18 later nodes, no
  horizontal overflow at 390 px. Before the fix the source cards overflowed by 149 px.
- Benchmarks (`docs/benchmarks.md`): 5M rows / 266 MB in 10.2 s under a 64 MB cap; warm rerun 0.48 s.

## Bugs found and fixed this round

- 64 MB cap: DuckDB's 30.5 MiB default CSV buffer could not fit. The buffer is now an eighth
  of the cap (regression test with 600k rows under 64 MB).
- Windows paths over 260 characters were invisible (`LongPathsEnabled=0`). Now read via `\\?\`.
- Timestamps such as `2026-01-01 00:00:00` were flagged as card numbers by the Luhn check;
  date-typed columns and date-like values are no longer screened as identifiers.
- Year ranges such as `2020-2024` were redacted as phone numbers; phones now need 10-15 digits.
- Report cards overflowed on phones; tables now scroll inside their cards.
- Quarantine nodes got a duplicate edge from the root (pre-existing); removed.
- Analyst noise: identifier claims on 5-row sheets and float columns, `4.825e+04` formatting,
  "0.0%" shares, correlations on 5 rows. Each has a rule and a test now.

## Open decisions (owner)

- Publish to PyPI? Remove `Private :: Do Not Upload` from `pyproject.toml` when ready.
- Copyright holder name in `NOTICE`.
- Studio scope: single-user loopback viewer and editor first, or multi-user sharing?

## Next action

Slice 9, Studio: FastAPI on 127.0.0.1 with a per-launch token and Origin checks, serving
the run list and each `report.html`, plus live progress from `events.jsonl` during a run.
Start with a test that a request without the token or with a foreign Origin gets 403.
