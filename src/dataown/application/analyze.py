"""``analyze`` use case: profile, verify, batch, analyze and synthesize into one run.

Flow (design-notes/0004):

1. inventory sources read-only;
2. reuse verified profiles from memory for unchanged files, otherwise run one
   sandboxed profiler sub-agent per structured file, in parallel;
3. check each sandbox result before using it; quarantine failures;
4. build model-safe evidence packets and partition them into batches of 5 or 10;
5. run the batch analyst on each batch, then synthesize upward to one root;
6. commit graph, report, findings and batches, manifest last;
7. record the run and new profiles in memory.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from dataown import __version__
from dataown.analytics.verify_profile import check_profile
from dataown.application.inspect import rehash_unchanged
from dataown.domain.canonical import MANIFEST_NAME
from dataown.domain.models import (
    Confidence,
    EdgeType,
    Finding,
    GraphEdge,
    GraphNode,
    LineageGraph,
    NodeType,
    RunManifest,
    RunStatus,
    SourceAsset,
    SourceKind,
    SourceProfile,
)
from dataown.ingest.discovery import discover
from dataown.lineage.graph import asset_node, compute_root, validate_graph
from dataown.pipeline.analyst import ANALYST, analyze_batch
from dataown.pipeline.packets import Batch, packets_for, partition
from dataown.pipeline.synthesis import Level, synthesize, totals_for
from dataown.privacy.classify import POLICY_VERSION, alias_for
from dataown.reporting.markdown import render_analysis_report
from dataown.sandbox.runner import run_job
from dataown.sandbox.worker import PROFILER, READERS
from dataown.storage.memory import MemoryStore
from dataown.storage.run_store import RunStore, utc_now_iso

ProgressFn = Callable[[str], None]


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


def _node(id_: str, type_: NodeType, label: str, conf: Confidence, **attrs: object) -> GraphNode:
    return GraphNode(id=id_, type=type_, label=label, confidence=conf, attributes=attrs)


def analyze_sources(
    source: Path,
    *,
    output_root: Path | None = None,
    fan_in: int = 5,
    memory_limit: str = "512MB",
    workers: int | None = None,
    timeout_s: float = 120.0,
    use_memory: bool = True,
    progress: ProgressFn | None = None,
) -> AnalyzeResult:
    say = progress or (lambda _m: None)
    out_root = output_root if output_root is not None else Path.cwd()
    source_root, assets = discover(source)
    store = RunStore.create(out_root)
    memory = MemoryStore(out_root)
    created_at = utc_now_iso()
    store.append_event(
        "run.started", command="analyze", producer=f"dataown/{__version__}", fan_in=fan_in
    )
    prior = memory.last_run(source_root) if use_memory else None
    store.append_event("memory.loaded", prior_run=prior["run_id"] if prior else None)

    profilable = [
        a for a in assets if a.kind is SourceKind.STRUCTURED and a.sha256 and a.format in READERS
    ]
    store.append_event("sources.discovered", files=len(assets), profilable=len(profilable))
    say(f"discovered {len(assets)} file(s), {len(profilable)} profilable")

    # 2-3. profiler sub-agents with result checks -----------------------------------------
    profiles: dict[str, SourceProfile] = {}
    quarantined: dict[str, str] = {}
    cache_hits = 0
    todo: list[SourceAsset] = []
    for a in profilable:
        cached = (
            memory.cached_profile(a.sha256 or "", a.path, PROFILER, POLICY_VERSION)
            if use_memory
            else None
        )
        if cached is not None:
            profiles[a.path] = cached
            cache_hits += 1
            store.append_event("cache.hit", source=a.path)
        else:
            todo.append(a)

    # Resolve and create every sandbox folder serially: path resolution must not race with
    # sibling folders being created by parallel workers.
    spills: dict[str, Path] = {}
    for a in todo:
        spill = store.resolve_inside(f"sandbox/{(a.sha256 or '')[:16]}-{len(spills)}")
        spill.mkdir(parents=True, exist_ok=True)
        spills[a.path] = spill

    def run_one(a: SourceAsset) -> tuple[SourceAsset, SourceProfile | None, str | None]:
        spill = spills[a.path]
        job = {
            "path": (source_root / a.path).as_posix(),
            "rel_path": a.path,
            "format": a.format,
            "sha256": a.sha256,
            "spill_dir": spill.as_posix(),
            "memory_limit": memory_limit,
            "threads": 2,
        }
        outcome = run_job(job, workdir=spill, timeout_s=timeout_s)
        if not outcome.ok or outcome.payload is None:
            return a, None, outcome.error or "sandbox failed"
        profile, problems = check_profile(outcome.payload, a, source_root / a.path)
        return a, profile, "; ".join(problems) if problems else None

    pool = max(1, min(workers or min(4, os.cpu_count() or 1), len(todo) or 1))
    with ThreadPoolExecutor(max_workers=pool) as ex:
        for a, profile, err in ex.map(run_one, todo):
            if profile is not None:
                profiles[a.path] = profile
                store.append_event("profile.verified", source=a.path, rows=profile.row_count)
                if use_memory:
                    memory.store_profile(profile, POLICY_VERSION)
            else:
                quarantined[a.path] = err or "unknown"
                store.append_event("profile.quarantined", source=a.path, reason=err)
    say(
        f"profiled {len(profiles)} source(s) ({cache_hits} from memory),"
        f" {len(quarantined)} quarantined"
    )

    # 4. evidence packets and batches ---------------------------------------------------
    order = sorted(profiles)
    aliases = {path: alias_for(i) for i, path in enumerate(order)}
    packets = [p for path in order for p in packets_for(profiles[path], aliases[path])]
    batches = partition(packets, fan_in)
    store.append_event(
        "batches.planned",
        packets=len(packets),
        batches=len(batches),
        oversize=sum(1 for b in batches if b.oversize),
    )

    # 5. analyze and synthesize -----------------------------------------------------------
    rows_by_source = {p: profiles[p].row_count for p in order}
    leaves: list[Level] = []
    for b in batches:
        found = tuple(sorted(analyze_batch(b), key=lambda f: (-f.severity, f.id)))
        srcs = frozenset(p.source_path for p in b.packets)
        leaves.append(
            Level(
                b.id,
                tuple(p.id for p in b.packets),
                srcs,
                found,
                0,
                totals_for(srcs, rows_by_source, found),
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

    graph = _build_graph(assets, profiles, quarantined, batches, leaves, synth, top, prior)
    graph_problems = validate_graph(graph)
    if graph_problems or problems:
        raise AssertionError(f"analysis graph invalid: {graph_problems + problems}")
    report_root = compute_root(graph.nodes, graph.edges)

    # 6. commit -----------------------------------------------------------------------------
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
    store.write_text(
        "REPORT.md",
        render_analysis_report(
            run_id=store.run_id,
            report_root=report_root,
            assets=assets,
            profiles=profiles,
            aliases=aliases,
            quarantined=quarantined,
            findings=findings,
            batches=len(batches),
            fan_in=fan_in,
            cache_hits=cache_hits,
            prior=prior,
            changes=changes,
            totals=top.totals if top else {},
        ),
    )
    store.append_event("artifacts.written", batches=len(batches), findings=len(findings))

    changed = rehash_unchanged(source_root, assets)
    status = RunStatus.FAILED if changed else RunStatus.COMPLETE
    store.append_event("sources.verified", unchanged=not changed, changed=changed)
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
        },
        sources=tuple(assets),
        sources_unchanged=not changed,
    )
    store.append_event("run.committed", status=status.value, report_root=report_root)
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
    )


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
    profiles: dict[str, SourceProfile],
    quarantined: dict[str, str],
    batches: list[Batch],
    leaves: list[Level],
    synth: list[Level],
    top: Level | None,
    prior: dict[str, object] | None,
) -> LineageGraph:
    nodes: dict[str, GraphNode] = {}
    edges: list[GraphEdge] = []
    asset_ids: dict[str, str] = {}
    for a in assets:
        n = asset_node(a)
        nodes[n.id] = n
        asset_ids[a.path] = n.id
    fact_ids: dict[str, str] = {}
    for path, prof in profiles.items():
        fid = "fact:" + (prof.sha256[:12]) + "-" + asset_ids[path][4:12]
        nodes[fid] = _node(
            fid,
            NodeType.PROFILE,
            f"Profile of {path}",
            Confidence.MEASURED,
            **prof.model_dump(mode="json"),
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
            stage="profile",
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
            analyst=ANALYST,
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
    child_ids = sorted(
        n
        for n in nodes
        if nodes[n].type in (NodeType.SOURCE_ASSET, NodeType.ERROR)
        and not any(e.target == n for e in edges)
    )
    root_id = "root:" + compute_root(tuple(nodes.values()), tuple(edges))[:16]
    root = _node(
        root_id, NodeType.REPORT_ROOT, "Analysis report", Confidence.MEASURED, **root_attrs
    )
    nodes[root_id] = root
    if top is not None:
        edges.append(GraphEdge(source=root_id, target=top.id, type=EdgeType.DERIVED_FROM))
    # assets without a profile (documents, unsupported) and quarantine nodes hang off the root
    for child in child_ids:
        kind = (
            EdgeType.FAILED_DURING if nodes[child].type is NodeType.ERROR else EdgeType.DERIVED_FROM
        )
        edges.append(GraphEdge(source=root_id, target=child, type=kind))
    for qid in [i for i in nodes if i.startswith("err:q-")]:
        edges.append(GraphEdge(source=root_id, target=qid, type=EdgeType.FAILED_DURING))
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
