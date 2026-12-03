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
    ERROR = "Error"
    REPORT_ROOT = "ReportRoot"


class EdgeType(StrEnum):
    DERIVED_FROM = "DERIVED_FROM"
    FAILED_DURING = "FAILED_DURING"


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
