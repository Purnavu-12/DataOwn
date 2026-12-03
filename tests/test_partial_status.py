"""Audit 0007 A08: a run that quarantined files is `partial`, and every reader copes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import anyio
from mcp import Client
from typer.testing import CliRunner

from dataown.application.analyze import analyze_sources
from dataown.application.studio_view import build_run_view, summarize_run
from dataown.application.verify import verify_run
from dataown.domain.models import RunStatus
from dataown.interfaces.cli.main import app
from dataown.interfaces.mcp.server import build_server
from dataown.storage.memory import MemoryStore

runner = CliRunner()
STATIC = Path(__file__).parents[1] / "src" / "dataown" / "interfaces" / "studio" / "static"


def _mixed(root: Path) -> Path:
    root.mkdir(parents=True)
    (root / "good.csv").write_text("a,b\n1,2\n3,4\n", encoding="utf-8")
    (root / "bad.parquet").write_bytes(b"not parquet")
    return root


def _manifest(run_dir: Path) -> dict[str, Any]:
    return json.loads((run_dir / "run-manifest.json").read_text(encoding="utf-8"))


def test_run_with_a_quarantined_file_is_partial_and_clean_run_is_complete(
    tmp_path: Path,
) -> None:
    mixed = analyze_sources(_mixed(tmp_path / "m"), output_root=tmp_path / "o1")
    clean_dir = tmp_path / "c"
    clean_dir.mkdir()
    (clean_dir / "good.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    clean = analyze_sources(clean_dir, output_root=tmp_path / "o2")

    assert mixed.status == "partial" and _manifest(mixed.run_dir)["status"] == "partial"
    assert mixed.analyzed == 1 and mixed.quarantined == ["bad.parquet"]
    assert "bad.parquet" in mixed.quarantine_reasons
    assert clean.status == "complete" and clean.analyzed == 1 and clean.quarantine_reasons == {}


def test_everything_quarantined_is_still_not_reported_complete(tmp_path: Path) -> None:
    root = tmp_path / "m"
    root.mkdir()
    (root / "bad.parquet").write_bytes(b"not parquet")

    r = analyze_sources(root, output_root=tmp_path / "o")

    assert r.status == "partial" and r.analyzed == 0


def test_verify_passes_a_partial_run_and_still_rejects_failed(tmp_path: Path) -> None:
    r = analyze_sources(_mixed(tmp_path / "m"), output_root=tmp_path / "o")

    report = verify_run(r.run_dir)

    assert report.ok, report.problems
    manifest = _manifest(r.run_dir)
    manifest["status"] = "failed"
    (r.run_dir / "run-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert any("not complete or partial" in p for p in verify_run(r.run_dir).problems)


def test_a_partial_run_is_the_baseline_for_the_next_run(tmp_path: Path) -> None:
    source = _mixed(tmp_path / "m")
    first = analyze_sources(source, output_root=tmp_path / "o")
    assert first.status == "partial"

    assert MemoryStore(tmp_path / "o").last_run(source)["run_id"] == first.run_id  # type: ignore[index]
    second = analyze_sources(source, output_root=tmp_path / "o")
    assert second.prior_root == first.report_root


def test_cli_partial_lists_reasons_and_exits_zero(tmp_path: Path) -> None:
    source = _mixed(tmp_path / "m")

    plain = runner.invoke(app, ["analyze", str(source), "--output-root", str(tmp_path / "o")])
    as_json = runner.invoke(
        app, ["analyze", str(source), "--output-root", str(tmp_path / "o2"), "--json"]
    )

    assert plain.exit_code == 0, plain.output
    assert "partial:" in plain.stdout and "quarantined: 1 of 2 file(s)" in plain.stdout
    assert "  - bad.parquet: " in plain.stdout
    payload = json.loads(as_json.stdout)
    assert as_json.exit_code == 0 and payload["status"] == "partial" and payload["analyzed"] == 1
    assert "bad.parquet" in payload["quarantine_reasons"]


def test_cli_nothing_analyzed_exits_one_with_a_plain_message(tmp_path: Path) -> None:
    source = tmp_path / "m"
    source.mkdir()
    (source / "unknown.bin").write_bytes(b"\x00\x01\x02")

    result = runner.invoke(app, ["analyze", str(source), "--output-root", str(tmp_path / "o")])

    assert result.exit_code == 1
    assert "0 of 1 files could be analyzed" in result.stdout


def test_mcp_reports_partial_lists_it_and_verifies_it(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    _mixed(root / "data")

    async def go() -> tuple[Any, Any, Any]:
        async with Client(build_server([root]), mode="legacy") as c:
            run = (await c.call_tool("analyze", {"path": "data"})).structured_content
            runs = (await c.call_tool("list_runs", {})).structured_content
            ver = (await c.call_tool("verify", {"run_id": run["run_id"]})).structured_content
            return run, runs, ver

    run, runs, ver = anyio.run(go)

    assert run["status"] == "partial" and run["analyzed"] == 1
    assert run["quarantined"] == ["bad.parquet"] and "bad.parquet" in run["quarantine_reasons"]
    assert runs["runs"][0]["status"] == "partial"
    assert ver["ok"] is True


def test_studio_view_serves_partial_and_the_page_does_not_paint_it_failed(
    tmp_path: Path,
) -> None:
    r = analyze_sources(_mixed(tmp_path / "m"), output_root=tmp_path / "o")

    view = build_run_view(r.run_dir)

    assert summarize_run(r.run_dir)["status"] == "partial"
    assert view["run"]["status"] == "partial"
    assert [q["path"] for q in view["quarantined"]] == ["bad.parquet"]
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "r.status === 'failed' ? 'failed'" in js and "!== 'complete'" not in js
    assert ".dot.partial" in (STATIC / "app.css").read_text(encoding="utf-8")


def test_status_enum_has_the_three_values() -> None:
    assert {s.value for s in RunStatus} == {"complete", "partial", "failed"}
