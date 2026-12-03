"""Excel, documents and richer statistics, all through the sandbox and the parent checks."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from dataown.analytics.verify_profile import check_document, check_profiles
from dataown.ingest.discovery import discover
from dataown.privacy.classify import path_reason, redact_text
from dataown.sandbox.runner import run_job


def _minimal_pdf(pages: list[str]) -> bytes:
    """A valid PDF with one Helvetica text line per page (no extra dependency)."""
    objects: list[bytes] = []
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    font_id = 3 + 2 * len(pages)
    for i, text in enumerate(pages):
        content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + 2 * i} 0 R"
            f" /Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


def _run(root: Path, rel: str, tmp_path: Path) -> tuple[dict, object]:  # type: ignore[type-arg]
    _, assets = discover(root)
    asset = next(a for a in assets if a.path == rel)
    job = {
        "path": (root / rel).as_posix(),
        "rel_path": rel,
        "format": asset.format,
        "sha256": asset.sha256,
        "spill_dir": (tmp_path / "spill").as_posix(),
        "memory_limit": "128MB",
        "threads": 1,
    }
    (tmp_path / "spill").mkdir(exist_ok=True)
    outcome = run_job(job, workdir=tmp_path / "spill")
    assert outcome.ok, outcome.error
    return outcome.payload or {}, asset


def test_xlsx_sheets_are_profiled_and_recounted(tmp_path: Path) -> None:
    from openpyxl import Workbook

    root = tmp_path / "in"
    root.mkdir()
    wb = Workbook()
    ws = wb.active
    ws.title = "Orders"
    ws.append(["id", "amount", "placed"])
    for i in range(1, 13):
        ws.append([i, i * 10.5, dt.date(2026, (i - 1) % 12 + 1, 1)])
    ws2 = wb.create_sheet("Notes")
    ws2.append(["note"])
    ws2.append(["hello"])
    wb.create_sheet("Empty")
    wb.save(root / "book.xlsx")

    payload, asset = _run(root, "book.xlsx", tmp_path)
    profiles, problems = check_profiles(payload, asset, root / "book.xlsx")  # type: ignore[arg-type]

    assert problems == []
    assert {(p.sheet, p.row_count) for p in profiles} == {("Orders", 12), ("Notes", 1)}
    orders = next(p for p in profiles if p.sheet == "Orders")
    placed = next(c for c in orders.columns if c.name == "placed")
    assert len(placed.monthly) == 12


def test_numeric_columns_get_distribution_outliers_and_correlations(tmp_path: Path) -> None:
    root = tmp_path / "in"
    root.mkdir()
    rows = ["x,y,z"] + [f"{i},{2 * i + 1},{(i * 7) % 5}" for i in range(1, 101)] + ["1000,2001,1"]
    (root / "n.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    payload, asset = _run(root, "n.csv", tmp_path)
    profiles, problems = check_profiles(payload, asset, root / "n.csv")  # type: ignore[arg-type]

    assert problems == []
    cols = {c.name: c for c in profiles[0].columns}
    assert cols["x"].outliers == 1
    assert sum(n for _, _, n in cols["x"].histogram) == 101
    assert cols["x"].quantiles is not None
    pair = next(r for r in profiles[0].correlations if {r.a, r.b} == {"x", "y"})
    assert pair.r > 0.99


def test_markdown_sections_have_locators_and_redacted_excerpts(tmp_path: Path) -> None:
    root = tmp_path / "in"
    root.mkdir()
    (root / "memo.md").write_text(
        "# Summary\nRevenue grew 12% in 2026.\n\n# Contacts\n"
        "Email jane.doe@example.com or call +1 415 555 0199 between 2020-2024.\n",
        encoding="utf-8",
    )

    payload, asset = _run(root, "memo.md", tmp_path)
    doc, problems = check_document(payload, asset, root / "memo.md")  # type: ignore[arg-type]

    assert problems == []
    assert doc is not None
    assert [s.locator for s in doc.sections] == ["L1-L3", "L4-L5"]
    contacts = doc.sections[1]
    assert "jane.doe" not in contacts.excerpt and "555" not in contacts.excerpt
    assert "2020-2024" in contacts.excerpt  # a year range is not a phone number
    assert doc.redactions == {"email": 1, "phone": 1}


def test_pdf_pages_become_sections(tmp_path: Path) -> None:
    root = tmp_path / "in"
    root.mkdir()
    (root / "r.pdf").write_bytes(_minimal_pdf(["Quarterly results page one", "Risks page two"]))

    payload, asset = _run(root, "r.pdf", tmp_path)
    doc, problems = check_document(payload, asset, root / "r.pdf")  # type: ignore[arg-type]

    assert problems == []
    assert doc is not None and doc.pages == 2
    assert [s.locator for s in doc.sections] == ["p.1", "p.2"]
    assert "Risks" in doc.sections[1].excerpt


def test_docx_headings_and_tables_become_sections(tmp_path: Path) -> None:
    from docx import Document

    root = tmp_path / "in"
    root.mkdir()
    d = Document()
    d.add_heading("Plan", level=1)
    d.add_paragraph("Ship the report in March.")
    d.add_heading("Budget", level=1)
    table = d.add_table(rows=2, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "item", "cost"
    table.cell(1, 0).text, table.cell(1, 1).text = "servers", "1200"
    d.save(root / "plan.docx")

    payload, asset = _run(root, "plan.docx", tmp_path)
    doc, problems = check_document(payload, asset, root / "plan.docx")  # type: ignore[arg-type]

    assert problems == []
    assert doc is not None
    headings = [s.heading for s in doc.sections]
    assert "Plan" in headings and "Table 1" in headings


def test_a_leaked_excerpt_is_rejected_by_the_parent(tmp_path: Path) -> None:
    root = tmp_path / "in"
    root.mkdir()
    (root / "m.md").write_text("# A\nplain text\n", encoding="utf-8")
    payload, asset = _run(root, "m.md", tmp_path)
    payload["document"]["sections"][0]["excerpt"] = "mail me at leak@example.com"

    doc, problems = check_document(payload, asset, root / "m.md")  # type: ignore[arg-type]

    assert doc is None
    assert any("unredacted email" in p for p in problems)


def test_legacy_xls_fails_with_a_clear_reason(tmp_path: Path) -> None:
    root = tmp_path / "in"
    root.mkdir()
    (root / "old.xls").write_bytes(b"\xd0\xcf\x11\xe0 not really")
    _, assets = discover(root)
    job = {
        "path": (root / "old.xls").as_posix(),
        "rel_path": "old.xls",
        "format": "xls",
        "sha256": assets[0].sha256,
        "spill_dir": (tmp_path / "s").as_posix(),
    }
    (tmp_path / "s").mkdir()

    outcome = run_job(job, workdir=tmp_path / "s")

    assert not outcome.ok and outcome.error == "worker error: UnsupportedFormat"


@pytest.mark.parametrize(
    ("path", "flagged"),
    [
        ("patients/patient-jane-doe.pdf", True),
        ("hr/salaries_2026.xlsx", True),
        ("exports/john.smith@example.com.csv", True),
        ("data/orders_2026.csv", False),
        ("reports/q3-summary.md", False),
    ],
)
def test_file_names_that_reveal_people_are_flagged(path: str, flagged: bool) -> None:
    assert (path_reason(path) is not None) is flagged


def test_redaction_keeps_ordinary_numbers() -> None:
    text, counts = redact_text("Sales were 1,234,567 in 2026; card 4111 1111 1111 1111.")

    assert "1,234,567" in text and "2026" in text
    assert counts == {"card": 1}


@pytest.mark.parametrize(
    "value",
    ["2026-01-01 00:00:00", "2026-03-15", "2026-03-15T10:20:30Z", "2026-03-15 10:20:30.123"],
)
def test_dates_and_timestamps_are_never_identifiers(value: str) -> None:
    from dataown.privacy.classify import value_reason

    assert value_reason(value) is None
