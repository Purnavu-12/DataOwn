"""Agent-readable Markdown reports. Local artifacts: they name files by real path.

The portable, shareable report is ``report.html``, which uses aliases by default.
"""

from __future__ import annotations

from collections import Counter

from dataown.domain.models import (
    DocumentProfile,
    Finding,
    LineageGraph,
    SourceAsset,
    SourceProfile,
)

SEVERITY = {0: "info", 1: "note", 2: "warning", 3: "critical"}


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
    tables: dict[str, SourceProfile],
    documents: dict[str, DocumentProfile],
    aliases: dict[str, str],
    quarantined: dict[str, str],
    findings: list[Finding],
    batches: int,
    fan_in: int,
    cache_hits: int,
    prior: dict[str, object] | None,
    changes: dict[str, list[str]],
    totals: dict[str, int],
    sensitive_names: dict[str, str],
    model_note: str | None = None,
) -> str:
    lines = [
        "# DataOwn analysis report",
        "",
        f"- Run: `{run_id}`",
        f"- Report root: `{report_root}`",
        f"- Files discovered: {_counts(assets)}",
        f"- Extracted: {len(aliases)} file(s) ({cache_hits} reused from memory),"
        f" quarantined: {len(quarantined)}",
        f"- Tables: {len(tables)}, rows covered: {totals.get('rows', 0):,};"
        f" documents: {len(documents)}, words: {sum(d.words for d in documents.values()):,}",
        f"- Evidence batches: {batches} (fan-in {fan_in})",
        f"- Findings: {len(findings)}",
        *([f"- **Model:** {model_note}"] if model_note else []),
        "",
        "Table facts are MEASURED by sandboxed DuckDB and document structure is EXTRACTED in",
        "the sandbox; both are checked before use. INFERRED findings are interpretations.",
        "Sensitive columns keep counts only and document excerpts are redacted.",
        "This file is local: it names files by path. Share `report.html` instead.",
        "",
        "## How to read this",
        "",
        "MEASURED was counted from the file. INFERRED is a rule, not a proof.",
        "EXTRACTED was taken from a document. A correlation is an association, not a cause.",
        "Warnings come first. Routine ranges and clean checks come last.",
        "",
        "## Findings",
        "",
    ]
    bands = (
        ("Needs a look", [f for f in findings if f.severity >= 2]),
        ("Signals", [f for f in findings if f.severity == 1]),
        ("Routine profile", [f for f in findings if f.severity == 0]),
    )
    if not findings:
        lines.append("No findings.")
    for title, group in bands:
        if not group:
            continue
        lines += ["", f"### {title}", ""]
        for f in group:
            cites = ", ".join(f"`{e}`" for e in f.evidence)
            lines.append(
                f"- **{SEVERITY[f.severity]}** [{f.confidence.value}] {_escape(f.claim)}"
                f" (evidence {cites})"
            )
    if tables:
        lines += [
            "",
            "## Tables",
            "",
            "| Alias | Path | Sheet | Rows | Columns | Repeated rows | Sensitive columns |",
            "|---|---|---|---:|---:|---:|---|",
        ]
        for key in sorted(tables):
            t = tables[key]
            sens = ", ".join(c.name for c in t.columns if c.sensitive) or "none"
            repeated = (
                "not checked" if t.duplicate_extra_rows is None else f"{t.duplicate_extra_rows:,}"
            )
            lines.append(
                f"| {aliases[t.path]} | {_escape(t.path)} | {_escape(t.sheet or '')}"
                f" | {t.row_count:,} | {t.total_columns} | {repeated} | {_escape(sens)} |"
            )
    if documents:
        lines += [
            "",
            "## Documents",
            "",
            "| Alias | Path | Pages | Words | Sections | Redacted |",
            "|---|---|---:|---:|---:|---:|",
        ]
        for path in sorted(documents):
            d = documents[path]
            lines.append(
                f"| {aliases[path]} | {_escape(path)} | {d.pages if d.pages is not None else ''}"
                f" | {d.words:,} | {len(d.sections)} | {sum(d.redactions.values())} |"
            )
    if sensitive_names:
        lines += [
            "",
            "## File names that may identify people",
            "",
            "These names are replaced by aliases in `report.html` and model batches.",
            "",
        ]
        lines += [f"- `{_escape(p)}`: {_escape(r)}" for p, r in sorted(sensitive_names.items())]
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
