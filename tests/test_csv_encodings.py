"""Audit 0007 A05/A06: non-UTF-8 text tables and ragged rows."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from dataown.analytics.verify_profile import check_profile
from dataown.application.analyze import analyze_sources
from dataown.domain.models import Confidence, SourceProfile
from dataown.ingest.discovery import discover
from dataown.sandbox.runner import run_job
from dataown.sandbox.worker import PROFILER
from tests.conftest import tree_digest


def _profile(tmp_path: Path, name: str, data: bytes) -> tuple[SourceProfile | None, list[str]]:
    root = tmp_path / "in"
    root.mkdir(exist_ok=True)
    (root / name).write_bytes(data)
    seen = [p.name for p in root.iterdir()]
    before = hashlib.sha256(data).hexdigest()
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
    assert hashlib.sha256((root / name).read_bytes()).hexdigest() == before
    assert sorted(p.name for p in root.iterdir()) == sorted(seen)  # nothing beside the source
    if not outcome.ok:
        raise AssertionError(outcome.error)
    return check_profile(outcome.payload or {}, asset, root / name)


@pytest.mark.parametrize("codec", ["cp1252", "latin-1"])
def test_legacy_encodings_are_decoded_and_flagged_as_guessed(tmp_path: Path, codec: str) -> None:
    text = "id,label,city\n1,José,Zürich\n2,Ana,Bern\n3,José,Zürich\n"
    profile, problems = _profile(tmp_path, "legacy.csv", text.encode(codec))

    assert problems == [] and profile is not None
    assert profile.row_count == 3
    assert profile.encoding == "cp1252" and profile.encoding_inferred
    cols = {c.name: c for c in profile.columns}
    assert ("José", 2) in cols["label"].top_values
    assert ("Zürich", 2) in cols["city"].top_values


def test_cp1252_only_characters_survive(tmp_path: Path) -> None:
    data = "k,v\n1,€5 “quoted”\n".encode("cp1252")
    profile, problems = _profile(tmp_path, "euro.csv", data)

    assert problems == [] and profile is not None
    assert profile.columns[1].top_values == (("€5 “quoted”", 1),)


def test_undefined_cp1252_byte_falls_back_to_latin1(tmp_path: Path) -> None:
    profile, problems = _profile(tmp_path, "odd.csv", b"a,b\n1,x\x81y\n")

    assert problems == [] and profile is not None
    assert profile.encoding == "latin-1" and profile.encoding_inferred


@pytest.mark.parametrize("codec", ["utf-16", "utf-32"])
def test_bom_files_are_read_and_not_marked_guessed(tmp_path: Path, codec: str) -> None:
    profile, problems = _profile(
        tmp_path, "wide.csv", "a,b\r\n1,Zürich\r\n2,Bern\r\n".encode(codec)
    )

    assert problems == [] and profile is not None
    assert profile.row_count == 2
    assert profile.encoding == codec and not profile.encoding_inferred
    assert {c.name for c in profile.columns} == {"a", "b"}


def test_utf8_bom_and_plain_utf8_are_not_guessed(tmp_path: Path) -> None:
    for name, data, enc in (
        ("bom.csv", "\ufeffa,b\n1,Zürich\n".encode(), "utf-8-sig"),
        ("plain.csv", "a,b\n1,Zürich\n".encode(), "utf-8"),
    ):
        profile, problems = _profile(tmp_path, name, data)
        assert problems == [] and profile is not None
        assert profile.encoding == enc and not profile.encoding_inferred
        assert profile.columns[0].name == "a"


def test_utf16_without_bom_is_refused_not_misread(tmp_path: Path) -> None:
    with pytest.raises(AssertionError, match="UnsupportedEncoding"):
        _profile(tmp_path, "nobom.csv", "a,b\n1,2\n".encode("utf-16-le"))


def test_ragged_rows_pad_with_nulls_and_are_counted(tmp_path: Path) -> None:
    profile, problems = _profile(tmp_path, "ragged.csv", b"a,b,c\n1,2,3\n4,5\n6,7,8,9\n10\n")

    assert problems == [] and profile is not None
    assert profile.row_count == 4
    assert len(profile.columns) == 4
    assert profile.ragged_rows == 3
    assert profile.delimiter == ","


def test_ragged_semicolon_file_keeps_its_delimiter(tmp_path: Path) -> None:
    profile, problems = _profile(tmp_path, "semi.csv", b"a;b;c\n1;2;3\n4;5\n")

    assert problems == [] and profile is not None
    assert profile.delimiter == ";" and len(profile.columns) == 3 and profile.ragged_rows == 1


def test_clean_files_report_no_ragged_rows(tmp_path: Path) -> None:
    profile, problems = _profile(tmp_path, "ok.csv", b"a,b\r\n1,2\n3,4\r\n")  # mixed endings

    assert problems == [] and profile is not None
    assert profile.row_count == 2 and profile.ragged_rows == 0


def test_quoted_newlines_count_as_one_row(tmp_path: Path) -> None:
    profile, problems = _profile(tmp_path, "q.csv", b'id,note\n1,"line one\nline two"\n2,x\n')

    assert problems == [] and profile is not None
    assert profile.row_count == 2


def test_profile_with_one_column_but_a_wide_header_is_rejected(tmp_path: Path) -> None:
    profile, _ = _profile(tmp_path, "t.csv", b"a,b,c\n1,2,3\n")
    assert profile is not None
    root = tmp_path / "in"
    _, assets = discover(root)
    bad = profile.model_copy(update={"columns": profile.columns[:1]}).model_dump(mode="json")

    _, problems = check_profile(bad, assets[0], root / "t.csv")

    assert any("one column" in p for p in problems)


def test_wrong_claimed_encoding_is_rejected(tmp_path: Path) -> None:
    profile, _ = _profile(tmp_path, "t.csv", "a,b\n1,Zürich\n".encode("cp1252"))
    assert profile is not None
    root = tmp_path / "in"
    _, assets = discover(root)
    lie = profile.model_copy(update={"encoding": "utf-8"}).model_dump(mode="json")

    _, problems = check_profile(lie, assets[0], root / "t.csv")

    assert problems == ["file does not decode as utf-8"]


def test_analyze_reports_guess_and_ragged_findings_and_leaves_sources_alone(
    tmp_path: Path,
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    (root / "legacy.csv").write_bytes("id,city\n1,Zürich\n2,Bern\n".encode("cp1252"))
    (root / "ragged.csv").write_bytes(b"a,b,c\n1,2,3\n4,5\n6,7,8,9\n10\n")
    before = tree_digest(root)

    r = analyze_sources(root, output_root=tmp_path / "out")

    assert r.quarantined == []
    assert tree_digest(root) == before
    by_claim = {f.claim: f for f in r.findings}
    guess = next(f for c, f in by_claim.items() if "not valid UTF-8" in c)
    assert guess.confidence is Confidence.INFERRED
    warn = next(f for c, f in by_claim.items() if "3 row(s) with a different number" in c)
    assert warn.severity == 2 and warn.confidence is Confidence.MEASURED


def test_profiler_bump_invalidates_old_cache_entries(tmp_path: Path) -> None:
    root = tmp_path / "data"
    root.mkdir()
    (root / "a.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    out = tmp_path / "out"
    assert PROFILER != "duckdb-profile-v3"
    analyze_sources(root, output_root=out)
    cache = out / "Report-DataOwn" / "memory" / "profile-cache"
    for f in cache.glob("*.json"):
        f.rename(f.with_name(f.name.replace(PROFILER, "duckdb-profile-v3")))

    r = analyze_sources(root, output_root=out)

    assert r.cache_hits == 0
