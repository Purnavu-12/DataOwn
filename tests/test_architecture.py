"""Executable form of the layer rules in AGENT.md."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / "src" / "dataown"

# layer -> dataown layers it may import (the package root ``dataown`` is always allowed)
ALLOWED: dict[str, set[str]] = {
    "domain": {"domain"},
    "storage": {"domain", "storage"},
    "ingest": {"domain"},
    "lineage": {"domain"},
    "reporting": {"domain"},
    "privacy": {"domain"},
    "pipeline": {"domain", "pipeline", "privacy"},
    "analytics": {"domain", "privacy"},
    # The sandbox worker runs isolated; it may only use privacy rules.
    "sandbox": {"privacy", "sandbox"},
    "application": {
        "domain",
        "storage",
        "ingest",
        "lineage",
        "reporting",
        "application",
        "pipeline",
        "privacy",
        "analytics",
        "sandbox",
    },
    "actions": {"domain", "storage", "application", "actions"},
    "interfaces": {"application", "domain", "interfaces", "actions"},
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


# Modules allowed to write files. Everything else must go through storage.
WRITERS = {
    "storage/run_store.py",  # guarded run, annex and memory writes
    "actions/adapters.py",  # the only writes outside Report-DataOwn, behind approval
    "domain/schemas.py",  # developer tool: regenerates schemas/
}
WRITE_CALLS = {"write_text", "write_bytes", "mkstemp", "replace", "unlink", "rmtree", "backup"}
# Receivers that are guarded storage objects (RunStore, Annex, MemoryStore).
GUARDED = {"store", "memory", "annex"}


def _writes(path: Path) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
        receiver = getattr(fn.value, "id", "") if isinstance(fn, ast.Attribute) else ""
        is_str_replace = (
            name == "replace"
            and bool(node.args)
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        )
        if name in WRITE_CALLS and receiver not in GUARDED and not is_str_replace:
            found.append(f"{name}() line {node.lineno}")
        if name == "open" and any(
            isinstance(a, ast.Constant) and isinstance(a.value, str) and set(a.value) & set("wax+")
            for a in [*node.args[1:], *(k.value for k in node.keywords if k.arg == "mode")]
        ):
            found.append(f"open(write) line {node.lineno}")
        if (
            name == "connect"
            and isinstance(fn, ast.Attribute)
            and getattr(fn.value, "id", "") == "sqlite3"
        ):
            found.append(f"sqlite3.connect line {node.lineno}")
    return found


@pytest.mark.parametrize(
    "path", sorted(PKG.rglob("*.py")), ids=lambda p: p.relative_to(PKG).as_posix()
)
def test_only_approved_modules_write_files(path: Path) -> None:
    rel = path.relative_to(PKG).as_posix()
    if rel in WRITERS:
        return
    assert _writes(path) == [], f"{rel} writes files; route the write through storage"
