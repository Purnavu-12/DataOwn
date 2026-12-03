from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from dataown.analytics.verify_profile import check_profile
from dataown.ingest.discovery import discover
from dataown.sandbox.runner import run_job
from dataown.sandbox.worker import _connect


def _job(root: Path, rel: str, spill: Path, sha: str, fmt: str = "csv") -> dict[str, object]:
    return {
        "path": str(root / rel),
        "rel_path": rel,
        "format": fmt,
        "sha256": sha,
        "spill_dir": str(spill),
        "memory_limit": "128MB",
        "threads": 1,
    }


def test_sandboxed_profile_matches_hand_computed_facts(tmp_path: Path) -> None:
    root = tmp_path / "in"
    root.mkdir()
    (root / "sales.csv").write_text(
        "region,amount,email\nnorth,10,a@x.com\nsouth,20,b@y.org\nnorth,,c@z.net\n",
        encoding="utf-8",
    )
    _, assets = discover(root)
    asset = assets[0]

    outcome = run_job(
        _job(root, "sales.csv", tmp_path / "spill", asset.sha256 or ""), workdir=tmp_path / "spill"
    )
    assert outcome.ok, outcome.error
    profile, problems = check_profile(outcome.payload or {}, asset, root / "sales.csv")

    assert problems == []
    assert profile is not None
    assert profile.row_count == 3
    cols = {c.name: c for c in profile.columns}
    assert cols["amount"].null_count == 1
    assert cols["amount"].mean == 15.0
    assert cols["region"].top_values[0] == ("north", 2)
    # sensitive column keeps counts only
    assert cols["email"].sensitive
    assert cols["email"].top_values == ()
    assert cols["email"].min is None and cols["email"].max is None


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT * FROM read_csv('{secret}')",
        "COPY (SELECT 1) TO '{out}'",
        "INSTALL httpfs",
        "SET enable_external_access=true",
        "SET allowed_paths=['{secret}']",
    ],
)
def test_locked_connection_refuses_everything_but_its_one_file(
    tmp_path: Path, statement: str
) -> None:
    allowed = tmp_path / "a.csv"
    allowed.write_text("x\n1\n", encoding="utf-8")
    secret = tmp_path / "secret.csv"
    secret.write_text("x\n999\n", encoding="utf-8")
    spill = tmp_path / "spill"
    spill.mkdir()
    con = _connect(allowed.as_posix(), spill.as_posix(), "64MB", 1)
    assert con.execute("SELECT count(*) FROM read_csv(?)", [allowed.as_posix()]).fetchone() == (1,)

    sql = statement.format(secret=secret.as_posix(), out=(tmp_path / "w.csv").as_posix())
    with pytest.raises(duckdb.Error):
        con.execute(sql)
    assert not (tmp_path / "w.csv").exists()


def test_corrupt_input_is_reported_not_crashed(tmp_path: Path) -> None:
    root = tmp_path / "in"
    root.mkdir()
    (root / "bad.parquet").write_bytes(b"not a parquet file")

    outcome = run_job(
        _job(root, "bad.parquet", tmp_path / "spill", "0" * 64, fmt="parquet"),
        workdir=tmp_path / "spill",
    )

    assert not outcome.ok
    assert outcome.error and outcome.error.startswith("worker error:")


def test_timeout_kills_the_worker(tmp_path: Path) -> None:
    root = tmp_path / "in"
    root.mkdir()
    (root / "a.csv").write_text("x\n1\n", encoding="utf-8")

    outcome = run_job(
        _job(root, "a.csv", tmp_path / "spill", "0" * 64),
        workdir=tmp_path / "spill",
        timeout_s=0.001,
    )

    assert not outcome.ok and outcome.error and "timeout" in outcome.error


def test_tampered_result_is_rejected_by_the_checker(tmp_path: Path) -> None:
    root = tmp_path / "in"
    root.mkdir()
    (root / "a.csv").write_text("x\n1\n2\n", encoding="utf-8")
    _, assets = discover(root)
    outcome = run_job(
        _job(root, "a.csv", tmp_path / "spill", assets[0].sha256 or ""), workdir=tmp_path / "spill"
    )
    tampered = dict((outcome.payload or {})["profile"], row_count=5)
    payload = {"profile": tampered}

    profile, problems = check_profile(payload, assets[0], root / "a.csv")

    assert profile is None
    assert any("independent count" in p for p in problems)


def test_mixed_line_endings_are_profiled_and_recounted(tmp_path: Path) -> None:
    """Regression: LF rows with a final CRLF row broke DuckDB's strict sniffer."""
    root = tmp_path / "in"
    root.mkdir()
    (root / "m.csv").write_bytes(b"id,v\n1,a\n2,b\n3,c\r\n")
    _, assets = discover(root)

    outcome = run_job(
        _job(root, "m.csv", tmp_path / "spill", assets[0].sha256 or ""), workdir=tmp_path / "spill"
    )
    profile, problems = check_profile(outcome.payload or {}, assets[0], root / "m.csv")

    assert outcome.ok, outcome.error
    assert problems == []
    assert profile is not None and profile.row_count == 3


@pytest.mark.parametrize(
    ("limit", "expected"),
    [("512MB", 32 << 20), ("64MB", 8_000_000), ("16MB", 2 << 20), ("1GiB", 32 << 20)],
)
def test_csv_buffer_scales_with_the_memory_cap(limit: str, expected: int) -> None:
    from dataown.sandbox.worker import csv_buffer

    assert csv_buffer(limit) == expected


def test_a_large_csv_profiles_under_a_small_memory_cap(tmp_path: Path) -> None:
    """Regression: a 30 MiB default read buffer could not fit under a 64 MB cap."""
    root = tmp_path / "in"
    root.mkdir()
    big = root / "big.csv"
    duckdb.connect().execute(
        "COPY (SELECT i AS id, i % 97 AS v, 'r' || (i % 5) AS cat FROM range(600000) t(i))"
        f" TO '{big.as_posix()}' (HEADER)"
    )
    _, assets = discover(root)
    job = _job(root, "big.csv", tmp_path / "spill", assets[0].sha256 or "")
    job["memory_limit"] = "64MB"

    outcome = run_job(job, workdir=tmp_path / "spill")
    profile, problems = check_profile(outcome.payload or {}, assets[0], big)

    assert outcome.ok, outcome.error
    assert problems == [] and profile is not None and profile.row_count == 600_000
