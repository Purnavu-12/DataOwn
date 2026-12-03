/* DataOwn Studio. No framework, no inline code (the page CSP forbids it).
   All dynamic text goes through esc(); charts arrive as SVG that the server already escaped. */
(function () {
'use strict';

var $ = function (s, r) { return (r || document).querySelector(s); };
var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
var ENT = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return ENT[c]; }); }
function fmt(n) { return Number(n || 0).toLocaleString('en-US'); }

var S = {runs: [], runId: null, view: null, tab: 'lineage', sel: null, frame: null,
         playing: false, share: false, minSev: 0, timer: null, canvas: null, verify: null};
var reduce = window.matchMedia('(prefers-reduced-motion: reduce)');

function api(path, body) {
  var opt = {credentials: 'same-origin', cache: 'no-store'};
  if (body !== undefined) {
    opt.method = 'POST';
    opt.headers = {'Content-Type': 'application/json'};
    opt.body = JSON.stringify(body);
  }
  return fetch(path, opt).then(function (r) {
    return r.json().then(function (j) {
      if (!r.ok) { throw new Error(j.error || ('HTTP ' + r.status)); }
      return j;
    });
  });
}
function toast(msg) {
  var t = document.createElement('div');
  t.className = 'toast'; t.setAttribute('role', 'status'); t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(function () { t.remove(); }, 4200);
}

/* ---------- naming: real paths locally, aliases in share view ---------- */
function inverseAliases() {
  var inv = {}, a = (S.view && S.view.aliases) || {};
  Object.keys(a).forEach(function (p) { inv[a[p]] = p; });
  return inv;
}
function pathLabel(p) {
  if (!S.share) { return p; }
  var a = (S.view && S.view.aliases) || {};
  return a[p] || 'source';
}
function claimText(c) {
  if (S.share) { return c; }
  var inv = inverseAliases();
  return c.replace(/\bsource-(\d+)\b/g, function (m) { return inv[m] || m; });
}

/* ---------- graph helpers ---------- */
function indexGraph() {
  var g = S.view.graph, nodes = {}, kids = {};
  g.columns.forEach(function (col, ci) {
    col.nodes.forEach(function (n) { n.col = ci; nodes[n.id] = n; });
  });
  g.edges.forEach(function (e) { (kids[e[0]] = kids[e[0]] || []).push(e[1]); });
  S.nodes = nodes; S.kids = kids;
}
function ancestors(start) {
  var seen = {}, stack = start.slice(), edges = [];
  while (stack.length) {
    var id = stack.pop();
    if (seen[id]) { continue; }
    seen[id] = true;
    (S.kids[id] || []).forEach(function (t) { edges.push([id, t]); stack.push(t); });
  }
  return {nodes: seen, edges: edges};
}
function selectionStart() {
  var s = S.sel;
  if (!s) { return []; }
  if (s.kind === 'finding') { return S.view.findings[s.i].holders.slice(); }
  if (s.kind === 'node') { return [s.id]; }
  if (s.kind === 'source') {
    return Object.keys(S.nodes).filter(function (id) {
      var n = S.nodes[id]; return n.src === s.path && n.stage !== 'err';
    });
  }
  return [];
}
function shownAt(i) {
  var shown = {}, now = {};
  for (var k = 0; k <= i; k++) {
    var ev = S.view.events[k];
    if (!ev.stage) { continue; }
    Object.keys(S.nodes).forEach(function (id) {
      var n = S.nodes[id];
      if (n.stage === ev.stage && (!ev.src || n.src === ev.src)) {
        shown[id] = true;
        if (k === i) { now[id] = true; }
      }
    });
  }
  Object.keys(S.nodes).forEach(function (id) { if (S.nodes[id].stage === 'prior') { shown[id] = true; } });
  return {shown: shown, now: now};
}

