"""``analyze`` use case: extract, verify, batch, analyze and synthesize into one run.

Flow (design-notes/0004, 0005):

1. inventory sources read-only;
2. reuse verified extractions from memory for unchanged files; send the rest to
   sandboxed extraction sub-agents, several files per process, processes in parallel;
3. check each result before using it; quarantine failures; delete sandbox scratch;
4. build model-safe evidence packets and partition them into batches of 5 or 10;
5. analyze each batch (deterministic, plus an optional local model), then
   synthesize upward to one root;
6. commit graph, findings, batches, REPORT.md and report.html, manifest last;
7. record the run and new extractions in memory.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dataown import __version__
from dataown.analytics.verify_profile import check_document, check_profiles
from dataown.application.inspect import rehash_unchanged
from dataown.domain.canonical import MANIFEST_NAME
from dataown.domain.models import (
    Confidence,
    DocumentProfile,
    EdgeType,
    Finding,
    GraphEdge,
    GraphNode,
    LineageGraph,
    NodeType,
    RunManifest,
    RunStatus,
    SourceAsset,
    SourceProfile,
)
from dataown.ingest.discovery import discover
from dataown.ingest.paths import io_path
from dataown.lineage.graph import asset_node, compute_root, validate_graph
from dataown.pipeline.analyst import ANALYST, analyze_batch, compact_findings
from dataown.pipeline.local_model import OllamaAnalyst
from dataown.pipeline.packets import Batch, Packet, document_packets, packets_for, partition
from dataown.pipeline.synthesis import Level, synthesize, totals_for
from dataown.privacy.classify import POLICY_VERSION, alias_for, path_reason
from dataown.reporting.html import render_html
from dataown.reporting.markdown import render_analysis_report
from dataown.sandbox.runner import run_jobs
from dataown.sandbox.worker import DOC_PROFILER, DOCUMENT_FORMATS, PROFILER, TABLE_FORMATS
from dataown.storage.memory import MemoryStore
from dataown.storage.run_store import RunStore, utc_now_iso

ProgressFn = Callable[[str], None]
FILES_PER_PROCESS = 8
EXTRACTABLE = (*TABLE_FORMATS, "xls", *DOCUMENT_FORMATS)


def friendly_error(error: str, fmt: str) -> str:
    """Readable reason for a sandbox failure; unknown worker errors name the format and type."""
    if error in FRIENDLY_ERRORS:
        return FRIENDLY_ERRORS[error]
    prefix = "worker error: "
    if error.startswith(prefix):
        return f"could not read {fmt}: {error[len(prefix) :]}"
    return error


FRIENDLY_ERRORS = {
    "worker error: UnsupportedFormat": "legacy .xls is not supported; save it as .xlsx",
    "worker error: UnsupportedEncoding": "text encoding not supported (UTF-16 needs a BOM)",
    "worker error: PermissionError": "file is encrypted or not readable",
    "worker error: InvalidInputException": "file is corrupt or not in the format its name says",
    "worker error: IOException": "file is corrupt or not in the format its name says",
    "worker error: BadZipFile": "file is corrupt or not in the format its name says",
    "worker error: PdfReadError": "PDF is corrupt or unreadable",
    "worker error: PdfStreamError": "PDF is corrupt or unreadable",
    "worker error: OleContainer": "encrypted or legacy Office file",
    "worker error: OutOfMemoryException": "file needs more memory than --memory-limit allows",
}


@dataclass(frozen=True)
class AnalyzeResult:
    run_dir: Path
    run_id: str
    report_root: str
    status: str
    assets: list[SourceAsset]
    findings: list[Finding]
    batches: int
    quarantined: list[str]
    cache_hits: int
    prior_root: str | None
    model_note: str | None = None
    analyzed: int = 0  # files that were extracted and verified
    quarantine_reasons: dict[str, str] = field(default_factory=dict)


Extraction = list[SourceProfile] | DocumentProfile


def _node(id_: str, type_: NodeType, label: str, conf: Confidence, **attrs: object) -> GraphNode:
    return GraphNode(id=id_, type=type_, label=label, confidence=conf, attributes=attrs)


def _profiler_for(fmt: str) -> str:
    return DOC_PROFILER if fmt in DOCUMENT_FORMATS else PROFILER


def _table_key(profile: SourceProfile) -> str:
    return f"{profile.path}#{profile.sheet}" if profile.sheet is not None else profile.path


def analyze_sources(
    source: Path,
    *,
    output_root: Path | None = None,
    fan_in: int = 5,
    memory_limit: str = "512MB",
    workers: int | None = None,
    timeout_s: float = 120.0,
    use_memory: bool = True,
    analyst: str | None = None,
    show_paths: bool = False,
    progress: ProgressFn | None = None,
) -> AnalyzeResult:
    say = progress or (lambda _m: None)
    model = (
        OllamaAnalyst(analyst.split(":", 1)[1])
        if analyst and analyst.startswith("ollama:")
        else None
    )
    if analyst and model is None:
        raise ValueError("analyst must be ollama:<model>")
    out_root = output_root if output_root is not None else Path.cwd()
    source_root, assets = discover(source)
    store = RunStore.create(out_root)
    memory = MemoryStore(out_root)
    created_at = utc_now_iso()
    store.append_event(
        "run.started",
        command="analyze",
        producer=f"dataown/{__version__}",
        fan_in=fan_in,
        analyst=model.name if model else ANALYST,
    )
    prior = memory.last_run(source_root) if use_memory else None
    store.append_event("memory.loaded", prior_run=prior["run_id"] if prior else None)

    candidates = [a for a in assets if a.sha256 and a.format in EXTRACTABLE]
    store.append_event("sources.discovered", files=len(assets), extractable=len(candidates))
    say(f"discovered {len(assets)} file(s), {len(candidates)} extractable")

    # 2-3. extraction sub-agents with result checks -------------------------------------
    extracted: dict[str, Extraction] = {}
    quarantined: dict[str, str] = {}
    cache_hits = 0
    todo: list[SourceAsset] = []
    for a in candidates:
        cached = (
            memory.cached_extraction(
                a.sha256 or "", a.path, _profiler_for(a.format), POLICY_VERSION
            )
            if use_memory
            else None
        )
        if cached is not None:
            extracted[a.path] = cached
            cache_hits += 1
            store.append_event("cache.hit", source=a.path)
        else:
            todo.append(a)

    groups = [todo[i : i + FILES_PER_PROCESS] for i in range(0, len(todo), FILES_PER_PROCESS)]
    group_jobs: list[tuple[list[SourceAsset], list[dict[str, Any]], Path]] = []
    for g, group in enumerate(groups):
        workdir = store.resolve_inside(f"sandbox/g{g}")
        workdir.mkdir(parents=True, exist_ok=True)
        jobs = []
        for j, a in enumerate(group):
            spill = workdir / f"j{j}"
            spill.mkdir(exist_ok=True)
            jobs.append(
                {
                    "path": str(io_path(source_root / a.path)),
                    "rel_path": a.path,
                    "format": a.format,
                    "sha256": a.sha256,
                    "spill_dir": spill.as_posix(),
                    "memory_limit": memory_limit,
                    "threads": 2,
                }
            )
        group_jobs.append((group, jobs, workdir))

    def run_group(
        item: tuple[list[SourceAsset], list[dict[str, Any]], Path],
    ) -> list[tuple[SourceAsset, Extraction | None, str | None]]:
        group, jobs, workdir = item
        outcomes = run_jobs(jobs, workdir=workdir, timeout_s=timeout_s * len(jobs))
        results: list[tuple[SourceAsset, Extraction | None, str | None]] = []
        for a, outcome in zip(group, outcomes, strict=True):
            if not outcome.ok or outcome.payload is None:
                err = outcome.error or "sandbox failed"
                results.append((a, None, friendly_error(err, a.format)))
                continue
            path = io_path(source_root / a.path)
            result: Extraction | None
            if a.format in DOCUMENT_FORMATS:
                result, problems = check_document(outcome.payload, a, path)
            else:
                tables, problems = check_profiles(outcome.payload, a, path)
                result = tables or None
            results.append((a, result, "; ".join(problems) if problems else None))
        return results

    pool = max(1, min(workers or min(4, os.cpu_count() or 1), len(group_jobs) or 1))
    with ThreadPoolExecutor(max_workers=pool) as ex:
        for batch_results in ex.map(run_group, group_jobs):
            for a, result, err in batch_results:
                if result is not None and err is None:
                    extracted[a.path] = result
                    store.append_event("extraction.verified", source=a.path)
                    if use_memory:
                        memory.store_extraction(result, _profiler_for(a.format), POLICY_VERSION)
                else:
                    quarantined[a.path] = err or "unknown"
                    store.append_event("extraction.quarantined", source=a.path, reason=err)
    store.remove_scratch("sandbox")  # spill files and sheet exports hold data copies
    store.append_event("sandbox.cleaned")
    say(
        f"extracted {len(extracted)} source(s) ({cache_hits} from memory),"
        f" {len(quarantined)} quarantined"
    )

    # 4. evidence packets and batches -----------------------------------------------------
    order = sorted(extracted)
    aliases = {path: alias_for(i) for i, path in enumerate(order)}
    tables: dict[str, SourceProfile] = {}
    documents: dict[str, DocumentProfile] = {}
    packets: list[Packet] = []
    for path in order:
        result = extracted[path]
        if isinstance(result, DocumentProfile):
            documents[path] = result
            packets += document_packets(result, aliases[path])
            continue
        for i, table in enumerate(result):
            key = _table_key(table)
            tables[key] = table
            label = aliases[path] if table.sheet is None else f"{aliases[path]}/sheet-{i + 1}"
            packets += packets_for(table, label, key)
    batches = partition(packets, fan_in)
    store.append_event(
        "batches.planned",
        packets=len(packets),
        batches=len(batches),
        oversize=sum(1 for b in batches if b.oversize),
    )

    # 5. analyze and synthesize -------------------------------------------------------------
    rows_by_source = {k: t.row_count for k, t in tables.items()} | {k: 0 for k in documents}
    leaves: list[Level] = []
    model_note: str | None = None
    model_calls = 0
    analyzed: list[tuple[Batch, list[Finding]]] = []
    for i, b in enumerate(batches):
        found = analyze_batch(b)
        if model is not None and model_note is None:
            extra, record = model.analyze(b)
            model_calls += 1
            store.append_event(
                "model.call",
                batch=b.id,
                analyst=model.name,
                prompt_sha256=record.prompt_sha256,
                response_sha256=record.response_sha256,
                accepted=record.accepted,
                rejected=record.rejected,
                error=record.error,
            )
            if record.error == "ModelUnavailable":
                # Circuit breaker: a dead endpoint must not cost one timeout per batch.
                store.append_event(
                    "model.unavailable",
                    analyst=model.name,
                    batch=b.id,
                    reason=record.reason,
                    calls_made=model_calls,
                    batches_skipped=len(batches) - i - 1,
                )
                model_note = (
                    f"Local model {model.name} became unavailable ({record.reason}) after"
                    f" {i} batch(es); the rest were analyzed deterministically only."
                    if i
                    else f"Local model {model.name} was unavailable ({record.reason});"
                    " the analysis is deterministic-only."
                )
                say(model_note)
            seen = {f.id for f in found}
            found += [f for f in extra if f.id not in seen]
        analyzed.append((b, found))
    compacted, folded_evidence = compact_findings(analyzed)
    for (b, _), found, more in zip(analyzed, compacted, folded_evidence, strict=True):
        ordered = tuple(sorted(found, key=lambda f: (-f.severity, f.claim)))
        srcs = frozenset(p.source_path for p in b.packets)
        leaves.append(
            Level(
                b.id,
                (*(p.id for p in b.packets), *more),
                srcs,
                ordered,
                0,
                totals_for(srcs, rows_by_source, ordered),
            )
        )
    synth, problems = synthesize(leaves, fan_in, rows_by_source)
    top = synth[-1] if synth else (leaves[0] if leaves else None)
    findings = list(top.findings) if top else []
    store.append_event(
        "synthesis.done",
        levels=len({s.depth for s in synth}),
        findings=len(findings),
        problems=problems,
    )

    graph = _build_graph(
        assets,
        tables,
        documents,
        quarantined,
        batches,
        leaves,
        synth,
        top,
        prior,
        model.name if model else ANALYST,
    )
    graph_problems = validate_graph(graph)
    if graph_problems or problems:
        raise AssertionError(f"analysis graph invalid: {graph_problems + problems}")
    report_root = compute_root(graph.nodes, graph.edges)

    # 6. commit -------------------------------------------------------------------------------
    store.write_json("graph.json", graph.model_dump(mode="json"))
    store.write_json("findings.json", [f.model_dump(mode="json") for f in findings])
    for b in batches:
        store.write_json(
            f"batches/{b.id.replace(':', '-')}.json",
            {
                "batch_id": b.id,
                "oversize": b.oversize,
                "tokens": b.tokens,
                "packets": [{"id": p.id, **p.payload} for p in b.packets],
            },
        )
    changes = _changes_since(prior, assets)
    sensitive_names = {a.path: r for a in assets if (r := path_reason(a.path))}
    totals = top.totals if top else {}
    store.write_text(
        "REPORT.md",
        render_analysis_report(
            run_id=store.run_id,
            report_root=report_root,
            assets=assets,
            tables=tables,
            documents=documents,
            aliases=aliases,
            quarantined=quarantined,
            findings=findings,
            batches=len(batches),
            fan_in=fan_in,
            cache_hits=cache_hits,
            prior=prior,
            changes=changes,
            totals=totals,
            sensitive_names=sensitive_names,
            model_note=model_note,
        ),
    )
    store.append_event("artifacts.written", batches=len(batches), findings=len(findings))

    changed = rehash_unchanged(source_root, assets)
    if changed:
        status = RunStatus.FAILED
    else:  # invariant 7: lost coverage is never reported as a clean run
        status = RunStatus.PARTIAL if quarantined else RunStatus.COMPLETE
    store.append_event("sources.verified", unchanged=not changed, changed=changed)
    store.append_event("run.committed", status=status.value, report_root=report_root)
    # report.html is rendered from the final event log so its timeline is complete.
    store.write_text(
        "report.html",
        render_html(
            run_id=store.run_id,
            report_root=report_root,
            created_at=created_at,
            assets=assets,
            tables=tables,
            documents=documents,
            aliases=aliases,
            quarantined=quarantined,
            findings=findings,
            graph=graph,
            events=_events(store.run_dir),
            totals=totals,
            prior=prior,
            changes=changes,
            fan_in=fan_in,
            show_paths=show_paths,
            sensitive_names=sensitive_names,
            sources_unchanged=not changed,
        ),
    )
    manifest = RunManifest(
        producer=f"dataown/{__version__}",
        run_id=store.run_id,
        created_at=created_at,
        command="analyze",
        source_root=str(source_root),
        status=status,
        report_root=report_root,
        artifacts={
            "graph": "graph.json",
            "report": "REPORT.md",
            "events": "events.jsonl",
            "findings": "findings.json",
            "batches": "batches/",
            "html": "report.html",
        },
        sources=tuple(assets),
        sources_unchanged=not changed,
    )
    store.write_json(MANIFEST_NAME, manifest.model_dump(mode="json"))
    if use_memory:
        memory.record_run(
            source_root=source_root,
            run_id=store.run_id,
            report_root=report_root,
            sources={a.path: a.sha256 or "" for a in assets},
            status=status.value,
        )
    say(f"{status.value}: {len(findings)} finding(s) across {len(batches)} batch(es)")
    return AnalyzeResult(
        store.run_dir,
        store.run_id,
        report_root,
        status.value,
        assets,
        findings,
        len(batches),
        sorted(quarantined),
        cache_hits,
        prior["report_root"] if prior else None,
        model_note,
        len(extracted),
        dict(sorted(quarantined.items())),
    )


def _events(run_dir: Path) -> list[dict[str, Any]]:
    import json

    lines = (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line]


def _changes_since(
    prior: dict[str, object] | None,
    assets: list[SourceAsset],
) -> dict[str, list[str]]:
    if not prior:
        return {}
    before: dict[str, str] = prior.get("sources", {})  # type: ignore[assignment]
    now = {a.path: a.sha256 or "" for a in assets}
    return {
        "added": sorted(set(now) - set(before)),
        "removed": sorted(set(before) - set(now)),
        "modified": sorted(p for p in set(now) & set(before) if now[p] != before[p]),
    }


def _build_graph(
    assets: list[SourceAsset],
    tables: dict[str, SourceProfile],
    documents: dict[str, DocumentProfile],
    quarantined: dict[str, str],
    batches: list[Batch],
    leaves: list[Level],
    synth: list[Level],
    top: Level | None,
    prior: dict[str, object] | None,
    analyst: str,
) -> LineageGraph:
    nodes: dict[str, GraphNode] = {}
    edges: list[GraphEdge] = []
    asset_ids: dict[str, str] = {}
    for a in assets:
        n = asset_node(a)
        nodes[n.id] = n
        asset_ids[a.path] = n.id
    fact_ids: dict[str, str] = {}
    for key, prof in tables.items():
        sheet = f"-{prof.sheet}" if prof.sheet is not None else ""
        fid = "fact:" + prof.sha256[:12] + "-" + asset_ids[prof.path][4:12] + _short(sheet)
        label = f"Profile of {prof.path}" + (f" [{prof.sheet}]" if prof.sheet else "")
        nodes[fid] = _node(
            fid, NodeType.PROFILE, label, Confidence.MEASURED, **prof.model_dump(mode="json")
        )
        edges.append(GraphEdge(source=fid, target=asset_ids[prof.path], type=EdgeType.DERIVED_FROM))
        fact_ids[key] = fid
    for path, doc in documents.items():
        fid = "fact:" + doc.sha256[:12] + "-" + asset_ids[path][4:12] + "-doc"
        nodes[fid] = _node(
            fid,
            NodeType.PROFILE,
            f"Document structure of {path}",
            Confidence.EXTRACTED,
            **doc.model_dump(mode="json"),
        )
        edges.append(GraphEdge(source=fid, target=asset_ids[path], type=EdgeType.DERIVED_FROM))
        fact_ids[path] = fid
    for path, reason in quarantined.items():
        eid = "err:q-" + asset_ids[path][4:]
        nodes[eid] = _node(
            eid,
            NodeType.ERROR,
            f"Quarantined: {path}",
            Confidence.FAILED,
            stage="extract",
            reason=reason,
        )
        edges.append(GraphEdge(source=eid, target=asset_ids[path], type=EdgeType.FAILED_DURING))
    for b in batches:
        for p in b.packets:
            nodes[p.id] = _node(
                p.id,
                NodeType.EVIDENCE_PACKET,
                f"{p.payload['kind']} packet",
                Confidence.MEASURED,
                **p.payload,
            )
            edges.append(
                GraphEdge(source=p.id, target=fact_ids[p.source_path], type=EdgeType.DERIVED_FROM)
            )
    for leaf in leaves:
        nodes[leaf.id] = _node(
            leaf.id,
            NodeType.BATCH_ANALYSIS,
            "Batch analysis",
            Confidence.INFERRED,
            analyst=analyst,
            totals=leaf.totals,
            findings=[f.model_dump(mode="json") for f in leaf.findings],
        )
        edges += [
            GraphEdge(source=leaf.id, target=c, type=EdgeType.SUMMARIZES) for c in leaf.children
        ]
    for s in synth:
        nodes[s.id] = _node(
            s.id,
            NodeType.SYNTHESIS,
            f"Synthesis level {s.depth}",
            Confidence.MEASURED,
            totals=s.totals,
            parent_root_ids=list(s.children),
            verified=True,
        )
        edges += [GraphEdge(source=s.id, target=c, type=EdgeType.SUMMARIZES) for c in s.children]

    root_attrs: dict[str, object] = dict(top.totals) if top else {}
    root_attrs["quarantined"] = len(quarantined)
    root_attrs["fan_in"] = len(top.children) if top else 0
    targeted = {e.target for e in edges}
    loose = sorted(
        n
        for n in nodes
        if nodes[n].type in (NodeType.SOURCE_ASSET, NodeType.ERROR) and n not in targeted
    )
    root_id = "root:" + compute_root(tuple(nodes.values()), tuple(edges))[:16]
    root = _node(
        root_id, NodeType.REPORT_ROOT, "Analysis report", Confidence.MEASURED, **root_attrs
    )
    nodes[root_id] = root
    if top is not None:
        edges.append(GraphEdge(source=root_id, target=top.id, type=EdgeType.DERIVED_FROM))
    for child in loose:
        kind = (
            EdgeType.FAILED_DURING if nodes[child].type is NodeType.ERROR else EdgeType.DERIVED_FROM
        )
        edges.append(GraphEdge(source=root_id, target=child, type=kind))
    if prior:
        pid = "prior:" + str(prior["report_root"])[:16]
        nodes[pid] = _node(
            pid,
            NodeType.PRIOR_REPORT_ROOT,
            "Previous report",
            Confidence.MEASURED,
            report_root=prior["report_root"],
            run_id=prior["run_id"],
        )
        edges.append(GraphEdge(source=root_id, target=pid, type=EdgeType.REFERENCES_PRIOR_ROOT))
    ordered = [root, *sorted((n for k, n in nodes.items() if k != root_id), key=lambda n: n.id)]
    return LineageGraph(
        nodes=tuple(ordered),
        edges=tuple(sorted(edges, key=lambda e: (e.source, e.target, e.type.value))),
        root_id=root_id,
    )


def _short(sheet: str) -> str:
    import hashlib

    return "-" + hashlib.sha256(sheet.encode("utf-8")).hexdigest()[:6] if sheet else ""
