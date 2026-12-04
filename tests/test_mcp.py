"""MCP server behavior through a real MCP client (in-process JSON-RPC, plus one stdio run)."""

from __future__ import annotations

import json
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client, StdioServerParameters
from mcp.types import ElicitResult

from dataown.actions import service as actions
from dataown.interfaces.mcp.server import MAX_RESULT_BYTES, Approval, build_server


@pytest.fixture
def root(tmp_path: Path) -> Path:
    r = tmp_path / "ws"
    (r / "data").mkdir(parents=True)
    rows = ["id,name,amount"] + [f"{i},n{i},{i}" for i in range(1, 30)]
    (r / "data" / "orders.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (tmp_path / "outside.csv").write_text("a\n1\n", encoding="utf-8")
    return r


Elicit = Callable[[Any, Any], Awaitable[ElicitResult]]


def call(root: Path, tool: str, args: dict[str, Any], elicit: Elicit | None = None) -> Any:
    async def go() -> Any:
        kwargs: dict[str, Any] = {"mode": "legacy"}
        if elicit is not None:
            kwargs["elicitation_callback"] = elicit
        async with Client(build_server([root]), **kwargs) as c:
            return await c.call_tool(tool, args)

    return anyio.run(go)


def ok(result: Any) -> dict[str, Any]:
    assert not result.is_error, result.content
    return result.structured_content  # type: ignore[no-any-return]


def test_tools_carry_honest_annotations(root: Path) -> None:
    async def go() -> Any:
        async with Client(build_server([root]), mode="legacy") as c:
            return (await c.list_tools()).tools

    tools = {t.name: t.annotations for t in anyio.run(go)}

    assert tools["execute_action"].destructive_hint is True
    for name in ("list_runs", "verify", "get_report", "list_findings", "explain", "get_batch"):
        assert tools[name].read_only_hint is True, name


def test_paths_outside_the_roots_are_refused(root: Path) -> None:
    result = call(root, "analyze", {"path": str(root.parent / "outside.csv")})

    assert result.is_error
    assert not (root.parent / "Report-DataOwn").exists()


def test_analyze_then_read_bounded_results(root: Path) -> None:
    run = ok(call(root, "analyze", {"path": "data"}))
    found = ok(call(root, "list_findings", {"run_id": run["run_id"], "limit": 2}))
    page = ok(call(root, "get_report", {"run_id": run["run_id"], "max_chars": 500}))

    assert len(found["findings"]) == 2 and found["next_cursor"] == 2
    assert len(page["text"]) == 500 and page["next_offset"] == 500
    trace = ok(
        call(root, "explain", {"run_id": run["run_id"], "node_id": found["findings"][0]["id"]})
    )
    assert trace["sources"] == ["orders.csv"]  # relative to the analyzed folder


def test_results_never_exceed_the_byte_cap(root: Path) -> None:
    run = ok(call(root, "analyze", {"path": "data"}))
    result = call(root, "list_findings", {"run_id": run["run_id"], "limit": 100})

    assert len(json.dumps(result.structured_content).encode()) <= MAX_RESULT_BYTES


def test_sub_agent_round_trip_accepts_only_cited_findings(root: Path) -> None:
    run = ok(call(root, "analyze", {"path": "data"}))["run_id"]
    batch_id = ok(call(root, "list_batches", {"run_id": run}))["batches"][0]["batch_id"]
    batch = ok(call(root, "get_batch", {"run_id": run, "batch_id": batch_id}))
    pid = batch["packets"][0]["id"]

    out = ok(
        call(
            root,
            "submit_batch_analysis",
            {
                "run_id": run,
                "batch_id": batch_id,
                "analyst": "claude-subagent-1",
                "findings": [
                    {"claim": "Amounts rise steadily with id.", "evidence": [pid], "severity": 1},
                    {"claim": "Invented from nowhere.", "evidence": ["pkt:ffffffffffffffff"]},
                ],
            },
        )
    )

    assert out["accepted"] == 1 and len(out["rejected"]) == 1
    assert ok(call(root, "verify", {"run_id": run}))["ok"]  # annex does not alter the root


def _proposal(root: Path, tmp_path: Path) -> tuple[str, str, Path]:
    run = ok(call(root, "analyze", {"path": "data"}))["run_id"]
    fid = ok(call(root, "list_findings", {"run_id": run}))["findings"][0]["id"]
    target = tmp_path / "exports" / "out.csv"
    prop = ok(
        call(
            root,
            "propose_action",
            {"run_id": run, "kind": "export_csv", "finding_ids": [fid], "target": str(target)},
        )
    )
    return run, prop["proposal_id"], target


@pytest.fixture
def allow_exports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    policy = tmp_path / "policy.toml"
    policy.write_text(
        "[actions]\nenabled = true\nallowed_targets = ["
        + json.dumps((tmp_path / "exports").as_posix())
        + "]\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("DATAOWN_POLICY", str(policy))


def test_execute_without_elicitation_support_fails_closed(
    root: Path, tmp_path: Path, allow_exports: None
) -> None:
    run, pid, target = _proposal(root, tmp_path)

    result = call(root, "execute_action", {"run_id": run, "proposal_id": pid})

    assert result.is_error
    assert not target.exists()


def test_human_decline_rejects_and_executes_nothing(
    root: Path, tmp_path: Path, allow_exports: None
) -> None:
    run, pid, target = _proposal(root, tmp_path)

    async def decline(_ctx: Any, _params: Any) -> ElicitResult:
        return ElicitResult(action="decline")

    out = ok(call(root, "execute_action", {"run_id": run, "proposal_id": pid}, decline))

    assert out == {"executed": False, "decision": "decline"}
    assert not target.exists()


def test_human_accept_with_the_code_executes(
    root: Path, tmp_path: Path, allow_exports: None
) -> None:
    run, pid, target = _proposal(root, tmp_path)
    seen: list[str] = []

    async def human(_ctx: Any, params: Any) -> ElicitResult:
        seen.append(params.message)
        code = params.message.split("type the code ")[1][:8]
        return ElicitResult(action="accept", content={"confirmation_code": code})

    out = ok(call(root, "execute_action", {"run_id": run, "proposal_id": pid}, human))

    assert out["executed"] is True and target.is_file()
    assert "IRREVERSIBLE" in seen[0]


def test_an_agent_guessing_the_code_is_refused(
    root: Path, tmp_path: Path, allow_exports: None
) -> None:
    run, pid, target = _proposal(root, tmp_path)

    async def bad(_ctx: Any, _params: Any) -> ElicitResult:
        return ElicitResult(action="accept", content={"confirmation_code": "AAAAAAAA"})

    assert call(root, "execute_action", {"run_id": run, "proposal_id": pid}, bad).is_error
    assert not target.exists()


def test_real_stdio_server_starts_and_answers(root: Path) -> None:
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "dataown", "mcp", "--root", str(root)]
    )

    async def go() -> Any:
        async with Client(params) as c:
            return await c.call_tool("list_runs", {})

    result = anyio.run(go)
    assert not result.is_error
    assert result.structured_content["total"] == 0


