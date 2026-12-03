"""Measure analyze on generated data. Prints one JSON line per scenario.

Usage:
  uv run python scripts/benchmark.py <work folder> [--rows 1000000 5000000] [--files 300]
         [--memory-limit 256MB]

Scenarios:
- one wide CSV of N rows (numeric, categorical, date and email columns), cold and
  then warm (memory reuses the verified profile);
- F small CSV files, cold, to measure per-file overhead.

Timings are wall-clock on the current machine; they are evidence, not a promise.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from dataown.application.analyze import analyze_sources


def make_big(path: Path, rows: int) -> None:
    import duckdb

    duckdb.connect().execute(
        "COPY (SELECT i AS id, (i * 7919 % 1000) / 10.0 AS amount, i % 13 AS units,"
        " ['north','south','east','west'][1 + i % 4] AS region,"
        " DATE '2024-01-01' + CAST(i % 730 AS INTEGER) AS placed,"
        " 'user' || (i % 50000) || '@example.com' AS email"
        f" FROM range({rows}) t(i)) TO '{path.as_posix()}' (HEADER, DELIMITER ',')"
    )


def run(label: str, src: Path, out: Path, memory_limit: str) -> dict[str, object]:
    t0 = time.perf_counter()
    r = analyze_sources(src, output_root=out, memory_limit=memory_limit)
    seconds = time.perf_counter() - t0
    return {
        "scenario": label,
        "seconds": round(seconds, 2),
        "status": r.status,
        "files": len(r.assets),
        "findings": len(r.findings),
        "cache_hits": r.cache_hits,
        "quarantined": len(r.quarantined),
        "report_html_kb": round((r.run_dir / "report.html").stat().st_size / 1024, 1),
        "scratch_left": (r.run_dir / "sandbox").exists(),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("work", type=Path)
    ap.add_argument("--rows", type=int, nargs="*", default=[1_000_000])
    ap.add_argument("--files", type=int, default=300)
    ap.add_argument("--memory-limit", default="256MB")
    args = ap.parse_args()
    work: Path = args.work.resolve()
    for rows in args.rows:
        src = work / f"big-{rows}"
        src.mkdir(parents=True, exist_ok=True)
        csv = src / "events.csv"
        if not csv.exists():
            make_big(csv, rows)
        out = work / f"out-big-{rows}"
        mb = round(csv.stat().st_size / 1e6, 1)
        for phase in ("cold", "warm"):
            result = run(f"{rows:,} rows ({mb} MB) {phase}", src, out, args.memory_limit)
            print(json.dumps(result), flush=True)
    if args.files:
        src = work / f"many-{args.files}"
        src.mkdir(parents=True, exist_ok=True)
        for i in range(args.files):
            f = src / f"part-{i:04d}.csv"
            if not f.exists():
                f.write_text(
                    "id,v,cat\n"
                    + "\n".join(f"{j},{j * i % 97},{'ab'[j % 2]}" for j in range(50))
                    + "\n",
                    encoding="utf-8",
                )
        print(
            json.dumps(
                run(f"{args.files} small files cold", src, work / "out-many", args.memory_limit)
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
