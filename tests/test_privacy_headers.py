"""Audit 0007 A03: column names are screened like values."""

from __future__ import annotations

from pathlib import Path

import pytest

from dataown.application.analyze import analyze_sources
from dataown.application.verify import verify_run
from dataown.privacy.classify import POLICY_VERSION, header_labels


def _texts(run_dir: Path) -> list[str]:
    files = list((run_dir / "batches").glob("*.json"))
    files += [run_dir / n for n in ("report.html", "findings.json")]
    return [f.read_text(encoding="utf-8") for f in files]


def test_data_row_header_becomes_column_n_everywhere(tmp_path: Path) -> None:
    root = tmp_path / "d"
    root.mkdir()
    (root / "h.csv").write_text("Jane Doe,John Smith,42\n1,2,3\n4,5,6\n", encoding="utf-8")

    r = analyze_sources(root, output_root=tmp_path / "out")

    assert verify_run(r.run_dir).ok
    for t in _texts(r.run_dir):
        assert "Jane Doe" not in t and "John Smith" not in t
    assert "column-1" in (r.run_dir / "report.html").read_text(encoding="utf-8")
    claims = [f for f in r.findings if "first row looks like data" in f.claim]
    assert len(claims) == 1 and claims[0].confidence.value == "INFERRED"


def test_identifier_header_is_replaced_but_others_stay(tmp_path: Path) -> None:
    root = tmp_path / "d"
    root.mkdir()
    (root / "h.csv").write_text("region,jane@x.com,amount\nn,1,2\ns,3,4\n", encoding="utf-8")

    r = analyze_sources(root, output_root=tmp_path / "out")

    for t in _texts(r.run_dir):
        assert "jane@x.com" not in t
    html = (r.run_dir / "report.html").read_text(encoding="utf-8")
    assert "column-2" in html and "region" in html and "amount" in html
    assert not any("first row looks like data" in f.claim for f in r.findings)


@pytest.mark.parametrize(
    "header",
    [
        ["region", "amount", "ordered_at"],
        ["Name", "Price", "Stock"],  # a product sheet
        ["Order Date", "Unit Price", "Total Amount"],
        ["Customer Name", "Product Name", "Sales Region"],
        ["Region", "2023", "2024"],  # pivot years
        ["id", "2026-01-01", "x"],
        ["Q1", "Q2", "Q3 2026"],
        ["Price ($)", "Qty", "Total (USD)"],
    ],
)
def test_ordinary_headers_are_unchanged(header: list[str]) -> None:
    assert header_labels(header) == (header, False)


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (["Jane Doe", "John Smith", "42"], True),
        (["Jane Doe", "John Smith", "Mary Major"], True),
        (["3.5", "4.1", "label"], True),
        (["555-123-4567", "x", "y"], False),  # masked alone, not a data row
    ],
)
def test_data_like_header_rows(header: list[str], expected: bool) -> None:
    labels, is_data = header_labels(header)
    assert is_data is expected
    assert not any(h in labels for h in header if h[0].isdigit() and "-" in h)


def test_old_policy_cache_entry_is_a_miss(tmp_path: Path) -> None:
    root = tmp_path / "d"
    root.mkdir()
    (root / "h.csv").write_text("a,b\n1,2\n3,4\n", encoding="utf-8")
    out = tmp_path / "out"
    analyze_sources(root, output_root=out)
    cache = out / "Report-DataOwn" / "memory" / "profile-cache"
    for f in cache.glob("*.json"):
        f.rename(f.with_name(f.name.replace(POLICY_VERSION, "privacy-v3")))

    assert analyze_sources(root, output_root=out).cache_hits == 0


def test_decimal_comma_finding_uses_safe_column_names(tmp_path: Path) -> None:
    root = tmp_path / "d"
    root.mkdir()
    (root / "h.csv").write_text("Jane Doe;John Smith;42\n1,5;2,5;3\n4,5;5,5;6\n", encoding="utf-8")

    r = analyze_sources(root, output_root=tmp_path / "out")

    for t in _texts(r.run_dir):
        assert "Jane Doe" not in t and "John Smith" not in t
