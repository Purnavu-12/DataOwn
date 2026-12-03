from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from dataown.application.inspect import inspect_sources
from dataown.storage.run_store import ContainmentError, RunStore

ESCAPES = [
    "../outside.txt",
    "..\\outside.txt",
    "sub/../../outside.txt",
    "/etc/passwd",
    "C:\\Windows\\evil.txt",
    "C:evil.txt",
    "\\\\server\\share\\x.txt",
    ".",
    "",
]


@pytest.mark.parametrize("relative", ESCAPES)
def test_writes_outside_the_run_directory_are_refused(tmp_path: Path, relative: str) -> None:
    store = RunStore.create(tmp_path)

    with pytest.raises(ContainmentError):
        store.write_text(relative, "x")

    assert not (tmp_path / "outside.txt").exists()
    assert not (tmp_path / "Report-DataOwn" / "outside.txt").exists()


@settings(max_examples=200, deadline=None)
@given(st.lists(st.sampled_from(["..", ".", "a", "b", "..\\", "c:", "/"]), max_size=6))
def test_any_accepted_write_target_stays_inside(
    tmp_path_factory: pytest.TempPathFactory, parts: list[str]
) -> None:
    store = RunStore.create(tmp_path_factory.mktemp("prop"))
    relative = "/".join(parts) + "/f.txt" if parts else "f.txt"
    try:
        target = store.resolve_inside(relative)
    except ContainmentError:
        return
    assert target.is_relative_to(store.run_dir)
    assert target != store.run_dir


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symlink support")
def test_symlinked_subdirectory_cannot_redirect_a_write(tmp_path: Path) -> None:
    store = RunStore.create(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        (store.run_dir / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlink creation needs privileges on this machine")

    with pytest.raises(ContainmentError):
        store.write_text("link/escaped.txt", "x")
    assert not (outside / "escaped.txt").exists()


def test_each_run_gets_its_own_directory(mixed_sources: Path, tmp_path: Path) -> None:
    first = inspect_sources(mixed_sources, output_root=tmp_path)
    second = inspect_sources(mixed_sources, output_root=tmp_path)

    assert first.run_dir != second.run_dir
    assert (first.run_dir / "run-manifest.json").is_file()
    assert (second.run_dir / "run-manifest.json").is_file()
    assert first.report_root == second.report_root


def test_report_root_is_independent_of_checkout_location(
    mixed_sources: Path, tmp_path: Path
) -> None:
    moved = tmp_path / "elsewhere" / "deeper" / "copy"
    shutil.copytree(mixed_sources, moved)

    a = inspect_sources(mixed_sources, output_root=tmp_path / "a")
    b = inspect_sources(moved, output_root=tmp_path / "b")

    assert a.report_root == b.report_root


def test_output_inside_the_source_folder_is_not_reingested(mixed_sources: Path) -> None:
    first = inspect_sources(mixed_sources, output_root=mixed_sources)
    second = inspect_sources(mixed_sources, output_root=mixed_sources)

    assert [a.path for a in second.assets] == [a.path for a in first.assets]
    assert not any(a.path.startswith("Report-DataOwn/") for a in second.assets)
    assert second.report_root == first.report_root


def test_unsupported_files_are_inventoried_not_dropped(mixed_sources: Path, tmp_path: Path) -> None:
    run = inspect_sources(mixed_sources, output_root=tmp_path)
    kinds = {a.path: a.kind.value for a in run.assets}

    assert kinds == {
        "docs/memo.txt": "document",
        "docs/notes.md": "document",
        "events.json": "structured",
        "logo.bin": "unsupported",
        "sales.csv": "structured",
    }
    graph = json.loads((run.run_dir / "graph.json").read_text(encoding="utf-8"))
    labels = {n["label"] for n in graph["nodes"]}
    assert "logo.bin" in labels


def test_single_file_input_is_supported(mixed_sources: Path, tmp_path: Path) -> None:
    run = inspect_sources(mixed_sources / "sales.csv", output_root=tmp_path)

    assert [a.path for a in run.assets] == ["sales.csv"]


def test_events_are_append_only_and_ordered(mixed_sources: Path, tmp_path: Path) -> None:
    run = inspect_sources(mixed_sources, output_root=tmp_path)
    lines = (run.run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    events = [json.loads(line) for line in lines]

    assert [e["seq"] for e in events] == list(range(len(events)))
    assert events[0]["type"] == "run.started"
    assert events[-1]["type"] == "run.committed"


def test_run_directory_name_is_valid_on_windows(mixed_sources: Path, tmp_path: Path) -> None:
    run = inspect_sources(mixed_sources, output_root=tmp_path)

    assert not set(run.run_dir.name) & set('<>:"/\\|?*')
    assert sys.platform != "win32" or len(str(run.run_dir)) < 260


@pytest.mark.skipif(sys.platform != "win32", reason="Windows MAX_PATH behaviour")
def test_sources_beyond_the_windows_path_limit_are_analyzed(tmp_path: Path) -> None:
    """Regression: LongPathsEnabled=0 made files under paths over 260 characters invisible."""
    from dataown.application.analyze import analyze_sources
    from dataown.application.verify import verify_run

    deep = tmp_path / "src"
    while len(str(deep)) < 290:
        deep = deep / ("level_" + "x" * 24)
    long_deep = "\\\\?\\" + str(deep)
    os.makedirs(long_deep)
    with open(long_deep + "\\table.csv", "w", encoding="utf-8") as handle:
        handle.write("id,amount\n1,10\n2,20\n3,30\n")
    with open(long_deep + "\\memo.md", "w", encoding="utf-8") as handle:
        handle.write("# Memo\nShort.\n")

    r = analyze_sources(tmp_path / "src", output_root=tmp_path / "out")

    assert len(str(deep / "table.csv")) > 260
    assert sorted(a.path.rsplit("/", 1)[-1] for a in r.assets) == ["memo.md", "table.csv"]
    assert r.quarantined == [] and r.status == "complete"
    assert any("has 3 rows" in f.claim for f in r.findings)
    assert verify_run(r.run_dir).ok
