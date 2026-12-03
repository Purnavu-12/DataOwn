# Benchmarks

Measured with `scripts/benchmark.py` on 2026-12-03. Machine: Windows, 16 logical
cores, Python 3.11, DuckDB 1.5, data on a local SSD. Wall-clock seconds for a full
`analyze`: discovery, hashing, sandboxed extraction, checks, batching, synthesis,
`REPORT.md`, `report.html` and commit.

| Scenario | Memory cap per worker | Cold | Warm (memory reuse) |
|---|---|---:|---:|
| 1,000,000 rows, 6 columns, 52 MB CSV | 256 MB | 2.3 s | 0.15 s |
| 5,000,000 rows, 6 columns, 266 MB CSV | 256 MB | 10.7 s | 0.47 s |
| 5,000,000 rows, 6 columns, 266 MB CSV | **64 MB** | 10.2 s | 0.48 s |
| 300 small CSV files (50 rows each) | 256 MB | 8.3 s | n/a |

Every run completed with `sources unchanged`, nothing quarantined, and no sandbox
scratch left behind. The warm time is mostly hashing the file to prove it is unchanged.

## What the numbers show

- **Large files are bounded by DuckDB's spilling, not by RAM.** The 5M-row file
  profiles the same under a 64 MB cap as under 256 MB. Before the read buffer was
  sized to the cap (design-notes/0005), it failed under 64 MB.
- **Memory turns repeat runs into a hash check.** Unchanged files skip the sandbox.
- **Many small files cost about 28 ms each,** mostly process start-up and DuckDB
  connection setup, after grouping 8 files per sandbox process.

## Limits seen

- The 300-file report (`report.html`, 2.3 MB) lists all 1,211 findings. Most are
  `info`-level size and range facts, so use the severity filter.
- The lineage panel shows at most 60 nodes per column and notes how many are hidden.

## Reproduce

```shell
uv run python scripts/benchmark.py <work folder> --rows 1000000 5000000 --files 300 --memory-limit 256MB
uv run python scripts/benchmark.py <work folder> --rows 5000000 --files 0 --memory-limit 64MB
```
