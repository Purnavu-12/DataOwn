"""Deterministic analyst rules, tested on hand-written packets."""

from __future__ import annotations

from typing import Any

from dataown.pipeline.analyst import analyze_batch
from dataown.pipeline.packets import Batch, Packet


def _claims(*payloads: dict[str, Any]) -> list[tuple[int, str]]:
    packets = tuple(Packet(f"pkt:{i:016x}", "s", p) for i, p in enumerate(payloads))
    return [(f.severity, f.claim) for f in analyze_batch(Batch("bat:" + "0" * 16, packets))]


def _num(column: str, rows: int, **kw: Any) -> dict[str, Any]:
    base = {
        "kind": "column",
        "source": "source-1",
        "content": "c",
        "column": column,
        "type": "DOUBLE",
        "rows": rows,
        "nulls": 0,
        "distinct": rows // 2,
        "min": "1",
        "max": "100",
        "mean": 50.0,
        "stddev": 10.0,
        "quantiles": [40.0, 50.0, 60.0],
        "outliers": 0,
        "top": [],
    }
    return {**base, **kw}


def test_a_single_extreme_value_is_a_warning() -> None:
    claims = _claims(_num("amount", 2019, max="48250", outliers=1))

    assert any(sev == 2 and "outside the typical range" in c and "48,250" in c for sev, c in claims)


def test_one_mild_outlier_in_a_large_table_is_noise() -> None:
    claims = _claims(_num("amount", 2019, max="95", outliers=1))

    assert not any("outside" in c for _, c in claims)


def test_several_mild_outliers_are_a_warning() -> None:
    claims = _claims(_num("amount", 2019, max="95", outliers=12))

    assert [sev for sev, c in claims if "outside" in c] == [2]


def test_small_tables_do_not_produce_identifier_findings() -> None:
    claims = _claims(_num("q1", 5, type="BIGINT", distinct=5, quantiles=[1.0, 3.0, 4.0]))

    assert not any("identifier" in c for _, c in claims)


def test_an_id_column_is_an_identifier_and_gets_no_range_noise() -> None:
    claims = _claims(_num("order_id", 500, type="BIGINT", distinct=500))

    assert any("likely an identifier" in c for _, c in claims)
    assert not any("ranges from" in c for _, c in claims)


def test_correlations_need_enough_rows() -> None:
    corr = {
        "kind": "correlations",
        "source": "source-1",
        "content": "c",
        "pairs": [["a", "b", 0.99]],
    }

    assert _claims({**corr, "rows": 5}) == []
    assert any("rise together" in c for _, c in _claims({**corr, "rows": 200}))


def test_gap_months_and_a_thin_last_month_are_reported() -> None:
    months = [["2026-01", 100], ["2026-02", 110], ["2026-04", 105], ["2026-05", 20]]
    col = {
        "kind": "column",
        "source": "source-1",
        "content": "c",
        "column": "placed",
        "type": "DATE",
        "rows": 335,
        "nulls": 0,
        "distinct": 120,
        "min": "2026-01-01",
        "max": "2026-05-02",
        "top": [],
        "monthly": months,
    }

    claims = _claims(col)

    assert any(sev == 2 and "no rows in 1 of 5 months" in c for sev, c in claims)
    assert any("may be incomplete" in c for _, c in claims)


def test_scanned_pdf_is_flagged() -> None:
    doc = {
        "kind": "document",
        "source": "source-1",
        "format": "pdf",
        "pages": 12,
        "words": 30,
        "sections": 12,
        "redactions": {},
        "content": "c",
    }

    assert any(sev == 2 and "may be scanned" in c for sev, c in _claims(doc))
