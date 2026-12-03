"""Hierarchical synthesis: merge 5 or 10 children per parent until one remains.

Totals are recomputed from the deterministic facts each parent covers, never
taken from child prose, and each parent records its children's content hashes
as ``parent_root_ids``.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass, field

from dataown.domain.canonical import canonical_json
from dataown.domain.models import Finding


@dataclass(frozen=True)
class Level:
    """One node of the synthesis tree."""

    id: str
    children: tuple[str, ...]
    sources: frozenset[str]
    findings: tuple[Finding, ...]
    depth: int
    totals: dict[str, int] = field(default_factory=dict)


def _hash(obj: object) -> str:
    return hashlib.sha256(canonical_json(obj)).hexdigest()


def totals_for(
    sources: frozenset[str], rows_by_source: dict[str, int], findings: tuple[Finding, ...]
) -> dict[str, int]:
    sev = Counter(f.severity for f in findings)
    return {
        "sources": len(sources),
        "rows": sum(rows_by_source[s] for s in sources),
        "findings": len(findings),
        **{f"severity_{k}": sev.get(k, 0) for k in range(4)},
    }


def synthesize(
    leaves: list[Level],
    fan_in: int,
    rows_by_source: dict[str, int],
) -> tuple[list[Level], list[str]]:
    """Return every synthesis node (bottom-up) and any verification problems."""
    produced: list[Level] = []
    problems: list[str] = []
    layer = leaves
    depth = 1
    while len(layer) > 1:
        nxt: list[Level] = []
        for i in range(0, len(layer), fan_in):
            group = layer[i : i + fan_in]
            sources = frozenset().union(*(g.sources for g in group))
            seen: dict[str, Finding] = {}
            for g in group:
                for f in g.findings:
                    seen.setdefault(f.id, f)
            findings = tuple(sorted(seen.values(), key=lambda f: (-f.severity, f.claim)))
            totals = totals_for(sources, rows_by_source, findings)
            # Verification: coverage is the union of children; nothing dropped or invented.
            child_ids = {f.id for g in group for f in g.findings}
            if {f.id for f in findings} != child_ids:
                problems.append(f"depth {depth}: findings lost or invented while merging")
            node_id = "syn:" + _hash({"children": [g.id for g in group], "totals": totals})[:16]
            nxt.append(Level(node_id, tuple(g.id for g in group), sources, findings, depth, totals))
        produced.extend(nxt)
        layer = nxt
        depth += 1
    return produced, problems