/* ---------- rail ---------- */
function renderRuns() {
  var ul = $('#runs');
  if (!S.runs.length) { ul.innerHTML = '<li class="empty">No runs yet. Use New analysis.</li>'; return; }
  ul.innerHTML = S.runs.map(function (r) {
    var when = r.created_at.replace('T', ' ').replace(/\.\d+Z$/, 'Z');
    var cls = r.status === 'complete' ? (r.command === 'inspect' ? 'inspect' : '') : 'failed';
    return '<li><button type="button" data-run="' + esc(r.run_id) + '" aria-current="' + (r.run_id === S.runId) + '">' +
      '<span class="t"><span class="dot ' + cls + '"></span>' + esc(r.run_id.slice(0, 16)) + '</span>' +
      '<span class="n">' + fmt(r.findings) + ' find</span>' +
      '<span class="s">' + esc(r.command) + ' · ' + fmt(r.files) + ' files · ' + esc(when) + '</span></button></li>';
  }).join('');
}
function renderSources() {
  var ul = $('#sources');
  if (!S.view) { ul.innerHTML = ''; return; }
  var hasTable = {};
  S.view.tables.concat(S.view.documents).forEach(function (t) { hasTable[t.path] = true; });
  var bad = {};
  S.view.quarantined.forEach(function (q) { bad[q.path] = true; });
  ul.innerHTML = S.view.sources.map(function (s) {
    var cur = S.sel && S.sel.kind === 'source' && S.sel.path === s.path;
    var mark = bad[s.path] ? '<span class="tag">set aside</span>' : '';
    return '<li><button type="button" data-src="' + esc(s.path) + '" aria-current="' + !!cur + '">' +
      '<span class="t">' + esc(pathLabel(s.path)) + '</span><span class="n">' + esc(s.format) + '</span>' +
      '<span class="s">' + esc(s.kind) + (hasTable[s.path] ? ' · extracted' : '') + mark + '</span></button></li>';
  }).join('');
}
function renderCrumb() {
  var v = S.view;
  $('#crumb').innerHTML = v ? '<b>' + esc(v.run.run_id) + '</b> · ' + esc(v.run.command) + ' · root ' +
    esc(v.run.report_root.slice(0, 12)) + '…' : 'No run selected';
}

/* ---------- lineage ---------- */
var COL_W = 226, NODE_W = 188, ROW_H = 30;
function renderLineage() {
  var g = S.view.graph;
  var rows = Math.max.apply(null, g.columns.map(function (c) { return c.nodes.length + (c.hidden ? 1 : 0); }).concat([1]));
  var h = 52 + rows * ROW_H + 24, w = 28 + g.columns.length * COL_W;
  var pos = {}, parts = [];
  g.columns.forEach(function (col, ci) {
    var off = (rows - col.nodes.length) * ROW_H / 2;
    col.nodes.forEach(function (n, ri) { pos[n.id] = [20 + ci * COL_W, 44 + off + ri * ROW_H]; });
  });
  parts.push('<svg id="lin" viewBox="0 0 ' + w + ' ' + h + '" width="' + w + '" height="' + h + '" role="group" aria-label="Lineage graph">');
  g.columns.forEach(function (c, ci) {
    parts.push('<text class="colhead" x="' + (20 + ci * COL_W) + '" y="26">' + esc(c.title) + '</text>');
  });
  g.edges.forEach(function (e) {
    var a = pos[e[0]], b = pos[e[1]];
    if (!a || !b) { return; }
    var x1 = a[0], x2 = b[0] + NODE_W, mid = (x1 + x2) / 2;
    parts.push('<path class="edge" data-s="' + esc(e[0]) + '" data-t="' + esc(e[1]) + '" d="M' + x1 + ',' + (a[1] + 11) +
      ' C' + mid + ',' + (a[1] + 11) + ' ' + mid + ',' + (b[1] + 11) + ' ' + x2 + ',' + (b[1] + 11) + '"/>');
  });
  g.columns.forEach(function (c) {
    c.nodes.forEach(function (n) {
      var p = pos[n.id], label = n.src ? pathLabel(n.src) + (n.type === 'DeterministicFact' && /\[(.+)\]$/.test(n.label) ? ' [' + n.label.match(/\[(.+)\]$/)[1] + ']' : '') : n.label;
      if (n.type === 'SourceAsset' || n.type === 'Error') { label = pathLabel(n.src || n.label); }
      var short = label.length > 25 ? label.slice(0, 24) + '…' : label;
      var cls = 'node t-' + n.stage + (n.type === 'Error' ? ' err' : '');
      parts.push('<g class="' + cls + '" data-id="' + esc(n.id) + '" tabindex="0" role="button" aria-label="' + esc(label) + '">' +
        '<rect x="' + p[0] + '" y="' + p[1] + '" width="' + NODE_W + '" height="22" rx="2"/>' +
        '<rect class="bar" x="' + p[0] + '" y="' + p[1] + '" width="4" height="22"/>' +
        '<text x="' + (p[0] + 11) + '" y="' + (p[1] + 15) + '">' + esc(short) + '</text>' +
        '<title>' + esc(label) + ' · ' + esc(n.confidence) + '</title></g>');
    });
    if (c.hidden) { /* shown as a note under the column */ }
  });
  g.columns.forEach(function (c, ci) {
    if (c.hidden) {
      parts.push('<text class="colhead" x="' + (20 + ci * COL_W) + '" y="' + (h - 10) + '">+' + c.hidden + ' more</text>');
    }
  });
  parts.push('</svg>');
  var v = $('#view');
  v.classList.add('noscroll');
  var f = S.view.figures;
  v.innerHTML = '<div class="banner"><span><b>' + fmt(g.nodes_total) + '</b> nodes · ' + fmt(g.packets_folded) +
    ' evidence packets folded into batches</span><span id="lin-note">Select a node or a finding to trace what it rests on.</span></div>' +
    '<div class="canvas" id="canvas">' + parts.join('') + '</div>';
  S.canvas = $('#canvas');
  S.nodeEl = {}; S.edgeEl = [];
  $$('.node', S.canvas).forEach(function (el) { S.nodeEl[el.dataset.id] = el; });
  $$('.edge', S.canvas).forEach(function (el) { S.edgeEl.push(el); });
  S.canvas.addEventListener('click', function (ev) {
    var g2 = ev.target.closest('.node');
    if (g2) { select({kind: 'node', id: g2.dataset.id}); }
  });
  S.canvas.addEventListener('keydown', function (ev) {
    var g2 = ev.target.closest && ev.target.closest('.node');
    if (g2 && (ev.key === 'Enter' || ev.key === ' ')) { ev.preventDefault(); select({kind: 'node', id: g2.dataset.id}); }
  });
  paintCanvas();
}
function paintCanvas() {
  if (!S.canvas) { return; }
  var start = selectionStart(), a = ancestors(start);
  var focus = start.length > 0;
  S.canvas.classList.toggle('focus', focus);
  Object.keys(S.nodeEl).forEach(function (id) {
    S.nodeEl[id].classList.toggle('on', !!a.nodes[id]);
    S.nodeEl[id].classList.toggle('sel', !!(S.sel && S.sel.kind === 'node' && S.sel.id === id));
  });
  S.edgeEl.forEach(function (el) { el.classList.remove('on'); });
  var onSet = {};
  a.edges.forEach(function (e) { onSet[e[0] + '>' + e[1]] = true; });
  S.edgeEl.forEach(function (el) { el.classList.toggle('on', !!onSet[el.dataset.s + '>' + el.dataset.t]); });
  var framed = S.frame !== null;
  S.canvas.classList.toggle('framed', framed);
  if (framed) {
    var f = shownAt(S.frame);
    Object.keys(S.nodeEl).forEach(function (id) {
      S.nodeEl[id].classList.toggle('later', !f.shown[id]);
      S.nodeEl[id].classList.toggle('now', !!f.now[id]);
    });
    S.edgeEl.forEach(function (el) { el.classList.toggle('later', !(f.shown[el.dataset.s] && f.shown[el.dataset.t])); });
  } else {
    Object.keys(S.nodeEl).forEach(function (id) { S.nodeEl[id].classList.remove('later', 'now'); });
    S.edgeEl.forEach(function (el) { el.classList.remove('later'); });
  }
  var note = $('#lin-note');
  if (note) {
    if (!focus) { note.textContent = 'Select a node or a finding to trace what it rests on.'; }
    else {
      var srcs = Object.keys(a.nodes).filter(function (id) { return S.nodes[id] && S.nodes[id].col === 0; }).length;
      note.textContent = 'Traced ' + Object.keys(a.nodes).length + ' node(s), reaching ' + srcs + ' source file(s).';
    }
  }
}

