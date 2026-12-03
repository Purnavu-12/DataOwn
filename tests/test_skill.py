"""The canonical Agent Skill follows the Agent Skills specification (agentskills.io)."""

from __future__ import annotations

import re
from pathlib import Path

from dataown import __version__

SKILLS = Path(__file__).resolve().parents[1] / "skills"


def _frontmatter(text: str) -> dict[str, str]:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert match, "SKILL.md must start with YAML frontmatter"
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if line and not line.startswith(" ") and ":" in line:
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip()
    return fields


def test_every_skill_has_valid_frontmatter() -> None:
    skill_dirs = [d for d in SKILLS.iterdir() if d.is_dir()]
    assert skill_dirs
    for d in skill_dirs:
        text = (d / "SKILL.md").read_text(encoding="utf-8").replace("\r\n", "\n")
        fm = _frontmatter(text)
        name = fm["name"]
        assert name == d.name
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) and len(name) <= 64
        assert 0 < len(fm["description"]) <= 1024
        assert len(fm.get("compatibility", "x")) <= 500
        assert len(text.splitlines()) < 500


def test_skill_version_tracks_the_package() -> None:
    text = (SKILLS / "dataown" / "SKILL.md").read_text(encoding="utf-8")
    assert f'dataown-version: "{__version__}"' in text


def test_skill_only_documents_commands_that_exist() -> None:
    from dataown.interfaces.cli.main import app

    registered = {
        c.name or (c.callback.__name__ if c.callback else "") for c in app.registered_commands
    }
    text = (SKILLS / "dataown" / "SKILL.md").read_text(encoding="utf-8")
    documented = set(re.findall(r"^\s*dataown (\w+)", text, re.M))
    assert documented
    assert documented <= registered


def test_every_reference_link_resolves() -> None:
    skill = SKILLS / "dataown"
    text = (skill / "SKILL.md").read_text(encoding="utf-8")
    links = re.findall(r"\]\((references/[^)]+)\)", text)
    assert links
    for link in links:
        assert (skill / link).is_file(), link


def test_mcp_reference_documents_exactly_the_served_tools(tmp_path: Path) -> None:
    import anyio
    from mcp import Client

    from dataown.interfaces.mcp.server import build_server

    async def names() -> set[str]:
        async with Client(build_server([tmp_path]), mode="legacy") as c:
            return {t.name for t in (await c.list_tools()).tools}

    served = anyio.run(names)
    doc = (SKILLS / "dataown" / "references" / "mcp-tools.md").read_text(encoding="utf-8")
    documented = set(re.findall(r"^\| `(\w+)\(", doc, re.M))
    assert documented == served
