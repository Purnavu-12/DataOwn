"""Irreversible downstream adapters. Called only by ``service.execute`` after approval.

Both write findings of one verified run, never raw source rows.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FIELDS = ("finding_id", "severity", "confidence", "claim", "run_id", "report_root")


@dataclass(frozen=True)
class Preview:
    kind: str
    target: str
    rows: int
    columns: tuple[str, ...]
    effect: str


def _rows(findings: list[dict[str, Any]], run_id: str, report_root: str) -> list[tuple[Any, ...]]:
    return [
        (f["id"], f["severity"], f["confidence"], f["claim"], run_id, report_root) for f in findings
    ]


def preview(kind: str, target: Path, findings: list[dict[str, Any]]) -> Preview:
    if kind == "export_csv":
        effect = f"create new file {target} (refused if it exists)"
    elif kind == "sqlite_apply":
        effect = f"insert rows into table 'escalations' of {target} (backup kept in the run annex)"
    else:
        raise ValueError(f"unknown action kind {kind!r}")
    return Preview(kind, str(target), len(findings), FIELDS, effect)


def export_csv(
    target: Path,
    findings: list[dict[str, Any]],
    run_id: str,
    report_root: str,
) -> dict[str, Any]:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(FIELDS)
    writer.writerows(_rows(findings, run_id, report_root))
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8", newline="") as handle:  # "x": never overwrite
        handle.write(buffer.getvalue())
    return {"written": str(target), "rows": len(findings)}


def sqlite_apply(
    target: Path, findings: list[dict[str, Any]], run_id: str, report_root: str, backup_to: Path
) -> dict[str, Any]:
    if not target.is_file():
        raise FileNotFoundError(f"database {target} does not exist")
    backup_to.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(target) as src, sqlite3.connect(backup_to) as dst:
        src.backup(dst)
    con = sqlite3.connect(target)
    try:
        with con:  # one transaction: all rows or none
            con.execute(
                "CREATE TABLE IF NOT EXISTS escalations (finding_id TEXT, severity INTEGER,"
                " confidence TEXT, claim TEXT, run_id TEXT, report_root TEXT,"
                " PRIMARY KEY (finding_id, report_root))"
            )
            cur = con.executemany(
                "INSERT OR IGNORE INTO escalations VALUES (?,?,?,?,?,?)",
                _rows(findings, run_id, report_root),
            )
            inserted = cur.rowcount
    finally:
        con.close()
    return {"database": str(target), "inserted": inserted, "backup": backup_to.name}
