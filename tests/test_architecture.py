"""Executable form of the layer rules in AGENT.md."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / "src" / "dataown"

# layer -> dataown layers it may import (the package root ``dataown`` is always allowed)
ALLOWED: dict[str, set[str]] = {
    "domain": {"domain"},
    "storage": {"domain"},
    "ingest": {"domain"},
    "lineage": {"domain"},
    "reporting": {"domain"},
    "application": {"domain", "storage", "ingest", "lineage", "reporting", "application"},
    "interfaces": {"application", "domain", "interfaces"},
}
FRAMEWORKS = {"typer", "click", "fastapi", "starlette", "mcp", "uvicorn"}


def _modules() -> list[Path]:
    return [p for p in PKG.rglob("*.py") if p.relative_to(PKG).parts[0] in ALLOWED]


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


@pytest.mark.parametrize("path", _modules(), ids=lambda p: p.relative_to(PKG).as_posix())
def test_module_respects_layer_rules(path: Path) -> None:
    layer = path.relative_to(PKG).parts[0]
    for name in _imports(path):
        top, *rest = name.split(".")
        if top in FRAMEWORKS:
            assert layer == "interfaces", f"{layer} must not import framework {top}"
        if top == "dataown" and rest:
            assert rest[0] in ALLOWED[layer] | {"__init__"}, f"{layer} imports dataown.{rest[0]}"
