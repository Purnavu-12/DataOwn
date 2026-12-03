from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from typer.testing import CliRunner

from dataown.interfaces.cli.main import app

runner = CliRunner()


def test_inspect_json_output_is_machine_readable(mixed_sources: Path, tmp_path: Path) -> None:
    result = runner.invoke(
        app, ["inspect", str(mixed_sources), "--output-root", str(tmp_path), "--json"]
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["status"] == "complete"
    assert Path(payload["run_dir"]).is_dir()
    assert payload["files"] == 5


def test_verify_exit_code_reflects_integrity(mixed_sources: Path, tmp_path: Path) -> None:
    inspected = json.loads(
        runner.invoke(
            app, ["inspect", str(mixed_sources), "--output-root", str(tmp_path), "--json"]
        ).stdout
    )
    run_dir = inspected["run_dir"]

    assert runner.invoke(app, ["verify", run_dir]).exit_code == 0

    (mixed_sources / "sales.csv").write_text("tampered\n", encoding="utf-8")
    failed = runner.invoke(app, ["verify", run_dir, "--json"])
    assert failed.exit_code == 1
    assert json.loads(failed.stdout)["ok"] is False


def test_missing_source_is_a_usage_error(tmp_path: Path) -> None:
    result = runner.invoke(app, ["inspect", str(tmp_path / "nope")])

    assert result.exit_code == 2


def test_installed_console_script_runs(mixed_sources: Path, tmp_path: Path) -> None:
    """The packaged entry point works as a real subprocess, as an agent would call it."""
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dataown",
            "inspect",
            str(mixed_sources),
            "--output-root",
            str(tmp_path),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["status"] == "complete"


def test_version_flag_prints_version_without_a_command() -> None:
    from dataown import __version__

    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == __version__
