# 0009 - Measured duplicates, exact distinct counts, and a report an analyst can read
- **Status:** Accepted
- **Date:** 2026-12-04

## Problem
Processing stopped at per-column statistics. A repeated row was invisible, so totals that
assume one row per record could be high and the report would still say the run was fine.
Distinct counts came from HyperLogLog, then a column with one value per row was called an
identifier. On a large table that estimate can be off, and the claim was still MEASURED in tone.

The shareable report listed every range, size and clean check in one list beside the warnings.
A reader could not see coverage, data quality and "do not treat this as a cause" without
reading the whole list. Charts named a column and not the number of values behind the shape.

## Options
1. Keep the report flat and add duplicate rows as another severity-0 line. Accurate, still noisy.
2. Measure duplicates and exact distinct counts inside the sandbox, check the duplicate count
   a second way on CSV, and split the report into warnings, notes and a collapsed routine list.
3. Let an analyst ask SQL for duplicates. AGENT.md forbids agent-supplied SQL.

## Decision
Option 2.

- Exact `GROUP BY ALL` for duplicate rows, and exact `count(DISTINCT)` per column, when the
  table has at most 250,000 rows and 8,000,000 cells. Above that budget the duplicate count
  is omitted (not reported as zero) and distinct counts stay approximate. Approximate counts
  are never called identifiers. A hash was rejected: a collision would invent or hide a duplicate.
- The parent recounts CSV/TSV duplicate rows with the csv module, padded to the header width.
  Decimal-comma columns are not compared that way, because parsing can collapse spellings.
- A constant column is a note. A clean table's "no repeated rows" stays info. A repeated row
  is a warning at 1% or at 3 copies. An unchecked table is a note, not a silent zero.
- Correlations name `n` and say the link is an association, not a cause.
- `report.html` leads with coverage, quality and how to read MEASURED / INFERRED / EXTRACTED.
  Findings are grouped. Sources (charts with `n=`, empty rates, a shape word) sit before the
  lineage audit trail. `REPORT.md` uses the same groups and a repeated-rows column.

## Consequences
- Profiler id is `duckdb-profile-v8`, so cached profiles are recomputed.
- Tables over the budget do not claim "no duplicates".
- Positive clean checks still exist, but only in the routine group.
