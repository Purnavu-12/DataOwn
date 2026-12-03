"""Regenerate schemas/*.schema.json from the domain models.

Usage: uv run python scripts/export_schemas.py
"""

from __future__ import annotations

from pathlib import Path

from dataown.domain.schemas import write_schemas

if __name__ == "__main__":
    for path in write_schemas(Path(__file__).resolve().parents[1] / "schemas"):
        print(path)
