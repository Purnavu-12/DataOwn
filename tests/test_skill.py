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
