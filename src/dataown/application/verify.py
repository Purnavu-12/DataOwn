"""``verify`` use case: prove a run is intact and its sources are unchanged.

Verification is read-only. It recomputes the report root from ``graph.json``,
checks graph invariants, and re-hashes every recorded source.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from dataown.application.inspect import rehash_unchanged
from dataown.domain.canonical import MANIFEST_NAME
from dataown.domain.models import LineageGraph, RunManifest, RunStatus
from dataown.lineage.graph import compute_root, validate_graph
from dataown.storage.run_store import Annex


@dataclass
class VerifyReport:
    run_dir: Path
    report_root: str | None = None
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def verify_run(run_dir: Path) -> VerifyReport:
    report = VerifyReport(run_dir=run_dir)
    manifest_path = run_dir / MANIFEST_NAME
    if not manifest_path.is_file():
        report.problems.append("manifest missing: run was never committed")
        return report
    try:
        manifest = RunManifest.model_validate_json(manifest_path.read_bytes())
    except ValueError as exc:
        report.problems.append(f"manifest invalid: {exc.__class__.__name__}")
        return report

    report.report_root = manifest.report_root
    if manifest.status not in (RunStatus.COMPLETE, RunStatus.PARTIAL):
        report.problems.append(
            f"manifest status is {manifest.status.value}, not complete or partial"
        )

    graph_path = run_dir / manifest.artifacts.get("graph", "graph.json")
    try:
        graph = LineageGraph.model_validate(json.loads(graph_path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        report.problems.append(f"graph unreadable: {exc.__class__.__name__}")
        return report

    report.problems.extend(f"graph invariant: {p}" for p in validate_graph(graph))
    recomputed = compute_root(graph.nodes, graph.edges)
    if recomputed != manifest.report_root:
        report.problems.append(
            f"report root mismatch: manifest {manifest.report_root[:12]}...,"
            f" recomputed {recomputed[:12]}..."
        )

    report.problems.extend(Annex(run_dir).chain_problems())
    changed = rehash_unchanged(Path(manifest.source_root), list(manifest.sources))
    report.problems.extend(f"source changed or missing: {p}" for p in changed)
    return report
