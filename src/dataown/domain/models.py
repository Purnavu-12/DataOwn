"""Versioned, framework-free contracts shared by every DataOwn interface.

These models are the external data contract. Their JSON Schemas are exported to
``schemas/`` and checked for drift in tests, so a change here is a schema change.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from dataown import SCHEMA_VERSION


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SourceKind(StrEnum):
    STRUCTURED = "structured"
    DOCUMENT = "document"
    UNSUPPORTED = "unsupported"


class Confidence(StrEnum):
    """How a claim or record was obtained. See AGENT.md invariant 6."""

    MEASURED = "MEASURED"
    EXTRACTED = "EXTRACTED"
    INFERRED = "INFERRED"
    AMBIGUOUS = "AMBIGUOUS"
    FAILED = "FAILED"


class NodeType(StrEnum):
    SOURCE_ASSET = "SourceAsset"
    PROFILE = "DeterministicFact"
    EVIDENCE_PACKET = "EvidencePacket"
    BATCH_ANALYSIS = "BatchAnalysis"
    SYNTHESIS = "Synthesis"
    ERROR = "Error"
    PRIOR_REPORT_ROOT = "PriorReportRoot"
    REPORT_ROOT = "ReportRoot"


class EdgeType(StrEnum):
    DERIVED_FROM = "DERIVED_FROM"
    SUMMARIZES = "SUMMARIZES"
    FAILED_DURING = "FAILED_DURING"
    REFERENCES_PRIOR_ROOT = "REFERENCES_PRIOR_ROOT"


class SourceAsset(_Frozen):
    """One discovered input file. ``path`` is POSIX and relative to the source root."""

    path: str
    kind: SourceKind
    format: str
    size_bytes: int = Field(ge=0)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    error: str | None = None


class GraphNode(_Frozen):
    id: str
    type: NodeType
    label: str
    confidence: Confidence
    attributes: dict[str, Any] = Field(default_factory=dict)


class GraphEdge(_Frozen):
    """A directed edge. ``source`` depends on, or derives from, ``target``."""

    source: str
    target: str
    type: EdgeType


class LineageGraph(_Frozen):
    schema_version: str = SCHEMA_VERSION
    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphEdge, ...]
    root_id: str


class RunStatus(StrEnum):
    COMPLETE = "complete"
    FAILED = "failed"


class ColumnProfile(_Frozen):
    """Aggregates only. ``top_values`` and string ``min``/``max`` are withheld when sensitive."""

    name: str
    type: str
    null_count: int = Field(ge=0)
    distinct_approx: int = Field(ge=0)
    min: str | None = None
    max: str | None = None
    mean: float | None = None
    top_values: tuple[tuple[str, int], ...] = ()
    sensitive: bool = False
    sensitive_reason: str | None = None


class SourceProfile(_Frozen):
    """MEASURED facts for one structured source, produced inside the sandbox."""

    path: str
    sha256: str
    format: str
    row_count: int = Field(ge=0)
    columns: tuple[ColumnProfile, ...]
    profiler: str


class Finding(_Frozen):
    """One claim. ``evidence`` lists the graph node ids it rests on."""

    id: str
    claim: str
    confidence: Confidence
    severity: int = Field(ge=0, le=3)
    evidence: tuple[str, ...] = Field(min_length=1)
    analyst: str


class RunManifest(_Frozen):
    """Written last. A run without a ``complete`` manifest is not a committed generation."""

    schema_version: str = SCHEMA_VERSION
    producer: str
    run_id: str
    created_at: str
    command: str
    source_root: str
    status: RunStatus
    report_root: str
    artifacts: dict[str, str]
    sources: tuple[SourceAsset, ...]
    sources_unchanged: bool


class RunEvent(_Frozen):
    seq: int = Field(ge=0)
    at: str
    type: str
    data: dict[str, Any] = Field(default_factory=dict)
