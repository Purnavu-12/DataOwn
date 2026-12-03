"""The only module allowed to write run artifacts.

Every write resolves its target and refuses anything outside the run directory.
Artifacts are written atomically (temporary file in the same directory, then
``os.replace``) and the manifest is written last, so a crash never leaves a run
that claims to be complete.
"""

from __future__ import annotations

import json
import os
import secrets
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dataown.domain.canonical import REPORT_DIR_NAME, canonical_json


class ContainmentError(PermissionError):
    """Raised when a write would land outside the run directory."""


def new_run_id(now: datetime | None = None) -> str:
    """``<UTC timestamp>-<random>``: sortable, unique, and valid on Windows (no colons)."""
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    return f"{moment:%Y%m%dT%H%M%S}Z-{secrets.token_hex(4)}"


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class RunStore:
    """A freshly created, uniquely named run directory and guarded writes into it."""

    def __init__(self, run_dir: Path, run_id: str) -> None:
        self.run_dir = run_dir
        self.run_id = run_id
        self._event_seq = 0

    @classmethod
    def create(cls, output_root: Path) -> RunStore:
        reports = output_root.resolve() / REPORT_DIR_NAME
        reports.mkdir(parents=True, exist_ok=True)
        for _ in range(8):
            run_id = new_run_id()
            run_dir = reports / run_id
            try:
                run_dir.mkdir()  # exclusive: never reuse or overwrite an existing run
            except FileExistsError:
                continue
            return cls(run_dir.resolve(), run_id)
        raise FileExistsError(f"could not allocate a unique run directory under {reports}")

    def resolve_inside(self, relative: str) -> Path:
        """Resolve ``relative`` and prove it stays inside the run directory."""
        # Artifact names are DataOwn's own, so the rule is a strict, platform-independent
        # allowlist: forward-slash segments only, no drive, colon, backslash, "." or "..".
        segments = relative.split("/")
        if (
            not relative
            or "\\" in relative
            or ":" in relative
            or "\x00" in relative
            or any(s in ("", ".", "..") for s in segments)
        ):
            raise ContainmentError(f"invalid artifact path: {relative!r}")
        candidate = Path(*segments)
        if candidate.is_absolute() or candidate.drive or candidate.anchor:
            raise ContainmentError(f"absolute paths are not allowed: {relative!r}")
        target = (self.run_dir / candidate).resolve()
        if target == self.run_dir or not target.is_relative_to(self.run_dir):
            raise ContainmentError(f"write escapes the run directory: {relative!r}")
        return target

    def write_bytes(self, relative: str, data: bytes) -> Path:
        target = self.resolve_inside(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=".tmp-", suffix=target.suffix)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            Path(tmp_name).replace(target)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise
        return target

    def write_text(self, relative: str, text: str) -> Path:
        return self.write_bytes(relative, text.encode("utf-8"))

    def write_json(self, relative: str, value: Any) -> Path:
        return self.write_bytes(
            relative, json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False).encode()
        )

    def append_event(self, event_type: str, **data: Any) -> None:
        """Append one event line to ``events.jsonl``. Events are never rewritten."""
        target = self.resolve_inside("events.jsonl")
        record = {"seq": self._event_seq, "at": utc_now_iso(), "type": event_type, "data": data}
        with target.open("ab") as handle:
            handle.write(canonical_json(record) + b"\n")
        self._event_seq += 1
