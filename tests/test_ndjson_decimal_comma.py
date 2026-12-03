"""Audit 0007 A10/A13: tolerant NDJSON and decimal-comma numbers in ;-delimited CSVs."""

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
    if not outcome.ok:
        raise AssertionError(outcome.error)
    return check_profile(outcome.payload or {}, asset, root / name)


def test_ndjson_with_one_broken_line_is_profiled_and_counted(tmp_path: Path) -> None:
    lines = [f'{{"a": {i}, "b": "{i}"}}' for i in range(30)]
    data = "\n".join([*lines[:10], "{broken", *lines[10:]]).encode()

    profile, problems = _profile(tmp_path, "d.ndjson", data)

    assert problems == [] and profile is not None
    assert profile.row_count == 30 and profile.skipped_rows == 1
    assert next(c for c in profile.columns if c.name == "a").null_count == 0


def test_ndjson_blank_lines_are_not_records_or_skips(tmp_path: Path) -> None:
    profile, problems = _profile(tmp_path, "d.ndjson", b'{"a":1}\n\n\r\n{"a":2}\n\n')

    assert problems == [] and profile is not None
    assert profile.row_count == 2 and profile.skipped_rows == 0


def test_ndjson_non_object_lines_are_skipped(tmp_path: Path) -> None:
    profile, problems = _profile(tmp_path, "d.ndjson", b'{"a":1}\n5\n[1,2]\n{"a":3}\r\n')

    assert problems == [] and profile is not None
    assert profile.row_count == 2 and profile.skipped_rows == 2


def test_ndjson_skipped_count_must_match_the_independent_check(tmp_path: Path) -> None:
    profile, _ = _profile(tmp_path, "d.ndjson", b'{"a":1}\n{x\n')
    assert profile is not None
    root = tmp_path / "in"
    _, assets = discover(root)
    lie = profile.model_copy(update={"skipped_rows": 0}).model_dump(mode="json")

    _, problems = check_profile(lie, assets[0], root / "d.ndjson")

    assert any("skipped lines" in p for p in problems)


def test_clean_ndjson_has_no_skips(tmp_path: Path) -> None:
    profile, problems = _profile(tmp_path, "d.ndjson", b'{"a":1}\n{"a":2}\n')

    assert problems == [] and profile is not None
    assert profile.skipped_rows == 0 and profile.row_count == 2


def _semi(price: list[str]) -> bytes:
    rows = [f"{i};{p};{i}" for i, p in enumerate(price, 1)]
    return ("id;price;qty\n" + "\n".join(rows) + "\n").encode()


def test_decimal_comma_column_in_semicolon_file_is_numeric(tmp_path: Path) -> None:
    profile, problems = _profile(tmp_path, "s.csv", _semi(["1,5", "2,5", "9,99"]))

    assert problems == [] and profile is not None
    price = next(c for c in profile.columns if c.name == "price")
    assert price.type == "DOUBLE" and price.mean == pytest.approx((1.5 + 2.5 + 9.99) / 3)
    assert profile.decimal_comma == ("price",)


def test_decimal_comma_allows_whole_numbers_and_nulls_beside_decimals(tmp_path: Path) -> None:
    profile, problems = _profile(tmp_path, "s.csv", _semi(["1,5", "3", "", "-2,25"]))

    assert problems == [] and profile is not None
    price = next(c for c in profile.columns if c.name == "price")
    assert price.type == "DOUBLE" and price.null_count == 1


@pytest.mark.parametrize(
    "values",
    [
        ["1,234,567", "2,345,678"],  # comma thousands
        ["1,234", "2,500"],  # could be thousands: ambiguous, stays text
        ["1,5", "n/a", "2,5"],  # mixed text
        ["1.234,5", "2.000,5"],  # dotted thousands
    ],
)
def test_ambiguous_or_mixed_values_stay_text(tmp_path: Path, values: list[str]) -> None:
    profile, problems = _profile(tmp_path, "s.csv", _semi(values))

    assert problems == [] and profile is not None
    price = next(c for c in profile.columns if c.name == "price")
    assert price.type == "VARCHAR"
    assert profile.decimal_comma == ()


def test_comma_file_with_quoted_decimal_commas_is_not_converted(tmp_path: Path) -> None:
    data = b'id,price\n1,"1,5"\n2,"2,5"\n'

    profile, problems = _profile(tmp_path, "c.csv", data)

    assert problems == [] and profile is not None
    assert next(c for c in profile.columns if c.name == "price").type == "VARCHAR"


def test_analyze_reports_both_findings_and_leaves_sources_alone(tmp_path: Path) -> None:
    root = tmp_path / "data"
    root.mkdir()
    (root / "d.ndjson").write_bytes(b'{"a":1}\n{broken\n{"a":2}\n')
    (root / "s.csv").write_bytes(_semi(["1,5", "2,5", "9,99"]))
    before = tree_digest(root)

    r = analyze_sources(root, output_root=tmp_path / "out")

    assert r.quarantined == [] and tree_digest(root) == before
    skip = next(f for f in r.findings if "not JSON objects" in f.claim)
    assert skip.confidence is Confidence.MEASURED and "1 line(s)" in skip.claim
    comma = next(f for f in r.findings if "decimal comma" in f.claim)
    assert comma.confidence is Confidence.INFERRED


def test_profiler_bump_invalidates_old_cache_entries(tmp_path: Path) -> None:
    root = tmp_path / "data"
    root.mkdir()
    (root / "a.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    out = tmp_path / "out"
    assert PROFILER != "duckdb-profile-v4"
    analyze_sources(root, output_root=out)
    cache = out / "Report-DataOwn" / "memory" / "profile-cache"
    for f in cache.glob("*.json"):
        f.rename(f.with_name(f.name.replace(PROFILER, "duckdb-profile-v4")))

    assert analyze_sources(root, output_root=out).cache_hits == 0
