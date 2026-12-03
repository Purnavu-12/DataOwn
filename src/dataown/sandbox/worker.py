"""Sandboxed extraction worker. Runs as ``python -I -m dataown.sandbox.worker``.

Reads ``{"jobs": [...]}`` from stdin and prints ``{"results": [...]}``, one result
per job, in order. A failing job never stops the others.

- Table jobs (csv, tsv, json, ndjson, parquet, xlsx) run fixed, parameterized SQL in a
  locked DuckDB connection whose only readable file is the job's input and whose only
  writable folder is the job's spill folder. Workbooks are first converted sheet by
  sheet to CSV inside that spill folder.
- Document jobs (pdf, docx, markdown, text) extract sections with locators. Text is
  redacted before it leaves this process and excerpts are bounded.

Sensitive columns are reduced to counts before anything leaves this process. Only the
exception type of a failure is reported, because messages can quote data.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

PROFILER = "duckdb-profile-v3"
DOC_PROFILER = "doc-extract-v1"
READERS = {
    "csv": "read_csv({p}, header=true, sample_size=-1, buffer_size={buf})",
    "tsv": "read_csv({p}, header=true, delim='\t', sample_size=-1, buffer_size={buf})",
    "json": "read_json_auto({p})",
    "ndjson": "read_json_auto({p}, format='newline_delimited')",
    "parquet": "read_parquet({p})",
}
TABLE_FORMATS = (*READERS, "xlsx")
DOCUMENT_FORMATS = ("pdf", "docx", "markdown", "text")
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
    "REAL",
)
TEMPORAL = ("DATE", "TIMESTAMP")
HIST_BINS = 10
MAX_MONTHS = 120
MAX_CORR_COLUMNS = 12
MAX_COLUMNS = 500
MAX_SECTIONS = 200
EXCERPT_CHARS = 300
_WORD = re.compile(r"\w+", re.UNICODE)
_NUMBER = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?%?(?![\w.])")


class UnsupportedFormat(Exception):
    pass


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _connect(path: str, spill: str, memory_limit: str, threads: int) -> Any:
    """A DuckDB connection that can read exactly ``path`` and write only inside ``spill``."""
    import duckdb

    con = duckdb.connect(str(Path(spill) / "work.duckdb"))
    con.execute("SET allowed_paths=?", [[path]])
    con.execute("SET allowed_directories=?", [[spill]])
    con.execute("SET temp_directory=?", [spill])
    con.execute("SET max_temp_directory_size='4GiB'")
    con.execute(f"SET memory_limit={_literal(memory_limit)}")
    con.execute(f"SET threads={int(threads)}")
    con.execute("SET preserve_insertion_order=false")
    con.execute("SET autoinstall_known_extensions=false")
    con.execute("SET enable_external_access=false")
    con.execute("SET lock_configuration=true")
    return con


def memory_bytes(limit: str) -> int:
    """Parse a DuckDB-style size such as "512MB", "1GiB" or "64 MB"."""
    text = limit.strip().upper().replace(" ", "")
    units = {
        "KIB": 1 << 10,
        "MIB": 1 << 20,
        "GIB": 1 << 30,
        "TIB": 1 << 40,
        "KB": 10**3,
        "MB": 10**6,
        "GB": 10**9,
        "TB": 10**12,
        "B": 1,
    }
    for unit, scale in units.items():
        if text.endswith(unit):
            return int(float(text[: -len(unit)]) * scale)
    return int(float(text))


def csv_buffer(limit: str) -> int:
    """CSV read buffer: an eighth of the memory cap, 2-32 MiB, so loading fits any cap."""
    return max(2 << 20, min(32 << 20, memory_bytes(limit) // 8))


def _load(con: Any, path: str, fmt: str, memory_limit: str = "512MB") -> None:
    """Materialize the source once into a disk-backed table, so every query scans it cheaply."""
    import duckdb

    reader = READERS[fmt].format(p=_literal(path), buf=csv_buffer(memory_limit))
    if fmt == "parquet":
        con.execute(f"CREATE VIEW src AS SELECT * FROM {reader}")
        return
    try:
        con.execute(f"CREATE TABLE src AS SELECT * FROM {reader}")
    except duckdb.InvalidInputException:
        if fmt not in ("csv", "tsv"):
            raise
        # Real exports often mix line endings or pad rows. Retry tolerantly; the parent's
        # independent row count still has to agree before the profile is accepted.
        con.execute("DROP TABLE IF EXISTS src")
        con.execute(f"CREATE TABLE src AS SELECT * FROM {reader[:-1]}, strict_mode=false)")


def _column(con: Any, name: str, col_type: str, rows: int, top_k: int) -> dict[str, Any]:
    from dataown.privacy.classify import classify_column

    q = _quote(name)
    upper = col_type.upper()
    numeric = upper.startswith(NUMERIC)
    temporal = upper.startswith(TEMPORAL)
    nulls, distinct, lo, hi = con.execute(
        f"SELECT count(*) - count({q}), approx_count_distinct({q}),"
        f" min({q})::VARCHAR, max({q})::VARCHAR FROM src"
    ).fetchone()
    top = con.execute(
        f"SELECT {q}::VARCHAR AS v, count(*) AS c FROM src WHERE {q} IS NOT NULL"
        " GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT ?",
        [top_k],
    ).fetchall()
    reason = classify_column(name, [str(v) for v, _ in top] + [str(lo), str(hi)], col_type)
    non_null = rows - int(nulls)
    out: dict[str, Any] = {
        "name": name,
        "type": col_type,
        "null_count": int(nulls),
        "distinct_approx": min(int(distinct), non_null),
        "sensitive": reason is not None,
        "sensitive_reason": reason,
    }
    if reason is not None:
        return out  # counts only
    out["min"], out["max"] = lo, hi
    out["top_values"] = [[str(v), int(c)] for v, c in top]
    if numeric and non_null:
        mean, sd, p25, p50, p75 = con.execute(
            f"SELECT avg({q})::DOUBLE, stddev_samp({q})::DOUBLE,"
            f" approx_quantile({q}, 0.25)::DOUBLE, approx_quantile({q}, 0.5)::DOUBLE,"
            f" approx_quantile({q}, 0.75)::DOUBLE FROM src"
        ).fetchone()
        out["mean"], out["stddev"] = mean, sd
        out["quantiles"] = [p25, p50, p75]
        iqr = p75 - p25
        low_fence, high_fence = p25 - 1.5 * iqr, p75 + 1.5 * iqr
        out["outliers"] = int(
            con.execute(
                f"SELECT count(*) FROM src WHERE {q} < ? OR {q} > ?", [low_fence, high_fence]
            ).fetchone()[0]
        )
        fmin, fmax = con.execute(f"SELECT min({q})::DOUBLE, max({q})::DOUBLE FROM src").fetchone()
        if fmax > fmin:
            width = (fmax - fmin) / HIST_BINS
            counts = dict(
                con.execute(
                    f"SELECT least(floor(({q}::DOUBLE - ?) / ?)::INTEGER, {HIST_BINS - 1}) AS b,"
                    f" count(*) FROM src WHERE {q} IS NOT NULL GROUP BY 1",
                    [fmin, width],
                ).fetchall()
            )
            out["histogram"] = [
                [fmin + i * width, fmin + (i + 1) * width, int(counts.get(i, 0))]
                for i in range(HIST_BINS)
            ]
        else:
            out["histogram"] = [[fmin, fmax, non_null]]
    if temporal and non_null:
        months = con.execute(
            f"SELECT strftime({q}::TIMESTAMP, '%Y-%m') AS m, count(*) FROM src"
            f" WHERE {q} IS NOT NULL GROUP BY 1 ORDER BY 1"
        ).fetchall()
        out["monthly"] = [[m, int(c)] for m, c in months[-MAX_MONTHS:]]
    return out


def _correlations(con: Any, columns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    nums = [c["name"] for c in columns if c.get("quantiles") is not None][:MAX_CORR_COLUMNS]
    pairs = [(a, b) for i, a in enumerate(nums) for b in nums[i + 1 :]]
    if not pairs:
        return []
    exprs = ", ".join(f"corr({_quote(a)}::DOUBLE, {_quote(b)}::DOUBLE)" for a, b in pairs)
    values = con.execute(f"SELECT {exprs} FROM src").fetchone()
    found = [
        {"a": a, "b": b, "r": max(-1.0, min(1.0, float(r)))}
        for (a, b), r in zip(pairs, values, strict=True)
        if r is not None and r == r and abs(r) >= 0.5
    ]
    return sorted(found, key=lambda x: -abs(x["r"]))[:10]


def _profile_table(con: Any, job: dict[str, Any], fmt: str, sheet: str | None) -> dict[str, Any]:
    rows = int(con.execute("SELECT count(*) FROM src").fetchone()[0])
    described = con.execute("DESCRIBE src").fetchall()[:MAX_COLUMNS]
    top_k = int(job.get("top_k", 5))
    columns = [_column(con, str(n), str(t), rows, top_k) for n, t, *_ in described]
    return {
        "path": job["rel_path"],
        "sha256": job["sha256"],
        "format": fmt,
        "sheet": sheet,
        "row_count": rows,
        "columns": columns,
        "correlations": _correlations(con, columns),
        "profiler": PROFILER,
    }


def _xlsx_to_csv(path: str, spill: Path) -> list[tuple[str, Path]]:
    """Convert each non-empty worksheet to a CSV inside the spill folder."""
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True, data_only=True)
    out: list[tuple[str, Path]] = []
    try:
        for index, ws in enumerate(book.worksheets):
            rows = ws.iter_rows(values_only=True)
            header = next(rows, None)
            if header is None:
                continue
            names: list[str] = []
            for i, h in enumerate(header):
                base = str(h).strip() if h is not None and str(h).strip() else f"column_{i + 1}"
                name, n = base, 2
                while name in names:
                    name, n = f"{base}_{n}", n + 1
                names.append(name)
            target = (spill / f"sheet-{index + 1}.csv").resolve()
            if not target.is_relative_to(spill.resolve()):
                raise PermissionError("sheet export escaped the spill folder")
            with target.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(names)
                width = len(names)
                for row in rows:
                    if row is None or all(v is None or v == "" for v in row):
                        continue
                    cells = [
                        "" if v is None else (v.isoformat() if hasattr(v, "isoformat") else v)
                        for v in row[:width]
                    ]
                    writer.writerow(cells + [""] * (width - len(cells)))
            out.append((str(ws.title), target))
    finally:
        book.close()
    return out


def run_table(job: dict[str, Any]) -> list[dict[str, Any]]:
    fmt = job["format"]
    spill = Path(job["spill_dir"])
    mem, threads = job.get("memory_limit", "512MB"), int(job.get("threads", 2))
    if fmt == "xls":
        raise UnsupportedFormat("legacy .xls")
    if fmt not in TABLE_FORMATS:
        raise UnsupportedFormat(fmt)
    if fmt != "xlsx":
        con = _connect(job["path"], spill.as_posix(), mem, threads)
        try:
            _load(con, job["path"], fmt, mem)
            return [_profile_table(con, job, fmt, None)]
        finally:
            con.close()
    profiles = []
    for i, (title, csv_path) in enumerate(_xlsx_to_csv(job["path"], spill)):
        sheet_spill = spill / f"db-{i + 1}"
        sheet_spill.mkdir(exist_ok=True)
        con = _connect(csv_path.as_posix(), sheet_spill.as_posix(), mem, threads)
        try:
            _load(con, csv_path.as_posix(), "csv", mem)
            profiles.append(_profile_table(con, job, "xlsx", title))
        finally:
            con.close()
    return profiles


# documents -----------------------------------------------------------------------------


def _section(locator: str, heading: str, text: str, redactions: dict[str, int]) -> dict[str, Any]:
    from dataown.privacy.classify import redact_text

    clean, counts = redact_text(text)
    head, head_counts = redact_text(heading.strip()[:200])
    for found in (counts, head_counts):
        for kind, n in found.items():
            redactions[kind] = redactions.get(kind, 0) + n
    excerpt = " ".join(clean.split())[:EXCERPT_CHARS]
    return {
        "locator": locator,
        "heading": head,
        "words": len(_WORD.findall(text)),
        "excerpt": excerpt,
        "numbers": len(_NUMBER.findall(text)),
    }


def _text_sections(text: str, markdown: bool) -> list[tuple[str, str, str]]:
    lines = text.splitlines()
    sections: list[tuple[str, str, str]] = []
    start, heading = 1, ""
    buf: list[str] = []
    for n, line in enumerate(lines, 1):
        is_heading = markdown and re.match(r"^#{1,6}\s+\S", line)
        long_block = not markdown and len(buf) >= 40 and not line.strip()
        if (is_heading or long_block) and any(b.strip() for b in buf):
            sections.append((f"L{start}-L{n - 1}", heading, "\n".join(buf)))
            start, buf, heading = n, [], ""
        if is_heading:
            heading = line.lstrip("#").strip()
        buf.append(line)
    if any(b.strip() for b in buf):
        sections.append((f"L{start}-L{len(lines)}", heading, "\n".join(buf)))
    return sections


def _pdf_sections(path: str) -> tuple[int, list[tuple[str, str, str]]]:
    from pypdf import PdfReader

    reader = PdfReader(path)
    if reader.is_encrypted and not reader.decrypt(""):
        raise PermissionError("encrypted PDF")
    out = []
    for i, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ""
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        out.append((f"p.{i}", first[:120], text))
    return len(reader.pages), out


def _docx_sections(path: str) -> list[tuple[str, str, str]]:
    from docx import Document

    doc = Document(path)
    out: list[tuple[str, str, str]] = []
    start, heading = 1, ""
    buf: list[str] = []
    paragraphs = doc.paragraphs
    for n, p in enumerate(paragraphs, 1):
        style = (p.style.name if p.style is not None else "") or ""
        if style.lower().startswith("heading") or style.lower() == "title":
            if any(b.strip() for b in buf):
                out.append((f"para {start}-{n - 1}", heading, "\n".join(buf)))
            start, heading, buf = n, p.text, []
        buf.append(p.text)
    if any(b.strip() for b in buf):
        out.append((f"para {start}-{len(paragraphs)}", heading, "\n".join(buf)))
    for t, table in enumerate(doc.tables, 1):
        cells = "\n".join(" | ".join(c.text for c in row.cells) for row in table.rows)
        out.append((f"table {t}", f"Table {t}", cells))
    return out


def run_document(job: dict[str, Any]) -> dict[str, Any]:
    fmt, path = job["format"], job["path"]
    pages: int | None = None
    if fmt == "pdf":
        pages, raw = _pdf_sections(path)
    elif fmt == "docx":
        raw = _docx_sections(path)
    elif fmt in ("markdown", "text"):
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        raw = _text_sections(text, markdown=fmt == "markdown")
    else:
        raise UnsupportedFormat(fmt)
    redactions: dict[str, int] = {}
    sections = [_section(loc, head, text, redactions) for loc, head, text in raw]
    return {
        "path": job["rel_path"],
        "sha256": job["sha256"],
        "format": fmt,
        "pages": pages,
        "words": sum(s["words"] for s in sections),
        "sections": sections[:MAX_SECTIONS],
        "sections_truncated": max(0, len(sections) - MAX_SECTIONS),
        "redactions": redactions,
        "profiler": DOC_PROFILER,
    }


def run_one(job: dict[str, Any]) -> dict[str, Any]:
    try:
        if job["format"] in DOCUMENT_FORMATS:
            return {"ok": True, "document": run_document(job)}
        return {"ok": True, "profiles": run_table(job)}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__}


def main() -> int:
    try:
        request = json.loads(sys.stdin.read())
        jobs = request["jobs"] if isinstance(request, dict) and "jobs" in request else [request]
        out: dict[str, Any] = {"results": [run_one(job) for job in jobs]}
    except Exception as exc:
        out = {"results": [], "error": type(exc).__name__}
    sys.stdout.write(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
