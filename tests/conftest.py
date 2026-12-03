from __future__ import annotations

import hashlib
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolated_home(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep tests independent of the developer's home directory and credentials."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "DATAOWN_PROVIDER"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def mixed_sources(tmp_path: Path) -> Path:
    """A small mixed-data folder: structured files, documents and an unsupported file."""
    root = tmp_path / "sources"
    (root / "docs").mkdir(parents=True)
    (root / "sales.csv").write_text("region,amount\nnorth,10\nsouth,20\n", encoding="utf-8")
    (root / "events.json").write_text('[{"id": 1}, {"id": 2}]', encoding="utf-8")
    (root / "docs" / "notes.md").write_text("# Notes\n\nRevenue grew.\n", encoding="utf-8")
    (root / "docs" / "memo.txt").write_text("Quarterly memo.\n", encoding="utf-8")
    (root / "logo.bin").write_bytes(b"\x00\x01\x02")
    return root


def tree_digest(root: Path) -> dict[str, str]:
    """Hash every file under root, keyed by POSIX relative path."""
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }
