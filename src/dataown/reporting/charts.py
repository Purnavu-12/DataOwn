"""Deterministic chart selection and server-side SVG rendering.

No chart library and no script: every chart is static SVG with a ``<title>``, a
``<desc>`` and a data table fallback, so ``report.html`` needs nothing at view
time. Selection rules (none of them asks a model):

- numeric column with a histogram -> histogram;
- date column with monthly counts -> monthly line;
- categorical column whose top values cover every non-empty row and has 2-6 values
  -> part-to-whole donut;
- other categorical column with 2+ top values -> ranked horizontal bars;
- document -> words per section (top 12).

Sensitive columns have no values to chart and are skipped. Identifier-like
columns (a distinct value per row) are skipped because their bars say nothing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from html import escape

from dataown.domain.models import ColumnProfile, DocumentProfile, SourceProfile

W, H = 520, 220
PAD_L, PAD_R, PAD_T, PAD_B = 44, 12, 14, 34
MAX_CHARTS_PER_TABLE = 8
PALETTE = ("var(--c1)", "var(--c2)", "var(--c3)", "var(--c4)", "var(--c5)", "var(--c6)")


@dataclass(frozen=True)
class Chart:
    kind: str
    title: str
    svg: str
    table: list[tuple[str, str]]  # (label, value) rows for the accessible fallback

    def html(self, chart_id: str) -> str:
        rows = "".join(f"<tr><td>{escape(a)}</td><td>{escape(b)}</td></tr>" for a, b in self.table)
        return (
            f'<figure class="chart" id="{chart_id}" data-kind="{self.kind}">'
            f"<figcaption>{escape(self.title)}</figcaption>{self.svg}"
            f"<details><summary>Data</summary><table><tbody>{rows}</tbody></table></details>"
            "</figure>"
        )


def _num(x: float) -> str:
    """Axis numbers people read: 48,250 and 1.2M, not 4.825e+04."""
    if x == 0:
        return "0"
    if abs(x) >= 1e9:
        return f"{x / 1e9:.3g}B"
    if abs(x) >= 1e6:
        return f"{x / 1e6:.3g}M"
    if abs(x) >= 1000:
        return f"{x:,.0f}"
    if abs(x) < 1e-3:
        return f"{x:.2e}"
    return f"{x:.4g}"


def _svg(title: str, desc: str, body: str) -> str:
    return (
        f'<svg viewBox="0 0 {W} {H}" role="img" preserveAspectRatio="xMidYMid meet">'
        f"<title>{escape(title)}</title><desc>{escape(desc)}</desc>{body}</svg>"
    )


def _axis(max_y: float) -> str:
    lines = []
    for i in range(5):
        y = PAD_T + (H - PAD_T - PAD_B) * i / 4
        value = max_y * (1 - i / 4)
        lines.append(
            f'<line class="grid" x1="{PAD_L}" x2="{W - PAD_R}" y1="{y:.1f}" y2="{y:.1f}"/>'
            f'<text class="tick" x="{PAD_L - 6}" y="{y + 3:.1f}" text-anchor="end">'
            f"{escape(_num(value))}</text>"
        )
    return "".join(lines)


def histogram(name: str, col: ColumnProfile) -> Chart:
    bins = col.histogram
    peak = max(n for _, _, n in bins) or 1
    plot_w, plot_h = W - PAD_L - PAD_R, H - PAD_T - PAD_B
    bw = plot_w / len(bins)
    bars = []
    for i, (lo, hi, n) in enumerate(bins):
        h = plot_h * n / peak
        x, y = PAD_L + i * bw, PAD_T + plot_h - h
        bars.append(
            f'<rect class="bar" x="{x + 1:.1f}" y="{y:.1f}" width="{max(bw - 2, 1):.1f}"'
            f' height="{h:.1f}"><title>{escape(_num(lo))} to {escape(_num(hi))}: {n:,}'
            "</title></rect>"
        )
    lo, hi = bins[0][0], bins[-1][1]
    labels = (
        f'<text class="tick" x="{PAD_L}" y="{H - 12}">{escape(_num(lo))}</text>'
        f'<text class="tick" x="{W - PAD_R}" y="{H - 12}" text-anchor="end">'
        f"{escape(_num(hi))}</text>"
    )
    total = sum(n for *_, n in bins)
    desc = f"Distribution of {name}: {total:,} values from {_num(lo)} to {_num(hi)}."
    return Chart(
        "histogram",
        f"{name}: distribution (n={total:,})",
        _svg(name, desc, _axis(peak) + "".join(bars) + labels),
        [(f"{_num(a)} to {_num(b)}", f"{n:,}") for a, b, n in bins],
    )


def monthly(name: str, col: ColumnProfile) -> Chart:
    months = col.monthly
    peak = max(c for _, c in months) or 1
    plot_w, plot_h = W - PAD_L - PAD_R, H - PAD_T - PAD_B
    step = plot_w / max(len(months) - 1, 1)
    pts = [(PAD_L + i * step, PAD_T + plot_h * (1 - c / peak)) for i, (_, c) in enumerate(months)]
    path = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
    area = path + f" L{pts[-1][0]:.1f},{PAD_T + plot_h:.1f} L{pts[0][0]:.1f},{PAD_T + plot_h:.1f} Z"
    dots = "".join(
        f'<circle class="dot" cx="{x:.1f}" cy="{y:.1f}" r="2.5"><title>{escape(m)}:'
        f" {c:,}</title></circle>"
        for (x, y), (m, c) in zip(pts, months, strict=True)
    )
    labels = (
        f'<text class="tick" x="{PAD_L}" y="{H - 12}">{escape(months[0][0])}</text>'
        f'<text class="tick" x="{W - PAD_R}" y="{H - 12}" text-anchor="end">'
        f"{escape(months[-1][0])}</text>"
    )
    body = _axis(peak) + f'<path class="area" d="{area}"/><path class="line" d="{path}"/>' + dots
    covered = sum(c for _, c in months)
    desc = (
        f"Rows per month for {name}, {months[0][0]} to {months[-1][0]},"
        f" {covered:,} rows, peak {peak:,}."
    )
    return Chart(
        "monthly",
        f"{name}: rows per month (n={covered:,})",
        _svg(name, desc, body + labels),
        [(m, f"{c:,}") for m, c in months],
    )


def bars(name: str, items: list[tuple[str, int]], title: str | None = None) -> Chart:
    items = items[:12]
    peak = max(n for _, n in items) or 1
    row_h = min(26.0, (H - 20) / len(items))
    label_w = 150
    rows = []
    for i, (label, n) in enumerate(items):
        y = 10 + i * row_h
        w = (W - label_w - 70) * n / peak
        short = label if len(label) <= 22 else label[:21] + "…"
        rows.append(
            f'<text class="label" x="{label_w - 8}" y="{y + row_h * 0.62:.1f}"'
            f' text-anchor="end">{escape(short)}</text>'
            f'<rect class="bar" x="{label_w}" y="{y + 2:.1f}" width="{max(w, 1):.1f}"'
            f' height="{row_h - 5:.1f}"><title>{escape(label)}: {n:,}</title></rect>'
            f'<text class="value" x="{label_w + w + 6:.1f}" y="{y + row_h * 0.62:.1f}">'
            f"{n:,}</text>"
        )
    desc = f"Most frequent values of {name}: " + ", ".join(f"{a} {n}" for a, n in items[:5]) + "."
    return Chart(
        "bars",
        title or f"{name}: most frequent values",
        _svg(name, desc, "".join(rows)),
        [(a, f"{n:,}") for a, n in items],
    )


def donut(name: str, items: list[tuple[str, int]]) -> Chart:
    total = sum(n for _, n in items) or 1
    cx, cy, r, r2 = 110, H / 2, 82, 50
    angle = -math.pi / 2
    segs, legend = [], []
    for i, (label, n) in enumerate(items):
        sweep = 2 * math.pi * n / total
        a2 = angle + sweep
        large = 1 if sweep > math.pi else 0
        if len(items) == 1:
            seg = (
                f'<circle cx="{cx}" cy="{cy}" r="{(r + r2) / 2}" fill="none"'
                f' stroke="{PALETTE[0]}" stroke-width="{r - r2}"/>'
            )
        else:
            p = [
                (cx + r * math.cos(angle), cy + r * math.sin(angle)),
                (cx + r * math.cos(a2), cy + r * math.sin(a2)),
                (cx + r2 * math.cos(a2), cy + r2 * math.sin(a2)),
                (cx + r2 * math.cos(angle), cy + r2 * math.sin(angle)),
            ]
            seg = (
                f'<path fill="{PALETTE[i % 6]}" d="M{p[0][0]:.1f},{p[0][1]:.1f}'
                f" A{r},{r} 0 {large} 1 {p[1][0]:.1f},{p[1][1]:.1f}"
                f" L{p[2][0]:.1f},{p[2][1]:.1f} A{r2},{r2} 0 {large} 0"
                f' {p[3][0]:.1f},{p[3][1]:.1f} Z"><title>{escape(label)}: {n:,}</title></path>'
            )
        segs.append(seg)
        y = 40 + i * 26
        legend.append(
            f'<rect x="250" y="{y - 10}" width="12" height="12" fill="{PALETTE[i % 6]}"/>'
            f'<text class="label" x="270" y="{y}">{escape(label[:28])}'
            f" — {n / total:.0%}</text>"
        )
        angle = a2
    desc = f"Share of {name}: " + ", ".join(f"{a} {n / total:.0%}" for a, n in items) + "."
    return Chart(
        "donut",
        f"{name}: share of {total:,} filled values",
        _svg(name, desc, "".join(segs + legend)),
        [(a, f"{n:,} ({n / total:.0%})") for a, n in items],
    )


def charts_for_table(table: SourceProfile) -> list[Chart]:
    out: list[Chart] = []
    for c in table.columns:
        if c.sensitive:
            continue
        non_null = table.row_count - c.null_count
        if c.histogram and len(c.histogram) > 1:
            out.append(histogram(c.name, c))
        elif c.monthly and len(c.monthly) >= 2:
            out.append(monthly(c.name, c))
        elif c.top_values and c.quantiles is None and not c.monthly:
            identifier = non_null >= 2 and c.distinct_approx >= non_null
            covered = sum(n for _, n in c.top_values)
            if identifier or len(c.top_values) < 2:
                continue
            items = [(v, n) for v, n in c.top_values]
            if 2 <= c.distinct_approx <= 6 and covered == non_null:
                out.append(donut(c.name, items))
            else:
                out.append(bars(c.name, items))
        if len(out) >= MAX_CHARTS_PER_TABLE:
            break
    return out


def chart_for_document(doc: DocumentProfile) -> Chart | None:
    sections = [(s.heading or s.locator, s.words) for s in doc.sections if s.words]
    if len(sections) < 2:
        return None
    sections.sort(key=lambda x: -x[1])
    return bars("sections", sections[:12], title="Words per section (largest 12)")
