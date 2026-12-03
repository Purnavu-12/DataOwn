"""JSON Schema export for the external artifact contracts."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from dataown.domain.models import LineageGraph, RunEvent, RunManifest

EXPORTED: dict[str, type[BaseModel]] = {
    "run-manifest.schema.json": RunManifest,
    "graph.schema.json": LineageGraph,
    "event.schema.json": RunEvent,
}


def render_schemas() -> dict[str, str]:
    return {
        name: json.dumps(model.model_json_schema(mode="serialization"), indent=2, sort_keys=True)
        + "\n"
        for name, model in EXPORTED.items()
    }


def write_schemas(directory: Path) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name, text in render_schemas().items():
        target = directory / name
        target.write_text(text, encoding="utf-8", newline="\n")
        written.append(target)
    return written
