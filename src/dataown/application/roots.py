"""Folders an interface may read, and how run ids are resolved inside them.

Shared by the MCP server and the Studio so both refuse paths outside the folders
the owner configured and both accept only well-formed run ids.
"""

from __future__ import annotations

import re
from pathlib import Path

from dataown.domain.canonical import MANIFEST_NAME, REPORT_DIR_NAME

RUN_ID = re.compile(r"\d{8}T\d{6}Z-[0-9a-f]{8}", re.ASCII)


class RootError(ValueError):
    """A path or run id outside the configured roots, or malformed."""


class Roots:
    def __init__(self, roots: list[Path]) -> None:
        if not roots:
            raise ValueError("at least one --root is required")
        self.roots = [r.resolve() for r in roots]

    def path(self, raw: str) -> Path:
        p = Path(raw)
        p = (self.roots[0] / p).resolve() if not p.is_absolute() else p.resolve()
        if not any(p == r or p.is_relative_to(r) for r in self.roots):
            raise RootError(f"{raw!r} is outside the configured roots")
        if not p.exists():
            raise RootError(f"{raw!r} does not exist")
        return p

    def owner(self, path: Path) -> Path:
        """The configured root that contains ``path`` (Report-DataOwn/ is created there)."""
        return next(r for r in self.roots if path == r or path.is_relative_to(r))

    def run(self, run_id: str) -> Path:
        if not RUN_ID.fullmatch(run_id):
            raise RootError("run_id must look like 20261203T083326Z-a8f1f16b")
        for r in self.roots:
            candidate = r / REPORT_DIR_NAME / run_id
            if (candidate / MANIFEST_NAME).is_file():
                return candidate
        raise RootError(f"no committed run {run_id} under the configured roots")

    def all_runs(self) -> list[Path]:
        found: list[Path] = []
        for r in self.roots:
            reports = r / REPORT_DIR_NAME
            if reports.is_dir():
                found += [
                    d
                    for d in reports.iterdir()
                    if RUN_ID.fullmatch(d.name) and (d / MANIFEST_NAME).is_file()
                ]
        return sorted(found, key=lambda d: d.name, reverse=True)
