"""Evidence packets and batch partitioning (math/hierarchical-batching.md).

A packet is the smallest unit any analyst sees: one column profile or one source
summary, with the source referred to by alias. Packets are partitioned into
batches of at most ``fan_in`` (5 or 10) and at most ``token_budget`` estimated
tokens. A packet larger than the budget gets a batch of its own and is flagged;
evidence is never truncated.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Any

from dataown.domain.canonical import canonical_json
from dataown.domain.models import SourceProfile

ALLOWED_FAN_IN = (5, 10)
DEFAULT_TOKEN_BUDGET = 2000


def estimate_tokens(payload: dict[str, Any]) -> int:
    return math.ceil(len(canonical_json(payload)) / 4)


@dataclass(frozen=True)
class Packet:
    id: str
    source_path: str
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


def packets_for(profile: SourceProfile, alias: str) -> list[Packet]:
    """Model-safe packets: no file name, no values from sensitive columns."""
    source = {
        "kind": "source",
        "source": alias,
        "format": profile.format,
        "rows": profile.row_count,
        "columns": len(profile.columns),
        "content": profile.sha256[:16],
    }
    out = [Packet(_pid(source), profile.path, source)]
    for c in profile.columns:
        payload: dict[str, Any] = {
            "kind": "column",
            "source": alias,
            "content": profile.sha256[:16],
            "column": c.name,
            "type": c.type,
            "rows": profile.row_count,
            "nulls": c.null_count,
            "distinct": c.distinct_approx,
        }
        if c.sensitive:
            payload["sensitive"] = c.sensitive_reason
        else:
            payload.update(
                {"min": c.min, "max": c.max, "mean": c.mean, "top": [list(t) for t in c.top_values]}
            )
        out.append(Packet(_pid(payload), profile.path, payload))
    return out


def partition(
    packets: list[Packet],
    fan_in: int,
    token_budget: int = DEFAULT_TOKEN_BUDGET,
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
