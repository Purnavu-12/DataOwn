"""Owner policy for downstream actions. DataOwn reads it and never writes it.

Location: ``$DATAOWN_POLICY`` if set, else ``~/.dataown/policy.toml``. With no
file, or ``enabled = false``, every action is refused (report-only, the default).

```toml
[actions]
enabled = true
allowed_targets = ["D:/exports", "D:/ops/escalations.db"]
```
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Policy:
    enabled: bool = False
    allowed_targets: tuple[Path, ...] = field(default_factory=tuple)
    source: str = "default (report-only)"

    def permits(self, target: Path) -> bool:
        resolved = target.resolve()
        return self.enabled and any(
            resolved == allowed or resolved.is_relative_to(allowed)
            for allowed in self.allowed_targets
        )


def policy_path() -> Path:
    env = os.environ.get("DATAOWN_POLICY")
    return Path(env) if env else Path.home() / ".dataown" / "policy.toml"


def load_policy() -> Policy:
    path = policy_path()
    if not path.is_file():
        return Policy()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return Policy(source=f"{path} (unreadable: report-only)")
    actions = data.get("actions", {})
    targets = tuple(Path(str(t)).resolve() for t in actions.get("allowed_targets", []))
    return Policy(enabled=actions.get("enabled") is True, allowed_targets=targets, source=str(path))
