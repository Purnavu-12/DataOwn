"""DataOwn MCP server (stdio). Launch: ``dataown mcp --root <folder> [--root ...]``.

Every path argument must resolve inside a configured root; run ids must match
the run-id pattern and exist under ``<root>/Report-DataOwn/``. Results are
bounded (``MAX_RESULT_BYTES``, ``limit``/``cursor``) so a large table or log
never floods the client's context. Failures raise, which the SDK returns as
``isError: true`` results, never as success text.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, ParamSpec, TypeVar

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError as SdkToolError
from mcp.types import ClientCapabilities, ElicitationCapability, ToolAnnotations
from pydantic import BaseModel, Field

from dataown import __version__
from dataown.actions import service as actions
from dataown.application import external
from dataown.application.analyze import analyze_sources
from dataown.application.inspect import inspect_sources
from dataown.application.lineage_query import ancestors
from dataown.application.verify import verify_run
from dataown.domain.canonical import MANIFEST_NAME, REPORT_DIR_NAME

MAX_RESULT_BYTES = 24_000
MAX_LIMIT = 100
P = ParamSpec("P")
T = TypeVar("T")
RUN_ID = re.compile(r"^\d{8}T\d{6}Z-[0-9a-f]{8}$")

INSTRUCTIONS = (
    "DataOwn analyzes local data files read-only and writes verifiable reports under "
    "Report-DataOwn/. Use analyze, then read list_findings and get_report. Never ask for raw "
    "rows: use get_batch for sanitized evidence. execute_action is irreversible and always asks "
    "the human through an elicitation form."
)


class ToolError(SdkToolError):
    """An anticipated failure. The SDK returns its message to the agent with is_error=True.

    Any other exception is a crash: the agent sees only "Error executing tool <name>".
    """


ANTICIPATED = (ValueError, FileNotFoundError, PermissionError, actions.ActionRefused)


def _guard(fn: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
    try:
        return fn(*args, **kwargs)
    except ANTICIPATED as exc:
        raise ToolError(str(exc)) from exc


def _cap(payload: dict[str, Any]) -> dict[str, Any]:
    """Shrink list fields until the JSON fits MAX_RESULT_BYTES; say what was dropped."""
    text = json.dumps(payload, default=str)
    if len(text.encode()) <= MAX_RESULT_BYTES:
        return payload
    out = dict(payload)
    for key in sorted(
        (k for k, v in out.items() if isinstance(v, list)),
        key=lambda k: -len(json.dumps(out[k], default=str)),
    ):
        items = out[key]
        while items and len(json.dumps(out, default=str).encode()) > MAX_RESULT_BYTES:
            items = items[: len(items) // 2]
            out[key] = items
        out["truncated"] = {
            "field": key,
            "kept": len(items),
            "hint": "narrow the query or page with cursor/limit",
        }
    if len(json.dumps(out, default=str).encode()) > MAX_RESULT_BYTES:
        return {
            "truncated": True,
            "hint": "result too large; read the artifact file instead",
            "keys": sorted(payload),
        }
    return out


class Roots:
    def __init__(self, roots: list[Path]) -> None:
        if not roots:
            raise ValueError("at least one --root is required")
        self.roots = [r.resolve() for r in roots]

    def path(self, raw: str) -> Path:
        p = Path(raw)
        p = (self.roots[0] / p).resolve() if not p.is_absolute() else p.resolve()
        if not any(p == r or p.is_relative_to(r) for r in self.roots):
            raise ToolError(f"{raw!r} is outside the configured roots")
        if not p.exists():
            raise ToolError(f"{raw!r} does not exist")
        return p

    def run(self, run_id: str) -> Path:
        if not RUN_ID.match(run_id):
            raise ToolError("run_id must look like 20261203T083326Z-a8f1f16b")
        for r in self.roots:
            candidate = r / REPORT_DIR_NAME / run_id
            if (candidate / MANIFEST_NAME).is_file():
                return candidate
        raise ToolError(f"no committed run {run_id} under the configured roots")

    def all_runs(self) -> list[Path]:
        found = []
        for r in self.roots:
            reports = r / REPORT_DIR_NAME
            if reports.is_dir():
                found += [
                    d
                    for d in reports.iterdir()
                    if RUN_ID.match(d.name) and (d / MANIFEST_NAME).is_file()
                ]
        return sorted(found, key=lambda d: d.name, reverse=True)


class Approval(BaseModel):
    """Elicitation form shown to the human before an irreversible action."""

    confirmation_code: str = Field(description="Type the 6-character code shown in the message")


def build_server(roots: list[Path]) -> MCPServer:
    allowed = Roots(roots)
    server = MCPServer("dataown", instructions=INSTRUCTIONS)
    reads = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
    writes_report = ToolAnnotations(
        read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False
    )

    @server.tool(annotations=reads)
    def list_runs(limit: int = 20, cursor: int = 0) -> dict[str, Any]:
        """List committed runs, newest first."""
        runs = allowed.all_runs()
        limit = max(1, min(limit, MAX_LIMIT))
        page = runs[cursor : cursor + limit]
        items = []
        for d in page:
            m = json.loads((d / MANIFEST_NAME).read_text(encoding="utf-8"))
            items.append(
                {
                    "run_id": d.name,
                    "command": m["command"],
                    "status": m["status"],
                    "files": len(m["sources"]),
                    "report_root": m["report_root"],
                }
            )
        nxt = cursor + limit if cursor + limit < len(runs) else None
        return _cap({"runs": items, "next_cursor": nxt, "total": len(runs)})

    @server.tool(annotations=writes_report)
    def inspect(path: str) -> dict[str, Any]:
        """Inventory a file or folder read-only. Writes only a new Report-DataOwn run."""
        src = allowed.path(path)
        r = inspect_sources(src, output_root=_owner_root(allowed, src))
        return {
            "run_id": r.run_id,
            "report_root": r.report_root,
            "files": len(r.assets),
            "status": "complete" if r.sources_unchanged else "failed",
        }

    @server.tool(annotations=writes_report)
    def analyze(path: str, fan_in: int = 5, analyst: str | None = None) -> dict[str, Any]:
        """Extract and analyze tables and documents (sandboxed, read-only). Summary only.
        analyst: optional "ollama:<model>" to add a local model's cited findings."""
        if fan_in not in (5, 10):
            raise ToolError("fan_in must be 5 or 10")
        src = allowed.path(path)
        r = _guard(
            analyze_sources,
            src,
            output_root=_owner_root(allowed, src),
            fan_in=fan_in,
            analyst=analyst,
        )
        return _cap(
            {
                "run_id": r.run_id,
                "status": r.status,
                "report_root": r.report_root,
                "findings": len(r.findings),
                "batches": r.batches,
                "quarantined": r.quarantined,
                "cache_hits": r.cache_hits,
                "prior_report_root": r.prior_root,
                "next": "list_findings, get_report or get_batch",
            }
        )

    @server.tool(annotations=reads)
    def verify(run_id: str) -> dict[str, Any]:
        """Recompute a run's report root and re-hash its sources."""
        rep = verify_run(allowed.run(run_id))
        return {"ok": rep.ok, "report_root": rep.report_root, "problems": rep.problems[:50]}

    @server.tool(annotations=reads)
    def get_report(run_id: str, offset: int = 0, max_chars: int = 8000) -> dict[str, Any]:
        """Read REPORT.md in bounded chunks. Page with offset."""
        text = (allowed.run(run_id) / "REPORT.md").read_text(encoding="utf-8")
        max_chars = max(500, min(max_chars, 16_000))
        chunk = text[offset : offset + max_chars]
        nxt = offset + max_chars if offset + max_chars < len(text) else None
        return {"text": chunk, "next_offset": nxt, "total_chars": len(text)}

    @server.tool(annotations=reads)
    def list_findings(
        run_id: str, min_severity: int = 0, limit: int = 25, cursor: int = 0
    ) -> dict[str, Any]:
        """List findings, most severe first. Each cites evidence node ids."""
        run = allowed.run(run_id)
        path = run / "findings.json"
        found = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
        found = [f for f in found if f["severity"] >= min_severity]
        limit = max(1, min(limit, MAX_LIMIT))
        nxt = cursor + limit if cursor + limit < len(found) else None
        return _cap(
            {"findings": found[cursor : cursor + limit], "next_cursor": nxt, "total": len(found)}
        )

    @server.tool(annotations=reads)
    def explain(run_id: str, node_id: str, max_depth: int = 6) -> dict[str, Any]:
        """Trace a finding or node to its evidence, facts and source files."""
        return _cap(
            _guard(ancestors, allowed.run(run_id), node_id, max_depth=max(1, min(max_depth, 12)))
        )

    @server.tool(name="list_batches", annotations=reads)
    def list_batches_tool(run_id: str) -> dict[str, Any]:
        """List evidence batches available for sub-agent analysis."""
        return _cap({"batches": _guard(external.list_batches, allowed.run(run_id))})

    @server.tool(annotations=reads)
    def get_batch(run_id: str, batch_id: str) -> dict[str, Any]:
        """Sanitized evidence packets of one batch (5 or 10 packets). No raw rows."""
        return _cap(_guard(external.read_batch, allowed.run(run_id), batch_id))

    @server.tool(annotations=writes_report)
    def submit_batch_analysis(
        run_id: str, batch_id: str, analyst: str, findings: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """Hand back a sub-agent's findings for one batch. Each finding: claim, evidence
        (packet ids from this batch), severity 0-3. Invalid findings are rejected."""
        return _guard(
            external.submit_batch_analysis, allowed.run(run_id), batch_id, analyst, findings
        )

    @server.tool(annotations=writes_report)
    def propose_action(
        run_id: str, kind: str, finding_ids: list[str], target: str
    ) -> dict[str, Any]:
        """Propose an irreversible action (export_csv or sqlite_apply). Does NOT execute.
        A human must approve it with execute_action or `dataown approve`."""
        t = Path(target).resolve()
        try:
            p = actions.propose(allowed.run(run_id), kind, finding_ids, t)
        except (ValueError, actions.ActionRefused) as exc:
            raise ToolError(str(exc)) from exc
        return {
            "proposal_id": p.id,
            "status": p.status,
            "preview": p.preview,
            "next": "ask the human to approve: execute_action or `dataown approve`",
        }

    @server.tool(
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=True
        )
    )
    async def execute_action(run_id: str, proposal_id: str, ctx: Context) -> dict[str, Any]:
        """IRREVERSIBLE. Asks the human through an elicitation form, then executes."""
        run = allowed.run(run_id)
        try:
            prop = actions.get_proposal(run, proposal_id)
        except actions.ActionRefused as exc:
            raise ToolError(str(exc)) from exc
        if prop["state"] == "previously_rejected":
            raise ToolError(
                "the human rejected this action before; a human must use"
                " `dataown approve` in a terminal to override"
            )
        session = ctx.request_context.session
        if not session.check_client_capability(
            ClientCapabilities(elicitation=ElicitationCapability())
        ):
            raise ToolError(
                "this client cannot ask the human (no elicitation support); "
                "run `dataown approve` in a terminal instead"
            )
        pv = prop["preview"]
        message = (
            f"DataOwn wants to perform an IRREVERSIBLE action.\n"
            f"Action: {pv['kind']}\nEffect: {pv['effect']}\nRows: {pv['rows']}\n"
            f"Run: {run_id}\nTo approve, type the code {prop['confirmation_code']}."
            f" Decline to reject."
        )
        answer = await ctx.elicit(message, Approval)
        if answer.action != "accept":
            actions.reject(run, proposal_id, decided_by=f"mcp-human:{answer.action}")
            return {"executed": False, "decision": answer.action}
        try:
            result = actions.execute(
                run,
                proposal_id,
                confirmation=answer.data.confirmation_code,
                decided_by="mcp-human:accept",
            )
        except actions.ActionRefused as exc:
            raise ToolError(f"refused: {exc}") from exc
        return {"executed": True, **result}

    @server.resource("dataown://version")
    def version() -> str:
        return __version__

    return server


def _owner_root(allowed: Roots, src: Path) -> Path:
    """Report-DataOwn goes in the configured root that contains the source."""
    return next(r for r in allowed.roots if src == r or src.is_relative_to(r))


def serve_stdio(roots: list[Path]) -> None:
    build_server(roots).run(transport="stdio")
