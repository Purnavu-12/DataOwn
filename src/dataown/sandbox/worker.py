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

import codecs
import csv
import io
import json
import re
import sys
from pathlib import Path
from typing import Any

PROFILER = "duckdb-profile-v8"
DOC_PROFILER = "doc-extract-v1"
READERS = {
    "csv": "read_csv({p}, header=true, sample_size=-1, buffer_size={buf}{opts})",
    "tsv": "read_csv({p}, header=true, delim='\t', sample_size=-1, buffer_size={buf}{opts})",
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
MAX_TYPE_CHARS = 200
# Exact duplicate rows and exact distinct counts stay inside this budget.
# Above it, distinct counts are approximate and duplicate rows are not claimed.
EXACT_DUPLICATE_MAX_ROWS = 250_000
EXACT_DUPLICATE_MAX_CELLS = 8_000_000
OLE_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")
MAX_SECTIONS = 200
EXCERPT_CHARS = 300
_WORD = re.compile(r"\w+", re.UNICODE)
_NUMBER = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?%?(?![\w.])")
DELIMITERS = (",", ";", "\t", "|")
_BOMS = (
    (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)
CHUNK = 1 << 20
csv.field_size_limit(64 * 1024 * 1024)


class UnsupportedFormat(Exception):
    pass


class UnsupportedEncoding(Exception):
    pass


class OleContainer(Exception):
    """An OOXML name on an old OLE2 container: encrypted or legacy Office file."""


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


def _is_utf8(path: str) -> bool:
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        with Path(path).open("rb") as handle:
            while chunk := handle.read(CHUNK):
                decoder.decode(chunk)
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return False
    return True


def _transcode(path: str, codec: str, spill: Path) -> str:
    """Decode ``path`` strictly with ``codec`` into a UTF-8 file inside the spill folder."""
    target = spill / "decoded.csv"
    decoder = codecs.getincrementaldecoder(codec)()
    with Path(path).open("rb") as src, target.open("wb") as out:
        while chunk := src.read(CHUNK):
            out.write(decoder.decode(chunk).encode("utf-8"))
        out.write(decoder.decode(b"", final=True).encode("utf-8"))
    return target.as_posix()


def _prepare_csv(path: str, spill: Path) -> tuple[str, str, bool]:
    """Pick how to read a text table: ``(readable path, encoding, guessed)``.

    Order: BOM (UTF-8-SIG, UTF-32, UTF-16), strict UTF-8, then cp1252, then latin-1 (which
    accepts every byte). A transcoded copy goes to the spill folder; the source is never
    touched. UTF-16 without a BOM looks like UTF-8 with NUL bytes, so it is refused.
    """
    with Path(path).open("rb") as handle:
        head = handle.read(4096)
    if head.startswith(codecs.BOM_UTF8):
        return path, "utf-8-sig", False
    for bom, codec in _BOMS:
        if head.startswith(bom):
            return _transcode(path, codec, spill), codec, False
    if b"\0" in head:
        raise UnsupportedEncoding("NUL bytes without a byte-order mark")
    if _is_utf8(path):
        return path, "utf-8", False
    for codec in ("cp1252", "latin-1"):
        try:
            return _transcode(path, codec, spill), codec, True
        except UnicodeDecodeError:
            continue
    raise UnsupportedEncoding("undecodable")  # pragma: no cover - latin-1 decodes every byte


def _sniff_delimiter(path: str, fmt: str) -> str:
    """The separator that splits the first record into the most fields; ``,`` on a tie."""
    if fmt == "tsv":
        return "\t"
    with Path(path).open(encoding="utf-8-sig", errors="ignore", newline="") as handle:
        sample = handle.read(65536)
    best, width = ",", 0
    for d in DELIMITERS:
        try:
            first = next(csv.reader(io.StringIO(sample, newline=""), delimiter=d), [])
        except csv.Error:
            continue
        if len(first) > width:
            best, width = d, len(first)
    return best


def _header_width(path: str, delimiter: str) -> int:
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        return len(next(csv.reader(handle, delimiter=delimiter), []))


def _ragged_rows(path: str, delimiter: str) -> int:
    """Records whose field count differs from the header's."""
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        rows = (r for r in csv.reader(handle, delimiter=delimiter) if r)
        width = len(next(rows, []))
        return sum(1 for r in rows if len(r) != width)


def _load(
    con: Any, path: str, fmt: str, memory_limit: str = "512MB", delimiter: str | None = None
) -> bool:
    """Materialize the source once into a disk-backed table, so every query scans it cheaply.

    Returns True when a CSV had to be read tolerantly (short or long rows padded with nulls).
    """
    import duckdb

    buf = csv_buffer(memory_limit)
    reader = READERS[fmt].format(p=_literal(path), buf=buf, opts="")
    if fmt == "parquet":
        con.execute(f"CREATE VIEW src AS SELECT * FROM {reader}")
        return False
    tabular = fmt in ("csv", "tsv")
    try:
        con.execute(f"CREATE TABLE src AS SELECT * FROM {reader}")
        if not tabular or delimiter is None:
            return False
        described = con.execute("DESCRIBE src").fetchall()
        if len(described) != 1 or _header_width(path, delimiter) <= 1:
            return False
        # One column although the header has several fields: the separator was missed.
    except duckdb.InvalidInputException:
        if not tabular:
            raise
    # Real exports pad or overflow rows. Retry with the sniffed separator, padding short
    # rows; the parent recounts rows and ragged rows independently before accepting.
    opts = ", strict_mode=false, null_padding=true"
    if fmt == "csv" and delimiter is not None:
        opts += f", delim={_literal(delimiter)}"
    con.execute("DROP TABLE IF EXISTS src")
    tolerant = READERS[fmt].format(p=_literal(path), buf=buf, opts=opts)
    con.execute(f"CREATE TABLE src AS SELECT * FROM {tolerant}")
    return True


def _column(con: Any, name: str, col_type: str, rows: int, top_k: int) -> dict[str, Any]:
    from dataown.privacy.classify import EMBEDDED_PREFILTER, classify_column, embedded_reason

    q = _quote(name)
    upper = col_type.upper()
    numeric = upper.startswith(NUMERIC)
    temporal = upper.startswith(TEMPORAL)
    distinct_exact = rows <= EXACT_DUPLICATE_MAX_ROWS
    distinct_sql = f"count(DISTINCT {q})" if distinct_exact else f"approx_count_distinct({q})"
    nulls, distinct, lo, hi = con.execute(
        f"SELECT count(*) - count({q}), {distinct_sql},"
        f" min({q})::VARCHAR, max({q})::VARCHAR FROM src"
    ).fetchone()
    top = con.execute(
        f"SELECT {q}::VARCHAR AS v, count(*) AS c FROM src WHERE {q} IS NOT NULL"
        " GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT ?",
        [top_k],
    ).fetchall()
    reason = classify_column(name, [str(v) for v, _ in top] + [str(lo), str(hi)], col_type)
    if reason is None and upper.startswith("VARCHAR"):
        # Every row, not just samples: one rare free-text value is enough. Candidates are
        # judged inside this process and only the reason leaves it.
        # shortcut: distinct candidates stream in 1000-row chunks and stop at the first hit.
        cur = con.execute(
            f"SELECT DISTINCT {q} FROM src WHERE regexp_matches({q}, ?)", [EMBEDDED_PREFILTER]
        )
        while reason is None and (chunk := cur.fetchmany(1000)):
            reason = next((r for (v,) in chunk if (r := embedded_reason(str(v)))), None)
    non_null = rows - int(nulls)
    out: dict[str, Any] = {
        "name": name,
        "type": col_type,
        "null_count": int(nulls),
        "distinct_approx": min(int(distinct), non_null),
        "distinct_exact": distinct_exact,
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


def _over_exact_budget(rows: int, columns: int) -> bool:
    return rows > EXACT_DUPLICATE_MAX_ROWS or rows * max(columns, 1) > EXACT_DUPLICATE_MAX_CELLS


def _duplicate_extra_rows(con: Any, rows: int, columns: int) -> int | None:
    """Rows beyond the first copy of each distinct record. None when unchecked.

    Group by every column. ``GROUP BY ALL`` cannot be used here: the only selected
    expression is ``count(*)``, so ALL would mean one group for the whole table.
    A hash would be smaller and could collide, which would invent or hide a duplicate,
    so a table over the budget is left unmeasured.
    """
    if rows < 2:
        return 0
    if columns == 0 or _over_exact_budget(rows, columns):
        return None
    names = [str(row[0]) for row in con.execute("DESCRIBE src").fetchall()]
    if not names:
        return None
    grouped = ", ".join(_quote(name) for name in names)
    extra = con.execute(
        "SELECT coalesce(sum(c - 1), 0)::BIGINT FROM ("
        f"SELECT count(*)::BIGINT AS c FROM src GROUP BY {grouped} HAVING count(*) > 1)"
    ).fetchone()[0]
    return int(extra)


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
    from dataown.privacy.classify import header_labels

    rows = int(con.execute("SELECT count(*) FROM src").fetchone()[0])
    every = con.execute("DESCRIBE src").fetchall()
    described = every[:MAX_COLUMNS]
    top_k = int(job.get("top_k", 5))
    # Type strings of deeply nested JSON can run to thousands of characters.
    columns = [_column(con, str(n), str(t)[:MAX_TYPE_CHARS], rows, top_k) for n, t, *_ in described]
    corr = _correlations(con, columns)
    duplicate_extra = _duplicate_extra_rows(con, rows, len(every))
    # Headers can hold personal data (a data row read as the header). Queries above used the
    # real names; everything that leaves the sandbox gets the safe label.
    labels, header_is_data = header_labels([c["name"] for c in columns])
    safe = {c["name"]: label for c, label in zip(columns, labels, strict=True)}
    for c in columns:
        c["name"] = safe[c["name"]]
    for r in corr:
        r["a"], r["b"] = safe[r["a"]], safe[r["b"]]
    return {
        "path": job["rel_path"],
        "sha256": job["sha256"],
        "format": fmt,
        "sheet": sheet,
        "row_count": rows,
        "columns": columns,
        "column_count": len(every),
        "columns_truncated": len(every) - len(described),
        "correlations": corr,
        "profiler": PROFILER,
        "header_looks_like_data": header_is_data,
        "duplicate_extra_rows": duplicate_extra,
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


def _clean_ndjson(path: str, spill: Path) -> tuple[str, int]:
    """Keep only lines that are JSON objects; return ``(readable path, lines skipped)``.

    DuckDB's own ``ignore_errors`` turns a broken line into an all-null row, which would
    invent data. Blank lines are not records and are not counted. The copy goes to the
    spill folder; the source is never touched.
    """

    def lines() -> Any:
        with Path(path).open("rb") as handle:
            for n, raw in enumerate(handle):
                line = raw.removeprefix(codecs.BOM_UTF8) if n == 0 else raw
                if line.strip():
                    yield line

    def is_object(line: bytes) -> bool:
        try:
            return isinstance(json.loads(line), dict)
        except ValueError:
            return False

    skipped = sum(1 for line in lines() if not is_object(line))
    if not skipped:
        return path, 0
    target = spill / "clean.ndjson"
    with target.open("wb") as out:
        for line in lines():
            if is_object(line):
                out.write(line.rstrip(b"\r\n") + b"\n")
    return target.as_posix(), skipped


_DECIMAL_COMMA = r"[+-]?\d+(,\d+)?"
_THOUSANDS = r"[+-]?\d+,\d{3}"


def _decimal_comma_columns(con: Any) -> list[str]:
    """Turn text columns such as ``1,5`` / ``9,99`` into DOUBLE; return their names.

    Only for ``;`` files, where a comma cannot be the separator. Every non-null value must
    be a decimal-comma number and at least one must show a decimal comma that is not a
    possible thousands group (``1,234`` is ambiguous, so it stays text).
    shortcut: dotted thousands such as ``1.234,5`` stay text; add a pattern if one shows up.
    """
    names = [
        str(n)
        for n, t, *_ in con.execute("DESCRIBE src").fetchall()[:MAX_COLUMNS]
        if str(t).upper() == "VARCHAR"
    ]
    if not names:
        return []
    exprs = []
    for n in names:
        q = _quote(n)
        exprs.append(
            f"count({q}) = count(*) FILTER (WHERE regexp_full_match({q}, '{_DECIMAL_COMMA}'))"
            f" AND count(*) FILTER (WHERE {q} LIKE '%,%'"
            f" AND NOT regexp_full_match({q}, '{_THOUSANDS}')) > 0 AND count({q}) > 0"
        )
    verdicts = con.execute("SELECT " + ", ".join(exprs) + " FROM src").fetchone()
    found = [n for n, ok in zip(names, verdicts, strict=True) if ok]
    for n in found:
        q = _quote(n)
        con.execute(
            f"ALTER TABLE src ALTER COLUMN {q} SET DATA TYPE DOUBLE"
            f" USING replace({q}, ',', '.')::DOUBLE"
        )
    return found


def run_table(job: dict[str, Any]) -> list[dict[str, Any]]:
    fmt = job["format"]
    spill = Path(job["spill_dir"])
    mem, threads = job.get("memory_limit", "512MB"), int(job.get("threads", 2))
    if fmt == "xls":
        raise UnsupportedFormat("legacy .xls")
    if fmt not in TABLE_FORMATS:
        raise UnsupportedFormat(fmt)
    if fmt != "xlsx":
        path = job["path"]
        meta: dict[str, Any] = {}
        delim: str | None = None
        if fmt in ("csv", "tsv"):
            path, encoding, guessed = _prepare_csv(path, spill)
            delim = _sniff_delimiter(path, fmt)
            meta = {"encoding": encoding, "encoding_inferred": guessed, "delimiter": delim}
        if fmt == "ndjson":
            path, skipped = _clean_ndjson(path, spill)
            meta = {"skipped_rows": skipped}
        con = _connect(path, spill.as_posix(), mem, threads)
        try:
            tolerant = _load(con, path, fmt, mem, delim)
            if delim == ";":
                meta["decimal_comma"] = _decimal_comma_columns(con)
            if tolerant and delim is not None:
                meta["ragged_rows"] = _ragged_rows(path, delim)
            profile = _profile_table(con, job, fmt, None)
            if meta.get("decimal_comma"):  # real names in, safe labels out
                real = [str(r[0]) for r in con.execute("DESCRIBE src").fetchall()[:MAX_COLUMNS]]
                safe = dict(zip(real, (c["name"] for c in profile["columns"]), strict=True))
                meta["decimal_comma"] = [safe[n] for n in meta["decimal_comma"] if n in safe]
            return [profile | meta]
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
        if job["format"] in ("xlsx", "docx"):
            with Path(job["path"]).open("rb") as handle:
                if handle.read(len(OLE_MAGIC)) == OLE_MAGIC:
                    raise OleContainer(job["format"])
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
