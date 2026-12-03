"""Read-only discovery of input files.

Files are opened in binary read mode only, hashed in streaming chunks, and never
modified. Symbolic links and anything that resolves outside the source root are
skipped, as are DataOwn's own output folders.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from pathlib import Path

from dataown.domain.canonical import REPORT_DIR_NAME
from dataown.domain.models import SourceAsset, SourceKind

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
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _walk(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        dirnames[:] = sorted(
            d for d in dirnames if d not in SKIPPED_DIR_NAMES and not (current / d).is_symlink()
        )
        for name in sorted(filenames):
            yield current / name


def discover(source: Path) -> tuple[Path, list[SourceAsset]]:
    """Return the resolved source root and one asset per regular file, sorted by path.

    ``source`` may be a single file or a directory.
    """
    resolved = source.resolve(strict=True)
    if resolved.is_file():
        root, candidates = resolved.parent, [resolved]
    else:
        root, candidates = resolved, list(_walk(resolved))

    assets: list[SourceAsset] = []
    for path in candidates:
        if path.is_symlink() or not path.is_file():
            continue
        if not path.resolve().is_relative_to(root):
            continue
        rel = path.relative_to(root).as_posix()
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
    return root, assets
