# Current Project State

- **Updated:** 2026-12-04
- **Accuracy:** exact duplicate-row counts and exact distinct counts under a stated budget (`design-notes/0009-accuracy-and-report.md`). The report leads with warnings, names `n` on charts, and collapses routine ranges.
- **Phase:** Roadmap slices 1-8 and 10 done, plus Excel, watch, local model and long paths.
  Studio (slice 9) done. Remaining: OCR, desktop shell.
- **Workspace:** `d:\DataOwn`

## What works

- `dataown analyze|inspect|verify|watch|studio|propose|approve|mcp` (`approve` is human only).
- `dataown studio`: local dashboard (rail, lineage, findings, tables, report, inspector, frame timeline). `design-notes/0006-studio.md`.
- Extraction in the sandbox: CSV, TSV, JSON, NDJSON, Parquet, XLSX (per sheet), PDF, DOCX,
  Markdown, text. `.xls` is quarantined with a clear reason.
- Profiles: quartiles, stddev, outliers, histograms, monthly counts, correlations.
- `report.html`: offline, CSP-pinned script, SVG charts, clickable lineage, timeline replay,
  aliases by default (`--show-paths` hides names that look personal).
- Optional `--analyst ollama:<model>` (loopback only, validated, never MEASURED).
- Six agent capabilities: `docs/AGENT-SYSTEM.md`. This round: `design-notes/0005-reports-documents-scale.md`.

## Validation evidence (2026-12-03, Windows, Python 3.11 venv)

- `uv run pytest`: 242 passed, 1 skipped (symlink test needs privileges locally).
- ruff and mypy strict clean on 50 source files.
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
- Studio next step: editing (tags, notes on findings) and live progress, or multi-user sharing?

## Studio validation (2026-12-03, editor redesign)

- Redesigned after the owner's reference screenshot: icon strip, searchable library, card canvas
  with ports, details tabs (Overview, Lineage, Notes), floating Validate/Export and bottom bar,
  run-log drawer with the frame timeline. Notes are appended to the annex; root unchanged.
- `scripts/check_studio_browser.py` (Edge): PASS on 38 checks with no console errors. It covers
  cards, edges, selection, rests-on and used-by, notes round trip, findings filter, search, zoom
  menu, fit, lock, timeline scrub, keyboard and play, data charts, sandboxed report, validate,
  REPORT.md download, share view, history, runs, dark theme, help, and no overflow at
  1440/1180/960 px.
- Screenshots were read and fixed: unreadable 45% first zoom, wrong set-aside card text,
  `4.825e+04` axes, and the toolbar moved by `scrollIntoView`.

## Next action

OCR for scanned PDFs as an optional, sandboxed extra; or Studio editing (finding notes saved in the run
annex, never in committed artifacts). Decide with the owner first.
Still open from the audit, not this slice: Excel formula cells with no cached value (A12), and whether an agent may run a fixed aggregate menu (A24, owner decision).
