"""Portable, self-contained ``report.html``.

- **Offline and inert.** One file, no network: a Content-Security-Policy allows no
  external source at all, and the single inline script is pinned by its SHA-256.
  Charts are static SVG, so the report reads fully with scripts disabled and prints.
- **Private by default.** Sources appear as aliases (``source-1``). ``show_paths``
  reveals real names except those whose names look personal. ``source_root`` and
  sensitive values are never included. Document excerpts are already redacted.
- **Traceable.** Clicking a finding highlights every ancestor in the lineage graph;
  the timeline scrubber replays ``events.jsonl`` frame by frame.
"""

from __future__ import annotations

import base64
import hashlib
import json
from html import escape
from typing import Any

from dataown import __version__
from dataown.domain.models import (
    ColumnProfile,
    DocumentProfile,
    Finding,
    LineageGraph,
    NodeType,
    SourceAsset,
    SourceProfile,
)
from dataown.reporting.charts import chart_for_document, charts_for_table

SEVERITY = {0: "info", 1: "note", 2: "warning", 3: "critical"}
COLUMN_TYPES = (
    ("Sources", (NodeType.SOURCE_ASSET, NodeType.ERROR)),
    ("Facts", (NodeType.PROFILE,)),
    ("Batches", (NodeType.BATCH_ANALYSIS,)),
    ("Synthesis", (NodeType.SYNTHESIS,)),
    ("Report", (NodeType.REPORT_ROOT, NodeType.PRIOR_REPORT_ROOT)),
)
MAX_PER_COLUMN = 60
ROW_H = 26
COL_W = 210

