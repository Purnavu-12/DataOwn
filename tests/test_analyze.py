from __future__ import annotations

import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from dataown.application.analyze import analyze_sources
from dataown.application.verify import verify_run
from dataown.pipeline.packets import Packet, partition
from dataown.storage.memory import MemoryStore
from tests.conftest import tree_digest


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    root.mkdir()
    rows = ["id,region,amount,email"] + [
        f"{i},{'north' if i % 4 else 'south'},{i * 2},u{i}@example.com" for i in range(1, 21)
    ]
    (root / "orders.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (root / "items.json").write_text(
        json.dumps([{"sku": f"s{i}", "qty": i} for i in range(6)]), encoding="utf-8"
    )
    (root / "corrupt.parquet").write_bytes(b"PAR1 broken")
    (root / "readme.md").write_text("# hi\n", encoding="utf-8")
    return root


def test_analysis_is_measured_verified_and_leaves_sources_untouched(
    data_dir: Path, tmp_path: Path
) -> None:
    before = tree_digest(data_dir)

    r = analyze_sources(data_dir, output_root=tmp_path / "out")

    assert tree_digest(data_dir) == before
    assert r.status == "partial"  # one file was quarantined
    assert verify_run(r.run_dir).ok
    claims = [f.claim for f in r.findings]
    assert any("has 20 rows and 4 columns" in c for c in claims)
    assert any("email" in c and "sensitive" in c for c in claims)
    # the corrupt file is quarantined while every other branch completed
    assert r.quarantined == ["corrupt.parquet"]
    report = (r.run_dir / "REPORT.md").read_text(encoding="utf-8")
    assert "corrupt.parquet" in report


def test_no_raw_sensitive_value_reaches_any_batch_or_report(data_dir: Path, tmp_path: Path) -> None:
    r = analyze_sources(data_dir, output_root=tmp_path / "out")

    texts = [p.read_text(encoding="utf-8") for p in (r.run_dir / "batches").glob("*.json")]
    texts += [
        (r.run_dir / n).read_text(encoding="utf-8")
        for n in ("REPORT.md", "graph.json", "findings.json")
    ]
    assert texts
    for t in texts:
        assert "@example.com" not in t
    for t in texts[:-3]:  # batches are what a model would see: no file names either
        assert "orders.csv" not in t


@pytest.mark.parametrize("fan_in", [5, 10])
def test_batches_respect_fan_in(data_dir: Path, tmp_path: Path, fan_in: int) -> None:
    r = analyze_sources(data_dir, output_root=tmp_path / str(fan_in), fan_in=fan_in)

    for f in (r.run_dir / "batches").glob("*.json"):
        assert len(json.loads(f.read_text(encoding="utf-8"))["packets"]) <= fan_in
    graph = json.loads((r.run_dir / "graph.json").read_text(encoding="utf-8"))
    fan = {}
    for e in graph["edges"]:
        if e["type"] == "SUMMARIZES" and e["source"].startswith("syn:"):
            fan[e["source"]] = fan.get(e["source"], 0) + 1
    assert all(n <= fan_in for n in fan.values())


