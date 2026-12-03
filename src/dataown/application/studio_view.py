"""View model for the Studio: everything one screen needs from a committed run.

The browser only renders this. Layout, stage mapping, charts and aliases are
computed here so they are tested in Python and the JavaScript stays small.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from dataown.domain.canonical import MANIFEST_NAME
from dataown.domain.models import (
    DocumentProfile,
    LineageGraph,
    NodeType,
    RunManifest,
    SourceProfile,
)
from dataown.privacy.classify import alias_for, path_reason
from dataown.reporting.charts import chart_for_document, charts_for_table
from dataown.storage.run_store import Annex

COLUMNS = (
    ("Sources", (NodeType.SOURCE_ASSET, NodeType.ERROR)),
    ("Facts", (NodeType.PROFILE,)),
    ("Batches", (NodeType.BATCH_ANALYSIS,)),
    ("Synthesis", (NodeType.SYNTHESIS,)),
    ("Report", (NodeType.REPORT_ROOT, NodeType.PRIOR_REPORT_ROOT)),
)
STAGE = {
    NodeType.SOURCE_ASSET: "source",
    NodeType.ERROR: "err",
    NodeType.PROFILE: "fact",
    NodeType.BATCH_ANALYSIS: "batch",
    NodeType.SYNTHESIS: "synth",
    NodeType.REPORT_ROOT: "root",
    NodeType.PRIOR_REPORT_ROOT: "prior",
}
LANES = ("Discover", "Extract", "Batch", "Synthesize", "Commit", "Actions")
_LANE_OF = {
    "run.started": "Discover",
    "memory.loaded": "Discover",
    "sources.discovered": "Discover",
    "cache.hit": "Extract",
    "extraction.verified": "Extract",
    "extraction.quarantined": "Extract",
    "profile.verified": "Extract",
    "profile.quarantined": "Extract",
    "sandbox.cleaned": "Extract",
    "batches.planned": "Batch",
    "model.call": "Batch",
    "synthesis.done": "Synthesize",
}
MAX_PER_COLUMN = 80
MAX_FRAMES = 2000


def _scalars(attrs: dict[str, Any]) -> dict[str, Any]:
    """Small, flat attributes only: no lists, no nested profiles."""
    out: dict[str, Any] = {}
    for k, v in attrs.items():
        if isinstance(v, str | int | float | bool) or v is None:
            out[k] = v if not isinstance(v, str) else v[:200]
        elif isinstance(v, dict) and all(isinstance(x, str | int | float) for x in v.values()):
            out[k] = {str(a): b for a, b in list(v.items())[:12]}
    return out


def _event_view(ev: dict[str, Any]) -> dict[str, Any]:
    t, d = str(ev.get("type", "")), ev.get("data") or {}
    stage: str | None = None
    src: str | None = None
    if t == "sources.discovered":
        stage = "source"
    elif t in ("extraction.verified", "cache.hit", "profile.verified"):
        stage, src = "fact", d.get("source")
    elif t in ("extraction.quarantined", "profile.quarantined"):
        stage, src = "err", d.get("source")
    elif t == "batches.planned":
        stage = "batch"
    elif t == "synthesis.done":
        stage = "synth"
    elif t == "run.committed":
        stage = "root"
    lane = _LANE_OF.get(t, "Actions" if t.startswith("annex.") else "Commit")
    return {
        "seq": ev.get("seq"),
        "type": t,
        "at": ev.get("at"),
        "lane": lane,
        "stage": stage,
        "src": src,
        "data": _scalars(d),
    }


def _annex_events(run_dir: Path, base_seq: int, first_at: str | None) -> list[dict[str, Any]]:
    out = []
    for i, e in enumerate(Annex(run_dir).entries()):
        data = e.get("data") or {}
        keep = {
            k: data[k]
            for k in ("id", "kind", "proposal_id", "batch_id", "analyst", "decided_by", "reason")
            if k in data
        }
        out.append(
            {
                "seq": base_seq + i,
                "type": f"annex.{e['type']}",
                "at": e.get("at") or first_at,
                "lane": "Actions",
                "stage": None,
                "src": None,
                "data": _scalars(keep),
            }
        )
    return out


def _node_view(n: Any) -> dict[str, Any]:
    attrs = n.attributes
    src: str | None = None
    label = n.label
    if n.type in (NodeType.SOURCE_ASSET, NodeType.PROFILE):
        src = attrs.get("path")
    if n.type is NodeType.ERROR:
        src = attrs.get("path") or n.label.split(": ", 1)[-1]
    if n.type is NodeType.PROFILE:
        label = n.label.replace("Profile of ", "").replace("Document structure of ", "")
    findings: int | None = None
    if n.type is NodeType.BATCH_ANALYSIS:
        findings = len(attrs.get("findings") or [])
        label = f"Batch · {findings} finding(s)"
    if n.type is NodeType.SYNTHESIS:
        label = n.label.replace("level ", "L")
    return {
        "id": n.id,
        "label": label,
        "type": n.type.value,
        "stage": STAGE[n.type],
        "src": src,
        "confidence": n.confidence.value,
        "findings": findings,
        "info": _scalars(attrs),
    }


def _graph_view(graph: LineageGraph) -> dict[str, Any]:
    packets = {n.id for n in graph.nodes if n.type is NodeType.EVIDENCE_PACKET}
    fact_of = {e.source: e.target for e in graph.edges if e.source in packets}
    by_id = {n.id: n for n in graph.nodes}
    edges: set[tuple[str, str]] = set()
    for e in graph.edges:
        s, t = e.source, e.target
        if s in packets:
            continue
        t = fact_of.get(t, t) if t in packets else t
        if s in by_id and t in by_id and t not in packets:
            edges.add((s, t))
    columns: list[dict[str, Any]] = []
    for title, types in COLUMNS:
        ids = sorted(n.id for n in graph.nodes if n.type in types)
        shown = ids[:MAX_PER_COLUMN]
        columns.append(
            {
                "title": title,
                "hidden": len(ids) - len(shown),
                "nodes": [_node_view(by_id[i]) for i in shown],
            }
        )
    visible = {n["id"] for c in columns for n in c["nodes"]}
    return {
        "columns": columns,
        "root_id": graph.root_id,
        "edges": sorted([s, t] for s, t in edges if s in visible and t in visible),
        "nodes_total": len(graph.nodes),
        "packets_folded": len(packets),
    }


def build_run_view(run_dir: Path) -> dict[str, Any]:
    manifest = RunManifest.model_validate_json((run_dir / MANIFEST_NAME).read_bytes())
    graph = LineageGraph.model_validate_json((run_dir / "graph.json").read_bytes())
    findings_path = run_dir / "findings.json"
    findings = (
        json.loads(findings_path.read_text(encoding="utf-8")) if findings_path.is_file() else []
    )
    raw = [
        json.loads(line)
        for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ][:MAX_FRAMES]
    events = [_event_view(e) for e in raw]
    events += _annex_events(run_dir, len(events), events[-1]["at"] if events else None)

    holders: dict[str, list[str]] = {}
    for n in graph.nodes:
        if n.type is NodeType.BATCH_ANALYSIS:
            for f in n.attributes.get("findings") or []:
                holders.setdefault(str(f["id"]), []).append(n.id)

    tables: list[dict[str, Any]] = []
    documents: list[dict[str, Any]] = []
    paths: set[str] = set()
    for n in graph.nodes:
        if n.type is not NodeType.PROFILE:
            continue
        if "sections" in n.attributes:
            doc = DocumentProfile.model_validate(n.attributes)
            paths.add(doc.path)
            chart = chart_for_document(doc)
            documents.append(
                {
                    "path": doc.path,
                    "format": doc.format,
                    "pages": doc.pages,
                    "words": doc.words,
                    "redactions": doc.redactions,
                    "sections": [s.model_dump(mode="json") for s in doc.sections[:60]],
                    "sections_total": len(doc.sections) + doc.sections_truncated,
                    "charts": [chart.html(f"dc-{len(documents)}")] if chart else [],
                }
            )
        elif "columns" in n.attributes:
            t = SourceProfile.model_validate(n.attributes)
            paths.add(t.path)
            tables.append(
                {
                    "path": t.path,
                    "sheet": t.sheet,
                    "format": t.format,
                    "rows": t.row_count,
                    "columns": [c.model_dump(mode="json") for c in t.columns],
                    "correlations": [r.model_dump(mode="json") for r in t.correlations],
                    "charts": [
                        c.html(f"ch-{len(tables)}-{i}") for i, c in enumerate(charts_for_table(t))
                    ],
                }
            )
    tables.sort(key=lambda t: (t["path"], t["sheet"] or ""))
    documents.sort(key=lambda d: d["path"])
    aliases = {p: alias_for(i) for i, p in enumerate(sorted(paths))}
    root_attrs = next((n.attributes for n in graph.nodes if n.id == graph.root_id), {})
    sensitive_names = {a.path: r for a in manifest.sources if (r := path_reason(a.path))}
    quarantined = [
        {"path": n.label.split(": ", 1)[-1], "reason": n.attributes.get("reason", "")}
        for n in graph.nodes
        if n.type is NodeType.ERROR
    ]
    return {
        "run": {
            "run_id": manifest.run_id,
            "command": manifest.command,
            "status": manifest.status.value,
            "created_at": manifest.created_at,
            "report_root": manifest.report_root,
            "source_root": manifest.source_root,
            "sources_unchanged": manifest.sources_unchanged,
            "has_report_html": (run_dir / "report.html").is_file(),
            "producer": manifest.producer,
        },
        "figures": {
            "files": len(manifest.sources),
            "tables": len(tables),
            "documents": len(documents),
            "rows": int(root_attrs.get("rows", 0) or 0),
            "findings": len(findings),
            "quarantined": len(quarantined),
            "warnings": sum(1 for f in findings if f["severity"] >= 2),
        },
        "findings": [{**f, "holders": holders.get(f["id"], [])} for f in findings],
        "graph": _graph_view(graph),
        "events": events,
        "lanes": list(LANES),
        "tables": tables,
        "documents": documents,
        "aliases": aliases,
        "sensitive_names": sensitive_names,
        "quarantined": quarantined,
        "sources": [
            {"path": a.path, "kind": a.kind.value, "format": a.format, "bytes": a.size_bytes}
            for a in manifest.sources
        ],
    }


def summarize_run(run_dir: Path) -> dict[str, Any]:
    """One line per run for the run list. Cheap: reads the manifest and findings only."""
    manifest = RunManifest.model_validate_json((run_dir / MANIFEST_NAME).read_bytes())
    findings_path = run_dir / "findings.json"
    n = len(json.loads(findings_path.read_text(encoding="utf-8"))) if findings_path.is_file() else 0
    return {
        "run_id": manifest.run_id,
        "command": manifest.command,
        "status": manifest.status.value,
        "created_at": manifest.created_at,
        "files": len(manifest.sources),
        "findings": n,
        "report_root": manifest.report_root,
        "has_report_html": (run_dir / "report.html").is_file(),
    }
