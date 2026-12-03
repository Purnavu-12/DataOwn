"""Filesystem paths that work past Windows' 260-character limit.

Windows rejects normal paths longer than MAX_PATH unless the machine-wide
``LongPathsEnabled`` setting is on. The extended-length form (``\\\\?\\C:\\...`` or
``\\\\?\\UNC\\server\\share\\...``) bypasses the limit for every API DuckDB and
Python use. DataOwn stores and shows normal paths, and converts them with
``io_path`` at the moment it touches the filesystem. On other systems it is a no-op.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_PREFIX = "\\\\?\\"
_UNC = "\\\\?\\UNC\\"
WINDOWS = sys.platform == "win32"


def io_path(path: Path | str) -> Path:
    """The path to pass to open/stat/walk/DuckDB. Absolute, extended-length on Windows."""
    text = str(path)
    if not WINDOWS:
        return Path(os.path.abspath(text))  # noqa: PTH100 - resolve() follows links
    if text.startswith(_PREFIX):
        return Path(text)
    # Pure string normalization that works at any length; resolve() would follow links
    # and fail on over-long paths.
    absolute = os.path.abspath(text)  # noqa: PTH100
    if absolute.startswith("\\\\"):
        return Path(_UNC + absolute[2:])
    return Path(_PREFIX + absolute)


def display_path(path: Path | str) -> Path:
    """The normal form of an ``io_path``, for manifests, messages and comparisons."""
    text = str(path)
    if text.startswith(_UNC):
        return Path("\\\\" + text[len(_UNC) :])
    if text.startswith(_PREFIX):
        return Path(text[len(_PREFIX) :])
    return Path(text)


def real_inside(path: Path, root: Path) -> bool:
    """True when ``path`` resolves (following links and junctions) inside ``root``."""
    real = display_path(os.path.realpath(io_path(path)))
    base = display_path(os.path.realpath(io_path(root)))
    try:
        return real == base or real.is_relative_to(base)
    except ValueError:
        return False
