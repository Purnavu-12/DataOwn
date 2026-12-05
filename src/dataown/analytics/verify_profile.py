"""Check a sandbox result before DataOwn acts on it.

Nothing enters the graph or the cache unless it parses as the expected model,
describes the requested file, satisfies arithmetic invariants and, where an
independent method exists, agrees with it:

- CSV/TSV: data rows and ragged rows recounted with Python's ``csv`` module, strictly, in
  the encoding the profile claims;
- XLSX: non-empty rows per sheet recounted with openpyxl in the parent;
- Markdown/text: words recounted from the raw file;
- every document: excerpts and headings re-scanned for unredacted identifiers.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from dataown.domain.models import DocumentProfile, SourceAsset, SourceProfile
from dataown.privacy.classify import unredacted_kinds

csv.field_size_limit(64 * 1024 * 1024)
_WORD = re.compile(r"\w+", re.UNICODE)
_EPS = 1e-6


# Python codecs the worker may report. Anything else is not trusted.
ENCODINGS = ("utf-8", "utf-8-sig", "utf-16", "utf-32", "cp1252", "latin-1")
# Same budget as the sandbox. Over it, duplicate_extra_rows stays unset on purpose.
EXACT_DUPLICATE_MAX_ROWS = 250_000
EXACT_DUPLICATE_MAX_CELLS = 8_000_000


def independent_csv_counts(
    path: Path, fmt: str, encoding: str | None = None, delimiter: str | None = None
) -> tuple[int, int, int]:
    """``(data rows, rows with another field count than the header, header fields)``.

    Counted with Python's csv module in the encoding the profile claims, strictly: a file
    that does not decode as claimed raises ``UnicodeDecodeError``.
    """
    sep = delimiter or ("\t" if fmt == "tsv" else ",")
    with path.open(newline="", encoding=encoding or "utf-8-sig", errors="strict") as handle:
        rows = (row for row in csv.reader(handle, delimiter=sep) if row)
        width = len(next(rows, []))
        records = ragged = 0
        for row in rows:
            records += 1
            ragged += len(row) != width
    return records, ragged, width


def _over_exact_budget(rows: int, columns: int) -> bool:
    return rows > EXACT_DUPLICATE_MAX_ROWS or rows * max(columns, 1) > EXACT_DUPLICATE_MAX_CELLS


def independent_csv_duplicate_extra(
    path: Path, fmt: str, encoding: str | None = None, delimiter: str | None = None
) -> int:
    """Extra copies of a record, counted from the file text and padded to the header width."""
    sep = delimiter or ("\t" if fmt == "tsv" else ",")
    with path.open(newline="", encoding=encoding or "utf-8-sig", errors="strict") as handle:
        rows = (row for row in csv.reader(handle, delimiter=sep) if row)
        width = len(next(rows, []))
        counts: Counter[tuple[str, ...]] = Counter()
        for row in rows:
            counts[tuple((row + [""] * width)[:width])] += 1
    return sum(c - 1 for c in counts.values() if c > 1)


def independent_ndjson_counts(path: Path) -> tuple[int, int]:
    """``(JSON-object lines, other non-blank lines)`` counted with the json module."""
    good = bad = 0
    with path.open("rb") as handle:
        for n, raw in enumerate(handle):
            line = raw.removeprefix(b"\xef\xbb\xbf") if n == 0 else raw
            if not line.strip():
                continue
            try:
                ok = isinstance(json.loads(line), dict)
            except ValueError:
                ok = False
            good, bad = good + ok, bad + (not ok)
    return good, bad


def _ndjson_problems(p: SourceProfile, source_path: Path) -> list[str]:
    good, bad = independent_ndjson_counts(source_path)
    problems = []
    if good != p.row_count:
        problems.append(f"row count {p.row_count} disagrees with independent count {good}")
    if bad != p.skipped_rows:
        problems.append(f"skipped lines {p.skipped_rows} disagree with independent count {bad}")
    return problems


def _csv_problems(p: SourceProfile, source_path: Path) -> list[str]:
    if (p.encoding is not None and p.encoding not in ENCODINGS) or (
        p.delimiter is not None and len(p.delimiter) != 1
    ):
        return [f"unsupported encoding: {p.encoding!r}"]
    try:
        records, ragged, width = independent_csv_counts(
            source_path, p.format, p.encoding, p.delimiter
        )
    except UnicodeDecodeError:
        return [f"file does not decode as {p.encoding}"]
    except csv.Error:
        return ["file is not readable as delimited text"]
    problems: list[str] = []
    if records != p.row_count:
        problems.append(f"row count {p.row_count} disagrees with independent count {records}")
    missing = set(p.decimal_comma) - {c.name for c in p.columns}
    if p.decimal_comma and (p.delimiter != ";" or missing):
        problems.append("decimal-comma columns claimed without a ';' delimiter or column")
    if len(p.columns) == 1 and width > 1:
        problems.append(f"profile has one column but the header has {width} fields")
    if p.ragged_rows and ragged != p.ragged_rows:
        problems.append(f"ragged rows {p.ragged_rows} disagree with independent count {ragged}")
    problems.extend(_duplicate_problems(p, source_path))
    return problems


def independent_sheet_rows(path: Path) -> dict[str, int]:
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True, data_only=True)
    try:
        counts = {}
        for ws in book.worksheets:
            rows = [
                r
                for r in ws.iter_rows(values_only=True)
                if r is not None and not all(v is None or v == "" for v in r)
            ]
            if rows:
                counts[str(ws.title)] = len(rows) - 1
        return counts
    finally:
        book.close()


def _duplicate_problems(p: SourceProfile, source_path: Path) -> list[str]:
    """The duplicate count must fit in the table, and must match a second count on CSV."""
    measured = p.duplicate_extra_rows
    problems: list[str] = []
    cap = max(p.row_count - 1, 0)
    if measured is not None and measured > cap:
        problems.append(f"duplicate rows {measured} exceed {cap}")
    within = p.format in ("csv", "tsv") and not _over_exact_budget(p.row_count, p.total_columns)
    if within and measured is None:
        problems.append("duplicate rows were not measured")
    if within and measured is not None and not p.decimal_comma:
        try:
            got = independent_csv_duplicate_extra(source_path, p.format, p.encoding, p.delimiter)
        except (UnicodeDecodeError, csv.Error):
            return problems
        if got != measured:
            problems.append(f"duplicate rows {measured} disagree with independent count {got}")
    return problems


def _table_problems(p: SourceProfile) -> list[str]:
    problems: list[str] = []
    names = [c.name for c in p.columns]
    if len(names) != len(set(names)):
        problems.append("duplicate column names")
    for c in p.columns:
        non_null = p.row_count - c.null_count
        if c.null_count > p.row_count:
            problems.append(f"{c.name}: nulls exceed rows")
        if c.distinct_approx > max(non_null, 0):
            problems.append(f"{c.name}: distinct exceeds non-null rows")
        if sum(n for _, n in c.top_values) > max(non_null, 0):
            problems.append(f"{c.name}: top-value counts exceed non-null rows")
        if c.sensitive and (
            c.top_values
            or c.histogram
            or c.quantiles
            or c.monthly
            or c.min is not None
            or c.max is not None
        ):
            problems.append(f"{c.name}: sensitive column leaked values")
        if c.histogram and sum(n for _, _, n in c.histogram) != non_null:
            problems.append(f"{c.name}: histogram does not cover every non-null value")
        if c.monthly and sum(n for _, n in c.monthly) > non_null:
            problems.append(f"{c.name}: monthly counts exceed non-null rows")
        if c.outliers is not None and c.outliers > non_null:
            problems.append(f"{c.name}: outliers exceed non-null rows")
        if c.quantiles is not None:
            q1, q2, q3 = c.quantiles
            if not q1 <= q2 + _EPS or not q2 <= q3 + _EPS:
                problems.append(f"{c.name}: quantiles out of order")
    if p.column_count is not None and (p.column_count != len(p.columns) + p.columns_truncated):
        problems.append("column_count does not match profiled plus truncated columns")
    known = set(names)
    for r in p.correlations:
        if r.a not in known or r.b not in known or r.a == r.b:
            problems.append(f"correlation names unknown columns: {r.a}, {r.b}")
    return problems


def check_profile(
    payload: dict[str, Any], asset: SourceAsset, source_path: Path
) -> tuple[SourceProfile | None, list[str]]:
    """Validate the single-table form ``{"profile": ...}`` or a bare profile dict."""
    profiles, problems = check_profiles(
        {"profiles": [payload.get("profile", payload)]}, asset, source_path
    )
    return (profiles[0] if profiles else None), problems


def check_profiles(
    payload: dict[str, Any], asset: SourceAsset, source_path: Path
) -> tuple[list[SourceProfile], list[str]]:
    raw = payload.get("profiles")
    if not isinstance(raw, list) or not raw:
        return [], ["no table found"]
    try:
        profiles = [SourceProfile.model_validate(p) for p in raw]
    except ValidationError as exc:
        return [], [f"schema: {exc.error_count()} error(s)"]
    problems: list[str] = []
    for p in profiles:
        if p.path != asset.path or p.sha256 != asset.sha256:
            problems.append("profile does not describe the requested source")
        problems.extend(_table_problems(p))
    sheets = [p.sheet for p in profiles]
    if len(sheets) != len(set(sheets)):
        problems.append("duplicate sheets")
    fmt = profiles[0].format
    if fmt in ("csv", "tsv"):
        problems.extend(_csv_problems(profiles[0], source_path))
    elif fmt == "ndjson":
        problems.extend(_ndjson_problems(profiles[0], source_path))
    elif fmt == "xlsx":
        expected = independent_sheet_rows(source_path)
        got = {p.sheet or "": p.row_count for p in profiles}
        if got != expected:
            problems.append(f"sheet row counts {got} disagree with independent counts {expected}")
    return ([] if problems else profiles), problems


def check_document(
    payload: dict[str, Any], asset: SourceAsset, source_path: Path
) -> tuple[DocumentProfile | None, list[str]]:
    try:
        doc = DocumentProfile.model_validate(payload.get("document"))
    except ValidationError as exc:
        return None, [f"schema: {exc.error_count()} error(s)"]
    problems: list[str] = []
    if doc.path != asset.path or doc.sha256 != asset.sha256:
        problems.append("profile does not describe the requested source")
    locators = [s.locator for s in doc.sections]
    if len(locators) != len(set(locators)):
        problems.append("duplicate section locators")
    if not doc.sections_truncated and sum(s.words for s in doc.sections) != doc.words:
        problems.append("section words do not add up to the document total")
    for s in doc.sections:
        leaked = unredacted_kinds(s.excerpt + " " + s.heading)
        if leaked:
            problems.append(f"{s.locator}: unredacted {', '.join(leaked)}")
    if doc.format in ("markdown", "text"):
        text = source_path.read_text(encoding="utf-8", errors="replace")
        recount = len(_WORD.findall(text))
        if recount != doc.words:
            problems.append(f"word count {doc.words} disagrees with independent count {recount}")
    return (None if problems else doc), problems
