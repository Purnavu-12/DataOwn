"""``watch`` use case: re-analyze a folder when its files change.

Polling, not OS events: it works the same on every platform and network drive.
Each poll compares a cheap snapshot (path, size, modification time) and only a
changed snapshot triggers ``analyze``. Memory makes the re-run cheap: unchanged
files reuse their verified extractions, and each report lists what changed and
cites the previous report root.

A change is analyzed only after the snapshot has been stable for one more poll,
so a file that is still being written is not caught half-way.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path

from dataown.application.analyze import AnalyzeResult, analyze_sources
from dataown.ingest.discovery import SKIPPED_DIR_NAMES
from dataown.ingest.paths import io_path

Snapshot = frozenset[tuple[str, int, int]]


def snapshot(source: Path) -> Snapshot:
    root = io_path(source)
    if root.is_file():
        st = root.stat()
        return frozenset({(root.name, st.st_size, st.st_mtime_ns)})
    entries = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if d not in SKIPPED_DIR_NAMES]
        for name in filenames:
            p = Path(dirpath) / name
            try:
                st = p.stat()
            except OSError:
                continue
            entries.append((p.relative_to(root).as_posix(), st.st_size, st.st_mtime_ns))
    return frozenset(entries)


def watch(
    source: Path,
    *,
    output_root: Path | None = None,
    interval_s: float = 30.0,
    max_runs: int | None = None,
    max_polls: int | None = None,
    on_run: Callable[[AnalyzeResult], None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    **analyze_kwargs: object,
) -> list[AnalyzeResult]:
    """Analyze now, then again after every settled change. Returns the runs it made."""
    runs: list[AnalyzeResult] = []

    def run() -> None:
        result = analyze_sources(source, output_root=output_root, **analyze_kwargs)  # type: ignore[arg-type]
        runs.append(result)
        if on_run:
            on_run(result)

    run()
    analyzed = snapshot(source)
    pending: Snapshot | None = None
    polls = 0
    while (max_runs is None or len(runs) < max_runs) and (max_polls is None or polls < max_polls):
        sleep(interval_s)
        polls += 1
        current = snapshot(source)
        if current == analyzed:
            pending = None
        elif current == pending:  # unchanged for one full interval: settled
            run()
            analyzed, pending = current, None
        else:
            pending = current
    return runs