/* ---------- findings ---------- */
var SEV = ['info', 'note', 'warning', 'critical'];
function renderFindings() {
  var v = $('#view'); v.classList.remove('noscroll');
  var list = S.view.findings.map(function (f, i) { return {f: f, i: i}; })
    .filter(function (x) { return x.f.severity >= S.minSev; });
  var btn = function (min, label) {
    return '<button type="button" data-min="' + min + '" aria-pressed="' + (S.minSev === min) + '">' + label + '</button>';
  };
  v.innerHTML = '<div class="filters" role="group" aria-label="Filter by severity">' + btn(0, 'all') + btn(1, 'notes+') + btn(2, 'warnings+') +
    '<span class="count">' + list.length + ' of ' + S.view.findings.length + '</span></div>' +
    '<ol class="findings">' + (list.map(function (x) {
      var cur = S.sel && S.sel.kind === 'finding' && S.sel.i === x.i;
      return '<li><button type="button" data-f="' + x.i + '" aria-current="' + !!cur + '">' +
        '<span class="no">' + String(x.i + 1).padStart(2, '0') + '</span><span class="sev sev-' + x.f.severity + '">' + SEV[x.f.severity] + '</span>' +
        '<span>' + esc(claimText(x.f.claim)) + '</span><span class="conf">' + esc(x.f.confidence) + '</span></button></li>';
    }).join('') || '<li class="empty">No findings at this level.</li>') + '</ol>';
}

