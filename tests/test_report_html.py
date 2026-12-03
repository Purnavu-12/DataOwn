"""report.html: self-contained, offline by policy, private by default, inert to injection."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from dataown.application.analyze import analyze_sources


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    (root / "hr").mkdir(parents=True)
    rows = ['id,"<script>alert(1)</script>",amount,placed,region']
    for i in range(1, 41):
        rows.append(
            f"{i},x{i % 3},{i * 2.5},2026-{(i % 12) + 1:02d}-03,{'north' if i % 3 else 'south'}"
        )
    (root / "orders_2026.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (root / "hr" / "salaries_jane.csv").write_text("band,count\nA,3\nB,5\n", encoding="utf-8")
    (root / "notes.md").write_text(
        "# Plan\nShip it. </script><img src=x onerror=alert(1)>\n", encoding="utf-8"
    )
    return root


class _Collect(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.attrs: list[tuple[str, str, str | None]] = []
        self.scripts: list[str] = []
        self._in_script = False
        self._script_attrs: dict[str, str | None] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for k, v in attrs:
            self.attrs.append((tag, k, v))
        if tag == "script":
            self._in_script, self._script_attrs = True, dict(attrs)
            self.scripts.append("")

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._in_script = False

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self.scripts[-1] += data


def _report(data_dir: Path, tmp_path: Path, **kw: object) -> str:
    r = analyze_sources(data_dir, output_root=tmp_path / "out", **kw)  # type: ignore[arg-type]
    return (r.run_dir / "report.html").read_text(encoding="utf-8")


def test_report_is_self_contained_and_offline_by_policy(data_dir: Path, tmp_path: Path) -> None:
    html = _report(data_dir, tmp_path)
    parsed = _Collect()
    parsed.feed(html)

    for tag, attr, value in parsed.attrs:
        if attr in ("src", "href", "action", "srcset", "data"):
            pytest.fail(f"external reference <{tag} {attr}={value!r}>")
    csp = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', html)
    assert csp and "default-src 'none'" in csp.group(1)
    code = [s for s in parsed.scripts if "use strict" in s]
    assert len(code) == 1
    digest = base64.b64encode(hashlib.sha256(code[0].encode("utf-8")).digest()).decode()
    assert f"'sha256-{digest}'" in csp.group(1), "CSP must pin the exact inline script"


def test_file_names_are_aliased_by_default(data_dir: Path, tmp_path: Path) -> None:
    html = _report(data_dir, tmp_path)

    for name in ("orders_2026", "salaries_jane", "notes.md"):
        assert name not in html
    assert "source-1" in html
    assert str(data_dir) not in html and data_dir.as_posix() not in html


def test_show_paths_still_hides_names_that_identify_people(data_dir: Path, tmp_path: Path) -> None:
    html = _report(data_dir, tmp_path, show_paths=True)

    assert "orders_2026.csv" in html
    assert "salaries_jane" not in html


def test_hostile_text_is_inert(data_dir: Path, tmp_path: Path) -> None:
    html = _report(data_dir, tmp_path)
    parsed = _Collect()
    parsed.feed(html)

    assert "<script>alert(1)</script>" not in html
    assert "onerror=alert" not in html.replace("onerror=alert(1)&gt;", "")
    assert all(attr != "onerror" for _, attr, _ in parsed.attrs)
    # exactly the two scripts DataOwn writes: the JSON data block and the pinned code
    assert len(parsed.scripts) == 2
    data = next(s for s in parsed.scripts if s.lstrip().startswith("{"))
    assert "</" not in data
    json.loads(data)


def test_report_has_charts_lineage_and_a_timeline(data_dir: Path, tmp_path: Path) -> None:
    html = _report(data_dir, tmp_path)

    kinds = set(re.findall(r'data-kind="(\w+)"', html))
    assert {"histogram", "monthly", "donut"} <= kinds
    assert html.count('class="node') >= 5
    assert 'id="scrub"' in html and "run.committed" in html
    for svg in re.findall(r"<svg[^>]*>", html):
        assert 'role="img"' in svg or 'role="group"' in svg
