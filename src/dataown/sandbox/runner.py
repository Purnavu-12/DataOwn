"""Run sandbox jobs in isolated subprocesses ("profiler sub-agents").

Jobs are grouped so one process handles several files (process start-up dominates
for small files), and every job still gets its own locked DuckDB connection inside
that process. Each process runs ``python -I -m dataown.sandbox.worker`` with a
scrubbed environment, a working directory inside the run, a wall-clock timeout and
an output cap. The runner never trusts the result: callers validate it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MAX_OUTPUT_BYTES = 16 * 1024 * 1024
DEFAULT_TIMEOUT_S = 120.0
_KEEP_ENV = ("SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "LANG", "LC_ALL")


@dataclass(frozen=True)
class SandboxOutcome:
    ok: bool
    payload: dict[str, Any] | None
    error: str | None
    seconds: float


def _env(scratch: Path) -> dict[str, str]:
    env = {k: os.environ[k] for k in _KEEP_ENV if k in os.environ}
    env.update(
        {
            "TEMP": str(scratch),
            "TMP": str(scratch),
            "TMPDIR": str(scratch),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONHASHSEED": "0",
        }
    )
    return env


def run_jobs(
    jobs: list[dict[str, Any]], *, workdir: Path, timeout_s: float = DEFAULT_TIMEOUT_S
) -> list[SandboxOutcome]:
    """Run ``jobs`` in one sandbox process. Always returns one outcome per job."""
    if not jobs:
        return []
    workdir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()

    def all_failed(reason: str) -> list[SandboxOutcome]:
        return [SandboxOutcome(False, None, reason, time.monotonic() - started) for _ in jobs]

    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv, no shell, no agent input
            [sys.executable, "-I", "-m", "dataown.sandbox.worker"],
            input=json.dumps({"jobs": jobs}).encode("utf-8"),
            capture_output=True,
            cwd=workdir,
            env=_env(workdir),
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return all_failed(f"timeout after {timeout_s:.0f}s")
    elapsed = time.monotonic() - started
    if len(proc.stdout) > MAX_OUTPUT_BYTES:
        return all_failed("output exceeded cap")
    try:
        out = json.loads(proc.stdout.decode("utf-8"))
        results = out["results"]
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError):
        return all_failed(f"unreadable output (exit {proc.returncode})")
    if not isinstance(results, list) or len(results) != len(jobs):
        return all_failed("result count mismatch")
    outcomes = []
    for r in results:
        if isinstance(r, dict) and r.get("ok"):
            outcomes.append(SandboxOutcome(True, r, None, elapsed))
        else:
            error = r.get("error", "unknown") if isinstance(r, dict) else "malformed"
            outcomes.append(SandboxOutcome(False, None, f"worker error: {error}", elapsed))
    return outcomes


def run_job(
    job: dict[str, Any], *, workdir: Path, timeout_s: float = DEFAULT_TIMEOUT_S
) -> SandboxOutcome:
    """Run one job. ``payload`` holds ``profile`` (first table) and ``profiles`` or ``document``."""
    outcome = run_jobs([job], workdir=workdir, timeout_s=timeout_s)[0]
    if outcome.ok and outcome.payload is not None and outcome.payload.get("profiles"):
        payload = dict(outcome.payload, profile=outcome.payload["profiles"][0])
        return SandboxOutcome(True, payload, None, outcome.seconds)
    return outcome
