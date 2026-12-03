from __future__ import annotations

import json
from pathlib import Path

from dataown.application.inspect import inspect_sources
from dataown.domain.models import LineageGraph, RunEvent, RunManifest
from dataown.domain.schemas import render_schemas

SCHEMAS = Path(__file__).resolve().parents[1] / "schemas"


def test_committed_schemas_match_the_models() -> None:
    """Fails when a model changes without `uv run python scripts/export_schemas.py`."""
    for name, text in render_schemas().items():
        committed = (SCHEMAS / name).read_text(encoding="utf-8")
        assert committed == text, f"schemas/{name} is stale; re-run scripts/export_schemas.py"


def test_real_artifacts_validate_against_the_contracts(mixed_sources: Path, tmp_path: Path) -> None:
    run = inspect_sources(mixed_sources, output_root=tmp_path)

    RunManifest.model_validate_json((run.run_dir / "run-manifest.json").read_bytes())
    LineageGraph.model_validate_json((run.run_dir / "graph.json").read_bytes())
    for line in (run.run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines():
        RunEvent.model_validate(json.loads(line))
