"""Tool approval: every gate in design-notes/0004 section 01."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dataown.actions import service as actions
from dataown.application.analyze import analyze_sources
from dataown.interfaces.cli.main import app


@pytest.fixture
def run(tmp_path: Path) -> Path:
    src = tmp_path / "data"
    src.mkdir()
    (src / "t.csv").write_text("id,v\n1,a\n2,b\n3,c\n4,d\n", encoding="utf-8")
    return analyze_sources(src, output_root=tmp_path).run_dir


@pytest.fixture
def allow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    def _allow(*targets: Path) -> None:
        policy = tmp_path / "policy.toml"
        listed = ", ".join(json.dumps(t.as_posix()) for t in targets)
        policy.write_text(
            f"[actions]\nenabled = true\nallowed_targets = [{listed}]\n", encoding="utf-8"
        )
        monkeypatch.setenv("DATAOWN_POLICY", str(policy))

    return _allow


def _finding_ids(run: Path) -> list[str]:
    return [f["id"] for f in json.loads((run / "findings.json").read_text(encoding="utf-8"))]


def test_proposal_never_executes_anything(run: Path, tmp_path: Path) -> None:
    target = tmp_path / "exports" / "out.csv"

    p = actions.propose(run, "export_csv", _finding_ids(run)[:1], target)

    assert p.status == "pending"
    assert not target.exists()


def test_default_policy_is_report_only(run: Path, tmp_path: Path) -> None:
    target = tmp_path / "exports" / "out.csv"
    p = actions.propose(run, "export_csv", _finding_ids(run)[:1], target)

    with pytest.raises(actions.ActionRefused, match="policy"):
        actions.execute(run, p.id, confirmation=p.confirmation_code, decided_by="test")
    assert not target.exists()


def test_wrong_confirmation_code_refuses(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    target = tmp_path / "exports" / "out.csv"
    allow(tmp_path / "exports")
    p = actions.propose(run, "export_csv", _finding_ids(run)[:1], target)

    with pytest.raises(actions.ActionRefused, match="confirmation"):
        actions.execute(run, p.id, confirmation="WRONG1", decided_by="test")
    assert not target.exists()


def test_stale_run_refuses(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    target = tmp_path / "exports" / "out.csv"
    allow(tmp_path / "exports")
    p = actions.propose(run, "export_csv", _finding_ids(run)[:1], target)
    (tmp_path / "data" / "t.csv").write_text("id,v\n9,z\n", encoding="utf-8")

    with pytest.raises(actions.ActionRefused, match="stale"):
        actions.execute(run, p.id, confirmation=p.confirmation_code, decided_by="test")
    assert not target.exists()


def test_approved_export_runs_once_and_is_recorded(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    target = tmp_path / "exports" / "out.csv"
    allow(tmp_path / "exports")
    ids = _finding_ids(run)[:2]
    p = actions.propose(run, "export_csv", ids, target)

    result = actions.execute(run, p.id, confirmation=p.confirmation_code.lower(), decided_by="t")

    assert target.read_text(encoding="utf-8").count("\n") == 3  # header + 2
    assert len(result["action_root"]) == 64
    with pytest.raises(actions.ActionRefused, match="already executed"):
        actions.execute(run, p.id, confirmation=p.confirmation_code, decided_by="t")


def test_sqlite_apply_backs_up_and_inserts_atomically(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    db = tmp_path / "ops" / "ops.db"
    db.parent.mkdir()
    sqlite3.connect(db).close()
    allow(db)
    ids = _finding_ids(run)
    p = actions.propose(run, "sqlite_apply", ids, db)

    result = actions.execute(run, p.id, confirmation=p.confirmation_code, decided_by="t")

    with sqlite3.connect(db) as con:
        assert con.execute("select count(*) from escalations").fetchone() == (len(ids),)
    assert (run / "annex" / "backups" / result["backup"]).is_file()


def test_rejection_is_remembered_for_the_next_proposal(run: Path, tmp_path: Path) -> None:
    target = tmp_path / "exports" / "out.csv"
    ids = _finding_ids(run)[:1]
    first = actions.propose(run, "export_csv", ids, target)
    actions.reject(run, first.id, decided_by="human")

    again = actions.propose(run, "export_csv", ids, target)

    assert again.status == "previously_rejected"


def test_annex_tampering_blocks_execution_and_fails_verify(
    run: Path, tmp_path: Path, allow
) -> None:  # type: ignore[no-untyped-def]
    from dataown.application.verify import verify_run

    target = tmp_path / "exports" / "out.csv"
    allow(tmp_path / "exports")
    p = actions.propose(run, "export_csv", _finding_ids(run)[:1], target)
    chain = run / "annex" / "chain.jsonl"
    chain.write_text(
        chain.read_text(encoding="utf-8").replace("export_csv", "sqlite_apply"), encoding="utf-8"
    )

    assert not verify_run(run).ok
    with pytest.raises(actions.ActionRefused):
        actions.execute(run, p.id, confirmation=p.confirmation_code, decided_by="t")
    assert not target.exists()


def test_targets_inside_report_dataown_are_not_actions(run: Path) -> None:
    with pytest.raises(ValueError, match="Report-DataOwn"):
        actions.propose(run, "export_csv", _finding_ids(run)[:1], run.parent / "x.csv")


def test_cli_approve_refuses_without_a_terminal(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    """An agent driving the CLI through pipes cannot approve."""
    target = tmp_path / "exports" / "out.csv"
    allow(tmp_path / "exports")
    p = actions.propose(run, "export_csv", _finding_ids(run)[:1], target)

    result = CliRunner().invoke(app, ["approve", str(run), p.id], input=p.confirmation_code + "\n")

    assert result.exit_code == 1
    assert "interactive terminal" in result.output
    assert not target.exists()


def test_cli_approve_executes_after_the_human_types_the_code(
    run: Path,
    tmp_path: Path,
    allow,
    monkeypatch: pytest.MonkeyPatch,  # type: ignore[no-untyped-def]
) -> None:
    import dataown.interfaces.cli.main as cli

    target = tmp_path / "exports" / "out.csv"
    allow(tmp_path / "exports")
    p = actions.propose(run, "export_csv", _finding_ids(run)[:1], target)
    monkeypatch.setattr(cli, "_is_interactive", lambda: True)

    result = CliRunner().invoke(app, ["approve", str(run), p.id], input=p.confirmation_code + "\n")

    assert result.exit_code == 0, result.output
    assert "IRREVERSIBLE" in result.output
    assert target.is_file()