/* ---------- tables & documents ---------- */
function colRows(t) {
  return t.columns.map(function (c) {
    var rng = c.sensitive || c.min == null ? '' : String(c.min).slice(0, 28) + ' … ' + String(c.max).slice(0, 28);
    var q = c.quantiles ? c.quantiles.map(function (x) { return Number(x).toPrecision(4).replace(/\.?0+$/, ''); }).join(' / ') : '';
    return '<tr><td><code>' + esc(c.name) + '</code>' + (c.sensitive ? '<span class="tag">withheld</span>' : '') + '</td><td>' + esc(c.type) +
      '</td><td>' + fmt(c.null_count) + '</td><td>' + fmt(c.distinct_approx) + '</td><td>' + esc(rng) + '</td><td>' + esc(q) +
      '</td><td>' + (c.outliers == null ? '' : fmt(c.outliers)) + '</td></tr>';
  }).join('');
}
function renderTables() {
  var v = $('#view'); v.classList.remove('noscroll');
  var cards = S.view.tables.map(function (t) {
    var sel = S.sel && S.sel.kind === 'source' && S.sel.path === t.path;
    return '<article class="card' + (sel ? ' sel' : '') + '" data-path="' + esc(t.path) + '"><header><h3>' + esc(pathLabel(t.path)) +
      (t.sheet ? ' · sheet ' + esc(t.sheet) : '') + '</h3><span class="mono muted">' + esc(t.format) + ' · ' + fmt(t.rows) + ' rows · ' +
      t.columns.length + ' columns</span></header><div class="charts">' + (t.charts.join('') || '<span class="muted">No chartable columns.</span>') +
      '</div><div class="tablewrap"><table class="cols"><thead><tr><th>Column</th><th>Type</th><th>Empty</th><th>Distinct</th><th>Range</th>' +
      '<th>p25 / p50 / p75</th><th>Outliers</th></tr></thead><tbody>' + colRows(t) + '</tbody></table></div></article>';
  });
  var docs = S.view.documents.map(function (d) {
    var sel = S.sel && S.sel.kind === 'source' && S.sel.path === d.path;
    var red = Object.keys(d.redactions).map(function (k) { return d.redactions[k] + ' ' + k; }).join(', ') || 'none';
    return '<article class="card' + (sel ? ' sel' : '') + '" data-path="' + esc(d.path) + '"><header><h3>' + esc(pathLabel(d.path)) +
      '</h3><span class="mono muted">' + esc(d.format) + (d.pages ? ' · ' + d.pages + ' pages' : '') + ' · ' + fmt(d.words) + ' words · redacted: ' + esc(red) +
      '</span></header><div class="charts">' + d.charts.join('') + '</div><div class="tablewrap"><table class="cols"><thead><tr><th>Locator</th><th>Heading</th><th>Words</th>' +
      '<th>Excerpt (redacted)</th></tr></thead><tbody>' + d.sections.map(function (s) {
        return '<tr><td><code>' + esc(s.locator) + '</code></td><td>' + esc(s.heading) + '</td><td>' + fmt(s.words) + '</td><td>' + esc(s.excerpt.slice(0, 140)) + '</td></tr>';
      }).join('') + '</tbody></table></div></article>';
  });
  v.innerHTML = '<div class="cards">' + (cards.concat(docs).join('') || '<p class="empty">No tables or documents were extracted in this run.</p>') + '</div>';
  var cur = $('.card.sel', v);
  if (cur) { cur.scrollIntoView({block: 'nearest'}); }
}

/* ---------- report ---------- */
function renderReport() {
  var v = $('#view'); v.classList.add('noscroll');
  if (!S.view.run.has_report_html) {
    v.innerHTML = '<p class="empty">This run has no report.html (it was an inventory-only run). Run an analysis to create one.</p>';
    return;
  }
  v.innerHTML = '<div class="banner"><span>The shareable report: files appear as aliases. It runs in a sandbox with no network.</span>' +
    '<a class="alink" target="_blank" rel="noopener" href="/runs/' + esc(S.runId) + '/report.html">Open in a new tab</a></div>' +
    '<iframe class="frame fill" title="report.html" sandbox="allow-scripts" src="/runs/' + esc(S.runId) + '/report.html"></iframe>';
}

