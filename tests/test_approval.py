"""Tool approval: every gate in design-notes/0004 section 01."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import asdict
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dataown.actions import service as actions
from dataown.application.analyze import analyze_sources
from dataown.interfaces.cli.main import app
from dataown.storage.run_store import Annex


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


def test_proposal_never_executes_anything(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    target = tmp_path / "exports" / "out.csv"
    allow(tmp_path / "exports")

    p = actions.propose(run, "export_csv", _finding_ids(run)[:1], target)

    assert p.status == "pending"
    assert not target.exists()


def test_default_policy_refuses_at_propose_time(run: Path, tmp_path: Path) -> None:
    target = tmp_path / "exports" / "out.csv"

    with pytest.raises(actions.ActionRefused, match="policy"):
        actions.propose(run, "export_csv", _finding_ids(run)[:1], target)
    assert not any(e["type"] == "proposal" for e in Annex(run).entries())


def test_target_outside_the_allow_list_refuses_at_propose_time(
    run: Path, tmp_path: Path, allow
) -> None:  # type: ignore[no-untyped-def]
    allow(tmp_path / "exports")

    with pytest.raises(actions.ActionRefused, match="does not permit"):
        actions.propose(run, "export_csv", _finding_ids(run)[:1], tmp_path / "elsewhere" / "o.csv")


def test_wrong_confirmation_code_refuses(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    target = tmp_path / "exports" / "out.csv"
    allow(tmp_path / "exports")
    p = actions.propose(run, "export_csv", _finding_ids(run)[:1], target)

    with pytest.raises(actions.ActionRefused, match="confirmation"):
        actions.begin_approval(run, p.id)
        actions.execute(run, p.id, confirmation="WRONG123", decided_by="test")
    assert not target.exists()


def test_stale_run_refuses(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    target = tmp_path / "exports" / "out.csv"
    allow(tmp_path / "exports")
    p = actions.propose(run, "export_csv", _finding_ids(run)[:1], target)
    (tmp_path / "data" / "t.csv").write_text("id,v\n9,z\n", encoding="utf-8")

    with pytest.raises(actions.ActionRefused, match="stale"):
        actions.execute(
            run, p.id, confirmation=actions.begin_approval(run, p.id), decided_by="test"
        )
    assert not target.exists()


def test_approved_export_runs_once_and_is_recorded(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    target = tmp_path / "exports" / "out.csv"
    allow(tmp_path / "exports")
    ids = _finding_ids(run)[:2]
    p = actions.propose(run, "export_csv", ids, target)

    result = actions.execute(
        run, p.id, confirmation=actions.begin_approval(run, p.id).lower(), decided_by="t"
    )

    assert target.read_text(encoding="utf-8").count("\n") == 3  # header + 2
    assert len(result["action_root"]) == 64
    with pytest.raises(actions.ActionRefused, match="already executed"):
        actions.execute(run, p.id, confirmation=actions.begin_approval(run, p.id), decided_by="t")


def test_sqlite_apply_backs_up_and_inserts_atomically(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    db = tmp_path / "ops" / "ops.db"
    db.parent.mkdir()
    sqlite3.connect(db).close()
    allow(db)
    ids = _finding_ids(run)
    p = actions.propose(run, "sqlite_apply", ids, db)

    result = actions.execute(
        run, p.id, confirmation=actions.begin_approval(run, p.id), decided_by="t"
    )

    with sqlite3.connect(db) as con:
        assert con.execute("select count(*) from escalations").fetchone() == (len(ids),)
    assert (run / "annex" / "backups" / result["backup"]).is_file()


def test_rejection_is_remembered_for_the_next_proposal(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    target = tmp_path / "exports" / "out.csv"
    allow(tmp_path / "exports")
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
        actions.execute(run, p.id, confirmation=actions.begin_approval(run, p.id), decided_by="t")
    assert not target.exists()


def test_targets_inside_report_dataown_are_not_actions(run: Path) -> None:
    with pytest.raises(ValueError, match="Report-DataOwn"):
        actions.propose(run, "export_csv", _finding_ids(run)[:1], run.parent / "x.csv")


def test_cli_approve_refuses_without_a_terminal(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    """An agent driving the CLI through pipes cannot approve."""
    target = tmp_path / "exports" / "out.csv"
    allow(tmp_path / "exports")
    p = actions.propose(run, "export_csv", _finding_ids(run)[:1], target)

    result = CliRunner().invoke(app, ["approve", str(run), p.id], input="AAAAAAAA\n")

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
    monkeypatch.setattr(actions.secrets, "choice", lambda alphabet: "A")

    result = CliRunner().invoke(app, ["approve", str(run), p.id], input="AAAAAAAA\n")

    assert result.exit_code == 0, result.output
    assert "IRREVERSIBLE" in result.output
    assert target.is_file()


def _proposal(run: Path, tmp_path: Path, allow) -> tuple[actions.Proposal, Path]:  # type: ignore[no-untyped-def]
    target = tmp_path / "exports" / "out.csv"
    allow(tmp_path / "exports")
    return actions.propose(run, "export_csv", _finding_ids(run)[:1], target), target


def test_the_old_derived_code_does_not_work(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    p, target = _proposal(run, tmp_path, allow)
    actions.begin_approval(run, p.id)
    derived = hashlib.sha256(("confirm:" + p.id).encode()).hexdigest()[:6].upper()

    with pytest.raises(actions.ActionRefused, match="did not match"):
        actions.execute(run, p.id, confirmation=derived, decided_by="agent")
    assert not target.exists()


def test_nothing_in_the_run_reveals_the_code(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    p, _ = _proposal(run, tmp_path, allow)
    code = actions.begin_approval(run, p.id)

    seen = json.dumps(actions.get_proposal(run, p.id)) + json.dumps(asdict(p))
    for f in run.rglob("*"):
        if f.is_file():
            seen += f.read_text(encoding="utf-8", errors="ignore")

    assert code not in seen
    assert len(code) == 8 and code != actions.begin_approval(run, p.id)


def test_a_code_works_once_and_cannot_be_replayed(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    p, target = _proposal(run, tmp_path, allow)
    code = actions.begin_approval(run, p.id)
    with pytest.raises(actions.ActionRefused, match="did not match"):
        actions.execute(run, p.id, confirmation="WRONGONE", decided_by="t")

    with pytest.raises(actions.ActionRefused, match="no open approval"):
        actions.execute(run, p.id, confirmation=code, decided_by="t")
    assert not target.exists()


def test_an_expired_code_refuses(
    run: Path, tmp_path: Path, allow, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    p, target = _proposal(run, tmp_path, allow)
    code = actions.begin_approval(run, p.id)
    monkeypatch.setattr(actions.time, "time", lambda: 2**40)

    with pytest.raises(actions.ActionRefused, match="expired"):
        actions.execute(run, p.id, confirmation=code, decided_by="t")
    assert not target.exists()


def test_a_code_from_another_proposal_does_not_work(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    first, target = _proposal(run, tmp_path, allow)
    second = actions.propose(run, "export_csv", _finding_ids(run)[:2], target)
    code_first = actions.begin_approval(run, first.id)
    actions.begin_approval(run, second.id)

    with pytest.raises(actions.ActionRefused):
        actions.execute(run, second.id, confirmation=code_first, decided_by="t")
    assert not target.exists()


def test_a_proposal_from_another_run_is_unknown(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    p, _ = _proposal(run, tmp_path, allow)
    other_src = tmp_path / "data2"
    other_src.mkdir()
    (other_src / "u.csv").write_text("id,v\n1,a\n2,b\n", encoding="utf-8")
    other = analyze_sources(other_src, output_root=tmp_path).run_dir

    with pytest.raises(actions.ActionRefused, match="no proposal"):
        actions.begin_approval(other, p.id)
    with pytest.raises(actions.ActionRefused, match="no proposal"):
        actions.execute(other, p.id, confirmation="AAAAAAAA", decided_by="t")


def test_an_old_proposal_must_be_proposed_again(run: Path, tmp_path: Path, allow) -> None:  # type: ignore[no-untyped-def]
    _, target = _proposal(run, tmp_path, allow)
    annex = Annex(run)
    old = next(e["data"] for e in annex.entries() if e["type"] == "proposal")
    legacy = {k: v for k, v in old.items() if k != "code_scheme"} | {"id": "act:legacy0000000000"}
    annex.append("proposal", legacy)

    with pytest.raises(actions.ActionRefused, match="propose the action again"):
        actions.begin_approval(run, legacy["id"])
    with pytest.raises(actions.ActionRefused, match="propose the action again"):
        actions.execute(run, legacy["id"], confirmation="AAAAAAAA", decided_by="t")
    assert not target.exists()
