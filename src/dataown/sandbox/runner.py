"""Run sandbox jobs as isolated subprocesses ("profiler sub-agents").

Each job runs ``python -I -m dataown.sandbox.worker`` with a scrubbed
environment, a working directory inside the run, a wall-clock timeout and an
output cap. The runner never trusts the result: callers validate it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MAX_OUTPUT_BYTES = 4 * 1024 * 1024
DEFAULT_TIMEOUT_S = 120.0
_KEEP_ENV = ("SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "LANG", "LC_ALL")


@dataclass(frozen=True)
class SandboxOutcome:
    ok: bool
    payload: dict[str, Any] | None
    error: str | None
    seconds: float


def _env(spill: Path) -> dict[str, str]:
    env = {k: os.environ[k] for k in _KEEP_ENV if k in os.environ}
    env.update(
        {
            "TEMP": str(spill),
            "TMP": str(spill),
            "TMPDIR": str(spill),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONHASHSEED": "0",
        }
    )
    return env


def run_job(
    job: dict[str, Any], *, workdir: Path, timeout_s: float = DEFAULT_TIMEOUT_S
) -> SandboxOutcome:
    import time

    workdir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-m", "dataown.sandbox.worker"],
            input=json.dumps(job).encode("utf-8"),
            capture_output=True,
            cwd=workdir,
            env=_env(workdir),
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return SandboxOutcome(
            False, None, f"timeout after {timeout_s:.0f}s", time.monotonic() - started
        )
    elapsed = time.monotonic() - started
    if len(proc.stdout) > MAX_OUTPUT_BYTES:
        return SandboxOutcome(False, None, "output exceeded cap", elapsed)
    try:
        result = json.loads(proc.stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return SandboxOutcome(False, None, f"unreadable output (exit {proc.returncode})", elapsed)
    if not isinstance(result, dict) or not result.get("ok"):
        error = result.get("error", "unknown") if isinstance(result, dict) else "malformed"
        return SandboxOutcome(False, None, f"worker error: {error}", elapsed)
    payload = result.get("profile")
    return SandboxOutcome(
        isinstance(payload, dict),
        payload if isinstance(payload, dict) else None,
        None if isinstance(payload, dict) else "missing profile",
        elapsed,
    )