CSS = """
:root{--paper:#f4f1ea;--ink:#1b1a17;--muted:#6f685c;--rule:#d6cfbf;--card:#fbf9f4;
--accent:#c8361d;--blue:#2b4a6f;--c1:#2b4a6f;--c2:#c8361d;--c3:#6b7f3a;--c4:#a0782b;
--c5:#6d4f7a;--c6:#3d7f7a;--warn:#a0521d;--crit:#c8361d;--ok:#3f6b3a;
--serif:"Iowan Old Style","Palatino Linotype","Book Antiqua",Palatino,Georgia,serif;
--text:Charter,"Bitstream Charter","Sitka Text",Cambria,Georgia,serif;
--mono:"Cascadia Mono","SF Mono",Consolas,"Liberation Mono",Menlo,monospace}
@media (prefers-color-scheme:dark){:root{--paper:#15140f;--ink:#ece6d8;--muted:#a39b8a;
--rule:#38352c;--card:#1d1b15;--accent:#ef6a4c;--blue:#8fb0d6;--c1:#8fb0d6;--c2:#ef6a4c;
--c3:#a9bd74;--c4:#d8b26a;--c5:#b996c8;--c6:#79c2bb;--warn:#e09a5c;--crit:#ef6a4c;--ok:#8fc285}}
*{box-sizing:border-box}html{background:var(--paper);color:var(--ink)}
body{margin:0;font:16px/1.55 var(--text);background:
repeating-linear-gradient(0deg,transparent 0 31px,color-mix(in srgb,var(--rule) 35%,transparent) 31px 32px)}
main{max-width:1120px;margin:0 auto;padding:40px 28px 80px}
h1,h2,h3{font-family:var(--serif);font-weight:600;letter-spacing:.01em;margin:0}
h1{font-size:2.5rem;line-height:1.1}h2{font-size:1.45rem;margin:56px 0 14px;display:flex;
gap:.6rem;align-items:baseline;border-bottom:1px solid var(--ink);padding-bottom:6px}
h2 .no{font-family:var(--mono);font-size:.8rem;color:var(--accent)}h3{font-size:1.1rem}
.mono,code{font-family:var(--mono);font-size:.82em}.muted{color:var(--muted)}
header .kicker{font-family:var(--mono);font-size:.75rem;letter-spacing:.18em;text-transform:uppercase;
color:var(--accent)}header .meta{display:flex;flex-wrap:wrap;gap:6px 22px;margin-top:12px;
font-family:var(--mono);font-size:.78rem;color:var(--muted)}
.stamp{display:inline-block;border:1.5px solid var(--ok);color:var(--ok);padding:1px 8px;
transform:rotate(-2deg);font-family:var(--mono);font-size:.72rem;letter-spacing:.12em}
.figures{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:0;margin-top:26px;
border-top:1px solid var(--ink);border-bottom:1px solid var(--ink)}
.figures div{padding:12px 14px;border-right:1px solid var(--rule)}.figures div:last-child{border:0}
.figures b{display:block;font-family:var(--serif);font-size:1.9rem;line-height:1}
.figures span{font-size:.78rem;color:var(--muted)}
.brief{font-family:var(--serif);font-size:1.15rem;max-width:60ch}
ol.findings{list-style:none;padding:0;margin:0;counter-reset:f}
ol.findings li{counter-increment:f;display:grid;grid-template-columns:3.2rem 6.5rem 1fr;gap:10px;
padding:9px 8px;border-bottom:1px solid var(--rule);cursor:pointer;border-left:3px solid transparent}
ol.findings li::before{content:counter(f,decimal-leading-zero);font-family:var(--mono);color:var(--muted);
font-size:.8rem;padding-top:3px}ol.findings li:hover,ol.findings li:focus-visible{background:var(--card);outline:none}
ol.findings li[aria-current=true]{border-left-color:var(--accent);background:var(--card)}
.sev{font-family:var(--mono);font-size:.72rem;text-transform:uppercase;letter-spacing:.08em;padding-top:3px}
.sev-2{color:var(--warn)}.sev-3{color:var(--crit);font-weight:700}.sev-0,.sev-1{color:var(--muted)}
.conf{font-family:var(--mono);font-size:.7rem;color:var(--muted);margin-left:.4rem}
.filters{display:flex;gap:6px;margin:0 0 10px}.filters button{font:inherit;font-family:var(--mono);
font-size:.75rem;background:none;border:1px solid var(--rule);color:var(--ink);padding:3px 10px;cursor:pointer}
.filters button[aria-pressed=true]{border-color:var(--ink);background:var(--ink);color:var(--paper)}
.sources{display:grid;gap:22px}.card{background:var(--card);border:1px solid var(--rule);padding:18px 20px}
.card header{display:flex;justify-content:space-between;gap:12px;align-items:baseline;margin-bottom:10px}
.charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));gap:16px}.card,.charts>*{min-width:0}.tablewrap{overflow-x:auto;max-width:100%}
figure.chart{margin:0}figcaption{font-family:var(--mono);font-size:.75rem;color:var(--muted);margin-bottom:4px}
figure svg{width:100%;height:auto;display:block}
svg .bar{fill:var(--c1)}svg .line{fill:none;stroke:var(--c2);stroke-width:2}
svg .area{fill:color-mix(in srgb,var(--c2) 14%,transparent)}svg .dot{fill:var(--c2)}
svg .grid{stroke:var(--rule);stroke-width:1}svg text{fill:var(--muted);font:11px var(--mono)}
svg text.label{fill:var(--ink)}details{font-size:.82rem;margin-top:4px}details table{border-collapse:collapse}
details td{padding:1px 10px 1px 0;font-family:var(--mono);font-size:.75rem}
table.cols{width:100%;border-collapse:collapse;font-size:.85rem;margin-top:12px}
table.cols th{text-align:left;font-family:var(--mono);font-size:.7rem;text-transform:uppercase;
letter-spacing:.06em;color:var(--muted);border-bottom:1px solid var(--ink);padding:4px 6px}
table.cols td{border-bottom:1px solid var(--rule);padding:4px 6px;vertical-align:top}
.tag{font-family:var(--mono);font-size:.68rem;border:1px solid currentColor;padding:0 5px;color:var(--warn)}
.lineage{background:var(--card);border:1px solid var(--rule);overflow:auto;max-height:640px}
.lineage svg{display:block}.lineage .edge{fill:none;stroke:var(--rule);stroke-width:1.2}
.lineage .node rect{fill:var(--paper);stroke:var(--muted);stroke-width:1}
.lineage .node text{fill:var(--ink);font:11px var(--mono)}.lineage .node{cursor:pointer}
.lineage .colhead{font:12px var(--serif);fill:var(--muted);letter-spacing:.08em;text-transform:uppercase}
.lineage .node.err rect{stroke:var(--crit);stroke-dasharray:3 2}
.lineage[data-focus] .node:not(.on){opacity:.22}.lineage[data-focus] .edge:not(.on){opacity:.12}
.lineage .node.on rect{stroke:var(--accent);stroke-width:2}.lineage .edge.on{stroke:var(--accent);stroke-width:1.8}
.lineage[data-frame] .node.later{opacity:.12}.lineage[data-frame] .edge.later{opacity:.06}
.lineage .node.now rect{fill:color-mix(in srgb,var(--accent) 18%,var(--paper));stroke:var(--accent)}
.legend{display:flex;justify-content:space-between;gap:12px;font-size:.8rem;color:var(--muted);margin:8px 0}
.timeline{display:grid;grid-template-columns:auto 1fr auto;gap:12px;align-items:center;margin-top:14px}
.timeline input{width:100%;accent-color:var(--accent)}.timeline button{font:inherit;font-family:var(--mono);
font-size:.78rem;background:none;border:1px solid var(--ink);color:var(--ink);padding:3px 12px;cursor:pointer}
.frame{font-family:var(--mono);font-size:.8rem;margin-top:8px;min-height:2.6em}
ol.events{font-family:var(--mono);font-size:.74rem;columns:2;column-gap:28px;padding-left:1.4rem;color:var(--muted)}
ol.events li.now{color:var(--accent)}ol.events li.later{opacity:.4}
.integrity{font-family:var(--mono);font-size:.8rem;word-break:break-all}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
footer{margin-top:64px;font-size:.8rem;color:var(--muted);border-top:1px solid var(--rule);padding-top:12px}
.reading{max-width:68ch;margin:8px 0 0;padding-left:1.1rem}.reading li{margin:.35rem 0}
h3.band{font-size:1.05rem;margin:22px 0 8px}h3.band span{font-family:var(--mono);font-size:.72rem;color:var(--muted);font-weight:400;margin-left:.6rem}
details.routine{margin-top:18px}details.routine > summary{cursor:pointer;font-family:var(--serif);font-size:1.05rem}
table.cols td.num{text-align:right;font-variant-numeric:tabular-nums;font-family:var(--mono);font-size:.8rem}
.shape{font-family:var(--mono);font-size:.68rem;letter-spacing:.04em;text-transform:uppercase;color:var(--blue)}.figures b{font-variant-numeric:tabular-nums}
@media (max-width:640px){main{padding:24px 16px}h1{font-size:1.9rem}
ol.findings li{grid-template-columns:2.4rem 1fr}ol.findings li .sev{grid-column:2}ol.events{columns:1}}
@media print{body{background:none}.lineage{max-height:none;overflow:visible}.timeline,.filters{display:none}
.card{break-inside:avoid}details.routine,details.routine > *{display:block!important}}
@media (prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}
"""

