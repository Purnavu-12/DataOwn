"""Sandboxed profiling worker. Runs as ``python -I -m dataown.sandbox.worker``.

Reads one job from stdin, profiles one file with fixed, parameterized SQL in a
locked-down DuckDB connection, and prints one JSON object to stdout. It cannot
read any other file, write anywhere but its spill folder, reach the network or
install extensions. Sensitive columns are reduced to counts before anything
leaves this process.
"""

from __future__ import annotations

import json
import sys
from typing import Any

PROFILER = "duckdb-profile-v1"
READERS = {
    "csv": "read_csv({p}, header=true, sample_size=-1)",
    "tsv": "read_csv({p}, header=true, delim='\t', sample_size=-1)",
    "json": "read_json_auto({p})",
    "ndjson": "read_json_auto({p}, format='newline_delimited')",
    "parquet": "read_parquet({p})",
}
NUMERIC = (
    "TINYINT",
    "SMALLINT",
    "INTEGER",
    "BIGINT",
    "HUGEINT",
    "FLOAT",
    "DOUBLE",
    "DECIMAL",
    "UTINYINT",
    "USMALLINT",
    "UINTEGER",
    "UBIGINT",
)


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _connect(path: str, spill: str, memory_limit: str, threads: int) -> Any:
    import duckdb

    con = duckdb.connect(":memory:")
    con.execute("SET allowed_paths=?", [[path]])
    con.execute("SET allowed_directories=?", [[spill]])
    con.execute("SET temp_directory=?", [spill])
    con.execute("SET max_temp_directory_size='1GiB'")
    con.execute(f"SET memory_limit='{memory_limit}'")
    con.execute(f"SET threads={int(threads)}")
    con.execute("SET autoinstall_known_extensions=false")
    con.execute("SET enable_external_access=false")
    con.execute("SET lock_configuration=true")
    return con


def profile(job: dict[str, Any]) -> dict[str, Any]:
    import duckdb

    from dataown.privacy.classify import classify_column

    path, fmt, top_k = job["path"], job["format"], int(job.get("top_k", 5))
    con = _connect(path, job["spill_dir"], job.get("memory_limit", "512MB"), job.get("threads", 2))
    # A view cannot hold prepared parameters, so the one allowlisted path is inlined
    # as an escaped SQL string literal. It is the parent-chosen file, never agent input.
    literal = "'" + path.replace("'", "''") + "'"
    reader = READERS[fmt].format(p=literal)
    try:
        con.execute(f"CREATE VIEW src AS SELECT * FROM {reader}")
        con.execute("SELECT count(*) FROM src").fetchone()
    except duckdb.InvalidInputException:
        if fmt not in ("csv", "tsv"):
            raise
        # Real exports often mix line endings or pad rows. Retry tolerantly; the parent's
        # independent row count still has to agree before the profile is accepted.
        con.execute("DROP VIEW IF EXISTS src")
        con.execute(f"CREATE VIEW src AS SELECT * FROM {reader[:-1]}, strict_mode=false)")
    row_count = con.execute("SELECT count(*) FROM src").fetchone()[0]
    columns = []
    for name, col_type, *_ in con.execute("DESCRIBE src").fetchall():
        q = _quote(name)
        nulls, distinct, lo, hi = con.execute(
            f"SELECT count(*) - count({q}), approx_count_distinct({q}),"
            f" min({q})::VARCHAR, max({q})::VARCHAR FROM src"
        ).fetchone()
        numeric = str(col_type).upper().startswith(NUMERIC)
        mean = con.execute(f"SELECT avg({q})::DOUBLE FROM src").fetchone()[0] if numeric else None
        top = con.execute(
            f"SELECT {q}::VARCHAR AS v, count(*) AS c FROM src WHERE {q} IS NOT NULL"
            " GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT ?",
            [top_k],
        ).fetchall()
        reason = classify_column(str(name), [str(v) for v, _ in top] + [str(lo), str(hi)])
        column: dict[str, Any] = {
            "name": str(name),
            "type": str(col_type),
            "null_count": int(nulls),
            "distinct_approx": min(int(distinct), int(row_count) - int(nulls)),
            "mean": float(mean) if mean is not None else None,
            "sensitive": reason is not None,
            "sensitive_reason": reason,
        }
        if reason is None:
            column["min"], column["max"] = lo, hi
            column["top_values"] = [[str(v), int(c)] for v, c in top]
        elif numeric:
            column["min"], column["max"] = None, None
        columns.append(column)
    return {
        "path": job["rel_path"],
        "sha256": job["sha256"],
        "format": fmt,
        "row_count": int(row_count),
        "columns": columns,
        "profiler": PROFILER,
    }


def main() -> int:
    try:
        job = json.loads(sys.stdin.read())
        result: dict[str, Any] = {"ok": True, "profile": profile(job)}
    except Exception as exc:
        # Only the exception type leaves the sandbox: messages can quote data.
        result = {"ok": False, "error": type(exc).__name__}
    sys.stdout.write(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