/* ---------- inspector ---------- */
function kv(rows) {
  return '<dl class="kv">' + rows.map(function (r) { return '<dt>' + esc(r[0]) + '</dt><dd>' + esc(r[1]) + '</dd>'; }).join('') + '</dl>';
}
function renderInspector() {
  var el = $('#inspector'), v = S.view;
  if (!v) { el.innerHTML = '<h2>Inspector</h2><p class="muted">Select a run.</p>'; return; }
  var html = '';
  var s = S.sel;
  if (s && s.kind === 'finding') {
    var f = v.findings[s.i], a = ancestors(f.holders);
    html += '<section><h2>Finding ' + String(s.i + 1).padStart(2, '0') + '</h2><h3>' + esc(claimText(f.claim)) + '</h3>' +
      kv([['severity', SEV[f.severity]], ['confidence', f.confidence], ['analyst', f.analyst], ['evidence', f.evidence.join(', ')]]) + '</section>';
    html += trail(a);
    html += '<section><button class="link" type="button" id="go-lineage">Show in lineage</button></section>';
  } else if (s && s.kind === 'node') {
    var n = S.nodes[s.id], a2 = ancestors([s.id]);
    var rows = [['type', n.type], ['confidence', n.confidence]].concat(Object.keys(n.info).filter(function (k) { return k !== 'sha256' || true; }).slice(0, 10).map(function (k) {
      var val = n.info[k]; if (typeof val === 'object' && val) { val = JSON.stringify(val); }
      if (S.share && (k === 'path')) { val = pathLabel(val); }
      return [k, val];
    }));
    html += '<section><h2>Node</h2><h3>' + esc(n.src ? pathLabel(n.src) : n.label) + '</h3>' + kv(rows) + '</section>' + trail(a2);
  } else if (s && s.kind === 'source') {
    var src = v.sources.filter(function (x) { return x.path === s.path; })[0] || {};
    html += '<section><h2>Source</h2><h3>' + esc(pathLabel(s.path)) + '</h3>' +
      kv([['kind', src.kind], ['format', src.format], ['bytes', fmt(src.bytes)]]) + '</section>';
    var q = v.quarantined.filter(function (x) { return x.path === s.path; })[0];
    if (q) { html += '<section><h2>Set aside</h2><p>' + esc(q.reason) + '</p></section>'; }
    html += trail(ancestors(selectionStart()));
  } else {
    var fg = v.figures;
    html += '<section><h2>Run</h2><div class="figures">' + [['files', fg.files], ['tables', fg.tables], ['documents', fg.documents], ['rows', fg.rows],
      ['findings', fg.findings], ['warnings', fg.warnings]].map(function (x) { return '<div><b>' + fmt(x[1]) + '</b><span>' + x[0] + '</span></div>'; }).join('') + '</div>' +
      kv([['status', v.run.status], ['created', v.run.created_at], ['command', v.run.command], ['sources', v.run.sources_unchanged ? 'unchanged' : 'CHANGED during run'],
          ['folder', S.share ? '(hidden in share view)' : v.run.source_root], ['producer', v.run.producer]]) + '</section>';
    html += '<section><h2>Integrity root</h2><div class="root">' + esc(v.run.report_root) + '</div></section>';
    if (v.quarantined.length) {
      html += '<section><h2>Set aside</h2><ul class="trail">' + v.quarantined.map(function (x) {
        return '<li><span class="k">file</span><span>' + esc(pathLabel(x.path)) + ' · ' + esc(x.reason) + '</span></li>';
      }).join('') + '</ul></section>';
    }
  }
  if (S.verify) {
    html += '<section><h2>Verification</h2>' + (S.verify.ok ? '<p class="good">Report root recomputed and every source re-hashed: intact.</p>' :
      '<p class="badtext">Problems found:</p><ul class="problems">' + S.verify.problems.map(function (p) { return '<li>' + esc(p) + '</li>'; }).join('') + '</ul>') + '</section>';
  }
  if (S.frame !== null) {
    var ev = v.events[S.frame];
    html += '<section><h2>Frame ' + (S.frame + 1) + ' of ' + v.events.length + '</h2><h3>' + esc(ev.type) + '</h3>' +
      kv([['lane', ev.lane], ['at', ev.at]].concat(Object.keys(ev.data).map(function (k) {
        var val = ev.data[k]; if (typeof val === 'object' && val) { val = JSON.stringify(val); }
        if (S.share && k === 'source') { val = pathLabel(val); }
        return [k, val];
      }))) + '</section>';
  }
  el.innerHTML = html;
  var go = $('#go-lineage'); if (go) { go.addEventListener('click', function () { setTab('lineage'); }); }
}
function trail(a) {
  var order = {}, cols = S.view.graph.columns;
  Object.keys(a.nodes).forEach(function (id) { var n = S.nodes[id]; if (n) { (order[n.col] = order[n.col] || []).push(n); } });
  var out = '';
  Object.keys(order).sort(function (x, y) { return y - x; }).forEach(function (ci) {
    order[ci].slice(0, 8).forEach(function (n) {
      var label = n.src ? pathLabel(n.src) : n.label;
      out += '<li><span class="k">' + esc(cols[ci].title) + '</span><span>' + esc(label) + '</span></li>';
    });
    if (order[ci].length > 8) { out += '<li><span class="k"></span><span class="muted">+' + (order[ci].length - 8) + ' more</span></li>'; }
  });
  return out ? '<section><h2>Rests on</h2><ul class="trail">' + out + '</ul></section>' : '';
}

/* ---------- timeline ---------- */
var LANE_H = 26, RULER_H = 22;
var CLIP = {'run.started': 'start', 'memory.loaded': 'memory', 'sources.discovered': 'scan', 'extraction.verified': 'ok', 'cache.hit': 'cache',
  'extraction.quarantined': 'aside', 'profile.verified': 'ok', 'profile.quarantined': 'aside', 'sandbox.cleaned': 'clean',
  'batches.planned': 'plan', 'model.call': 'model', 'synthesis.done': 'merge', 'artifacts.written': 'write', 'sources.verified': 'hash', 'run.committed': 'commit'};