JS = r"""
(function(){
'use strict';
var data = JSON.parse(document.getElementById('dataown-data').textContent);
var lin = document.querySelector('.lineage');
var nodes = {}, parents = {};
lin.querySelectorAll('.node').forEach(function(n){ nodes[n.dataset.id] = n; });
var edges = Array.prototype.slice.call(lin.querySelectorAll('.edge'));
edges.forEach(function(e){ (parents[e.dataset.s] = parents[e.dataset.s] || []).push(e); });
function ancestors(start){
  var seen = {}, stack = start.slice(), lit = [];
  while (stack.length){
    var id = stack.pop(); if (seen[id]) continue; seen[id] = 1;
    (parents[id] || []).forEach(function(e){ lit.push(e); stack.push(e.dataset.t); });
  }
  return {nodes: seen, edges: lit};
}
var current = null, readout = document.getElementById('lin-readout');
function clearFocus(){
  lin.removeAttribute('data-focus');
  lin.querySelectorAll('.on').forEach(function(x){ x.classList.remove('on'); });
  document.querySelectorAll('ol.findings li[aria-current]').forEach(function(li){
    li.removeAttribute('aria-current'); });
}
function focusIds(ids, label, li){
  clearFocus(); clearFrame();
  if (!ids.length){ readout.textContent = 'Select a finding or a node to trace it.'; return; }
  var a = ancestors(ids);
  Object.keys(a.nodes).forEach(function(id){ if (nodes[id]) nodes[id].classList.add('on'); });
  a.edges.forEach(function(e){ e.classList.add('on'); });
  lin.setAttribute('data-focus', '1');
  if (li) li.setAttribute('aria-current', 'true');
  var src = Object.keys(a.nodes).filter(function(id){
    return nodes[id] && nodes[id].dataset.col === '0'; }).length;
  readout.textContent = label + ' rests on ' + Object.keys(a.nodes).length +
    ' node(s), reaching ' + src + ' source file(s).';
}
document.querySelectorAll('ol.findings li').forEach(function(li){
  function pick(){
    if (current === li){ current = null; clearFocus(); readout.textContent =
      'Select a finding or a node to trace it.'; return; }
    current = li; focusIds(data.findings[li.dataset.f] || [], 'Finding ' + li.dataset.n, li);
    lin.scrollIntoView({block: 'nearest'});
  }
  li.addEventListener('click', pick);
  li.addEventListener('keydown', function(ev){
    if (ev.key === 'Enter' || ev.key === ' '){ ev.preventDefault(); pick(); }
    if (ev.key === 'Escape'){ current = null; clearFocus(); }
  });
});
Object.keys(nodes).forEach(function(id){
  nodes[id].addEventListener('click', function(){
    current = null; focusIds([id], nodes[id].dataset.label, null); });
});
document.querySelectorAll('.filters button').forEach(function(b){
  b.addEventListener('click', function(){
    document.querySelectorAll('.filters button').forEach(function(x){
      x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
    var min = +b.dataset.min;
    document.querySelectorAll('ol.findings li').forEach(function(li){
      li.hidden = +li.dataset.sev < min; });
  });
});
var slider = document.getElementById('scrub'), play = document.getElementById('play');
var frameText = document.getElementById('frame'), evItems = document.querySelectorAll('ol.events li');
var live = document.getElementById('live');
var reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
function stageOf(ev){
  var t = ev.type, d = ev.data || {};
  if (t === 'sources.discovered') return {stage: 'source'};
  if (t === 'extraction.verified' || t === 'cache.hit' || t === 'profile.verified')
    return {stage: 'fact', src: d.source};
  if (t === 'extraction.quarantined' || t === 'profile.quarantined') return {stage: 'err', src: d.source};
  if (t === 'batches.planned') return {stage: 'batch'};
  if (t === 'synthesis.done') return {stage: 'synth'};
  if (t === 'run.committed') return {stage: 'root'};
  return null;
}
function matches(n, s){
  if (n.dataset.stage !== s.stage) return false;
  return !s.src || n.dataset.src === s.src;
}
function clearFrame(){
  lin.removeAttribute('data-frame');
  lin.querySelectorAll('.later,.now').forEach(function(x){ x.classList.remove('later','now'); });
  evItems.forEach(function(li){ li.classList.remove('now','later'); });
}
function showFrame(i){
  clearFocus(); current = null;
  lin.setAttribute('data-frame', String(i));
  var shown = {}, now = {};
  for (var k = 0; k <= i; k++){
    var s = stageOf(data.events[k]); if (!s) continue;
    Object.keys(nodes).forEach(function(id){
      if (matches(nodes[id], s)){ shown[id] = 1; if (k === i) now[id] = 1; } });
  }
  Object.keys(nodes).forEach(function(id){
    var keep = shown[id] || nodes[id].dataset.stage === 'prior';
    nodes[id].classList.toggle('later', !keep); nodes[id].classList.toggle('now', !!now[id]); });
  edges.forEach(function(e){ e.classList.toggle('later', !(shown[e.dataset.s] && shown[e.dataset.t])); });
  evItems.forEach(function(li, k){ li.classList.toggle('now', k === i); li.classList.toggle('later', k > i); });
  var ev = data.events[i];
  var text = 'Frame ' + (i + 1) + ' of ' + data.events.length + ' · ' + ev.type +
    (ev.data && ev.data.source ? ' · ' + ev.data.source : '');
  frameText.textContent = text;
  slider.setAttribute('aria-valuetext', text);
  live.textContent = ev.type;
}
slider.addEventListener('input', function(){ stop(); showFrame(+slider.value); });
var timer = null;
function stop(){ if (timer){ clearInterval(timer); timer = null; } play.textContent = 'Play'; }
play.addEventListener('click', function(){
  if (timer){ stop(); return; }
  if (+slider.value >= data.events.length - 1) slider.value = 0;
  if (reduce.matches){ slider.value = data.events.length - 1; showFrame(+slider.value); return; }
  play.textContent = 'Pause'; showFrame(+slider.value);
  timer = setInterval(function(){
    if (+slider.value >= data.events.length - 1){ stop(); return; }
    slider.value = +slider.value + 1; showFrame(+slider.value);
  }, 450);
});
document.getElementById('reset').addEventListener('click', function(){
  stop(); clearFrame(); clearFocus(); slider.value = data.events.length - 1;
  frameText.textContent = 'Showing the finished run.';
});
})();
"""


