# 0005 — Visual Reports, Documents, Excel, Scale and Watch

- **Status:** Accepted, implemented
- **Date:** 2026-12-03
- **Responds to:** the owner's review of 2026-12-03 (gaps and weaknesses)

## Decisions

### Portable `report.html`: server-side SVG, not a chart library

Options: vendor Apache ECharts or Vega-Lite into each report, or render charts as
SVG in Python.

Chosen: **SVG rendered in Python** (`reporting/charts.py`). Reasons:

- The report stays readable with scripts disabled, prints, and needs no 500 KB to 1 MB
  library per file.
- The only script is about 6 KB, inline, and pinned by SHA-256 in a
  Content-Security-Policy with `default-src 'none'`. The browser therefore refuses any
  network request and any other script, including one smuggled in through data.
- Chart choice is deterministic: histogram for numbers, monthly line for dates, donut
  for 2-6 categories that cover every row, ranked bars otherwise, words per section
  for documents. Sensitive and identifier columns are never charted.

Interactivity is limited to what tracing needs: clicking a finding lights its
ancestors in a layered lineage graph (packets folded into batches), the timeline
scrubber replays `events.jsonl` frame by frame, and findings filter by severity.

Privacy default: **aliases for every file** (`source-1`). `--show-paths` names files,
except those whose names look personal (`privacy.classify.path_reason`). The absolute
source folder and sensitive values never appear. `REPORT.md` stays local and names
real paths, flagging the personal-looking ones.

### Documents are extracted in the sandbox

PDF (pypdf, BSD), DOCX (python-docx, MIT), Markdown and text are parsed inside the
sandbox worker, because document parsers are a classic attack surface. Each section
keeps a locator (`p.3`, `L12-L40`, `para 8-15`, `table 2`), a word count, a numbers
count and a redacted excerpt of at most 300 characters. The parent rejects the result
if any excerpt or heading still contains an email, phone number, card number, SSN or
IP address, and recounts words for Markdown and text.

Not supported: OCR for scanned PDFs. The analyst flags PDFs with fewer than 20 words
per page as possibly scanned.

### Excel through openpyxl, not DuckDB's excel extension

DuckDB's extension must be downloaded at runtime, and the sandbox forbids extension
installs by design. Instead, the worker streams each worksheet (openpyxl `read_only`)
to a CSV inside its spill folder, then profiles it with the same locked DuckDB code.
The parent recounts non-empty rows per sheet with openpyxl. Each sheet is its own
table (`source-3/sheet-1`). Legacy `.xls` is quarantined with "save it as .xlsx".

### Richer deterministic analysis

The profile now holds quartiles, standard deviation, outlier counts (1.5 × IQR), a
10-bin histogram, monthly counts for date columns, and correlations (|r| ≥ 0.5,
at most 12 numeric columns). The analyst adds outliers (a warning for an extreme
value beyond 3 × IQR, or for 3 or more), skew, missing months, a thin last month,
strong correlations (|r| ≥ 0.8, at least 10 rows), possibly scanned PDFs, and
redacted identifiers. Noise rules: no identifier claims below 20 rows or on float
columns, and no range claim for identifiers.

### Scale

- **Grouped sandbox processes.** Up to 8 files share one process (each still gets
  its own locked DuckDB connection), which cuts per-file start-up cost for folders
  of small files.
- **Disk-backed loading.** The source loads once into a DuckDB table inside the spill
  folder, so a dozen queries per column scan it cheaply and can spill. The spill
  folder is deleted after extraction because it holds data copies.
- **CSV buffer scaled to the cap.** The default 30.5 MiB read buffer could not fit a
  64 MB cap. It is now an eighth of the cap, clamped to 2-32 MiB. 5M rows (266 MB)
  profile under 64 MB in about 10 s (`docs/benchmarks.md`).
- **Windows long paths.** With `LongPathsEnabled=0`, files under paths longer than 260
  characters were invisible to discovery. `ingest/paths.io_path` converts to the
  `\\?\` form at every filesystem call, and DuckDB accepts it.

### Optional local model

`--analyst ollama:<model>` adds a local model's findings per batch. Only loopback
URLs are allowed. Prompts carry aliases and sanitized packets only. Answers go
through the same validation as sub-agent findings: they must cite packets of their
batch and are never MEASURED. Each call records prompt and response hashes, not text.
An unreachable model leaves the deterministic report intact.

### Watch

`dataown watch` polls a cheap snapshot (path, size, mtime) and re-analyzes after a
change has stayed the same for one full interval, so half-written files are not read.
Memory makes the re-run incremental, and each report cites the previous root.

## Not done, and why

| Gap | Reason | Path forward |
|---|---|---|
| Studio (local web app) | `report.html` now covers viewing, tracing and replay. A server adds editing and collaboration, which need auth and multi-user design. | Next major slice: FastAPI on loopback with a per-launch token, reusing `report.html` components. |
| OCR | Needs a native engine (Tesseract) or a model; large install. | Optional extra, sandboxed. |
| Streaming sources | DataOwn's guarantees rest on immutable snapshots with content hashes. | `watch` covers changing folders. Databases and queues need snapshot-on-read adapters. |
| Statistical tests (seasonality, change points) | Need care to avoid false alarms. | Add per rule with fixtures, like the existing analyst tests. |
