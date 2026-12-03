from __future__ import annotations

import json
from pathlib import Path

from dataown.application.inspect import inspect_sources
from tests.conftest import tree_digest


def test_inspect_commits_a_complete_run_without_touching_sources(
    mixed_sources: Path, tmp_path: Path
) -> None:
    before = tree_digest(mixed_sources)
    output_root = tmp_path / "out"

    result = inspect_sources(mixed_sources, output_root=output_root)

    assert tree_digest(mixed_sources) == before
    assert result.run_dir.parent == output_root / "Report-DataOwn"
    manifest = json.loads((result.run_dir / "run-manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "complete"
    assert manifest["report_root"] == result.report_root
    for name in ("graph.json", "events.jsonl", "REPORT.md"):
        assert (result.run_dir / name).is_file()
