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
    PARTIAL = "partial"  # committed, but at least one file was quarantined
    FAILED = "failed"


class ColumnProfile(_Frozen):
    """Aggregates only. Values and distributions are withheld when ``sensitive``."""

    name: str
    type: str
    null_count: int = Field(ge=0)
    distinct_approx: int = Field(ge=0)
    # True when distinct_approx is count(DISTINCT), not a HyperLogLog estimate.
    distinct_exact: bool = False
    min: str | None = None
    max: str | None = None
    mean: float | None = None
    stddev: float | None = None
    quantiles: tuple[float, float, float] | None = None  # p25, p50, p75
    outliers: int | None = Field(default=None, ge=0)  # outside the 1.5 x IQR fences
    histogram: tuple[tuple[float, float, int], ...] = ()  # (low, high, count) bins
    monthly: tuple[tuple[str, int], ...] = ()  # ("YYYY-MM", rows) for date columns
    top_values: tuple[tuple[str, int], ...] = ()
    sensitive: bool = False
    sensitive_reason: str | None = None


class Correlation(_Frozen):
    a: str
    b: str
    r: float = Field(ge=-1.0, le=1.0)


class SourceProfile(_Frozen):
    """MEASURED facts for one table (a file, or one sheet of a workbook), from the sandbox."""

    path: str
    sha256: str
    format: str
    sheet: str | None = None
    row_count: int = Field(ge=0)
    columns: tuple[ColumnProfile, ...]
    # True width of the table. ``columns`` stops at the profiling limit, so
    # ``columns_truncated`` columns were not profiled. None on profiles that predate this.
    column_count: int | None = Field(default=None, ge=0)
    columns_truncated: int = Field(default=0, ge=0)
    correlations: tuple[Correlation, ...] = ()
    profiler: str
    # csv/tsv only: how the text was decoded (``encoding_inferred`` when guessed, not declared
    # by a BOM or valid UTF-8), the field separator used, and rows whose field count differed
    # from the header (padded with empty cells).
    encoding: str | None = None
    encoding_inferred: bool = False
    delimiter: str | None = Field(default=None, max_length=1)
    ragged_rows: int = Field(default=0, ge=0)
    # ndjson: lines that were not JSON objects and were left out of the table.
    skipped_rows: int = Field(default=0, ge=0)
    # ';' csv: text columns read as numbers because every value had a decimal comma.
    decimal_comma: tuple[str, ...] = ()
    # the first row looked like data, so column names were replaced by ``column-N``
    header_looks_like_data: bool = False
    # Extra copies of a row that already appears, from an exact GROUP BY.
    # None means the table was over the exact-check budget. 0 means every row is unique.
    duplicate_extra_rows: int | None = Field(default=None, ge=0)

    @property
    def total_columns(self) -> int:
        return self.column_count if self.column_count is not None else len(self.columns)


class DocumentSection(_Frozen):
    """One locatable unit of a document. ``excerpt`` is redacted and bounded."""

    locator: str  # "p.3", "L12-L40", "para 8-15"
    heading: str = Field(max_length=200)
    words: int = Field(ge=0)
    excerpt: str = Field(max_length=400)
    numbers: int = Field(ge=0)


class DocumentProfile(_Frozen):
    """EXTRACTED structure of one document, from the sandbox. Text is redacted and bounded."""

    path: str
    sha256: str
    format: str
    pages: int | None = Field(default=None, ge=0)
    words: int = Field(ge=0)
    sections: tuple[DocumentSection, ...]
    sections_truncated: int = Field(default=0, ge=0)
    redactions: dict[str, int] = Field(default_factory=dict)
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
    """Written last. A run whose status is not ``complete`` or ``partial`` is not a committed
    generation."""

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
