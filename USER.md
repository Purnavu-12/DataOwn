# User Preferences Template

This tracked template records preferences that help DataOwn contributors and agents work consistently. Do not place secrets or sensitive personal information here.

## Product priorities

- Local-first operation
- Source files must never be modified
- Timestamped, self-contained report directories
- Mixed structured-file and document analysis
- Deterministic facts combined with LLM interpretation
- Batch fan-in of 5 or 10 evidence nodes
- Git-like lineage and a frame-style execution timeline
- Direct use from AI coding agents
- Portable offline reports

## Preferred stack

- Python 3.11+
- `uv` packaging and execution
- DuckDB as the analytical query spine
- Polars for selected lazy/streaming transforms
- Typer CLI
- FastAPI local service
- React, Vite, TypeScript, and Tailwind CSS
- Apache ECharts
- MCP stdio and secured loopback Streamable HTTP
- Agent Skills with progressive references

## Collaboration preferences

- Research prior art before major architecture decisions.
- Keep important reasoning in repository documents.
- Build complete vertical increments with demonstrations.
- Do not compromise privacy, lineage, or source immutability for speed.
- Surface limitations instead of hiding partial results.

## Decisions still open

- Initial model-provider adapters:
- Supported document parser implementations:
- Desktop-shell release timing:
- Root software license:
- Minimum supported Windows, macOS, and Linux versions:
