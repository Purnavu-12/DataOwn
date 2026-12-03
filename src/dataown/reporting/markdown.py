"""Agent-readable Markdown report for a committed run."""

from __future__ import annotations

from collections import Counter

from dataown.domain.models import LineageGraph, SourceAsset


def _escape(cell: str) -> str:
    return cell.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def render_inventory_report(
    *, run_id: str, report_root: str, assets: list[SourceAsset], graph: LineageGraph
) -> str:
    kinds = Counter(a.kind.value for a in assets)
    errors = [a for a in assets if a.error]
    lines = [
        "# DataOwn source inventory",
        "",
        f"- Run: `{run_id}`",
        f"- Report root: `{report_root}`",
        f"- Files discovered: {len(assets)}"
        f" (structured {kinds.get('structured', 0)},"
        f" documents {kinds.get('document', 0)},"
        f" unsupported {kinds.get('unsupported', 0)})",
        f"- Unreadable files: {len(errors)}",
        f"- Graph: {len(graph.nodes)} nodes, {len(graph.edges)} edges",
        "",
        "All values below are MEASURED from the files. No model was used.",
        "Source files were opened read-only and re-hashed after the run.",
        "",
        "| Path | Kind | Format | Bytes | SHA-256 |",
        "|---|---|---|---:|---|",
    ]
    for a in assets:
        digest = f"`{a.sha256[:12]}...`" if a.sha256 else f"error: {_escape(a.error or '')}"
        lines.append(
            f"| {_escape(a.path)} | {a.kind.value} | {_escape(a.format)}"
            f" | {a.size_bytes} | {digest} |"
        )
    lines += [
        "",
        "## Verify",
        "",
        "Run `dataown verify <this-run-directory>` to recompute the report root and",
        "confirm the source files still match their recorded hashes.",
        "",
    ]
    return "\n".join(lines)