def _json_block(value: Any) -> str:
    text = json.dumps(value, separators=(",", ":"), ensure_ascii=True)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _label_map(
    assets: list[SourceAsset],
    aliases: dict[str, str],
    show_paths: bool,
    sensitive_names: dict[str, str],
) -> dict[str, str]:
    labels: dict[str, str] = {}
    extra = len(aliases)
    for a in assets:
        if a.path in aliases:
            alias = aliases[a.path]
        else:
            extra += 1
            alias = f"source-{extra}"
        visible = show_paths and a.path not in sensitive_names
        labels[a.path] = a.path if visible else alias
    return labels


def _display_label(node_label: str, labels: dict[str, str]) -> str:
    for path in sorted(labels, key=len, reverse=True):
        if path in node_label:
            return node_label.replace(path, labels[path])
    return node_label


def _lineage(graph: LineageGraph, labels: dict[str, str]) -> tuple[str, dict[str, list[str]]]:
    """Layered SVG of the lineage, with packets folded into their batches."""
    by_id = {n.id: n for n in graph.nodes}
    packet_ids = {n.id for n in graph.nodes if n.type is NodeType.EVIDENCE_PACKET}
    packet_fact = {e.source: e.target for e in graph.edges if e.source in packet_ids}
    shown_edges: set[tuple[str, str]] = set()
    for e in graph.edges:
        s, t = e.source, e.target
        if s in packet_ids:
            continue
        if t in packet_ids:
            t = packet_fact.get(t, t)
        if s in by_id and t in by_id and t not in packet_ids:
            shown_edges.add((s, t))
    columns: list[list[str]] = []
    for _, types in COLUMN_TYPES:
        ids = sorted(n.id for n in graph.nodes if n.type in types)
        columns.append(ids)
    hidden: dict[int, int] = {}
    for i, col in enumerate(columns):
        if len(col) > MAX_PER_COLUMN:
            hidden[i] = len(col) - MAX_PER_COLUMN
            columns[i] = col[:MAX_PER_COLUMN]
    pos: dict[str, tuple[float, float]] = {}
    rows = max(len(c) for c in columns) + (1 if hidden else 0)
    height = 40 + rows * ROW_H + 20
    width = 24 + len(columns) * COL_W
    for ci, col in enumerate(columns):
        offset = (rows - len(col)) * ROW_H / 2
        for ri, nid in enumerate(col):
            pos[nid] = (16 + ci * COL_W, 40 + offset + ri * ROW_H)
    parts = [
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        'role="group" aria-label="Lineage graph">'
    ]
    for ci, (title, _) in enumerate(COLUMN_TYPES):
        parts.append(f'<text class="colhead" x="{16 + ci * COL_W}" y="22">{escape(title)}</text>')
    for s, t in sorted(shown_edges):
        if s not in pos or t not in pos:
            continue
        (x1, y1), (x2, y2) = pos[s], pos[t]
        # edges point from a node to what it derives from (right to left)
        sx, tx = x1, x2 + COL_W - 40
        mid = (sx + tx) / 2
        parts.append(
            f'<path class="edge" data-s="{escape(s)}" data-t="{escape(t)}" '
            f'd="M{sx:.0f},{y1 + 9:.0f} C{mid:.0f},{y1 + 9:.0f} {mid:.0f},{y2 + 9:.0f} '
            f'{tx:.0f},{y2 + 9:.0f}"/>'
        )
    stage_of = {
        NodeType.SOURCE_ASSET: "source",
        NodeType.ERROR: "err",
        NodeType.PROFILE: "fact",
        NodeType.BATCH_ANALYSIS: "batch",
        NodeType.SYNTHESIS: "synth",
        NodeType.REPORT_ROOT: "root",
        NodeType.PRIOR_REPORT_ROOT: "prior",
    }
    for ci, col in enumerate(columns):
        for nid in col:
            n = by_id[nid]
            x, y = pos[nid]
            label = _display_label(n.label, labels)
            src = (
                n.attributes.get("path")
                if n.type in (NodeType.PROFILE, NodeType.SOURCE_ASSET, NodeType.ERROR)
                else None
            )
            if n.type is NodeType.ERROR and src is None:
                src = n.label.split(": ", 1)[-1]
            if n.type is NodeType.BATCH_ANALYSIS:
                label = f"Batch · {len(n.attributes.get('findings', []))} finding(s)"
            elif n.type is NodeType.PROFILE:
                label = label.replace("Profile of ", "").replace("Document structure of ", "")
            short = label if len(label) <= 26 else label[:25] + "…"
            cls = "node err" if n.type is NodeType.ERROR else "node"
            src_label = labels.get(str(src), "source") if src else None
            src_attr = f' data-src="{escape(src_label)}"' if src_label else ""
            parts.append(
                f'<g class="{cls}" data-id="{escape(nid)}" data-col="{ci}" '
                f'data-stage="{stage_of[n.type]}"{src_attr} data-label="{escape(label)}">'
                f'<rect x="{x}" y="{y}" width="{COL_W - 40}" height="18" rx="2"/>'
                f'<text x="{x + 7}" y="{y + 13}">{escape(short)}</text>'
                f"<title>{escape(label)} · {escape(n.confidence.value)}</title></g>"
            )
    for ci, n_hidden in hidden.items():
        parts.append(
            f'<text class="colhead" x="{16 + ci * COL_W}" y="{height - 14}">+{n_hidden} more</text>'
        )
    parts.append("</svg>")
    # finding -> display node ids it rests on (its batch, then everything below)
    holders: dict[str, list[str]] = {}
    for n in graph.nodes:
        if n.type is NodeType.BATCH_ANALYSIS:
            for f in n.attributes.get("findings", []):
                holders.setdefault(str(f["id"]), []).append(n.id)
    return "".join(parts), holders


