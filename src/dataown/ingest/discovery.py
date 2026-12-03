"""Read-only discovery of input files.

Files are opened in binary read mode only, hashed in streaming chunks, and never
modified. Symbolic links, junctions and anything that resolves outside the source
root are skipped, as are DataOwn's own output folders. Paths longer than Windows'
260-character limit are handled through ``ingest.paths.io_path``.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from pathlib import Path

from dataown.domain.canonical import REPORT_DIR_NAME
from dataown.domain.models import SourceAsset, SourceKind
from dataown.ingest.paths import display_path, io_path, real_inside

STRUCTURED_FORMATS = {
    ".csv": "csv",
    ".tsv": "tsv",
    ".json": "json",
    ".ndjson": "ndjson",
    ".jsonl": "ndjson",
    ".parquet": "parquet",
    ".xlsx": "xlsx",
    ".xls": "xls",
}
DOCUMENT_FORMATS = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".md": "markdown",
    ".markdown": "markdown",
    ".txt": "text",
}
SKIPPED_DIR_NAMES = {REPORT_DIR_NAME, ".git", ".hg", ".svn", "__pycache__", "node_modules", ".venv"}
_CHUNK = 1024 * 1024


def classify(path: Path) -> tuple[SourceKind, str]:
    suffix = path.suffix.lower()
    if suffix in STRUCTURED_FORMATS:
        return SourceKind.STRUCTURED, STRUCTURED_FORMATS[suffix]
    if suffix in DOCUMENT_FORMATS:
        return SourceKind.DOCUMENT, DOCUMENT_FORMATS[suffix]
    return SourceKind.UNSUPPORTED, suffix.lstrip(".") or "unknown"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with io_path(path).open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _is_link(path: Path) -> bool:
    junction = getattr(path, "is_junction", None)
    return path.is_symlink() or bool(junction and junction())


def _walk(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        dirnames[:] = sorted(
            d for d in dirnames if d not in SKIPPED_DIR_NAMES and not _is_link(current / d)
        )
        for name in sorted(filenames):
            yield current / name


def discover(source: Path) -> tuple[Path, list[SourceAsset]]:
    """Return the source root (normal form) and one asset per regular file, sorted by path.

    ``source`` may be a single file or a directory.
    """
    long_source = io_path(source)
    if not long_source.exists():
        raise FileNotFoundError(f"{source} does not exist")
    if long_source.is_file():
        long_root, candidates = long_source.parent, [long_source]
    else:
        long_root, candidates = long_source, list(_walk(long_source))

    assets: list[SourceAsset] = []
    for path in candidates:
        if _is_link(path) or not path.is_file():
            continue
        if not real_inside(path, long_root):
            continue
        rel = path.relative_to(long_root).as_posix()
        kind, fmt = classify(path)
        try:
            size = path.stat().st_size
            digest = sha256_file(path)
        except OSError as exc:
            assets.append(
                SourceAsset(path=rel, kind=kind, format=fmt, size_bytes=0, error=type(exc).__name__)
            )
            continue
        assets.append(SourceAsset(path=rel, kind=kind, format=fmt, size_bytes=size, sha256=digest))
    assets.sort(key=lambda a: a.path)
    return display_path(long_root), assets
