"""Cross-run memory in ``Report-DataOwn/memory/`` (see design-notes/0004, section 03).

- ``runs.jsonl``: one line per committed run, used to find the previous run on
  the same source folder, so the next report shows what changed and cites it.
- ``profile-cache/``: verified profiles keyed by content hash, profiler and
  privacy policy. Unchanged files skip the sandbox on the next run.
- ``decisions.jsonl``: human decisions on proposals, so a rejected proposal is
  not put to the human again.

Every entry is self-hashed. A corrupt or edited entry is ignored, never trusted.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from dataown.domain.canonical import canonical_json
from dataown.domain.models import DocumentProfile, SourceProfile
from dataown.storage.run_store import GuardedDir, reports_dir, sha256_bytes, utc_now_iso

MEMORY_DIR = "memory"


def source_key(source_root: Path) -> str:
    """Stable id for a source folder (case-insensitive on Windows)."""
    text = str(source_root.resolve())
    if Path("A").resolve() == Path("a").resolve():
        text = text.lower()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _seal(record: dict[str, Any]) -> dict[str, Any]:
    return {**record, "hash": sha256_bytes(canonical_json(record))}


def _unseal(record: dict[str, Any]) -> dict[str, Any] | None:
    body = {k: v for k, v in record.items() if k != "hash"}
    return body if sha256_bytes(canonical_json(body)) == record.get("hash") else None


class MemoryStore(GuardedDir):
    def __init__(self, output_root: Path) -> None:
        super().__init__(reports_dir(output_root) / MEMORY_DIR)
        self.base.mkdir(parents=True, exist_ok=True)

    def _lines(self, name: str) -> list[dict[str, Any]]:
        path = self.base / name
        if not path.is_file():
            return []
        out = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                body = _unseal(json.loads(line))
            except json.JSONDecodeError:
                continue
            if body is not None:
                out.append(body)
        return out

    # runs -------------------------------------------------------------------
    def record_run(
        self,
        *,
        source_root: Path,
        run_id: str,
        report_root: str,
        sources: dict[str, str],
        status: str,
    ) -> None:
        self.append_line(
            "runs.jsonl",
            _seal(
                {
                    "at": utc_now_iso(),
                    "source_key": source_key(source_root),
                    "run_id": run_id,
                    "report_root": report_root,
                    "sources": sources,
                    "status": status,
                }
            ),
        )

    def last_run(self, source_root: Path) -> dict[str, Any] | None:
        key = source_key(source_root)
        matches = [
            r
            for r in self._lines("runs.jsonl")
            if r.get("source_key") == key and r.get("status") in ("complete", "partial")
        ]
        return matches[-1] if matches else None

    # extraction cache -------------------------------------------------------
    @staticmethod
    def _cache_name(sha256: str, profiler: str, policy: str) -> str:
        return f"profile-cache/{sha256}-{profiler}-{policy}.json"

    def cached_extraction(
        self, sha256: str, path: str, profiler: str, policy: str
    ) -> list[SourceProfile] | DocumentProfile | None:
        """Verified tables or document for this exact content, re-labelled with ``path``."""
        file = self.base / self._cache_name(sha256, profiler, policy)
        if not file.is_file():
            return None
        try:
            body = _unseal(json.loads(file.read_text(encoding="utf-8")))
            if body is None:
                return None
            if "document" in body:
                doc = DocumentProfile.model_validate(body["document"])
                return doc.model_copy(update={"path": path}) if doc.sha256 == sha256 else None
            tables = [SourceProfile.model_validate(t) for t in body["profiles"]]
        except (json.JSONDecodeError, KeyError, ValueError, TypeError):
            return None
        if not tables or any(t.sha256 != sha256 for t in tables):
            return None
        return [t.model_copy(update={"path": path}) for t in tables]

    def store_extraction(
        self, result: list[SourceProfile] | DocumentProfile, profiler: str, policy: str
    ) -> None:
        body: dict[str, Any]
        if isinstance(result, DocumentProfile):
            sha, body = result.sha256, {"document": result.model_dump(mode="json")}
        else:
            sha, body = result[0].sha256, {"profiles": [t.model_dump(mode="json") for t in result]}
        self.write_json(self._cache_name(sha, profiler, policy), _seal(body))

    # decisions --------------------------------------------------------------
    def record_decision(
        self, *, fingerprint: str, proposal_id: str, decision: str, run_id: str
    ) -> None:
        self.append_line(
            "decisions.jsonl",
            _seal(
                {
                    "at": utc_now_iso(),
                    "fingerprint": fingerprint,
                    "proposal_id": proposal_id,
                    "decision": decision,
                    "run_id": run_id,
                }
            ),
        )

    def decision_for(self, fingerprint: str) -> str | None:
        matches = [
            d["decision"]
            for d in self._lines("decisions.jsonl")
            if d.get("fingerprint") == fingerprint
        ]
        return matches[-1] if matches else None
