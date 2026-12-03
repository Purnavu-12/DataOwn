"""``inspect`` use case: inventory sources into one committed run generation.

Commit order (see design-notes/0002-run-generation.md):

1. create a unique run directory;
2. discover and hash sources read-only;
3. write graph and report;
4. re-hash sources;
5. write the manifest last.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from dataown import __version__
from dataown.domain.canonical import MANIFEST_NAME
from dataown.domain.models import RunManifest, RunStatus, SourceAsset
from dataown.ingest.discovery import discover, sha256_file
from dataown.lineage.graph import build_inventory_graph, compute_root, validate_graph
from dataown.reporting.markdown import render_inventory_report
from dataown.storage.run_store import RunStore, utc_now_iso


@dataclass(frozen=True)
class InspectResult:
    run_dir: Path
    run_id: str
    report_root: str
    assets: list[SourceAsset]
    sources_unchanged: bool


def rehash_unchanged(root: Path, assets: list[SourceAsset]) -> list[str]:
    """Return the relative paths whose content no longer matches the recorded hash."""
    changed: list[str] = []
    for a in assets:
        if a.sha256 is None:
            continue
        path = root / a.path
        try:
            if sha256_file(path) != a.sha256:
                changed.append(a.path)
        except OSError:
            changed.append(a.path)
    return changed


def inspect_sources(source: Path, *, output_root: Path | None = None) -> InspectResult:
    source_root, assets = discover(source)
    store = RunStore.create(output_root if output_root is not None else Path.cwd())
    created_at = utc_now_iso()
    store.append_event("run.started", command="inspect", producer=f"dataown/{__version__}")
    store.append_event(
        "sources.discovered",
        files=len(assets),
        errors=sum(1 for a in assets if a.error),
    )

    graph = build_inventory_graph(assets)
    problems = validate_graph(graph)
    if problems:
        raise AssertionError(f"inventory graph violates invariants: {problems}")
    report_root = compute_root(graph.nodes, graph.edges)
    store.write_json("graph.json", graph.model_dump(mode="json"))
    store.append_event("graph.written", nodes=len(graph.nodes), edges=len(graph.edges))
    store.write_text(
        "REPORT.md",
        render_inventory_report(
            run_id=store.run_id, report_root=report_root, assets=assets, graph=graph
        ),
    )
    store.append_event("report.written", artifact="REPORT.md")

    changed = rehash_unchanged(source_root, assets)
    store.append_event("sources.verified", unchanged=not changed, changed=changed)

    manifest = RunManifest(
        producer=f"dataown/{__version__}",
        run_id=store.run_id,
        created_at=created_at,
        command="inspect",
        source_root=str(source_root),
        status=RunStatus.FAILED if changed else RunStatus.COMPLETE,
        report_root=report_root,
        artifacts={"graph": "graph.json", "report": "REPORT.md", "events": "events.jsonl"},
        sources=tuple(assets),
        sources_unchanged=not changed,
    )
    store.append_event("run.committed", status=manifest.status.value, report_root=report_root)
    store.write_json(MANIFEST_NAME, manifest.model_dump(mode="json"))
    return InspectResult(
        run_dir=store.run_dir,
        run_id=store.run_id,
        report_root=report_root,
        assets=assets,
        sources_unchanged=not changed,
    )