function frameWidth() {
  var track = $('#track'), n = S.view.events.length;
  var avail = track ? track.clientWidth : 600;
  return Math.max(36, Math.floor(avail / Math.max(n, 1)));
}
function renderTimeline() {
  var tl = $('#timeline');
  if (!S.view) { tl.innerHTML = ''; return; }
  var ev = S.view.events, lanes = S.view.lanes, n = ev.length;
  tl.innerHTML = '<div class="transport">' +
    '<button type="button" id="t-home" aria-label="First frame">⏮</button><button type="button" id="t-back" aria-label="Previous frame">◀</button>' +
    '<button type="button" id="t-play" aria-label="Play">▶</button><button type="button" id="t-fwd" aria-label="Next frame">▶|</button>' +
    '<button type="button" id="t-end" aria-label="Last frame">⏭</button><button type="button" id="t-live" class="ghost wide">Finished run</button>' +
    '<span class="counter" id="t-count"></span><span class="what" id="t-what"></span></div>' +
    '<div class="lanes">' + lanes.map(function (l) { return '<div>' + esc(l) + '</div>'; }).join('') + '</div>' +
    '<div class="track" id="track" tabindex="0" role="slider" aria-label="Execution timeline" aria-valuemin="1" aria-valuemax="' + n + '"><div class="inner" id="inner"></div></div>' +
    '<div class="hint-row"><span>drag the ruler or use ← → · space plays · Home / End jump</span><span id="t-elapsed"></span><span class="sr" id="t-live-region" aria-live="polite"></span></div>';
  paintTimeline();
  $('#t-home').addEventListener('click', function () { setFrame(0); });
  $('#t-back').addEventListener('click', function () { step(-1); });
  $('#t-fwd').addEventListener('click', function () { step(1); });
  $('#t-end').addEventListener('click', function () { setFrame(S.view.events.length - 1); });
  $('#t-live').addEventListener('click', function () { stopPlay(); setFrame(null); });
  $('#t-play').addEventListener('click', togglePlay);
  var track = $('#track'), dragging = false;
  function at(ev2) {
    var r = track.getBoundingClientRect(), x = ev2.clientX - r.left + track.scrollLeft;
    var i = Math.max(0, Math.min(S.view.events.length - 1, Math.floor(x / S.fw)));
    stopPlay(); setFrame(i);
  }
  track.addEventListener('pointerdown', function (e) { dragging = true; track.setPointerCapture(e.pointerId); at(e); track.focus(); });
  track.addEventListener('pointermove', function (e) { if (dragging) { at(e); } });
  track.addEventListener('pointerup', function () { dragging = false; });
  track.addEventListener('pointercancel', function () { dragging = false; });
}
function paintTimeline() {
  var ev = S.view.events, lanes = S.view.lanes, n = ev.length;
  var track = $('#track'), inner = $('#inner');
  if (!track) { return; }
  S.fw = frameWidth();
  inner.style.width = (n * S.fw) + 'px';
  inner.style.setProperty('--fw', S.fw + 'px');
  var html = '<div class="ruler">';
  for (var i = 0; i < n; i += Math.max(1, Math.round(60 / S.fw))) {
    html += '<span data-x="' + (i * S.fw) + '">' + (i + 1) + '</span>';
  }
  html += '</div>';
  lanes.forEach(function (l, li) { html += '<div class="lane" data-y="' + (RULER_H + li * LANE_H) + '"></div>'; });
  ev.forEach(function (e, i) {
    var li = lanes.indexOf(e.lane); if (li < 0) { li = lanes.length - 1; }
    var label = CLIP[e.type] || (e.type.indexOf('annex.') === 0 ? e.type.slice(6, 12) : e.type.slice(0, 6));
    var bad = /quarantined|refused|rejected/.test(e.type);
    var past = S.frame !== null && i > S.frame;
    html += '<div class="clip l-' + esc(e.lane) + (bad ? ' bad' : '') + (past ? ' past' : '') + '" data-i="' + i + '" data-x="' + (i * S.fw + 1) + '" data-w="' + (S.fw - 3) +
      '" data-y="' + (RULER_H + li * LANE_H + 4) + '" title="' + esc(e.type) + '">' + esc(label) + '</div>';
  });
  html += '<div class="playhead" id="playhead"></div>';
  inner.innerHTML = html;
  // The page policy forbids style attributes in markup, so positions go through the CSSOM.
  $$('[data-x],[data-y],[data-w]', inner).forEach(function (el) {
    if (el.dataset.x !== undefined) { el.style.left = el.dataset.x + 'px'; }
    if (el.dataset.y !== undefined) { el.style.top = el.dataset.y + 'px'; }
    if (el.dataset.w !== undefined) { el.style.width = el.dataset.w + 'px'; }
  });
  paintPlayhead();
}
function paintPlayhead() {
  var ev = S.view.events, n = ev.length;
  var f = S.frame === null ? n - 1 : S.frame;
  var ph = $('#playhead'); if (!ph) { return; }
  ph.style.left = Math.round(f * S.fw + S.fw / 2 - 1) + 'px';
  ph.style.opacity = S.frame === null ? '.45' : '1';
  $$('.clip').forEach(function (c) { c.classList.toggle('past', S.frame !== null && +c.dataset.i > S.frame); });
  var e = ev[f], t0 = Date.parse(ev[0].at), dt = Date.parse(e.at) - t0;
  $('#t-count').innerHTML = S.frame === null ? 'Finished run · <b>' + n + '</b> frames' : 'Frame <b>' + (f + 1) + '</b> / ' + n;
  $('#t-what').textContent = e.type + (e.src ? ' · ' + pathLabel(e.src) : '');
  $('#t-elapsed').textContent = '+' + (isNaN(dt) ? 0 : dt) + ' ms';
  var track = $('#track');
  track.setAttribute('aria-valuenow', f + 1);
  track.setAttribute('aria-valuetext', 'Frame ' + (f + 1) + ' of ' + n + ', ' + e.type);
  var x = f * S.fw;
  if (x < track.scrollLeft || x + S.fw > track.scrollLeft + track.clientWidth) { track.scrollLeft = Math.max(0, x - track.clientWidth / 2); }
  $('#t-play').textContent = S.playing ? '⏸' : '▶';
  $('#t-play').setAttribute('aria-label', S.playing ? 'Pause' : 'Play');
}
function setFrame(i) {
  S.frame = i;
  if (!S.view) { return; }
  paintCanvas(); paintPlayhead(); renderInspector();
  var lr = $('#t-live-region');
  if (lr && i !== null) { lr.textContent = 'Frame ' + (i + 1) + ': ' + S.view.events[i].type; }
}
function step(d) {
  stopPlay();
  var n = S.view.events.length, cur = S.frame === null ? n - 1 : S.frame;
  setFrame(Math.max(0, Math.min(n - 1, cur + d)));
}
function stopPlay() { if (S.timer) { clearInterval(S.timer); S.timer = null; } S.playing = false; if ($('#t-play')) { paintPlayhead(); } }
function togglePlay() {
  if (S.playing) { stopPlay(); return; }
  var n = S.view.events.length;
  if (reduce.matches) { setFrame(n - 1); return; }
  if (S.frame === null || S.frame >= n - 1) { setFrame(0); }
  S.playing = true; paintPlayhead();
  S.timer = setInterval(function () {
    if (S.frame >= n - 1) { stopPlay(); return; }
    setFrame(S.frame + 1);
  }, 420);
}

