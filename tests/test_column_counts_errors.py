"""Audit 0007 A07/A09/A28: true column counts, readable extraction errors, bounded type strings."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dataown.analytics.verify_profile import check_profile
from dataown.application.analyze import FRIENDLY_ERRORS, analyze_sources, friendly_error
from dataown.domain.models import Confidence, SourceProfile
from dataown.ingest.discovery import discover
from dataown.sandbox.runner import run_job
from dataown.sandbox.worker import MAX_COLUMNS, MAX_TYPE_CHARS, PROFILER


def _run(tmp_path: Path, name: str, data: bytes) -> tuple[str | None, dict[str, object] | None]:
    root = tmp_path / "in"
    root.mkdir(exist_ok=True)
    (root / name).write_bytes(data)
    _, assets = discover(root)
    asset = next(a for a in assets if a.path == name)
    spill = tmp_path / f"spill-{name}"
    spill.mkdir()
    job = {
        "path": str(root / name),
        "rel_path": name,
        "format": asset.format,
        "sha256": asset.sha256,
        "spill_dir": str(spill),
        "memory_limit": "128MB",
        "threads": 1,
    }
    outcome = run_job(job, workdir=spill)
    return outcome.error, outcome.payload


def _wide(n: int) -> bytes:
    return (
        ",".join(f"c{i}" for i in range(n)) + "\n" + ",".join("1" for _ in range(n)) + "\n"
    ).encode()


def test_wide_table_keeps_true_count_and_reports_truncation(tmp_path: Path) -> None:
    root = tmp_path / "data"
    root.mkdir()
    (root / "wide.csv").write_bytes(_wide(MAX_COLUMNS + 300))

    r = analyze_sources(root, output_root=tmp_path / "out")

    assert r.quarantined == []
    warn = next(f for f in r.findings if "were not profiled" in f.claim)
    assert warn.severity == 2 and warn.confidence is Confidence.MEASURED
    assert "800 columns; 300 were not profiled" in warn.claim
    report = (r.run_dir / "REPORT.md").read_text(encoding="utf-8")
    assert "| 1 | 800 |" in report and "500 columns" not in report.replace("first 500", "")
    assert "800 columns" in (r.run_dir / "report.html").read_text(encoding="utf-8")


def test_profile_stores_counts_and_verifier_checks_them(tmp_path: Path) -> None:
    error, payload = _run(tmp_path, "w.csv", _wide(MAX_COLUMNS + 3))
    assert error is None
    root = tmp_path / "in"
    _, assets = discover(root)
    profile, problems = check_profile(payload or {}, assets[0], root / "w.csv")
    assert problems == [] and profile is not None
    assert profile.column_count == MAX_COLUMNS + 3 and profile.columns_truncated == 3
    assert len(profile.columns) == MAX_COLUMNS and profile.total_columns == MAX_COLUMNS + 3

    lie = profile.model_copy(update={"columns_truncated": 0}).model_dump(mode="json")
    _, problems = check_profile(lie, assets[0], root / "w.csv")
    assert any("column_count" in p for p in problems)


def test_table_at_the_limit_is_not_truncated(tmp_path: Path) -> None:
    error, payload = _run(tmp_path, "w.csv", _wide(MAX_COLUMNS))
    assert error is None
    root = tmp_path / "in"
    _, assets = discover(root)
    profile, problems = check_profile(payload or {}, assets[0], root / "w.csv")
    assert problems == [] and profile is not None
    assert profile.column_count == MAX_COLUMNS and profile.columns_truncated == 0


def test_profile_without_a_stored_count_falls_back_to_its_columns() -> None:
    p = SourceProfile.model_validate(
        {
            "path": "a",
            "sha256": "x",
            "format": "csv",
            "row_count": 0,
            "columns": [],
            "profiler": "p",
        }
    )
    assert p.column_count is None and p.total_columns == 0


def test_deeply_nested_json_type_string_is_truncated(tmp_path: Path) -> None:
    depth = 300
    text = '{"a":' * depth + "1" + "}" * depth
    error, payload = _run(tmp_path, "deep.json", text.encode())
    if error is not None:  # DuckDB may refuse this depth; the guard only matters when it reads
        pytest.skip(error)
    profiles = (payload or {})["profiles"]
    assert isinstance(profiles, list)
    types = [c["type"] for c in profiles[0]["columns"]]
    assert types and all(len(t) <= MAX_TYPE_CHARS for t in types)


def test_garbage_pdf_gets_a_plain_reason(tmp_path: Path) -> None:
    error, _ = _run(tmp_path, "g.pdf", b"%PDF-1.4\nthis is not a pdf at all\n")
    assert error is not None
    reason = friendly_error(error, "pdf")
    assert "worker error" not in reason and "Pdf" not in reason and "corrupt" in reason


@pytest.mark.parametrize("name", ["fake.xlsx", "fake.docx"])
def test_ole_container_with_an_ooxml_name_is_called_encrypted_or_legacy(
    tmp_path: Path, name: str
) -> None:
    error, _ = _run(tmp_path, name, bytes.fromhex("d0cf11e0a1b11ae1") + b"\0" * 600)
    assert error == "worker error: OleContainer"
    assert friendly_error(error, "xlsx") == "encrypted or legacy Office file"


def test_unknown_worker_errors_name_the_format_and_type() -> None:
    assert friendly_error("worker error: UnicodeDecodeError", "markdown") == (
        "could not read markdown: UnicodeDecodeError"
    )
    assert friendly_error("worker error: Weird", "csv") == "could not read csv: Weird"
    assert (
        friendly_error("worker error: PdfStreamError", "pdf")
        == (FRIENDLY_ERRORS["worker error: PdfStreamError"])
    )
    # reasons the sandbox already wrote in words pass through
    assert friendly_error("timed out after 5s", "csv") == "timed out after 5s"


def test_analyze_quarantine_reasons_are_readable(tmp_path: Path) -> None:
    root = tmp_path / "data"
    root.mkdir()
    (root / "g.pdf").write_bytes(b"%PDF-1.4\nnot a pdf\n")
    (root / "e.xlsx").write_bytes(bytes.fromhex("d0cf11e0a1b11ae1") + b"\0" * 600)
    (root / "ok.csv").write_text("a,b\n1,2\n", encoding="utf-8")

    r = analyze_sources(root, output_root=tmp_path / "out")

    assert sorted(r.quarantined) == ["e.xlsx", "g.pdf"]
    events = [
        json.loads(line)
        for line in (r.run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    reasons = {
        e["data"]["source"]: e["data"]["reason"]
        for e in events
        if e["type"] == "extraction.quarantined"
    }
    assert reasons == {
        "e.xlsx": "encrypted or legacy Office file",
        "g.pdf": "PDF is corrupt or unreadable",
    }


def test_profiler_bump_invalidates_old_cache_entries(tmp_path: Path) -> None:
    root = tmp_path / "data"
    root.mkdir()
    (root / "a.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    out = tmp_path / "out"
    assert PROFILER != "duckdb-profile-v6"
    analyze_sources(root, output_root=out)
    cache = out / "Report-DataOwn" / "memory" / "profile-cache"
    for f in cache.glob("*.json"):
        f.rename(f.with_name(f.name.replace(PROFILER, "duckdb-profile-v6")))

    assert analyze_sources(root, output_root=out).cache_hits == 0
