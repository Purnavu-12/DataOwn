"""``dataown`` command line. A thin adapter: parsing and printing only.

Every command has a ``--json`` mode whose stdout is a single JSON object, so
coding agents and scripts can call DataOwn without scraping human output.
Exit codes: 0 success, 1 run, verification or approval failure, 2 usage error.

``approve`` is the one command meant only for a human: it refuses to run
without an interactive terminal.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer

from dataown import __version__
from dataown.actions import service as actions
from dataown.application.analyze import AnalyzeResult, analyze_sources
from dataown.application.inspect import inspect_sources
from dataown.application.verify import verify_run

app = typer.Typer(
    name="dataown",
    help="Local-first data analysis with deterministic facts and verifiable lineage.",
    no_args_is_help=True,
    add_completion=False,
)

JsonFlag = Annotated[bool, typer.Option("--json", help="Print one JSON object to stdout.")]
OutputRoot = Annotated[
    Path | None,
    typer.Option(help="Folder that will contain Report-DataOwn/. Defaults to the CWD."),
]
AnalystOpt = Annotated[
    str | None,
    typer.Option(help="Also ask a local model: ollama:<model>. Loopback only."),
]
ShowPaths = Annotated[
    bool,
    typer.Option(
        "--show-paths", help="Name files in report.html (names that look personal stay hidden)."
    ),
]
RunDir = Annotated[
    Path, typer.Argument(exists=True, file_okay=False, help="A Report-DataOwn run directory.")
]


def _emit(payload: dict[str, object], as_json: bool, human: str) -> None:
    typer.echo(json.dumps(payload, indent=2) if as_json else human)


def _print_version(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit


@app.callback()
def _root(
    version: Annotated[
        bool,
        typer.Option(
            "--version", callback=_print_version, is_eager=True, help="Show the version and exit."
        ),
    ] = False,
) -> None:
    """Local-first data analysis with deterministic facts and verifiable lineage."""


@app.command()
def inspect(
    source: Annotated[
        Path, typer.Argument(exists=True, readable=True, help="A file or folder to inventory.")
    ],
    output_root: OutputRoot = None,
    as_json: JsonFlag = False,
) -> None:
    """Inventory sources read-only and commit a verifiable run under Report-DataOwn/."""
    result = inspect_sources(source, output_root=output_root)
    status = "complete" if result.sources_unchanged else "failed"
    payload: dict[str, object] = {
        "status": status,
        "run_id": result.run_id,
        "run_dir": str(result.run_dir),
        "report_root": result.report_root,
        "files": len(result.assets),
        "errors": sum(1 for a in result.assets if a.error),
    }
    _emit(
        payload,
        as_json,
        f"{status}: {len(result.assets)} file(s) inventoried\n"
        f"run:  {result.run_dir}\nroot: {result.report_root}",
    )
    if not result.sources_unchanged:
        raise typer.Exit(code=1)


@app.command()
def analyze(
    source: Annotated[
        Path, typer.Argument(exists=True, readable=True, help="A file or folder to analyze.")
    ],
    output_root: OutputRoot = None,
    fan_in: Annotated[int, typer.Option(help="Evidence packets per batch: 5 or 10.")] = 5,
    memory_limit: Annotated[str, typer.Option(help="DuckDB memory cap per profiler.")] = "512MB",
    workers: Annotated[int | None, typer.Option(help="Parallel profiler sub-agents.")] = None,
    no_memory: Annotated[bool, typer.Option("--no-memory", help="Ignore and skip memory.")] = False,
    analyst: AnalystOpt = None,
    show_paths: ShowPaths = False,
    as_json: JsonFlag = False,
) -> None:
    """Extract tables and documents in a sandbox, analyze in batches, commit one report."""
    if fan_in not in (5, 10):
        raise typer.BadParameter("must be 5 or 10", param_hint="--fan-in")
    progress: Callable[[str], None] | None = (
        None if as_json else (lambda m: typer.echo(m, err=True))
    )
    try:
        r = analyze_sources(
            source,
            output_root=output_root,
            fan_in=fan_in,
            memory_limit=memory_limit,
            workers=workers,
            use_memory=not no_memory,
            analyst=analyst,
            show_paths=show_paths,
            progress=progress,
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="--analyst") from exc
    payload: dict[str, object] = {
        "status": r.status,
        "run_id": r.run_id,
        "run_dir": str(r.run_dir),
        "report_root": r.report_root,
        "files": len(r.assets),
        "findings": len(r.findings),
        "batches": r.batches,
        "analyzed": r.analyzed,
        "quarantined": r.quarantined,
        "quarantine_reasons": r.quarantine_reasons,
        "cache_hits": r.cache_hits,
        "prior_report_root": r.prior_root,
        "model_note": r.model_note,
    }
    human = (
        f"{r.status}: {len(r.findings)} finding(s)\nrun:  {r.run_dir}\nroot: {r.report_root}\n"
        f"open: {r.run_dir / 'report.html'}" + (f"\nmodel: {r.model_note}" if r.model_note else "")
    )
    if r.quarantined:
        human += f"\nquarantined: {len(r.quarantined)} of {len(r.assets)} file(s)"
        for path in r.quarantined:
            human += f"\n  - {path}: {r.quarantine_reasons.get(path, 'unknown')}"
    nothing = r.analyzed == 0
    if nothing:
        human += f"\n0 of {len(r.assets)} files could be analyzed"
    _emit(payload, as_json, human)
    if r.status == "failed" or nothing:
        raise typer.Exit(code=1)


@app.command()
def watch(
    source: Annotated[
        Path, typer.Argument(exists=True, readable=True, help="A file or folder to watch.")
    ],
    output_root: OutputRoot = None,
    interval: Annotated[float, typer.Option(help="Seconds between polls (min 2).")] = 30.0,
    max_runs: Annotated[int | None, typer.Option(help="Stop after this many runs.")] = None,
    fan_in: Annotated[int, typer.Option(help="Evidence packets per batch: 5 or 10.")] = 5,
    analyst: AnalystOpt = None,
    show_paths: ShowPaths = False,
) -> None:
    """Analyze now, then again whenever files change (after they settle). Ctrl+C stops."""
    from dataown.application.watch import watch as run_watch

    if fan_in not in (5, 10):
        raise typer.BadParameter("must be 5 or 10", param_hint="--fan-in")

    def show(r: AnalyzeResult) -> None:
        typer.echo(
            json.dumps(
                {
                    "status": r.status,
                    "run_id": r.run_id,
                    "findings": len(r.findings),
                    "cache_hits": r.cache_hits,
                }
            )
        )

    try:
        run_watch(
            source,
            output_root=output_root,
            interval_s=max(interval, 2.0),
            max_runs=max_runs,
            on_run=show,
            fan_in=fan_in,
            analyst=analyst,
            show_paths=show_paths,
        )
    except KeyboardInterrupt:
        typer.echo("stopped", err=True)


@app.command()
def verify(run_dir: RunDir, as_json: JsonFlag = False) -> None:
    """Recompute the report root and re-hash sources. Exit 1 on any mismatch."""
    report = verify_run(run_dir)
    payload: dict[str, object] = {
        "ok": report.ok,
        "run_dir": str(run_dir),
        "report_root": report.report_root,
        "problems": report.problems,
    }
    human = "verified" if report.ok else "FAILED\n" + "\n".join(f"- {p}" for p in report.problems)
    _emit(payload, as_json, human)
    if not report.ok:
        raise typer.Exit(code=1)


@app.command()
def propose(
    run_dir: RunDir,
    kind: Annotated[str, typer.Option(help="export_csv or sqlite_apply.")],
    target: Annotated[Path, typer.Option(help="Output CSV path or SQLite database.")],
    finding: Annotated[list[str], typer.Option(help="Finding id to include. Repeatable.")],
    as_json: JsonFlag = False,
) -> None:
    """Propose an irreversible action. Nothing runs until a human approves it."""
    try:
        p = actions.propose(run_dir, kind, finding, target)
    except (ValueError, actions.ActionRefused) as exc:
        typer.echo(f"refused: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    payload: dict[str, object] = {
        "proposal_id": p.id,
        "status": p.status,
        "preview": p.preview,
        "next": f"dataown approve {run_dir} {p.id}",
    }
    _emit(
        payload,
        as_json,
        f"proposed {p.id} ({p.status})\n{p.preview['effect']}\n"
        f'A human must run: dataown approve "{run_dir}" {p.id}',
    )


def _is_interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


@app.command()
def approve(
    run_dir: RunDir,
    proposal_id: Annotated[str, typer.Argument(help="Proposal id from `dataown propose`.")],
    reject: Annotated[bool, typer.Option("--reject", help="Reject instead of approving.")] = False,
) -> None:
    """HUMAN ONLY. Review a proposal and type its code to execute it, or --reject it."""
    if not _is_interactive():
        typer.echo(
            "refused: approve needs an interactive terminal; an agent cannot approve.", err=True
        )
        raise typer.Exit(code=1)
    try:
        prop = actions.get_proposal(run_dir, proposal_id)
    except actions.ActionRefused as exc:
        typer.echo(f"refused: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    pv = prop["preview"]
    typer.echo(
        f"\nIRREVERSIBLE ACTION {proposal_id}\n  kind:   {pv['kind']}\n"
        f"  effect: {pv['effect']}\n  rows:   {pv['rows']} ({', '.join(pv['columns'])})\n"
        f"  state:  {prop['state']}"
    )
    if reject:
        actions.reject(run_dir, proposal_id, decided_by="cli-human")
        typer.echo("rejected")
        return
    if prop["state"] == "previously_rejected":
        typer.echo("  note:   you rejected this same action before.")
    try:
        code = actions.begin_approval(run_dir, proposal_id)
    except actions.ActionRefused as exc:
        typer.echo(f"refused: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typed = typer.prompt(f"Type {code} to execute, anything else to cancel")
    if typed.strip().upper() != code:
        typer.echo("cancelled; nothing was executed")
        raise typer.Exit(code=1)
    try:
        result = actions.execute(run_dir, proposal_id, confirmation=typed, decided_by="cli-human")
    except (actions.ActionRefused, OSError) as exc:
        typer.echo(f"refused: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(result, indent=2))


@app.command()
def mcp(
    root: Annotated[list[Path], typer.Option(help="Folder the server may read. Repeatable.")],
) -> None:
    """Run the MCP server on stdio, confined to the given root folders."""
    from dataown.interfaces.mcp.server import serve_stdio

    for r in root:
        if not r.is_dir():
            raise typer.BadParameter(f"{r} is not a folder", param_hint="--root")
    serve_stdio(root)


@app.command()
def studio(
    root: Annotated[
        list[Path] | None,
        typer.Option(help="Folder the Studio may read and analyze. Repeatable. Default: here."),
    ] = None,
    port: Annotated[int, typer.Option(help="Port on 127.0.0.1. 0 picks a free one.")] = 0,
    open_browser: Annotated[
        bool, typer.Option("--open/--no-open", help="Open the link in your browser.")
    ] = False,
) -> None:
    """Open the local dashboard: runs, lineage, findings, charts, report and a frame timeline."""
    from dataown.interfaces.studio.server import serve

    roots = root or [Path.cwd()]
    for r in roots:
        if not r.is_dir():
            raise typer.BadParameter(f"{r} is not a folder", param_hint="--root")
    serve(roots, port=port, open_browser=open_browser, echo=typer.echo)
