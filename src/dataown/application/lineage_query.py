"""Bounded ancestry queries over a run's lineage graph ("click an insight")."""

from __future__ import annotations

import json
from collections import deque
from pathlib import Path
from typing import Any

from dataown.domain.models import LineageGraph

MAX_NODES = 60


def ancestors(run_dir: Path, node_id: str, *, max_depth: int = 6) -> dict[str, Any]:
    """Everything ``node_id`` derives from, nearest first, plus the source files reached.

    A finding id (``fnd:...``) is resolved to the batch analysis that holds it.
    """
    graph = LineageGraph.model_validate_json((run_dir / "graph.json").read_bytes())
    nodes = {n.id: n for n in graph.nodes}
    start = node_id
    if node_id.startswith("fnd:"):
        holder = next(
            (
                n
                for n in graph.nodes
                if n.type.value == "BatchAnalysis"
                and any(f.get("id") == node_id for f in n.attributes.get("findings") or [])
            ),
            None,
        )
        if holder is None:
            findings_path = run_dir / "findings.json"
            known = (
                json.loads(findings_path.read_text(encoding="utf-8"))
                if findings_path.is_file()
                else []
            )
            if not any(f["id"] == node_id for f in known):
                raise ValueError(f"unknown finding {node_id}")
        start = holder.id if holder else graph.root_id
    if start not in nodes:
        raise ValueError(f"unknown node {node_id}")
    children: dict[str, list[str]] = {}
    for e in graph.edges:
        children.setdefault(e.source, []).append(e.target)

    seen = {start: 0}
    queue = deque([start])
    while queue and len(seen) < MAX_NODES:
        cur = queue.popleft()
        if seen[cur] >= max_depth:
            continue
        for nxt in children.get(cur, []):
            if nxt not in seen:
                seen[nxt] = seen[cur] + 1
                queue.append(nxt)
    path = [
        {"id": i, "type": nodes[i].type.value, "label": nodes[i].label, "depth": d}
        for i, d in sorted(seen.items(), key=lambda kv: (kv[1], kv[0]))
    ]
    sources = sorted(nodes[i].label for i in seen if nodes[i].type.value == "SourceAsset")
    return {
        "node": node_id,
        "ancestors": path,
        "sources": sources,
        "complete": len(seen) < MAX_NODES and not queue,
    }