def test_bad_model_name_is_an_error_not_a_run(root: Path) -> None:
    result = call(root, "analyze", {"path": "data", "analyst": "ollama:x; http://evil"})

    assert result.is_error


def test_negative_paging_values_are_refused(root: Path) -> None:
    assert call(root, "list_runs", {"cursor": -1}).is_error
    assert call(root, "list_runs", {"limit": -5}).is_error is False  # limit is clamped to 1


def test_get_report_refuses_a_negative_offset(root: Path) -> None:
    run = ok(call(root, "analyze", {"path": "data"}))["run_id"]

    assert call(root, "get_report", {"run_id": run, "offset": -1}).is_error
    assert not call(root, "get_report", {"run_id": run, "offset": 0}).is_error


def test_run_id_with_a_trailing_newline_is_refused_without_echo(root: Path) -> None:
    run = ok(call(root, "analyze", {"path": "data"}))["run_id"]

    result = call(root, "verify", {"run_id": run + "\n"})

    assert result.is_error
    assert run not in json.dumps([c.model_dump() for c in result.content])


def test_propose_action_refuses_a_target_the_policy_forbids(
    root: Path, tmp_path: Path, allow_exports: None
) -> None:
    run = ok(call(root, "analyze", {"path": "data"}))["run_id"]
    fid = ok(call(root, "list_findings", {"run_id": run}))["findings"][0]["id"]
    out = call(
        root,
        "propose_action",
        {
            "run_id": run,
            "kind": "export_csv",
            "finding_ids": [fid],
            "target": str(tmp_path / "no.csv"),
        },
    )

    assert out.is_error


def test_approval_form_states_the_real_code_length() -> None:
    hint = Approval.model_fields["confirmation_code"].description or ""
    assert f"{actions.CODE_LENGTH}-character" in hint
