# License Decision

- **Decision:** Apache-2.0 (`LICENSE`, `NOTICE`)
- **Date:** 2026-12-03
- **Recorded in:** `design-notes/0004-agent-capabilities.md`

## Why Apache-2.0

- It includes an explicit patent grant, which MIT lacks. That matters for a data tool
  that companies may embed.
- It is compatible with every runtime dependency: DuckDB, the MCP Python SDK, pydantic
  and Typer are all MIT.
- It is widely accepted by corporate open-source policies.

## Still owner-controlled

- **Publication.** `pyproject.toml` keeps the `Private :: Do Not Upload` classifier, so
  PyPI rejects an accidental upload. Remove it when you decide to publish.
- **Copyright holder.** `NOTICE` names "Purnavu-12 and DataOwn contributors". Change it
  if the copyright belongs to an organization.

## Constraints that still apply

- Do not copy code, templates, skill prose or interface assets from Remotion without
  file-level legal review. Remotion uses custom and mixed licensing.
- Record every new dependency's license in `NOTICE` before distribution.