def _redact_event(ev: dict[str, Any], labels: dict[str, str]) -> dict[str, Any]:
    data = dict(ev.get("data", {}))
    for key in ("source",):
        if key in data and isinstance(data[key], str):
            data[key] = labels.get(data[key], "source")
    if "changed" in data:
        data["changed"] = [labels.get(p, "source") for p in data["changed"]]
    data.pop("reason", None)
    return {"seq": ev.get("seq"), "type": ev.get("type"), "at": ev.get("at"), "data": data}


def _pct(part: int, whole: int) -> str:
    if not whole or part == 0:
        return "0%"
    share = part / whole
    if share < 0.001:
        return "<0.1%"
    return f"{share:.1%}" if share < 0.1 else f"{share:.0%}"


def _shape(column: ColumnProfile, rows: int) -> str:
    """A column's role, in words. Color is not the signal."""
    non_null = rows - column.null_count
    if column.sensitive:
        return "withheld"
    if non_null == 0:
        return "empty"
    if column.distinct_exact and column.distinct_approx == 1:
        return "constant"
    numeric = column.type.upper().startswith(("DOUBLE", "FLOAT", "REAL", "DECIMAL"))
    if (
        column.distinct_exact
        and not column.null_count
        and column.distinct_approx == rows
        and rows >= 20
        and not numeric
    ):
        return "candidate key"
    if rows and column.null_count / rows >= 0.2:
        return "mostly empty"
    return ""


