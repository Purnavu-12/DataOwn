"""Agent-readable Markdown reports for committed runs."""

from __future__ import annotations

from collections import Counter

from dataown.domain.models import Finding, LineageGraph, SourceAsset, SourceProfile

_SEVERITY = {0: "info", 1: "note", 2: "warning", 3: "critical"}


def _escape(cell: object) -> str:
    return str(cell).replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def _inventory_table(assets: list[SourceAsset]) -> list[str]:
    lines = ["| Path | Kind | Format | Bytes | SHA-256 |", "|---|---|---|---:|---|"]
    for a in assets:
        digest = f"`{a.sha256[:12]}...`" if a.sha256 else f"error: {_escape(a.error or '')}"
        lines.append(
            f"| {_escape(a.path)} | {a.kind.value} | {_escape(a.format)}"
            f" | {a.size_bytes} | {digest} |"
        )
    return lines


def _counts(assets: list[SourceAsset]) -> str:
    kinds = Counter(a.kind.value for a in assets)
    return (
        f"{len(assets)} (structured {kinds.get('structured', 0)},"
        f" documents {kinds.get('document', 0)}, unsupported {kinds.get('unsupported', 0)})"
    )


_VERIFY = [
    "## Verify",
    "",
    "Run `dataown verify <this-run-directory>` to recompute the report root and",
    "confirm the source files still match their recorded hashes.",
    "",
]


def render_inventory_report(
    *, run_id: str, report_root: str, assets: list[SourceAsset], graph: LineageGraph
) -> str:
    errors = [a for a in assets if a.error]
    lines = [
        "# DataOwn source inventory",
        "",
        f"- Run: `{run_id}`",
        f"- Report root: `{report_root}`",
        f"- Files discovered: {_counts(assets)}",
        f"- Unreadable files: {len(errors)}",
        f"- Graph: {len(graph.nodes)} nodes, {len(graph.edges)} edges",
        "",
        "All values below are MEASURED from the files. No model was used.",
        "Source files were opened read-only and re-hashed after the run.",
        "",
        *_inventory_table(assets),
        "",
        *_VERIFY,
    ]
    return "\n".join(lines)


def render_analysis_report(
    *,
    run_id: str,
    report_root: str,
    assets: list[SourceAsset],
    profiles: dict[str, SourceProfile],
    aliases: dict[str, str],
    quarantined: dict[str, str],
    findings: list[Finding],
    batches: int,
    fan_in: int,
    cache_hits: int,
    prior: dict[str, object] | None,
    changes: dict[str, list[str]],
    totals: dict[str, int],
) -> str:
    lines = [
        "# DataOwn analysis report",
        "",
        f"- Run: `{run_id}`",
        f"- Report root: `{report_root}`",
        f"- Files discovered: {_counts(assets)}",
        f"- Profiled: {len(profiles)} ({cache_hits} reused from memory),"
        f" quarantined: {len(quarantined)}",
        f"- Rows covered: {totals.get('rows', 0):,}",
        f"- Evidence batches: {batches} (fan-in {fan_in})",
        f"- Findings: {len(findings)}",
        "",
        "Facts are MEASURED by sandboxed DuckDB and checked before use. Findings marked",
        "INFERRED are interpretations. Sensitive columns keep counts only.",
        "",
        "## Findings",
        "",
    ]
    if not findings:
        lines.append("No findings.")
    for f in findings:
        cites = ", ".join(f"`{e}`" for e in f.evidence)
        lines.append(
            f"- **{_SEVERITY[f.severity]}** [{f.confidence.value}] {_escape(f.claim)}"
            f" (evidence {cites})"
        )
    lines += [
        "",
        "## Sources",
        "",
        "| Alias | Path | Rows | Columns | Sensitive columns |",
        "|---|---|---:|---:|---|",
    ]
    for path in sorted(profiles):
        p = profiles[path]
        sens = ", ".join(c.name for c in p.columns if c.sensitive) or "none"
        lines.append(
            f"| {aliases[path]} | {_escape(path)} | {p.row_count:,} | {len(p.columns)}"
            f" | {_escape(sens)} |"
        )
    if quarantined:
        lines += ["", "## Quarantined", ""]
        lines += [f"- `{_escape(p)}`: {_escape(r)}" for p, r in sorted(quarantined.items())]
    lines += ["", "## Since the previous run", ""]
    if prior is None:
        lines.append("No previous run on this source folder.")
    else:
        lines.append(f"Previous run `{prior['run_id']}`, root `{prior['report_root']}`.")
        for key in ("added", "modified", "removed"):
            items = changes.get(key, [])
            lines.append(f"- {key.capitalize()}: {', '.join(items) if items else 'none'}")
    lines += ["", "## Inventory", "", *_inventory_table(assets), "", *_VERIFY]
    return "\n".join(lines)