def test_memory_reuses_profiles_and_cites_the_previous_root(data_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    first = analyze_sources(data_dir, output_root=out)
    second = analyze_sources(data_dir, output_root=out)

    assert first.cache_hits == 0
    assert second.cache_hits == 3  # orders.csv, items.json and readme.md
    assert second.prior_root == first.report_root
    assert [f.id for f in second.findings] == [f.id for f in first.findings]
    graph = json.loads((second.run_dir / "graph.json").read_text(encoding="utf-8"))
    assert any(e["type"] == "REFERENCES_PRIOR_ROOT" for e in graph["edges"])


def test_changed_file_is_reprofiled_and_reported(data_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    analyze_sources(data_dir, output_root=out)
    (data_dir / "orders.csv").write_text("id,amount\n1,5\n", encoding="utf-8")

    r = analyze_sources(data_dir, output_root=out)

    assert r.cache_hits == 2  # items.json and readme.md
    assert "- Modified: orders.csv" in (r.run_dir / "REPORT.md").read_text(encoding="utf-8")


def test_corrupted_memory_is_ignored_not_trusted(data_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    analyze_sources(data_dir, output_root=out)
    for cached in (out / "Report-DataOwn" / "memory" / "profile-cache").glob("*.json"):
        data = json.loads(cached.read_text(encoding="utf-8"))
        for table in data.get("profiles", []):
            table["row_count"] = 999_999
        cached.write_text(json.dumps(data), encoding="utf-8")

    r = analyze_sources(data_dir, output_root=out)

    assert r.cache_hits == 1  # only the untouched document entry is reused
    assert not any("999,999" in f.claim for f in r.findings)
    assert MemoryStore(out).last_run(data_dir) is not None


def _pkt(i: int, size: int) -> Packet:
    return Packet(f"pkt:{i:016x}", "s", {"kind": "column", "pad": "x" * size})


@settings(max_examples=150, deadline=None)
@given(st.lists(st.integers(min_value=0, max_value=12_000), max_size=40), st.sampled_from([5, 10]))
def test_partition_never_exceeds_limits_or_drops_packets(sizes: list[int], fan_in: int) -> None:
    packets = [_pkt(i, s) for i, s in enumerate(sizes)]

    batches = partition(packets, fan_in, token_budget=2000)

    assert [p.id for b in batches for p in b.packets] == [p.id for p in packets]
    for b in batches:
        assert len(b.packets) <= fan_in
        assert b.oversize or b.tokens <= 2000
        assert not b.oversize or len(b.packets) == 1


def test_fan_in_must_be_five_or_ten() -> None:
    with pytest.raises(ValueError):
        partition([], 7)


def test_sandbox_scratch_is_removed_after_extraction(data_dir: Path, tmp_path: Path) -> None:
    """Spill files and sheet exports are copies of user data; none may remain."""
    r = analyze_sources(data_dir, output_root=tmp_path / "out")

    assert not (r.run_dir / "sandbox").exists()
    assert (r.run_dir / "report.html").is_file()


def test_documents_are_extracted_and_analyzed(data_dir: Path, tmp_path: Path) -> None:
    (data_dir / "memo.md").write_text(
        "# Results\nRevenue grew.\n\n# Contact\nWrite to ceo@example.com.\n", encoding="utf-8"
    )

    r = analyze_sources(data_dir, output_root=tmp_path / "out")

    claims = " ".join(f.claim for f in r.findings)
    assert "words in 2 section(s)" in claims
    assert "personal identifiers (1 email)" in claims
    for f in (r.run_dir / "batches").glob("*.json"):
        assert "ceo@example.com" not in f.read_text(encoding="utf-8")


def test_legacy_xls_is_quarantined_with_a_clear_reason(data_dir: Path, tmp_path: Path) -> None:
    (data_dir / "old.xls").write_bytes(b"\xd0\xcf\x11\xe0 legacy")

    r = analyze_sources(data_dir, output_root=tmp_path / "out")

    assert "old.xls" in r.quarantined
    assert "save it as .xlsx" in (r.run_dir / "REPORT.md").read_text(encoding="utf-8")


def test_outliers_and_missing_months_become_warnings(tmp_path: Path) -> None:
    src = tmp_path / "ts"
    src.mkdir()
    months = ["2026-01", "2026-02", "2026-03", "2026-05", "2026-06", "2026-07"]
    rows = ["day,amount"]
    for i in range(60):
        rows.append(f"{months[i % 6]}-15,{10 + i % 5}")
    rows.append("2026-07-20,5000")
    (src / "ts.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    r = analyze_sources(src, output_root=tmp_path / "out")

    warnings = [f.claim for f in r.findings if f.severity == 2]
    assert any("outside the typical range" in w for w in warnings)
    assert any("no rows in 1 of 7 months" in w for w in warnings)