def _table_card(key: str, t: SourceProfile, name: str, idx: int) -> str:
    del key
    title = name + (f" · sheet {escape(t.sheet)}" if t.sheet else "")
    charts = "".join(c.html(f"ch-{idx}-{i}") for i, c in enumerate(charts_for_table(t)))
    rows = []
    for c in t.columns:
        tag = ' <span class="tag">withheld</span>' if c.sensitive else ""
        shape = _shape(c, t.row_count)
        shape_html = (
            f'<span class="shape">{escape(shape)}</span>' if shape and not c.sensitive else ""
        )
        rng = "" if c.sensitive or c.min is None else f"{c.min} … {c.max}"
        q = "" if c.quantiles is None else " / ".join(f"{v:,.4g}" for v in c.quantiles)
        approx = "" if c.distinct_exact or c.sensitive else " ~"
        rows.append(
            f"<tr><td><code>{escape(c.name)}</code>{tag}</td><td>{escape(c.type)}</td>"
            f'<td class="num">{c.null_count:,} ({_pct(c.null_count, t.row_count)})</td>'
            f'<td class="num">{c.distinct_approx:,}{approx}</td>'
            f"<td>{escape(rng[:60])}</td><td>{escape(q)}</td>"
            f'<td class="num">{"" if c.outliers is None else f"{c.outliers:,}"}</td>'
            f"<td>{shape_html}</td></tr>"
        )
    repeated = t.duplicate_extra_rows
    if repeated is None:
        dup = "repeated rows not checked"
    elif repeated == 0:
        dup = "no repeated rows"
    else:
        dup = f"{repeated:,} repeated row(s)"
    return (
        f'<article class="card" id="t-{idx}"><header><h3>{title}</h3>'
        f'<span class="mono muted">{t.format} · {t.row_count:,} rows · '
        f"{t.total_columns} columns · {dup}</span></header>"
        f'<div class="charts">{charts or "<p class=muted>No chartable columns.</p>"}</div>'
        '<div class="tablewrap"><table class="cols"><thead><tr><th>Column</th>'
        "<th>Type</th><th>Empty</th>"
        "<th>Distinct</th><th>Range</th><th>p25 / p50 / p75</th><th>Outliers</th>"
        f"<th>Shape</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></article>"
    )


def _document_card(d: DocumentProfile, name: str, idx: int) -> str:
    chart = chart_for_document(d)
    sections = "".join(
        f"<tr><td><code>{escape(s.locator)}</code></td><td>{escape(s.heading)}</td>"
        f"<td>{s.words:,}</td><td>{escape(s.excerpt[:160])}</td></tr>"
        for s in d.sections[:40]
    )
    more = (
        f"<p class=muted>{len(d.sections) - 40} more section(s).</p>"
        if len(d.sections) > 40
        else ""
    )
    red = ", ".join(f"{n} {k}" for k, n in sorted(d.redactions.items())) or "none"
    pages = f"{d.pages} pages · " if d.pages else ""
    return (
        f'<article class="card" id="d-{idx}"><header><h3>{escape(name)}</h3>'
        f'<span class="mono muted">{d.format} · {pages}{d.words:,} words · redacted: '
        f"{escape(red)}</span></header>"
        f'<div class="charts">{chart.html(f"dc-{idx}") if chart else ""}</div>'
        '<div class="tablewrap"><table class="cols"><thead><tr><th>Locator</th>'
        "<th>Heading</th><th>Words</th>"
        f"<th>Excerpt (redacted)</th></tr></thead><tbody>{sections}</tbody></table></div>"
        f"{more}"
        "</article>"
    )