/* ---------- selection, tabs, runs ---------- */
function select(sel) {
  S.sel = sel;
  renderSources(); renderInspector(); paintCanvas();
  if (S.tab === 'findings') { renderFindings(); }
  if (S.tab === 'tables') { renderTables(); }
}
function setTab(tab) {
  S.tab = tab;
  $$('#tabs button').forEach(function (b) { b.setAttribute('aria-selected', String(b.dataset.tab === tab)); });
  renderView();
}
function renderView() {
  if (!S.view) { $('#view').innerHTML = '<p class="empty">No runs found in the configured folders. Choose New analysis.</p>'; return; }
  if (S.tab === 'lineage') { renderLineage(); }
  else if (S.tab === 'findings') { renderFindings(); }
  else if (S.tab === 'tables') { renderTables(); }
  else { renderReport(); }
}
function renderAll() {
  renderRuns(); renderSources(); renderCrumb(); renderView(); renderInspector(); renderTimeline();
}
function loadRun(id, keep) {
  stopPlay();
  return api('/api/runs/' + encodeURIComponent(id)).then(function (view) {
    S.runId = id; S.view = view; S.verify = null;
    if (!keep) { S.sel = null; S.frame = null; }
    indexGraph();
    $('#verify-chip').hidden = true;
    renderAll();
    $('#app').dataset.ready = '1';
    history.replaceState(null, '', '#run=' + id + '&tab=' + S.tab);
  }).catch(function (e) { toast('Could not load the run: ' + e.message); });
}
function verify() {
  if (!S.runId) { return; }
  var chip = $('#verify-chip');
  chip.hidden = false; chip.className = 'chip wait'; chip.textContent = 'verifying…';
  api('/api/runs/' + encodeURIComponent(S.runId) + '/verify', {}).then(function (r) {
    S.verify = r;
    chip.className = 'chip ' + (r.ok ? 'ok' : 'bad');
    chip.textContent = r.ok ? 'verified' : r.problems.length + ' problem(s)';
    renderInspector();
  }).catch(function (e) { chip.className = 'chip bad'; chip.textContent = 'error'; toast(e.message); });
}

