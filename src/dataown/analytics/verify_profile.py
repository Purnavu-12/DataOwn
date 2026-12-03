"""Check a sandbox result before DataOwn acts on it.

A profile enters the graph or the cache only if it parses as ``SourceProfile``,
matches the asset it claims to describe, satisfies arithmetic invariants and,
for CSV/TSV, agrees with an independent row count from the standard library.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from dataown.domain.models import SourceAsset, SourceProfile

csv.field_size_limit(64 * 1024 * 1024)


def independent_row_count(path: Path, fmt: str) -> int | None:
    """Data rows counted by Python's csv module (header excluded). ``None`` if not applicable."""
    if fmt not in ("csv", "tsv"):
        return None
    with path.open(newline="", encoding="utf-8", errors="replace") as handle:
        reader = csv.reader(handle, delimiter="\t" if fmt == "tsv" else ",")
        records = sum(1 for row in reader if row)
    return max(records - 1, 0)


def check_profile(
    payload: dict[str, Any], asset: SourceAsset, source_path: Path
) -> tuple[SourceProfile | None, list[str]]:
    try:
        profile = SourceProfile.model_validate(payload)
    except ValidationError as exc:
        return None, [f"schema: {exc.error_count()} error(s)"]
    problems: list[str] = []
    if profile.path != asset.path or profile.sha256 != asset.sha256:
        problems.append("profile does not describe the requested source")
    names = [c.name for c in profile.columns]
    if len(names) != len(set(names)):
        problems.append("duplicate column names")
    for c in profile.columns:
        non_null = profile.row_count - c.null_count
        if c.null_count > profile.row_count:
            problems.append(f"{c.name}: nulls exceed rows")
        if c.distinct_approx > max(non_null, 0):
            problems.append(f"{c.name}: distinct exceeds non-null rows")
        if sum(n for _, n in c.top_values) > max(non_null, 0):
            problems.append(f"{c.name}: top-value counts exceed non-null rows")
        if c.sensitive and c.top_values:
            problems.append(f"{c.name}: sensitive column leaked values")
    recount = independent_row_count(source_path, profile.format)
    if recount is not None and recount != profile.row_count:
        problems.append(f"row count {profile.row_count} disagrees with independent count {recount}")
    return (profile if not problems else None), problems
