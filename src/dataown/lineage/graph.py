"""Content-addressed lineage graph and its integrity root.

Node identifiers derive from content, and the report root is a hash over the
canonical node and edge records (see ``math/report-root.md``). Run-specific
values such as the run id and timestamps are deliberately excluded, so the same
inputs produce the same root on any machine and checkout path.
"""

from __future__ import annotations

import hashlib

from dataown.domain.canonical import canonical_json
from dataown.domain.models import (
    Confidence,
    EdgeType,
    GraphEdge,
    GraphNode,
    LineageGraph,
    NodeType,
    SourceAsset,
)

_DOMAIN_NODE = b"dataown/node/v1\x00"
_DOMAIN_EDGE = b"dataown/edge/v1\x00"
_DOMAIN_ROOT = b"dataown/root/v1\x00"


def _h(*parts: bytes) -> str:
    return hashlib.sha256(b"".join(parts)).hexdigest()


def node_hash(node: GraphNode) -> str:
    return _h(_DOMAIN_NODE, canonical_json(node.model_dump(mode="json")))


def edge_hash(edge: GraphEdge) -> str:
    return _h(_DOMAIN_EDGE, canonical_json(edge.model_dump(mode="json")))


def compute_root(nodes: tuple[GraphNode, ...], edges: tuple[GraphEdge, ...]) -> str:
    """Hash of the sorted node hashes followed by the sorted edge hashes."""
    leaves = [*sorted(node_hash(n) for n in nodes), "|", *sorted(edge_hash(e) for e in edges)]
    return _h(_DOMAIN_ROOT, "\n".join(leaves).encode("ascii"))


def _asset_node(asset: SourceAsset) -> GraphNode:
    attrs = asset.model_dump(mode="json", exclude_none=True)
    if asset.error:
        return GraphNode(
            id="err:" + _h(asset.path.encode("utf-8"))[:16],
            type=NodeType.ERROR,
            label=f"Unreadable: {asset.path}",
            confidence=Confidence.FAILED,
            attributes=attrs,
        )
    return GraphNode(
        id="src:" + _h(asset.path.encode("utf-8"), b"\x00", (asset.sha256 or "").encode())[:16],
        type=NodeType.SOURCE_ASSET,
        label=asset.path,
        confidence=Confidence.MEASURED,
        attributes=attrs,
    )


def build_inventory_graph(assets: list[SourceAsset]) -> LineageGraph:
    """A report root that derives from every readable source and records every failure."""
    asset_nodes = tuple(_asset_node(a) for a in assets)
    counts = {
        "sources": sum(1 for n in asset_nodes if n.type is NodeType.SOURCE_ASSET),
        "errors": sum(1 for n in asset_nodes if n.type is NodeType.ERROR),
    }
    child_ids = sorted(n.id for n in asset_nodes)
    root = GraphNode(
        id="root:" + _h(*(c.encode() for c in child_ids))[:16],
        type=NodeType.REPORT_ROOT,
        label="Source inventory",
        confidence=Confidence.MEASURED,
        attributes=counts,
    )
    edges = tuple(
        GraphEdge(
            source=root.id,
            target=n.id,
            type=EdgeType.FAILED_DURING if n.type is NodeType.ERROR else EdgeType.DERIVED_FROM,
        )
        for n in sorted(asset_nodes, key=lambda n: n.id)
    )
    nodes = (root, *sorted(asset_nodes, key=lambda n: n.id))
    return LineageGraph(nodes=nodes, edges=edges, root_id=root.id)


def validate_graph(graph: LineageGraph) -> list[str]:
    """Structural invariants: unique ids, known endpoints, acyclic, everything reaches root."""
    problems: list[str] = []
    ids = [n.id for n in graph.nodes]
    if len(ids) != len(set(ids)):
        problems.append("duplicate node ids")
    known = set(ids)
    if graph.root_id not in known:
        problems.append("root node missing")
    children: dict[str, list[str]] = {i: [] for i in known}
    for e in graph.edges:
        if e.source not in known or e.target not in known:
            problems.append(f"edge endpoint missing: {e.source}->{e.target}")
            continue
        children[e.source].append(e.target)

    state: dict[str, int] = {}

    def visit(node: str) -> bool:
        state[node] = 1
        for nxt in children.get(node, []):
            if state.get(nxt) == 1 or (nxt not in state and not visit(nxt)):
                return False
        state[node] = 2
        return True

    if graph.root_id in known:
        if not visit(graph.root_id):
            problems.append("cycle detected")
        unreachable = known - set(state)
        if unreachable:
            problems.append(f"{len(unreachable)} node(s) unreachable from root")
    return problems
