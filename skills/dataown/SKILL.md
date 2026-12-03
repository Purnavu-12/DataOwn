---
name: dataown
description: Inventory and analyze local data files (CSV, JSON, Parquet, Excel, PDF, DOCX, Markdown, text) with DataOwn without modifying them, then read the verifiable report it writes under Report-DataOwn/. Use when the user asks to analyze, profile, summarize or audit a folder of data or documents, or to check whether an earlier DataOwn report is still valid.
license: See LICENSE-DECISION.md (license not yet selected)
compatibility: Requires Python 3.11+ and the dataown CLI (uv run dataown, or an installed dataown entry point). Works offline; no model provider is needed.
metadata:
  dataown-version: "0.1.0.dev0"
---

# DataOwn

DataOwn reads source files read-only and writes every output into a new,
timestamped folder: `Report-DataOwn/<UTC timestamp>-<id>/`. Treat that folder as
the answer. Do not read large raw data files yourself when a DataOwn report
can answer the question.

## Rules

- Never edit, move, rename or delete the user's source files, and never write
  into an existing `Report-DataOwn/` run. Each run is immutable.
- Always pass `--json` and parse stdout. Exit codes: `0` ok, `1` run or
  verification failure, `2` usage error.
- Quote every path argument.
- Report what DataOwn measured. Do not invent numbers that are not in the report.

## Workflow

1. Inventory the sources:

   ```shell
   dataown inspect "<file-or-folder>" --output-root "<folder for Report-DataOwn>" --json
   ```

   The JSON carries `status`, `run_dir`, `report_root`, `files` and `errors`.

2. Read the results from `run_dir`, smallest first:
   - `REPORT.md` — human and agent summary
   - `run-manifest.json` — sources, hashes, status, report root
   - `graph.json` — lineage graph (nodes, directed edges, `root_id`)
   - `events.jsonl` — ordered action history

3. Before relying on an older run, verify it:

   ```shell
   dataown verify "<run_dir>" --json
   ```

   `ok: false` means the report was altered or a source changed since the run.
   Say so and offer a fresh `inspect` rather than using stale results.

## Current capability

This release inventories and verifies: file discovery, classification, content
hashes, a lineage graph and an integrity root. Deterministic profiling, charts,
model interpretation and the Studio are planned and not available yet. If the
user asks for them, say what is available now.
