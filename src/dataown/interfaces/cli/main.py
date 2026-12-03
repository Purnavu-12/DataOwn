"""``dataown`` command line. A thin adapter: parsing and printing only.

Every command has a ``--json`` mode whose stdout is a single JSON object, so
coding agents and scripts can call DataOwn without scraping human output.
Exit codes: 0 success, 1 verification or run failure, 2 usage error.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from dataown import __version__
from dataown.application.inspect import inspect_sources
from dataown.application.verify import verify_run

app = typer.Typer(
    name="dataown",
    help="Local-first data analysis with deterministic facts and verifiable lineage.",
    no_args_is_help=True,
    add_completion=False,
)

JsonFlag = Annotated[bool, typer.Option("--json", help="Print one JSON object to stdout.")]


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
    output_root: Annotated[
        Path | None,
        typer.Option(help="Folder that will contain Report-DataOwn/. Defaults to the CWD."),
    ] = None,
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
def verify(
    run_dir: Annotated[
        Path, typer.Argument(exists=True, file_okay=False, help="A Report-DataOwn run directory.")
    ],
    as_json: JsonFlag = False,
) -> None:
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
