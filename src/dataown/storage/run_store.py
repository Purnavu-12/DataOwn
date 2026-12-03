"""The only module allowed to write DataOwn artifacts.

``GuardedDir`` refuses any write that resolves outside its base directory and
writes atomically (temporary file in the same folder, then replace). Three
stores build on it, all under ``Report-DataOwn/``:

- ``RunStore``: a new, uniquely named run. The manifest is written last.
- ``Annex``: an append-only, hash-chained log inside an existing run, for things
  that happen after commit (external analyses, proposals, approvals). It never
  touches committed artifacts.
- ``memory.MemoryStore``: cross-run memory in ``Report-DataOwn/memory/``.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dataown.domain.canonical import REPORT_DIR_NAME, canonical_json


class ContainmentError(PermissionError):
    """Raised when a write would land outside its permitted directory."""


def new_run_id(now: datetime | None = None) -> str:
    """``<UTC timestamp>-<random>``: sortable, unique, and valid on Windows (no colons)."""
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    return f"{moment:%Y%m%dT%H%M%S}Z-{secrets.token_hex(4)}"


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class GuardedDir:
    """Writes confined to one directory, with an optional allowlist of top-level names."""

    def __init__(self, base: Path, *, writable_prefixes: tuple[str, ...] | None = None) -> None:
        self.base = base.resolve()
        self._prefixes = writable_prefixes

    def resolve_inside(self, relative: str) -> Path:
        """Resolve ``relative`` and prove it stays strictly inside the base directory."""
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
        if self._prefixes is not None and segments[0] not in self._prefixes:
            raise ContainmentError(f"{segments[0]!r} is not writable here")
        target = (self.base / candidate).resolve()
        if target == self.base or not target.is_relative_to(self.base):
            raise ContainmentError(f"write escapes {self.base.name}: {relative!r}")
        return target

    def write_bytes(self, relative: str, data: bytes, *, exclusive: bool = False) -> Path:
        target = self.resolve_inside(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        if exclusive and target.exists():
            raise FileExistsError(f"refusing to overwrite {relative}")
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

    def write_json(self, relative: str, value: Any, *, exclusive: bool = False) -> Path:
        data = json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return self.write_bytes(relative, data, exclusive=exclusive)

    def append_line(self, relative: str, record: dict[str, Any]) -> None:
        target = self.resolve_inside(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("ab") as handle:
            handle.write(canonical_json(record) + b"\n")


class RunStore(GuardedDir):
    """A freshly created, uniquely named run directory."""

    def __init__(self, run_dir: Path, run_id: str) -> None:
        super().__init__(run_dir)
        self.run_dir = self.base
        self.run_id = run_id
        self._event_seq = 0

    @classmethod
    def create(cls, output_root: Path) -> RunStore:
        reports = reports_dir(output_root)
        reports.mkdir(parents=True, exist_ok=True)
        for _ in range(8):
            run_id = new_run_id()
            run_dir = reports / run_id
            try:
                run_dir.mkdir()  # exclusive: never reuse or overwrite an existing run
            except FileExistsError:
                continue
            return cls(run_dir, run_id)
        raise FileExistsError(f"could not allocate a unique run directory under {reports}")

    def remove_scratch(self, name: str) -> None:
        """Delete a scratch folder of this run (sandbox spill, sheet exports)."""
        import shutil

        target = self.resolve_inside(name)
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)

    def append_event(self, event_type: str, **data: Any) -> None:
        """Append one event line to ``events.jsonl``. Events are never rewritten."""
        record = {"seq": self._event_seq, "at": utc_now_iso(), "type": event_type, "data": data}
        self.append_line("events.jsonl", record)
        self._event_seq += 1


def reports_dir(output_root: Path) -> Path:
    return output_root.resolve() / REPORT_DIR_NAME


ANNEX_CHAIN = "annex/chain.jsonl"
_GENESIS = "0" * 64


class Annex(GuardedDir):
    """Append-only, hash-chained log for an already committed run."""

    def __init__(self, run_dir: Path) -> None:
        super().__init__(run_dir, writable_prefixes=("annex",))

    def entries(self) -> list[dict[str, Any]]:
        path = self.base / ANNEX_CHAIN
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]

    def append(self, entry_type: str, data: dict[str, Any]) -> dict[str, Any]:
        existing = self.entries()
        prev = existing[-1]["hash"] if existing else _GENESIS
        body = {
            "seq": len(existing),
            "at": utc_now_iso(),
            "type": entry_type,
            "data": data,
            "prev": prev,
        }
        record = {**body, "hash": sha256_bytes(canonical_json(body))}
        self.append_line(ANNEX_CHAIN, record)
        return record

    def chain_problems(self) -> list[str]:
        prev = _GENESIS
        for i, record in enumerate(self.entries()):
            body = {k: record.get(k) for k in ("seq", "at", "type", "data", "prev")}
            if record.get("seq") != i or record.get("prev") != prev:
                return [f"annex entry {i} is out of order or unlinked"]
            if sha256_bytes(canonical_json(body)) != record.get("hash"):
                return [f"annex entry {i} was modified"]
            prev = record["hash"]
        return []
