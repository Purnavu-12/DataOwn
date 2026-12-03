"""Audit 0007 A01/A02: identifiers hidden in free text and in name-like columns."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dataown.application.analyze import analyze_sources
from dataown.application.verify import verify_run
from dataown.privacy.classify import POLICY_VERSION, name_reason

SECRETS = ["123-45-6789", "4111 1111 1111 1111", "555-123-4567", "Jane Doe", "jdoe", "Zed Quill"]


@pytest.fixture
def messy(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    root.mkdir()
    rows = ["id,note,employee_name,username,ref,plain"]
    for i in range(1, 301):
        note = "ok"
        if i == 150:
            note = "ssn 123-45-6789"  # one rare row, never in top-k, min or max
        if i == 151:
            note = "card 4111 1111 1111 1111"
        if i == 152:
            note = "call 555-123-4567"
        name = "Jane Doe" if i % 2 else "Zed Quill"
        rows.append(f"{i},{note},{name},jdoe,{9_000_000_000_000 + i},{i % 7}")
    (root / "people.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    return root


def _outputs(run_dir: Path) -> list[str]:
    files = list((run_dir / "batches").glob("*.json"))
    files += [run_dir / n for n in ("report.html", "REPORT.md", "findings.json")]
    return [f.read_text(encoding="utf-8") for f in files]


def test_embedded_identifiers_and_name_columns_never_leave_the_sandbox(
    messy: Path, tmp_path: Path
) -> None:
    r = analyze_sources(messy, output_root=tmp_path / "out")

    assert verify_run(r.run_dir).ok
    for text in _outputs(r.run_dir):
        for secret in SECRETS:
            assert secret not in text
    flagged, plain = _columns(r.run_dir)
    assert {"note", "employee_name", "username"} <= flagged
    # a plain 13-digit numeric ID and an ordinary small integer are not flagged
    assert {"ref", "plain", "id"} <= plain


def _columns(run_dir: Path) -> tuple[set[str], set[str]]:
    flagged: set[str] = set()
    plain: set[str] = set()
    for f in (run_dir / "batches").glob("*.json"):
        for pkt in json.loads(f.read_text(encoding="utf-8"))["packets"]:
            body = pkt.get("payload", pkt)
            if body.get("kind") == "column":
                (flagged if body.get("sensitive") else plain).add(body["column"])
    return flagged, plain


def test_nearby_inputs_are_not_flagged(tmp_path: Path) -> None:
    root = tmp_path / "d"
    root.mkdir()
    rows = ["when,span,price,code,label,last_login"]
    for i in range(60):
        rows.append(
            f"2026-01-{i % 28 + 1:02d} 10:00:00,2020-2024,${i}.99,A{i}-B,item {i},2026-02-01"
        )
    (root / "t.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    r = analyze_sources(root, output_root=tmp_path / "out")

    claims = " ".join(f.claim for f in r.findings)
    assert "sensitive" not in claims


def test_old_policy_cache_entry_is_a_miss(messy: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    analyze_sources(messy, output_root=out)
    cache = out / "Report-DataOwn" / "memory" / "profile-cache"
    for f in cache.glob("*.json"):
        f.rename(f.with_name(f.name.replace(POLICY_VERSION, "privacy-v2")))

    r = analyze_sources(messy, output_root=out)

    assert POLICY_VERSION != "privacy-v2"
    assert r.cache_hits == 0


@pytest.mark.parametrize(
    "column",
    ["employee_name", "username", "login", "user_id", "contact", "owner", "author", "manager",
     "client", "userName", "Display Name"],
)  # fmt: skip
def test_person_like_names_are_personal(column: str) -> None:
    assert name_reason(column) is not None


@pytest.mark.parametrize("column", ["last_login", "product_name", "owner_type", "amount", "region"])
def test_ordinary_names_are_not_personal(column: str) -> None:
    assert name_reason(column) is None
