from __future__ import annotations

import json
from pathlib import Path

from dataown.application.inspect import inspect_sources
from dataown.application.verify import verify_run


def test_intact_run_verifies(mixed_sources: Path, tmp_path: Path) -> None:
    run = inspect_sources(mixed_sources, output_root=tmp_path)

    report = verify_run(run.run_dir)

    assert report.ok, report.problems
    assert report.report_root == run.report_root


def test_tampered_graph_is_detected(mixed_sources: Path, tmp_path: Path) -> None:
    run = inspect_sources(mixed_sources, output_root=tmp_path)
    graph_path = run.run_dir / "graph.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    graph["nodes"][1]["label"] = "forged"
    graph_path.write_text(json.dumps(graph), encoding="utf-8")

    report = verify_run(run.run_dir)

    assert not report.ok
    assert any("report root" in p for p in report.problems)


def test_changed_source_is_detected(mixed_sources: Path, tmp_path: Path) -> None:
    run = inspect_sources(mixed_sources, output_root=tmp_path)
    (mixed_sources / "sales.csv").write_text("region,amount\nnorth,999\n", encoding="utf-8")

    report = verify_run(run.run_dir)

    assert not report.ok
    assert any("sales.csv" in p for p in report.problems)


def test_run_without_manifest_is_not_a_committed_generation(
    mixed_sources: Path, tmp_path: Path
) -> None:
    run = inspect_sources(mixed_sources, output_root=tmp_path)
    (run.run_dir / "run-manifest.json").unlink()

    report = verify_run(run.run_dir)

    assert not report.ok
    assert any("manifest" in p for p in report.problems)
