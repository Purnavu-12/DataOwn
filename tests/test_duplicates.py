"""Exact duplicate rows: measured, checked a second way, and said in the report."""

from __future__ import annotations

from pathlib import Path

from dataown.analytics.verify_profile import (
    EXACT_DUPLICATE_MAX_CELLS as VERIFY_CELLS,
)
from dataown.analytics.verify_profile import (
    EXACT_DUPLICATE_MAX_ROWS as VERIFY_ROWS,
)
from dataown.analytics.verify_profile import check_profile
from dataown.application.analyze import analyze_sources
from dataown.ingest.discovery import discover
from dataown.pipeline.packets import (
    EXACT_DUPLICATE_MAX_CELLS as PACKET_CELLS,
)
from dataown.pipeline.packets import (
    EXACT_DUPLICATE_MAX_ROWS as PACKET_ROWS,
)
from dataown.sandbox.runner import run_job
from dataown.sandbox.worker import (
    EXACT_DUPLICATE_MAX_CELLS as WORKER_CELLS,
)
from dataown.sandbox.worker import (
    EXACT_DUPLICATE_MAX_ROWS as WORKER_ROWS,
)


def test_the_exact_check_budget_is_one_number() -> None:
    assert (WORKER_ROWS, WORKER_CELLS) == (VERIFY_ROWS, VERIFY_CELLS) == (PACKET_ROWS, PACKET_CELLS)


def _profile(tmp_path: Path, text: str, name: str = "t.csv"):
    root = tmp_path / "in"
    root.mkdir()
    (root / name).write_text(text, encoding="utf-8")
    _, assets = discover(root)
    outcome = run_job(
        {
            "path": str(root / name),
            "rel_path": name,
            "format": "csv",
            "sha256": assets[0].sha256 or "",
            "spill_dir": str(tmp_path / "spill"),
            "memory_limit": "128MB",
            "threads": 1,
        },
        workdir=tmp_path / "spill",
    )
    assert outcome.ok, outcome.error
    profile, problems = check_profile(outcome.payload or {}, assets[0], root / name)
    assert problems == [], problems
    assert profile is not None
    return profile


def test_repeated_rows_are_counted_exactly(tmp_path: Path) -> None:
    profile = _profile(
        tmp_path,
        "id,name\n1,a\n1,a\n2,b\n1,a\n",
    )
    assert profile.duplicate_extra_rows == 2
    assert profile.columns[0].distinct_exact is True
    assert profile.columns[0].distinct_approx == 2


def test_a_unique_table_reports_zero_repeated_rows(tmp_path: Path) -> None:
    profile = _profile(tmp_path, "id,name\n1,a\n2,b\n3,c\n")
    assert profile.duplicate_extra_rows == 0


def test_a_lied_duplicate_count_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "in"
    root.mkdir()
    (root / "t.csv").write_text("id\n1\n1\n2\n", encoding="utf-8")
    _, assets = discover(root)
    outcome = run_job(
        {
            "path": str(root / "t.csv"),
            "rel_path": "t.csv",
            "format": "csv",
            "sha256": assets[0].sha256 or "",
            "spill_dir": str(tmp_path / "spill"),
            "memory_limit": "128MB",
            "threads": 1,
        },
        workdir=tmp_path / "spill",
    )
    tampered = dict((outcome.payload or {})["profile"], duplicate_extra_rows=0)
    _, problems = check_profile({"profile": tampered}, assets[0], root / "t.csv")
    assert any("duplicate rows" in p for p in problems)


def test_the_report_says_repeated_rows_and_keeps_ranges_collapsed(tmp_path: Path) -> None:
    root = tmp_path / "in"
    root.mkdir()
    (root / "orders.csv").write_text(
        "id,region,amount\n1,north,10\n1,north,10\n2,south,20\n3,north,10\n",
        encoding="utf-8",
    )
    run = analyze_sources(root, output_root=tmp_path / "out")
    claims = [f.claim for f in run.findings]
    assert any("repeats itself: 1 row" in c for c in claims)
    html = (run.run_dir / "report.html").read_text(encoding="utf-8")
    assert "Needs a look" in html
    assert "How to read a claim" in html
    assert "repeated row" in html
    assert "Routine profile" in html
    report = (run.run_dir / "REPORT.md").read_text(encoding="utf-8")
    assert "### Needs a look" in report
    assert "association, not a cause" in report or "Repeated rows" in report
