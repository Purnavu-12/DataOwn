"""Evidence packets and batch partitioning (math/hierarchical-batching.md).

A packet is the smallest unit any analyst sees: a table or column summary, a
correlation set, a document summary or one redacted document section. Sources are
named by alias, never by file name. Packets are partitioned into batches of at
most ``fan_in`` (5 or 10) and at most ``token_budget`` estimated tokens. A packet
larger than the budget gets a batch of its own and is flagged; evidence is never
truncated.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Any

from dataown.domain.canonical import canonical_json
from dataown.domain.models import DocumentProfile, SourceProfile

ALLOWED_FAN_IN = (5, 10)
DEFAULT_TOKEN_BUDGET = 2000
# Kept equal to sandbox.worker and analytics.verify_profile. A test asserts that.
EXACT_DUPLICATE_MAX_ROWS = 250_000
EXACT_DUPLICATE_MAX_CELLS = 8_000_000


def estimate_tokens(payload: dict[str, Any]) -> int:
    return math.ceil(len(canonical_json(payload)) / 4)


@dataclass(frozen=True)
class Packet:
    id: str
    source_path: str  # the fact key the packet derives from (file, or file#sheet)
    payload: dict[str, Any]

    @property
    def tokens(self) -> int:
        return estimate_tokens(self.payload)


@dataclass(frozen=True)
class Batch:
    id: str
    packets: tuple[Packet, ...]
    oversize: bool = False

    @property
    def tokens(self) -> int:
        return sum(p.tokens for p in self.packets)


def _pid(payload: dict[str, Any]) -> str:
    return "pkt:" + hashlib.sha256(canonical_json(payload)).hexdigest()[:16]


def _round(x: float | None) -> float | None:
    return None if x is None else float(f"{x:.6g}")


def packets_for(profile: SourceProfile, alias: str, key: str | None = None) -> list[Packet]:
    """Model-safe packets for one table: no file name, no values from sensitive columns."""
    key = key or profile.path
    table: dict[str, Any] = {
        "kind": "table",
        "source": alias,
        "format": profile.format,
        "rows": profile.row_count,
        "columns": profile.total_columns,
        "content": profile.sha256[:16],
    }
    if profile.header_looks_like_data:
        table["header_looks_like_data"] = True
    if profile.encoding_inferred:
        table["encoding"] = profile.encoding
    if profile.columns_truncated:
        table["columns_truncated"] = profile.columns_truncated
    if profile.skipped_rows:
        table["skipped_rows"] = profile.skipped_rows
    if profile.decimal_comma:
        table["decimal_comma"] = list(profile.decimal_comma)
    if profile.ragged_rows:
        table["ragged_rows"] = profile.ragged_rows
    if profile.duplicate_extra_rows is not None:
        table["duplicate_extra_rows"] = profile.duplicate_extra_rows
    elif (
        profile.row_count > EXACT_DUPLICATE_MAX_ROWS
        or profile.row_count * max(profile.total_columns, 1) > EXACT_DUPLICATE_MAX_CELLS
    ):
        table["duplicates_unchecked"] = True
    out = [Packet(_pid(table), key, table)]
    for c in profile.columns:
        p: dict[str, Any] = {
            "kind": "column",
            "source": alias,
            "content": profile.sha256[:16],
            "column": c.name,
            "type": c.type,
            "rows": profile.row_count,
            "nulls": c.null_count,
            "distinct": c.distinct_approx,
            "distinct_exact": c.distinct_exact,
        }
        if c.sensitive:
            p["sensitive"] = c.sensitive_reason
        else:
            p.update(
                {
                    "min": c.min,
                    "max": c.max,
                    "mean": _round(c.mean),
                    "top": [list(t) for t in c.top_values],
                }
            )
            if c.quantiles is not None:
                p["quantiles"] = [_round(q) for q in c.quantiles]
                p["stddev"] = _round(c.stddev)
                p["outliers"] = c.outliers
            if c.histogram:
                p["histogram"] = [n for _, _, n in c.histogram]
            if c.monthly:
                p["monthly"] = [list(m) for m in c.monthly]
        out.append(Packet(_pid(p), key, p))
    if profile.correlations:
        corr = {
            "kind": "correlations",
            "source": alias,
            "content": profile.sha256[:16],
            "rows": profile.row_count,
            "pairs": [[r.a, r.b, _round(r.r)] for r in profile.correlations],
        }
        out.append(Packet(_pid(corr), key, corr))
    return out


def document_packets(doc: DocumentProfile, alias: str) -> list[Packet]:
    """A summary packet plus one packet per redacted section."""
    summary = {
        "kind": "document",
        "source": alias,
        "format": doc.format,
        "pages": doc.pages,
        "words": doc.words,
        "sections": len(doc.sections) + doc.sections_truncated,
        "redactions": dict(sorted(doc.redactions.items())),
        "content": doc.sha256[:16],
    }
    out = [Packet(_pid(summary), doc.path, summary)]
    for s in doc.sections:
        p = {
            "kind": "section",
            "source": alias,
            "content": doc.sha256[:16],
            "locator": s.locator,
            "heading": s.heading,
            "words": s.words,
            "numbers": s.numbers,
            "excerpt": s.excerpt,
        }
        out.append(Packet(_pid(p), doc.path, p))
    return out


def partition(
    packets: list[Packet], fan_in: int, token_budget: int = DEFAULT_TOKEN_BUDGET
) -> list[Batch]:
    if fan_in not in ALLOWED_FAN_IN:
        raise ValueError(f"fan_in must be one of {ALLOWED_FAN_IN}, got {fan_in}")
    batches: list[Batch] = []
    current: list[Packet] = []

    def flush() -> None:
        if current:
            ids = "".join(p.id for p in current).encode()
            batches.append(Batch("bat:" + hashlib.sha256(ids).hexdigest()[:16], tuple(current)))
            current.clear()

    for p in packets:
        if p.tokens > token_budget:
            flush()
            batches.append(Batch("bat:" + p.id[4:], (p,), oversize=True))
            continue
        if len(current) == fan_in or sum(x.tokens for x in current) + p.tokens > token_budget:
            flush()
        current.append(p)
    flush()
    return batches
