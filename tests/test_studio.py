"""Studio server: authentication, request hygiene, confinement, and the view model."""

from __future__ import annotations

import http.client
import json
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from dataown.application.analyze import analyze_sources
from dataown.application.studio_view import build_run_view
from dataown.interfaces.studio.server import create_server


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    (ws / "data").mkdir(parents=True)
    rows = ["id,region,amount,placed,email"]
    for i in range(1, 61):
        rows.append(
            f"{i},{'n' if i % 3 else 's'},{i * 2.5},2026-{(i % 6) + 1:02d}-04,u{i}@example.com"
        )
    (ws / "data" / "orders.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (ws / "data" / "memo.md").write_text("# Plan\nShip it.\n\n# Risks\nNone.\n", encoding="utf-8")
    (tmp_path / "outside.csv").write_text("a\n1\n", encoding="utf-8")
    return ws


@pytest.fixture
def run_id(workspace: Path) -> str:
    return analyze_sources(workspace / "data", output_root=workspace).run_id


class Client:
    def __init__(self, port: int, token: str) -> None:
        self.port, self.token = port, token

    def req(
        self,
        method: str,
        path: str,
        body: Any = None,
        *,
        cookie: bool = True,
        headers: dict[str, str] | None = None,
        host: str | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        if cookie:
            h["Cookie"] = f"dataown_token_{self.port}={self.token}"
        if body is not None:
            h["Content-Type"] = "application/json"
            h["Origin"] = f"http://127.0.0.1:{self.port}"
        h.update(headers or {})
        conn.request(method, path, json.dumps(body) if body is not None else None, h)
        r = conn.getresponse()
        data = r.read()
        out = (r.status, {k.lower(): v for k, v in r.getheaders()}, data)
        conn.close()
        return out

    def json(self, *a: Any, **k: Any) -> tuple[int, Any]:
        status, _, data = self.req(*a, **k)
        return status, json.loads(data or b"null")


@pytest.fixture
def studio(workspace: Path, run_id: str) -> Iterator[Client]:
    server, state = create_server([workspace])
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield Client(state.port, state.token)
    server.shutdown()
    server.server_close()


def test_api_requires_the_launch_token(studio: Client, run_id: str) -> None:
    assert studio.req("GET", "/api/runs", cookie=False)[0] == 401
    assert studio.req("GET", f"/api/runs/{run_id}", cookie=False)[0] == 401
    assert studio.req("GET", f"/runs/{run_id}/report.html", cookie=False)[0] == 401
    bad = studio.req(
        "GET", "/api/runs", cookie=False, headers={"Cookie": f"dataown_token_{studio.port}=nope"}
    )
    assert bad[0] == 401


def test_opening_the_launch_link_sets_a_strict_cookie(studio: Client) -> None:
    status, headers, _ = studio.req("GET", f"/?token={studio.token}", cookie=False)

    assert status == 302 and headers["location"] == "/"
    cookie = headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert studio.req("GET", "/?token=wrong", cookie=False)[0] == 401


def test_the_page_forbids_inline_and_remote_code(studio: Client) -> None:
    status, headers, body = studio.req("GET", "/")

    assert status == 200 and b'<script src="/static/app.js">' in body
    csp = headers["content-security-policy"]
    assert "script-src 'self'" in csp and "'unsafe-inline'" not in csp.split("style-src")[0]
    assert "frame-ancestors 'none'" in csp
    assert b"<script>" not in body


def test_a_foreign_host_header_is_refused_to_stop_dns_rebinding(studio: Client) -> None:
    assert studio.req("GET", "/api/runs", host="evil.example.com")[0] == 421
    assert studio.req("GET", "/api/runs", host=f"evil.example.com:{studio.port}")[0] == 421


def test_mutating_requests_need_json_and_a_matching_origin(studio: Client) -> None:
    ok = {"path": "data", "fan_in": 5}
    assert (
        studio.req("POST", "/api/analyze", ok, headers={"Origin": "http://evil.example.com"})[0]
        == 403
    )
    form = studio.req(
        "POST",
        "/api/analyze",
        None,
        headers={
            "Origin": f"http://127.0.0.1:{studio.port}",
            "Content-Type": "text/plain",
            "Content-Length": "2",
        },
    )
    assert form[0] in (400, 415)


def test_run_list_and_view_model(studio: Client, run_id: str) -> None:
    status, listing = studio.json("GET", "/api/runs")
    assert status == 200 and listing["runs"][0]["run_id"] == run_id

    status, view = studio.json("GET", f"/api/runs/{run_id}")
    assert status == 200
    assert view["run"]["status"] == "complete" and view["figures"]["tables"] == 1
    assert view["figures"]["documents"] == 1
    assert [c["title"] for c in view["graph"]["columns"]] == [
        "Sources",
        "Facts",
        "Batches",
        "Synthesis",
        "Report",
    ]
    assert (
        view["events"][0]["type"] == "run.started" and view["events"][-1]["type"] == "run.committed"
    )
    assert view["findings"] and all(f["holders"] for f in view["findings"])
    assert any(c.startswith("<figure") for t in view["tables"] for c in t["charts"])


def test_run_ids_cannot_escape_the_reports_folder(studio: Client, run_id: str) -> None:
    for bad in ("..", "../x", "20261203T083326Z-zzzzzzzz", "%2e%2e%2f", run_id + "/../.."):
        status, _ = studio.json("GET", f"/api/runs/{bad}")
        assert status in (400, 404), bad
    assert studio.req("GET", "/static/../server.py")[0] == 404
    assert studio.req("GET", "/static/index.html")[0] == 404


def test_report_is_served_sandboxed(studio: Client, run_id: str) -> None:
    status, headers, body = studio.req("GET", f"/runs/{run_id}/report.html")

    assert status == 200 and b"DataOwn" in body
    assert headers["content-security-policy"] == "sandbox allow-scripts"
    assert headers["x-content-type-options"] == "nosniff"


def test_verify_detects_a_changed_source(studio: Client, run_id: str, workspace: Path) -> None:
    assert studio.json("POST", f"/api/runs/{run_id}/verify", {})[1]["ok"] is True
    (workspace / "data" / "memo.md").write_text("# changed\n", encoding="utf-8")

    result = studio.json("POST", f"/api/runs/{run_id}/verify", {})[1]

    assert result["ok"] is False and any("memo.md" in p for p in result["problems"])


def test_analysis_is_confined_to_the_roots(studio: Client, workspace: Path) -> None:
    outside = workspace.parent / "outside.csv"

    status, body = studio.json("POST", "/api/analyze", {"path": str(outside), "fan_in": 5})

    assert status == 400 and "outside the configured roots" in body["error"]
    assert not (workspace.parent / "Report-DataOwn").exists()
    assert studio.json("POST", "/api/analyze", {"path": "data", "fan_in": 7})[0] == 400


def test_starting_an_analysis_creates_a_new_run(studio: Client, run_id: str) -> None:
    status, job = studio.json("POST", "/api/analyze", {"path": "data", "fan_in": 5})
    assert status == 202

    deadline = time.time() + 60
    while time.time() < deadline:
        state = studio.json("GET", f"/api/jobs/{job['id']}")[1]
        if state["state"] != "running":
            break
        time.sleep(0.2)

    assert state["state"] == "done", state
    runs = studio.json("GET", "/api/runs")[1]["runs"]
    assert state["run_id"] in [r["run_id"] for r in runs] and len(runs) == 2


def test_view_model_survives_a_run_with_set_aside_files(workspace: Path) -> None:
    (workspace / "data" / "bad.parquet").write_bytes(b"not parquet")
    run = analyze_sources(workspace / "data", output_root=workspace)

    view = build_run_view(run.run_dir)

    assert view["quarantined"] and view["quarantined"][0]["path"] == "bad.parquet"
    stages = {n["stage"] for c in view["graph"]["columns"] for n in c["nodes"]}
    assert {"source", "err", "fact", "batch", "root"} <= stages


def test_view_model_of_an_inspect_only_run(workspace: Path) -> None:
    from dataown.application.inspect import inspect_sources

    run = inspect_sources(workspace / "data", output_root=workspace)

    view = build_run_view(run.run_dir)

    assert view["figures"]["tables"] == 0 and view["findings"] == []
    assert view["run"]["has_report_html"] is False


def test_the_static_app_has_no_inline_code_or_style_attributes() -> None:
    """The page policy forbids both, so the shipped files must not contain them."""
    from importlib import resources

    root = resources.files("dataown.interfaces.studio").joinpath("static")
    html = root.joinpath("index.html").read_text(encoding="utf-8")
    js = root.joinpath("app.js").read_text(encoding="utf-8")

    assert "<script>" not in html and " onclick=" not in html and 'style="' not in html
    assert 'style="' not in js and "style='" not in js and "eval(" not in js
    assert "innerHTML" in js  # charts are server-escaped SVG; see design-notes/0006


def test_studio_command_refuses_a_missing_root(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from dataown.interfaces.cli.main import app

    result = CliRunner().invoke(app, ["studio", "--root", str(tmp_path / "nope")])

    assert result.exit_code == 2


def test_the_server_binds_to_loopback_only(workspace: Path) -> None:
    server, _ = create_server([workspace])
    try:
        assert server.server_address[0] == "127.0.0.1"
    finally:
        server.server_close()


def test_only_one_analysis_runs_at_a_time(workspace: Path) -> None:
    server, state = create_server([workspace])
    try:
        state.start_job("data", 5)
        with pytest.raises(RuntimeError, match="already running"):
            state.start_job("data", 5)
        deadline = time.time() + 60
        while state.running() and time.time() < deadline:
            time.sleep(0.1)
    finally:
        server.server_close()


def test_every_node_has_a_card(studio: Client, run_id: str) -> None:
    view = studio.json("GET", f"/api/runs/{run_id}")[1]

    nodes = [n for col in view["graph"]["columns"] for n in col["nodes"]]
    assert nodes
    for n in nodes:
        card = n["card"]
        assert card["kicker"] and card["icon"] and card["desc"] and len(card["meta"]) == 2
    kickers = {n["card"]["kicker"] for n in nodes}
    assert {"Report root", "Batch", "Table", "Document"} <= kickers
    table = next(n for n in nodes if n["card"]["kicker"] == "Table")
    assert table["card"]["desc"].startswith("60 rows")
    assert "withheld" in table["card"]["desc"]  # the email column


def test_notes_are_saved_in_the_annex_and_leave_the_report_intact(
    studio: Client, run_id: str
) -> None:
    view = studio.json("GET", f"/api/runs/{run_id}")[1]
    finding = view["findings"][0]["id"]

    status, note = studio.json(
        "POST",
        f"/api/runs/{run_id}/notes",
        {"target": finding, "text": "Checked with finance.\x07"},
    )

    assert status == 201 and note["text"] == "Checked with finance."
    after = studio.json("GET", f"/api/runs/{run_id}")[1]
    assert [n["text"] for n in after["notes"] if n["target"] == finding] == [
        "Checked with finance."
    ]
    assert any(e["type"] == "annex.note" for e in after["events"])
    assert studio.json("POST", f"/api/runs/{run_id}/verify", {})[1]["ok"] is True


def test_bad_notes_are_refused(studio: Client, run_id: str) -> None:
    path = f"/api/runs/{run_id}/notes"
    assert studio.json("POST", path, {"target": "nope", "text": "x"})[0] == 400
    assert studio.json("POST", path, {"target": "run", "text": "   "})[0] == 400
    assert studio.json("POST", path, {"target": "run", "text": "x" * 2001})[0] == 400
    assert studio.json("POST", path, {"target": "run"})[0] == 400
    foreign = studio.req(
        "POST", path, {"target": "run", "text": "hi"}, headers={"Origin": "http://evil.example.com"}
    )
    assert foreign[0] == 403


def test_artifacts_download_from_an_allowlist_only(studio: Client, run_id: str) -> None:
    status, headers, body = studio.req("GET", f"/runs/{run_id}/files/REPORT.md")
    assert status == 200 and body.startswith(b"# DataOwn analysis report")
    assert headers["content-disposition"].startswith("attachment;")

    for name in ("graph.json", "findings.json", "events.jsonl", "run-manifest.json"):
        assert studio.req("GET", f"/runs/{run_id}/files/{name}")[0] == 200
    for bad in ("report.html", "..", "annex", "batches", "sandbox", "x.json"):
        assert studio.req("GET", f"/runs/{run_id}/files/{bad}")[0] in (400, 404), bad
    assert studio.req("GET", f"/runs/{run_id}/files/REPORT.md", cookie=False)[0] == 401


def test_a_set_aside_file_says_so_on_its_source_card(workspace: Path) -> None:
    (workspace / "data" / "bad.parquet").write_bytes(b"not parquet")
    run = analyze_sources(workspace / "data", output_root=workspace)

    nodes = [n for c in build_run_view(run.run_dir)["graph"]["columns"] for n in c["nodes"]]

    src = next(n for n in nodes if n["type"] == "SourceAsset" and n["src"] == "bad.parquet")
    assert src["card"]["meta"][1] == "SET ASIDE"


def test_chart_axes_use_readable_numbers() -> None:
    from dataown.reporting.charts import _num

    assert [_num(48250), _num(1_234_567), _num(18.07), _num(0)] == ["48,250", "1.23M", "18.07", "0"]