def render_html(
    *,
    run_id: str,
    report_root: str,
    created_at: str,
    assets: list[SourceAsset],
    tables: dict[str, SourceProfile],
    documents: dict[str, DocumentProfile],
    aliases: dict[str, str],
    quarantined: dict[str, str],
    findings: list[Finding],
    graph: LineageGraph,
    events: list[dict[str, Any]],
    totals: dict[str, int],
    prior: dict[str, object] | None,
    changes: dict[str, list[str]],
    fan_in: int,
    show_paths: bool,
    sensitive_names: dict[str, str],
    sources_unchanged: bool = True,
) -> str:
    labels = _label_map(assets, aliases, show_paths, sensitive_names)
    lineage_svg, holders = _lineage(graph, labels)
    by_sev = {k: sum(1 for f in findings if f.severity == k) for k in range(4)}
    serious = [f for f in findings if f.severity >= 2]

    def _li(i: int, f: Finding) -> str:
        claim = _display_label(f.claim, labels)
        return (
            f'<li tabindex="0" data-f="{escape(f.id)}" data-n="{i + 1}" '
            f'data-sev="{f.severity}"><span class="sev sev-{f.severity}">'
            f"{SEVERITY[f.severity]}</span><span>{escape(claim)}"
            f'<span class="conf">{f.confidence.value}</span></span></li>'
        )

    def _group(title: str, group: list[tuple[int, Finding]], empty: str) -> str:
        body = (
            f'<ol class="findings">{"".join(_li(i, f) for i, f in group)}</ol>'
            if group
            else f'<p class="muted">{empty}</p>'
        )
        return f'<h3 class="band">{title}<span>{len(group)}</span></h3>{body}'

    indexed = list(enumerate(findings))
    warns = [(i, f) for i, f in indexed if f.severity >= 2]
    notes = [(i, f) for i, f in indexed if f.severity == 1]
    routine = [(i, f) for i, f in indexed if f.severity == 0]
    findings_html = _group("Needs a look", warns, "No warnings.") + _group(
        "Signals", notes, "No notes."
    )
    if routine:
        opened = "" if warns or notes else " open"
        findings_html += (
            f'<details class="routine"{opened}><summary>Routine profile'
            f"<span> {len(routine)} column ranges, sizes and clean checks</span></summary>"
            f'<ol class="findings">{"".join(_li(i, f) for i, f in routine)}</ol></details>'
        )
    elif not findings:
        findings_html += "<p>No findings.</p>"
    lead = (
        f"{len(serious)} finding(s) need attention."
        if serious
        else "Nothing in this run rose to a warning."
    )
    brief_html = (
        f"<p>{escape(lead)} Every figure is computed by DataOwn, not estimated by a model.</p>"
        "<ul class=reading>"
        f"<li><b>Coverage.</b> {totals.get('rows', 0):,} rows in {len(tables)} table(s) and "
        f"{len(documents)} document(s), from {len(assets)} file(s). "
        f"{len(quarantined)} file(s) could not be read.</li>"
        f"<li><b>Quality.</b> {by_sev[2] + by_sev[3]} warning(s), {by_sev[1]} note(s), "
        f"and {by_sev[0]} routine fact(s). Routine facts stay collapsed so they do not "
        "crowd the warnings. A source card states whether its rows repeat.</li>"
        "<li><b>How to read a claim.</b> MEASURED was counted from the file. INFERRED is a "
        "rule, not a proof. EXTRACTED was taken from a document. A correlation is an "
        "association, not a cause. A distinct count with a tilde is an estimate.</li>"
        "</ul>"
    )
    cards = []
    for idx, key in enumerate(sorted(tables)):
        cards.append(_table_card(key, tables[key], labels.get(tables[key].path, "source"), idx))
    for idx, path in enumerate(sorted(documents)):
        cards.append(_document_card(documents[path], labels.get(path, "source"), idx))
    safe_events = [_redact_event(e, labels) for e in events]
    ev_items = "".join(
        f"<li>{escape(str(e['type']))}"
        f"{' · ' + escape(str(e['data']['source'])) if 'source' in e['data'] else ''}</li>"
        for e in safe_events
    )
    q_rows = "".join(
        f"<li><code>{escape(labels.get(p, 'source'))}</code>: {escape(r)}</li>"
        for p, r in sorted(quarantined.items())
    )
    if prior:
        chg = "".join(
            f"<li>{k.capitalize()}: {escape(', '.join(labels.get(p, 'a source') for p in v)) or 'none'}</li>"
            for k, v in changes.items()
        )
        since = (
            f"<p>Compared with run <code>{escape(str(prior['run_id']))}</code> "
            f"(root <code>{escape(str(prior['report_root'])[:16])}…</code>).</p><ul>{chg}</ul>"
        )
    else:
        since = "<p class=muted>No previous run on this source folder.</p>"
    data = {"findings": holders, "events": safe_events}
    script_hash = base64.b64encode(hashlib.sha256(JS.encode("utf-8")).digest()).decode("ascii")
    csp = (
        "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
        f"script-src 'sha256-{script_hash}'; base-uri 'none'; form-action 'none'"
    )
    figures = "".join(
        f"<div><b>{v}</b><span>{escape(k)}</span></div>"
        for k, v in [
            ("files", f"{len(assets):,}"),
            ("tables", f"{len(tables):,}"),
            ("rows", f"{totals.get('rows', 0):,}"),
            ("documents", f"{len(documents):,}"),
            ("findings", f"{len(findings):,}"),
            ("warnings", f"{by_sev[2] + by_sev[3]:,}"),
            ("quarantined", f"{len(quarantined):,}"),
        ]
    )
    stamp = (
        '<span class="stamp">SOURCES UNCHANGED</span>'
        if sources_unchanged
        else '<span class="stamp" style="color:var(--crit);border-color:var(--crit)">'
        "SOURCES CHANGED DURING RUN</span>"
    )
    names_note = (
        "Real file names shown, except names that may identify people."
        if show_paths
        else "Files appear as aliases. Re-run with --show-paths to name them."
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta name="generator" content="dataown/{__version__}">
<title>DataOwn report · {escape(run_id)}</title><style>{CSS}</style></head>
<body><main>
<header><div class="kicker">DataOwn · analysis report</div>
<h1>What the data says, and where each claim comes from</h1>
<div class="meta"><span>run {escape(run_id)}</span><span>{escape(created_at)}</span>
<span>fan-in {fan_in}</span>{stamp}</div>
<div class="figures">{figures}</div></header>

<section><h2><span class="no">01</span>Brief</h2><div class="brief">{brief_html}</div>
<p class="muted">{escape(names_note)}</p></section>
<section><h2><span class="no">02</span>Findings</h2>
<div class="filters" role="group" aria-label="Filter by severity">
<button data-min="0" aria-pressed="true">all</button><button data-min="1" aria-pressed="false">notes+</button>
<button data-min="2" aria-pressed="false">warnings+</button></div>
{findings_html}
<p class="muted">Select a finding to trace it through the lineage graph. The word next to each claim is its level; color repeats it and is not the only signal.</p></section>
<section><h2><span class="no">03</span>Sources</h2><div class="sources">{"".join(cards) or "<p class=muted>No tables or documents were extracted.</p>"}</div></section>
<section><h2><span class="no">04</span>Lineage &amp; timeline</h2>
<div class="legend"><span id="lin-readout" aria-live="polite">Select a finding or a node to trace it.</span>
<span>{len(graph.nodes):,} nodes · evidence packets folded into batches</span></div>
<div class="lineage">{lineage_svg}</div>
<div class="timeline"><button id="play" type="button">Play</button>
<input id="scrub" type="range" min="0" max="{max(len(safe_events) - 1, 0)}" value="{max(len(safe_events) - 1, 0)}"
 aria-label="Execution timeline frame"><button id="reset" type="button">Reset</button></div>
<div id="frame" class="frame">Showing the finished run. Drag or press Play to replay it frame by frame.</div>
<div id="live" class="sr" aria-live="polite"></div>
<ol class="events">{ev_items}</ol></section>

<section><h2><span class="no">05</span>Quarantined &amp; changes</h2>
{f"<ul>{q_rows}</ul>" if q_rows else "<p class=muted>Nothing was quarantined.</p>"}
{since}</section>

<section><h2><span class="no">06</span>Integrity</h2>
<p>This report is the rendering of a lineage graph whose content hash is</p>
<p class="integrity">{escape(report_root)}</p>
<p class="muted">The holder of the original run folder can confirm it with
<code>dataown verify &lt;run folder&gt;</code>, which recomputes this root and re-hashes every
source file.</p></section>

<footer>Generated by DataOwn {__version__}. Self-contained: no network access, no external files.
</footer></main>
<script type="application/json" id="dataown-data">{_json_block(data)}</script>
<script>{JS}</script>
</body></html>
"""
