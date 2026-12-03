"""Canonical serialization and shared names used across layers."""

from __future__ import annotations

import json
from typing import Any

REPORT_DIR_NAME = "Report-DataOwn"
MANIFEST_NAME = "run-manifest.json"


def canonical_json(value: Any) -> bytes:
    """Deterministic JSON: sorted keys, no insignificant whitespace, UTF-8, no NaN."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