/* ---------- new analysis ---------- */
function newAnalysis() {
  var dlg = $('#dlg-new'), log = $('#new-log');
  log.hidden = true; log.textContent = ''; $('#new-go').disabled = false;
  dlg.showModal(); $('#new-path').focus();
}
function submitNew(ev) {
  ev.preventDefault();
  var log = $('#new-log'), go = $('#new-go');
  go.disabled = true; log.hidden = false; log.textContent = 'Starting…';
  api('/api/analyze', {path: $('#new-path').value, fan_in: +$('#new-fan').value}).then(function (job) {
    var poll = setInterval(function () {
      api('/api/jobs/' + job.id).then(function (j) {
        log.textContent = j.lines.join('\n') || 'Running…';
        if (j.state === 'running') { return; }
        clearInterval(poll);
        if (j.state === 'error') { log.textContent += '\n' + j.error; go.disabled = false; return; }
        $('#dlg-new').close();
        api('/api/runs').then(function (r) { S.runs = r.runs; return loadRun(j.run_id); });
      }).catch(function (e) { clearInterval(poll); log.textContent = e.message; go.disabled = false; });
    }, 500);
  }).catch(function (e) { log.textContent = e.message; go.disabled = false; });
}

/* ---------- wiring ---------- */
function boot() {
  $('#runs').addEventListener('click', function (e) {
    var b = e.target.closest('button[data-run]'); if (b) { loadRun(b.dataset.run); }
  });
  $('#sources').addEventListener('click', function (e) {
    var b = e.target.closest('button[data-src]'); if (!b) { return; }
    var path = b.dataset.src;
    var has = S.view.tables.concat(S.view.documents).some(function (t) { return t.path === path; });
    select({kind: 'source', path: path});
    if (has && S.tab !== 'lineage') { setTab('tables'); }
  });
  $('#tabs').addEventListener('click', function (e) {
    var b = e.target.closest('button[data-tab]'); if (b) { setTab(b.dataset.tab); }
  });
  $('#view').addEventListener('click', function (e) {
    var f = e.target.closest('button[data-f]');
    if (f) { select({kind: 'finding', i: +f.dataset.f}); return; }
    var m = e.target.closest('.filters button[data-min]');
    if (m) { S.minSev = +m.dataset.min; renderFindings(); }
  });
  $('#share').addEventListener('change', function (e) { S.share = e.target.checked; if (S.view) { renderAll(); } });
  $('#btn-verify').addEventListener('click', verify);
  $('#btn-new').addEventListener('click', newAnalysis);
  $('#new-cancel').addEventListener('click', function () { $('#dlg-new').close(); });
  $('#form-new').addEventListener('submit', submitNew);
  document.addEventListener('keydown', function (e) {
    if (/INPUT|SELECT|TEXTAREA/.test(e.target.tagName) || e.target.closest('dialog') || !S.view) { return; }
    if (e.key === 'ArrowRight') { e.preventDefault(); step(1); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); step(-1); }
    else if (e.key === 'Home') { e.preventDefault(); stopPlay(); setFrame(0); }
    else if (e.key === 'End') { e.preventDefault(); stopPlay(); setFrame(S.view.events.length - 1); }
    else if (e.key === ' ' && e.target.tagName !== 'BUTTON') { e.preventDefault(); togglePlay(); }
    else if (e.key === 'Escape') { select(null); }
  });
  var resize = null;
  window.addEventListener('resize', function () {
    clearTimeout(resize);
    resize = setTimeout(function () { if (S.view) { paintTimeline(); } }, 120);
  });
  var hash = {};
  location.hash.replace(/^#/, '').split('&').forEach(function (p) { var kv2 = p.split('='); if (kv2[0]) { hash[kv2[0]] = decodeURIComponent(kv2[1] || ''); } });
  if (hash.tab && /^(lineage|findings|tables|report)$/.test(hash.tab)) { S.tab = hash.tab; }
  $$('#tabs button').forEach(function (b) { b.setAttribute('aria-selected', String(b.dataset.tab === S.tab)); });
  api('/api/runs').then(function (r) {
    S.runs = r.runs; renderRuns();
    var first = hash.run || (r.runs[0] && r.runs[0].run_id);
    if (!first) { renderView(); $('#app').dataset.ready = '1'; return; }
    return loadRun(first).then(function () {
      if (hash.frame !== undefined && hash.frame !== '' && S.view) { setFrame(Math.min(+hash.frame, S.view.events.length - 1)); }
      if (hash.find !== undefined && hash.find !== '' && S.view.findings[+hash.find]) { select({kind: 'finding', i: +hash.find}); }
    });
  }).catch(function (e) {
    $('#view').innerHTML = '<p class="empty">' + esc(e.message) + '</p>';
  });
}
boot();
}());
