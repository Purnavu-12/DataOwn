/* DataOwn Studio. No framework and no inline code (the page CSP forbids it).
   Every dynamic string goes through esc(); chart SVG arrives already escaped by the server.
   Positions are applied through the CSSOM (place()), never through style attributes. */
(function () {
'use strict';

/* ================= helpers ================= */
var $ = function (s, r) { return (r || document).querySelector(s); };
var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
var ENT = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return ENT[c]; }); }
function fmt(n) { return Number(n || 0).toLocaleString('en-US'); }
function clamp(x, a, b) { return Math.max(a, Math.min(b, x)); }
function place(root) {
  $$('[data-x],[data-y],[data-w]', root).forEach(function (el) {
    if (el.dataset.x !== undefined) { el.style.left = el.dataset.x + 'px'; }
    if (el.dataset.y !== undefined) { el.style.top = el.dataset.y + 'px'; }
    if (el.dataset.w !== undefined) { el.style.width = el.dataset.w + 'px'; }
  });
}
function when(iso) {
  var d = new Date(iso);
  if (isNaN(d)) { return iso || ''; }
  return d.toLocaleString('en-US', {month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'});
}

var I = {
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  chevr: '<path d="m9 6 6 6-6 6"/>', chevd: '<path d="m6 9 6 6 6-6"/>', chevl: '<path d="m15 6-6 6 6 6"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  graph: '<rect x="3" y="3" width="7" height="6" rx="1.5"/><rect x="14" y="15" width="7" height="6" rx="1.5"/><rect x="14" y="3" width="7" height="6" rx="1.5"/><path d="M10 6h4M17.5 9v6"/>',
  list: '<path d="M10 6h10M10 12h10M10 18h10"/><path d="m3.5 6 1.2 1.2L7 5M3.5 12l1.2 1.2L7 11M3.5 18l1.2 1.2L7 17"/>',
  file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>',
  history: '<path d="M3 12a9 9 0 1 0 2.6-6.4L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/>',
  shield: '<path d="M12 3 5 6v5c0 4.5 3 8 7 10 4-2 7-5.5 7-10V6z"/><path d="m9 12 2 2 4-4"/>',
  download: '<path d="M12 4v11m0 0-4-4m4 4 4-4M5 20h14"/>',
  copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h8"/>',
  braces: '<path d="M8 4H7a2 2 0 0 0-2 2v3a2 2 0 0 1-2 2 2 2 0 0 1 2 2v3a2 2 0 0 0 2 2h1M16 4h1a2 2 0 0 1 2 2v3a2 2 0 0 0 2 2 2 2 0 0 0-2 2v3a2 2 0 0 1-2 2h-1"/>',
  crosshair: '<circle cx="12" cy="12" r="7"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4"/>',
  terminal: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m7 9 3 3-3 3M13 15h4"/>',
  undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
  redo: '<path d="m15 14 5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  unlock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.6-1.8"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.6 9.2a2.5 2.5 0 1 1 3.4 2.4c-.6.3-1 .8-1 1.5v.4M12 17h.01"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  table: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M3 15h18M9 10v10"/>',
  doc: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
  alert: '<path d="M10.3 3.9 2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  db: '<ellipse cx="12" cy="5.5" rx="7" ry="2.5"/><path d="M5 5.5v13c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5v-13M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
  merge: '<circle cx="6" cy="6" r="2.5"/><circle cx="6" cy="18" r="2.5"/><circle cx="18" cy="12" r="2.5"/><path d="M8.5 6.8 15.6 11M8.5 17.2l7.1-4.2"/>',
  flag: '<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  play: '<path d="M7 5v14l12-7z"/>', pause: '<path d="M8 5v14M16 5v14"/>',
  first: '<path d="M6 5v14M18 6l-8 6 8 6z"/>', last: '<path d="M18 5v14M6 6l8 6-8 6z"/>',
  fit: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
  ext: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  note: '<path d="M5 4h10l4 4v12H5z"/><path d="M9 12h6M9 16h4"/>',
  chart: '<path d="M4 20V11M10 20V5M16 20v-6M3 20h18"/>',
  check: '<path d="m5 12 4.5 4.5L19 7"/>'
};
function ic(name, cls) {
  return '<svg class="i' + (cls ? ' ' + cls : '') + '" viewBox="0 0 24 24" aria-hidden="true">' + (I[name] || '') + '</svg>';
}

/* ================= state ================= */
var S = {
  runs: [], roots: [], runId: null, view: null,
  nodes: {}, kids: {}, parents: {}, order: [], pos: {}, world: [0, 0], cardEl: {}, edgeEl: [], anc: {},
  sel: null, hist: [], hi: -1, frame: null, playing: false, timer: null,
  share: false, minSev: 0, query: '', left: 'graph', center: 'canvas', right: true, logs: false, locked: false,
  z: {s: 1, x: 0, y: 0}, collapsed: {}, verify: null, tab: 'overview', raw: false, leftOpen: false
};
var reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
var CW = 236, CH = 118, PX = 320, PY = 142, TOP = 60, PAD = 48;
var SEV = ['info', 'note', 'warning', 'critical'];
var GROUP_ICON = ['file', 'db', 'layers', 'merge', 'flag'];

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
function toast(msg, bad) {
  var t = document.createElement('div');
  t.className = 'toast' + (bad ? ' bad' : '');
  t.textContent = msg;
  var box = $('#toasts');
  while (box.children.length >= 3) { box.firstChild.remove(); }
  box.appendChild(t);
  setTimeout(function () { t.remove(); }, 3800);
}
function copy(text, what) {
  var done = function () { toast((what || 'Text') + ' copied'); };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(done, function () { toast('Copy failed: ' + text, true); });
  } else { toast(text); }
}

/* ================= theme ================= */
function setTheme(t) {
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem('dataown.theme', t); } catch (e) { /* private mode */ }
  var b = $('#btn-theme');
  b.innerHTML = ic(t === 'dark' ? 'sun' : 'moon');
  b.setAttribute('aria-label', t === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
}
function initTheme() {
  var t = null;
  try { t = localStorage.getItem('dataown.theme'); } catch (e) { /* ignore */ }
  setTheme(t || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
}

/* ================= naming ================= */
function alias(p) { return (S.view && S.view.aliases[p]) || 'source'; }
function pathLabel(p) { return S.share ? alias(p) : p; }
function base(p) { return S.share ? alias(p) : String(p).split('/').pop(); }
function claimText(c) {
  if (S.share) { return c; }
  var inv = {}, a = S.view.aliases;
  Object.keys(a).forEach(function (p) { inv[a[p]] = p; });
  return c.replace(/\bsource-(\d+)\b/g, function (m) { return inv[m] || m; });
}
function nodeTitle(n) {
  if (!n.src) { return n.card.title; }
  return base(n.src) + (n.card.sheet ? ' · ' + n.card.sheet : '');
}
function nodeTitleFull(n) {
  if (!n.src) { return n.card.title; }
  return pathLabel(n.src) + (n.card.sheet ? ' · sheet ' + n.card.sheet : '');
}

/* ================= graph model ================= */
function indexGraph() {
  var g = S.view.graph;
  S.nodes = {}; S.kids = {}; S.parents = {}; S.order = []; S.anc = {};
  g.columns.forEach(function (col, ci) {
    col.nodes.forEach(function (n, ri) { n.col = ci; n.row = ri; S.nodes[n.id] = n; S.order.push(n.id); });
  });
  g.edges.forEach(function (e) {
    (S.kids[e[0]] = S.kids[e[0]] || []).push(e[1]);
    (S.parents[e[1]] = S.parents[e[1]] || []).push(e[0]);
  });
}
function walk(start, next) {
  var seen = {}, stack = start.slice(), edges = [];
  while (stack.length) {
    var id = stack.pop();
    if (seen[id]) { continue; }
    seen[id] = true;
    (next[id] || []).forEach(function (t) { edges.push(next === S.kids ? [id, t] : [t, id]); stack.push(t); });
  }
  return {nodes: seen, edges: edges};
}
function ancOf(id) { if (!S.anc[id]) { S.anc[id] = walk([id], S.kids).nodes; } return S.anc[id]; }
function selectionStart() {
  var s = S.sel;
  if (!s) { return []; }
  if (s.kind === 'finding') { return S.view.findings[s.i].holders.slice(); }
  if (s.kind === 'node') { return [s.id]; }
  if (s.kind === 'source') {
    return S.order.filter(function (id) {
      var n = S.nodes[id]; return n.src === s.path && (n.stage === 'source' || n.stage === 'err');
    });
  }
  return [];
}
function findingsFor(id) {
  var out = [];
  S.view.findings.forEach(function (f, i) {
    if (f.holders.some(function (h) { return h === id || ancOf(h)[id] || ancOf(id)[h]; })) { out.push(i); }
  });
  return out;
}
function shownAt(i) {
  var shown = {}, now = {};
  for (var k = 0; k <= i; k++) {
    var ev = S.view.events[k];
    if (!ev.stage) { continue; }
    S.order.forEach(function (id) {
      var n = S.nodes[id];
      if (n.stage === ev.stage && (!ev.src || n.src === ev.src)) { shown[id] = true; if (k === i) { now[id] = true; } }
    });
  }
  S.order.forEach(function (id) { if (S.nodes[id].stage === 'prior') { shown[id] = true; } });
  return {shown: shown, now: now};
}
function matches(n, q) {
  return (nodeTitleFull(n) + ' ' + n.card.kicker + ' ' + n.card.desc + ' ' + n.card.meta.join(' ')).toLowerCase().indexOf(q) >= 0;
}

/* ================= canvas ================= */
function layout() {
  var cols = S.view.graph.columns;
  var rows = Math.max.apply(null, cols.map(function (c) { return c.nodes.length; }).concat([1]));
  S.pos = {};
  cols.forEach(function (c, ci) {
    var off = (rows - c.nodes.length) * PY / 2;
    c.nodes.forEach(function (n, ri) { S.pos[n.id] = [PAD + ci * PX, TOP + off + ri * PY]; });
  });
  S.world = [PAD * 2 + (cols.length - 1) * PX + CW, TOP + rows * PY + 40];
}
function edgePath(s, t) {
  var a = S.pos[s], b = S.pos[t];
  if (!a || !b) { return null; }
  if (S.nodes[s].col === S.nodes[t].col) {
    var x = a[0] + CW, y1 = a[1] + CH / 2, y2 = b[1] + CH / 2, k = 54;
    return 'M' + x + ',' + y1 + ' C' + (x + k) + ',' + y1 + ' ' + (x + k) + ',' + y2 + ' ' + (x + 4) + ',' + y2;
  }
  var x1 = b[0] + CW, yb = b[1] + CH / 2, x2 = a[0] - 2, ya = a[1] + CH / 2, dx = Math.max(40, (x2 - x1) / 2);
  return 'M' + x1 + ',' + yb + ' C' + (x1 + dx) + ',' + yb + ' ' + (x2 - dx) + ',' + ya + ' ' + x2 + ',' + ya;
}
function marker(id) {
  return '<marker id="' + id + '" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z"/></marker>';
}
function cardHtml(n) {
  var p = S.pos[n.id], c = n.card, full = nodeTitleFull(n);
  return '<div class="card st-' + n.stage + (n.stage === 'err' ? ' err' : '') + '" data-id="' + esc(n.id) + '" data-x="' + p[0] +
    '" data-y="' + p[1] + '" tabindex="0" role="button" aria-label="' + esc(c.kicker + ': ' + full) + '">' +
    '<span class="port in"></span><span class="port out"></span>' +
    '<div class="k">' + ic(c.icon, 'sm') + '<span>' + esc(c.kicker) + '</span><i class="conf c-' + esc(n.confidence) + '" title="' + esc(n.confidence) + '"></i></div>' +
    '<div class="ti" title="' + esc(full) + '">' + esc(nodeTitle(n)) + '</div>' +
    '<div class="de">' + esc(c.desc) + '</div>' +
    '<div class="ft"><span>' + esc(c.meta[0] || '') + '</span><span>' + esc(c.meta[1] || '') + '</span></div></div>';
}
function renderCanvas() {
  layout();
  var g = S.view.graph, w = S.world[0], h = S.world[1], p = [];
  p.push('<svg class="edges" width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '" aria-hidden="true"><defs>' +
    marker('arr') + marker('arr-on') + '</defs>');
  g.edges.forEach(function (e) {
    var d = edgePath(e[0], e[1]);
    if (d) { p.push('<path class="edge" data-s="' + esc(e[0]) + '" data-t="' + esc(e[1]) + '" d="' + d + '"/>'); }
  });
  p.push('</svg>');
  g.columns.forEach(function (c, ci) {
    p.push('<div class="colhead" data-x="' + (PAD + ci * PX + 2) + '" data-y="22">' + esc(c.title) + '<span>' + fmt(c.nodes.length + c.hidden) + '</span></div>');
    if (c.hidden) {
      p.push('<div class="colmore" data-x="' + (PAD + ci * PX + 2) + '" data-y="' + (h - 30) + '">+' + c.hidden + ' more not drawn</div>');
    }
  });
  S.order.forEach(function (id) { p.push(cardHtml(S.nodes[id])); });
  var world = $('#world');
  world.innerHTML = p.join('');
  world.style.width = w + 'px';
  world.style.height = h + 'px';
  place(world);
  S.cardEl = {};
  $$('.card', world).forEach(function (el) { S.cardEl[el.dataset.id] = el; });
  S.edgeEl = $$('.edge', world);
  paintCanvas();
  applyZoom();
}
function paintCanvas() {
  var vp = $('#viewport');
  if (!S.view) { return; }
  var start = selectionStart(), up = walk(start, S.kids), down = walk(start, S.parents);
  var focus = start.length > 0, q = S.query.trim().toLowerCase(), searching = !!q && !focus;
  var f = S.frame !== null ? shownAt(S.frame) : null;
  vp.classList.toggle('focus', focus);
  vp.classList.toggle('searching', searching);
  vp.classList.toggle('framed', !!f);
  S.order.forEach(function (id) {
    var el = S.cardEl[id];
    if (!el) { return; }
    el.classList.toggle('on', !!up.nodes[id]);
    el.classList.toggle('down', !up.nodes[id] && !!down.nodes[id]);
    el.classList.toggle('sel', !!(S.sel && S.sel.kind === 'node' && S.sel.id === id));
    el.classList.toggle('match', searching && matches(S.nodes[id], q));
    el.classList.toggle('later', !!f && !f.shown[id]);
    el.classList.toggle('now', !!f && !!f.now[id]);
  });
  var lit = {}, low = {};
  up.edges.forEach(function (e) { lit[e[0] + '>' + e[1]] = 1; });
  down.edges.forEach(function (e) { low[e[0] + '>' + e[1]] = 1; });
  S.edgeEl.forEach(function (el) {
    var key = el.dataset.s + '>' + el.dataset.t;
    el.classList.toggle('on', !!lit[key]);
    el.classList.toggle('down', !lit[key] && !!low[key]);
    el.classList.toggle('later', !!f && !(f.shown[el.dataset.s] && f.shown[el.dataset.t]));
  });
  renderSelTool();
}
function applyZoom(animate) {
  var world = $('#world');
  world.classList.toggle('anim', !!animate && !reduce.matches);
  world.style.transform = 'translate(' + Math.round(S.z.x) + 'px,' + Math.round(S.z.y) + 'px) scale(' + S.z.s + ')';
  $('#viewport').style.backgroundPosition = Math.round(S.z.x) + 'px ' + Math.round(S.z.y) + 'px';
  $('#viewport').style.backgroundSize = (22 * S.z.s) + 'px ' + (22 * S.z.s) + 'px';
  $('#btn-zoom').innerHTML = '<span>' + Math.round(S.z.s * 100) + '%</span>' + ic('chevd', 'sm');
  if (animate) { setTimeout(function () { world.classList.remove('anim'); }, 320); }
}
function usable() {
  var r = $('#viewport').getBoundingClientRect();
  var top = 64, bottom = S.logs ? 312 : 64;
  return {w: r.width, h: r.height, top: top, bottom: bottom, left: r.left, topPx: r.top};
}
function fit(animate) {
  if (!S.view) { return; }
  var u = usable(), w = S.world[0], h = S.world[1];
  var s = clamp(Math.min((u.w - 48) / w, (u.h - u.top - u.bottom) / h, 1.1), 0.2, 2);
  S.z.s = s;
  S.z.x = (u.w - w * s) / 2;
  S.z.y = u.top + Math.max(0, (u.h - u.top - u.bottom - h * s) / 2);
  applyZoom(animate);
}
function readable() {
  if (!S.view) { return; }
  var u = usable(), w = S.world[0], h = S.world[1];
  var s = Math.min((u.w - 48) / w, (u.h - u.top - u.bottom) / h, 1.1);
  if (s >= 0.72) { fit(false); return; }
  S.z.s = 0.85;
  S.z.x = 16;
  S.z.y = u.top + Math.max(0, (u.h - u.top - u.bottom - h * S.z.s) / 2);
  applyZoom(false);
}
function zoomAt(s, cx, cy, animate) {
  var u = usable(), px = cx === undefined ? u.w / 2 : cx - u.left, py = cy === undefined ? u.h / 2 : cy - u.topPx;
  var wx = (px - S.z.x) / S.z.s, wy = (py - S.z.y) / S.z.s;
  S.z.s = clamp(s, 0.2, 2);
  S.z.x = px - wx * S.z.s;
  S.z.y = py - wy * S.z.s;
  applyZoom(animate);
}
function centerOn(id) {
  var p = S.pos[id];
  if (!p || S.center !== 'canvas') { return; }
  var u = usable();
  if (S.z.s < 0.7) { S.z.s = 0.9; }
  S.z.x = u.w / 2 - (p[0] + CW / 2) * S.z.s;
  S.z.y = u.top + (u.h - u.top - u.bottom) / 2 - (p[1] + CH / 2) * S.z.s;
  applyZoom(true);
}

/* ================= selection ================= */
function select(sel, opts) {
  opts = opts || {};
  if (!opts.noHist) {
    S.hist = S.hist.slice(0, S.hi + 1);
    S.hist.push(sel);
    S.hi = S.hist.length - 1;
  }
  S.sel = sel; S.raw = false;
  if (!opts.keepTab) { S.tab = 'overview'; }
  if (sel) { setRight(true); }
  paintCanvas(); renderLeftBody(); renderDetails(); renderBottom();
  if (S.center === 'data') { renderData(); }
  if (opts.center && sel) {
    var target = sel.kind === 'node' ? sel.id : sel.kind === 'finding' ? S.view.findings[sel.i].holders[0] : selectionStart()[0];
    if (target) { centerOn(target); }
  }
}
function setRight(open) {
  S.right = open;
  $('#app').classList.toggle('no-right', !open);
}
function renderSelTool() {
  var el = $('#seltool'), s = S.sel;
  if (!s || S.center !== 'canvas') { el.hidden = true; return; }
  var label = s.kind === 'finding' ? 'Finding ' + (s.i + 1) : s.kind === 'source' ? 'Source' : '1 selected';
  var count = selectionStart().length;
  el.hidden = false;
  el.innerHTML = '<span>' + esc(label) + (s.kind !== 'node' ? ' · ' + count + ' node(s)' : '') + '</span>' +
    '<button type="button" class="icon-btn" data-act="center" title="Center on canvas">' + ic('crosshair', 'sm') + '</button>' +
    '<button type="button" class="icon-btn" data-act="copy" title="Copy id">' + ic('copy', 'sm') + '</button>' +
    '<button type="button" class="icon-btn" data-act="raw" title="Show raw JSON" aria-pressed="' + S.raw + '">' + ic('braces', 'sm') + '</button>' +
    '<button type="button" class="icon-btn" data-act="clear" title="Clear selection (Esc)">' + ic('x', 'sm') + '</button>';
}
function selId() {
  var s = S.sel;
  if (!s) { return 'run'; }
  if (s.kind === 'node') { return s.id; }
  if (s.kind === 'finding') { return S.view.findings[s.i].id; }
  return selectionStart()[0] || 'run';
}

/* ================= left library ================= */
function renderStrip() {
  $$('#strip button[data-left]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.left === S.left)); });
  $$('#strip button[data-center]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.center === S.center)); });
}
function itemNode(n) {
  var cur = S.sel && S.sel.kind === 'node' && S.sel.id === n.id;
  return '<li><button type="button" class="item" data-node="' + esc(n.id) + '" aria-current="' + !!cur + '">' +
    '<span class="it" title="' + esc(nodeTitleFull(n)) + '">' + esc(nodeTitle(n)) + '</span>' +
    '<span class="id">' + (n.stage === 'err' ? '<span class="tag bad">set aside</span> ' : '') + esc(n.card.desc) + '</span>' + ic('crosshair', 'sm loc') + '</button></li>';
}
function group(key, title, iconName, count, open, inner) {
  return '<section class="grp"><button type="button" class="grp-h" data-grp="' + esc(key) + '" aria-expanded="' + open + '">' +
    ic(iconName) + '<span>' + esc(title) + '</span><em>' + fmt(count) + '</em>' + ic(open ? 'chevd' : 'chevr', 'sm chev') + '</button>' +
    (open ? '<ul>' + inner + '</ul>' : '') + '</section>';
}
function renderLeft() {
  var titles = {graph: 'Lineage', findings: 'Findings', sources: 'Sources', runs: 'Runs'};
  $('#left-title').textContent = titles[S.left];
  var tools = $('#left-tools');
  if (S.left === 'findings') {
    tools.innerHTML = '<span class="chips">' + [[0, 'All'], [1, 'Notes+'], [2, 'Warnings']].map(function (x) {
      return '<button type="button" class="chip-btn" data-min="' + x[0] + '" aria-pressed="' + (S.minSev === x[0]) + '">' + x[1] + '</button>';
    }).join('') + '</span>';
  } else { tools.innerHTML = ''; }
  renderStrip();
  renderLeftBody();
}
function renderLeftBody() {
  var b = $('#left-body'), q = S.query.trim().toLowerCase(), v = S.view;
  if (S.left === 'runs') {
    var runs = S.runs.filter(function (r) { return !q || (r.run_id + ' ' + r.source_name + ' ' + r.command).toLowerCase().indexOf(q) >= 0; });
    b.innerHTML = runs.length ? '<ul class="grp">' + runs.map(function (r) {
      var cls = r.status === 'failed' ? 'failed' : r.status === 'partial' ? 'partial' : r.command === 'inspect' ? 'inspect' : '';
      return '<li><button type="button" class="item run" data-run="' + esc(r.run_id) + '" aria-current="' + (r.run_id === S.runId) + '">' +
        '<span class="it"><span class="dot ' + cls + '"></span> ' + esc(when(r.created_at)) + ' · ' + esc(r.command) + '</span>' +
        '<span class="id">' + esc(r.source_name) + ' · ' + fmt(r.files) + ' files · ' + fmt(r.findings) + ' findings' +
        (r.warnings ? ', ' + r.warnings + ' warnings' : '') + '</span></button></li>';
    }).join('') + '</ul>' : '<p class="empty">No runs. Choose New analysis.</p>';
    return;
  }
  if (!v) { b.innerHTML = '<p class="empty">No run loaded.</p>'; return; }
  if (S.left === 'graph') {
    b.innerHTML = v.graph.columns.map(function (c, ci) {
      var items = c.nodes.filter(function (n) { return !q || matches(n, q); });
      if (q && !items.length) { return ''; }
      var open = q ? true : !S.collapsed[c.title];
      return group(c.title, c.title, GROUP_ICON[ci], c.nodes.length + c.hidden, open, items.slice(0, 200).map(itemNode).join(''));
    }).join('') || '<p class="empty">Nothing matches “' + esc(S.query) + '”.</p>';
  } else if (S.left === 'findings') {
    var list = v.findings.map(function (f, i) { return {f: f, i: i}; }).filter(function (x) {
      return x.f.severity >= S.minSev && (!q || claimText(x.f.claim).toLowerCase().indexOf(q) >= 0);
    });
    b.innerHTML = list.length ? '<ul class="grp">' + list.slice(0, 500).map(function (x) {
      var cur = S.sel && S.sel.kind === 'finding' && S.sel.i === x.i;
      return '<li><button type="button" class="item f" data-f="' + x.i + '" aria-current="' + !!cur + '">' +
        '<span class="sev s-' + x.f.severity + '">' + SEV[x.f.severity] + '</span>' +
        '<span class="it">' + esc(claimText(x.f.claim)) + '</span>' +
        '<span class="id">' + esc(x.f.confidence.toLowerCase()) + ' · ' + esc(x.f.analyst) + '</span></button></li>';
    }).join('') + '</ul>' : '<p class="empty">No findings at this level.</p>';
  } else {
    var bad = {};
    v.quarantined.forEach(function (x) { bad[x.path] = x.reason; });
    var kinds = [['structured', 'Tables', 'table'], ['document', 'Documents', 'doc'], ['unsupported', 'Other files', 'file']];
    var html = kinds.map(function (k) {
      var items = v.sources.filter(function (s) { return s.kind === k[0] && !bad[s.path] && (!q || pathLabel(s.path).toLowerCase().indexOf(q) >= 0); });
      if (!items.length) { return ''; }
      var open = q ? true : !S.collapsed['src-' + k[0]];
      return group('src-' + k[0], k[1], k[2], items.length, open, items.map(srcItem).join(''));
    }).join('');
    var aside = v.sources.filter(function (s) { return bad[s.path] && (!q || pathLabel(s.path).toLowerCase().indexOf(q) >= 0); });
    if (aside.length) {
      html += group('src-aside', 'Set aside', 'alert', aside.length, q ? true : !S.collapsed['src-aside'], aside.map(function (s) {
        return srcItem(s, bad[s.path]);
      }).join(''));
    }
    b.innerHTML = html || '<p class="empty">Nothing matches.</p>';
  }
}
function srcItem(s, reason) {
  var cur = S.sel && S.sel.kind === 'source' && S.sel.path === s.path;
  return '<li><button type="button" class="item" data-src="' + esc(s.path) + '" aria-current="' + !!cur + '">' +
    '<span class="it" title="' + esc(pathLabel(s.path)) + '">' + esc(pathLabel(s.path)) + '</span>' +
    '<span class="id">' + esc(reason || (s.format + ' · ' + s.size)) + '</span>' + ic('crosshair', 'sm loc') + '</button></li>';
}

/* ================= details panel ================= */
function field(label, value, mono) {
  return '<div class="field"><span class="lbl">' + esc(label) + '</span><div class="val' + (mono ? ' mono' : '') + '">' + esc(value) + '</div></div>';
}
function tabsHtml(list) {
  if (!list.some(function (t) { return t[0] === S.tab; })) { S.tab = list[0][0]; }
  return '<div class="tabs" role="tablist">' + list.map(function (t) {
    return '<button type="button" role="tab" data-tab="' + t[0] + '" aria-selected="' + (S.tab === t[0]) + '">' + esc(t[1]) + '</button>';
  }).join('') + '</div>';
}
function hero(iconName, kicker, title, err) {
  return '<div class="hero"><span class="tile' + (err ? ' err' : '') + '">' + ic(iconName, 'lg') + '</span><div><div class="k">' + esc(kicker) +
    '</div><h3>' + esc(title) + '</h3></div></div>';
}
function trailHtml(ids, title, empty) {
  if (!ids.length) { return empty ? '<div class="sub">' + esc(title) + '</div><p class="hint">' + esc(empty) + '</p>' : ''; }
  ids.sort(function (a, b) { return S.nodes[a].col - S.nodes[b].col || S.nodes[a].row - S.nodes[b].row; });
  return '<div class="sub">' + esc(title) + '<em>' + ids.length + '</em></div><ul class="trail">' + ids.slice(0, 40).map(function (id) {
    var n = S.nodes[id];
    return '<li><button type="button" data-node="' + esc(id) + '">' + ic(n.card.icon, 'sm') + '<span class="t">' + esc(nodeTitleFull(n)) +
      '</span><span class="c">' + esc(S.view.graph.columns[n.col].title) + '</span></button></li>';
  }).join('') + '</ul>' + (ids.length > 40 ? '<p class="hint">+' + (ids.length - 40) + ' more</p>' : '');
}
function findingList(idx) {
  if (!idx.length) { return ''; }
  return '<div class="sub">Findings<em>' + idx.length + '</em></div><ul class="trail">' + idx.slice(0, 30).map(function (i) {
    var f = S.view.findings[i];
    return '<li><button type="button" data-f="' + i + '"><span class="sev s-' + f.severity + '">' + SEV[f.severity] + '</span><span class="t">' +
      esc(claimText(f.claim)) + '</span><span class="c"></span></button></li>';
  }).join('') + '</ul>';
}
function notesHtml(target) {
  var list = S.view.notes.filter(function (n) { return n.target === target; });
  return (list.length ? '<ul class="notes">' + list.map(function (n) {
    return '<li><p>' + esc(n.text) + '</p><time>' + esc(when(n.at)) + '</time></li>';
  }).join('') + '</ul>' : '<p class="hint">No notes yet. Notes are saved in this run’s tamper-evident annex; the report itself never changes.</p>') +
    '<div class="field"><label for="note-text">Add a note</label><textarea id="note-text" maxlength="2000" placeholder="What did you check, decide or ask?"></textarea>' +
    '<div class="note-foot"><span id="note-count">0 / 2000</span><button type="button" class="btn dark" id="note-save" data-target="' + esc(target) + '">Save note</button></div></div>';
}
function tableFor(n) {
  return S.view.tables.filter(function (t) { return t.node === n.id; })[0] || S.view.documents.filter(function (d) { return d.node === n.id; })[0];
}
function renderDetails() {
  var el = $('#right-body'), v = S.view, s = S.sel, html = '';
  if (!v) { el.innerHTML = '<p class="empty">Select a run.</p>'; return; }
  if (s && s.kind === 'node' && S.nodes[s.id]) {
    var n = S.nodes[s.id];
    html += hero(n.card.icon, n.card.kicker, nodeTitleFull(n), n.stage === 'err') + '<p class="desc">' + esc(n.card.desc) + '</p>';
    html += tabsHtml([['overview', 'Overview'], ['lineage', 'Lineage'], ['notes', 'Notes']]);
    if (S.tab === 'overview') {
      if (S.raw) { html += '<pre class="json">' + esc(JSON.stringify({id: n.id, type: n.type, confidence: n.confidence, attributes: n.info}, null, 2)) + '</pre>'; }
      var t = tableFor(n);
      html += '<div class="row2">' + field('Confidence', n.confidence) + field('Stage', v.graph.columns[n.col].title) + '</div>';
      if (t && t.columns) {
        html += '<div class="row2">' + field('Rows', fmt(t.rows)) + field('Columns', fmt(t.columns.length)) + '</div>';
        html += '<div class="sub">Columns</div><div class="collist">' + t.columns.map(function (c) {
          return '<span class="' + (c.sensitive ? 'w' : '') + '" title="' + esc(c.type + (c.sensitive ? ', withheld: ' + c.sensitive_reason : '')) + '">' + esc(c.name) + '</span>';
        }).join('') + '</div>';
        if (t.charts.length) { html += '<div class="sub">Charts<em>' + t.charts.length + '</em></div><div class="charts">' + t.charts.slice(0, 2).join('') + '</div>'; }
        html += '<p><button type="button" class="link" data-goto-data="' + esc(n.id) + '">' + ic('chart', 'sm') + 'Open in Data view</button></p>';
      } else if (t) {
        html += '<div class="row2">' + field('Words', fmt(t.words)) + field('Sections', fmt(t.sections_total)) + '</div>';
        if (t.charts.length) { html += '<div class="charts">' + t.charts.join('') + '</div>'; }
        html += '<p><button type="button" class="link" data-goto-data="' + esc(n.id) + '">' + ic('chart', 'sm') + 'Open in Data view</button></p>';
      } else {
        Object.keys(n.info).filter(function (k) { return ['findings', 'path'].indexOf(k) < 0; }).slice(0, 10).forEach(function (k) {
          var val = n.info[k];
          if (val && typeof val === 'object') {
            val = Object.keys(val).map(function (x) {
              var m = /^severity_(\d)$/.exec(x);
              return (m ? SEV[+m[1]] : x) + ' ' + fmt(val[x]);
            }).join(' · ');
          }
          html += field(k.replace(/_/g, ' '), val === null ? '—' : val, typeof val === 'string' && val.length > 30);
        });
      }
      if (n.src) { html += field('Path', pathLabel(n.src), true); }
      html += '<div class="field"><span class="lbl">Node id</span><div class="copyrow"><div class="val mono">' + esc(n.id) +
        '</div><button type="button" class="icon-btn" data-copy="' + esc(n.id) + '" title="Copy id">' + ic('copy', 'sm') + '</button></div></div>';
    } else if (S.tab === 'lineage') {
      var up = Object.keys(walk([n.id], S.kids).nodes).filter(function (x) { return x !== n.id; });
      var down = Object.keys(walk([n.id], S.parents).nodes).filter(function (x) { return x !== n.id; });
      html += trailHtml(up, 'Rests on', 'Nothing: this is where data enters.');
      html += trailHtml(down, 'Used by', 'Nothing uses this node.');
      html += findingList(findingsFor(n.id));
    } else { html += notesHtml(n.id); }
  } else if (s && s.kind === 'finding') {
    var f = v.findings[s.i];
    html += hero('list', 'Finding ' + (s.i + 1) + ' · ' + SEV[f.severity], claimText(f.claim), f.severity >= 3);
    html += tabsHtml([['overview', 'Overview'], ['lineage', 'Lineage'], ['notes', 'Notes']]);
    if (S.tab === 'overview') {
      if (S.raw) { html += '<pre class="json">' + esc(JSON.stringify(f, null, 2)) + '</pre>'; }
      html += '<div class="row2">' + field('Severity', SEV[f.severity]) + field('Confidence', f.confidence) + '</div>' + field('Analyst', f.analyst);
      html += '<div class="field"><span class="lbl">Evidence packets</span><div class="val mono">' + esc(f.evidence.join('\n')) + '</div></div>';
      html += '<p class="hint">' + (f.confidence === 'MEASURED' ? 'Computed by deterministic code from the packets above.' :
        'An interpretation. It must cite packets from its own batch to be accepted.') + '</p>';
      html += field('Finding id', f.id, true);
    } else if (S.tab === 'lineage') {
      var anc = Object.keys(walk(f.holders, S.kids).nodes);
      html += trailHtml(anc, 'Rests on', 'No lineage recorded.');
    } else { html += notesHtml(f.id); }
  } else if (s && s.kind === 'source') {
    var src = v.sources.filter(function (x) { return x.path === s.path; })[0] || {};
    var q = v.quarantined.filter(function (x) { return x.path === s.path; })[0];
    html += hero(q ? 'alert' : src.kind === 'document' ? 'doc' : src.kind === 'structured' ? 'table' : 'file', 'Source · ' + (src.format || ''), pathLabel(s.path), !!q);
    html += tabsHtml([['overview', 'Overview'], ['lineage', 'Lineage'], ['notes', 'Notes']]);
    var nid = selectionStart()[0];
    if (S.tab === 'overview') {
      html += '<div class="row2">' + field('Kind', src.kind) + field('Size', src.size) + '</div>' + field('Format', src.format);
      if (q) { html += field('Set aside because', q.reason); }
      else if (src.error) { html += field('Read error', src.error); }
      else { html += '<p class="hint">Opened read-only and re-hashed after the run; it was unchanged.</p>'; }
    } else if (S.tab === 'lineage') {
      var built = nid ? Object.keys(walk([nid], S.parents).nodes).filter(function (x) { return x !== nid; }) : [];
      html += trailHtml(built, 'Used by', 'Nothing was built from this file.');
      if (nid) { html += findingList(findingsFor(nid)); }
    } else { html += nid ? notesHtml(nid) : '<p class="hint">This file is not on the canvas.</p>'; }
  } else {
    var fg = v.figures, r = v.run;
    html += hero('history', r.command + ' run · ' + r.status, when(r.created_at));
    html += '<p class="desc">' + esc(pathLabel(r.source_name)) + ' · ' + fmt(fg.files) + ' files, ' + fmt(fg.rows) + ' rows covered.</p>';
    html += tabsHtml([['overview', 'Overview'], ['activity', 'Integrity'], ['notes', 'Notes']]);
    if (S.tab === 'overview') {
      html += '<div class="figs">' + [['files', fg.files], ['tables', fg.tables], ['documents', fg.documents], ['findings', fg.findings],
        ['warnings', fg.warnings], ['set aside', fg.quarantined]].map(function (x) { return '<div><b>' + fmt(x[1]) + '</b><span>' + x[0] + '</span></div>'; }).join('') + '</div>';
      html += field('Run', r.run_id, true) + field('Folder', S.share ? 'hidden in share view' : r.source_root, true) + field('Producer', r.producer, true);
      if (v.quarantined.length) {
        html += '<div class="sub">Set aside<em>' + v.quarantined.length + '</em></div><ul class="trail">' + v.quarantined.map(function (x) {
          return '<li><button type="button" data-src="' + esc(x.path) + '">' + ic('alert', 'sm') + '<span class="t">' + esc(pathLabel(x.path)) +
            '<small>' + esc(x.reason) + '</small></span><span class="c"></span></button></li>';
        }).join('') + '</ul>';
      }
    } else if (S.tab === 'activity') {
      html += '<div class="field"><span class="lbl">Integrity root</span><div class="copyrow"><div class="val mono">' + esc(r.report_root) +
        '</div><button type="button" class="icon-btn" data-copy="' + esc(r.report_root) + '" title="Copy root">' + ic('copy', 'sm') + '</button></div></div>';
      html += '<div class="check"><span>Sources at commit</span><span class="' + (r.sources_unchanged ? 'status-ok">unchanged' : 'status-bad">changed') + '</span></div>';
      if (S.verify) {
        html += '<div class="check"><span>Validated now</span><span class="' + (S.verify.ok ? 'status-ok">intact' : 'status-bad">' + S.verify.problems.length + ' problem(s)') + '</span></div>';
        if (!S.verify.ok) { html += '<ul class="problems">' + S.verify.problems.map(function (p) { return '<li>' + esc(p) + '</li>'; }).join('') + '</ul>'; }
      }
      html += '<p><button type="button" class="btn dark" id="validate2">' + ic('shield', 'sm') + 'Validate now</button></p>';
      html += '<p class="hint">Validation recomputes the report root from graph.json, checks the annex chain and re-hashes every source file.</p>';
    } else { html += notesHtml('run'); }
  }
  el.innerHTML = html;
  var ta = $('#note-text');
  if (ta) { ta.addEventListener('input', function () { $('#note-count').textContent = ta.value.length + ' / 2000'; }); }
}

/* ================= toolbars ================= */
function renderToolbar() {
  $('#seg').innerHTML = [['canvas', 'graph', 'Canvas'], ['data', 'chart', 'Data'], ['report', 'doc', 'Report']].map(function (x) {
    return '<button type="button" data-center="' + x[0] + '" aria-pressed="' + (S.center === x[0]) + '">' + ic(x[1], 'sm') + x[2] + '</button>';
  }).join('');
  var b = $('#btn-validate');
  if (!S.verify) { b.className = 'btn'; b.innerHTML = ic('shield', 'sm') + 'Validate'; }
  else if (S.verify.ok) { b.className = 'btn ok validate-ok'; b.innerHTML = ic('check', 'sm') + 'Verified'; }
  else { b.className = 'btn bad'; b.innerHTML = ic('alert', 'sm') + S.verify.problems.length + ' problem(s)'; }
  $('#btn-export').innerHTML = 'Export' + ic('chevd', 'sm');
  var id = encodeURIComponent(S.runId || '');
  var items = '';
  if (S.view && S.view.run.has_report_html) {
    items += '<a role="menuitem" href="/runs/' + id + '/report.html" target="_blank" rel="noopener">' + ic('ext', 'sm') + 'Open report.html</a>';
  }
  [['REPORT.md', 'Markdown report'], ['findings.json', 'Findings (JSON)'], ['graph.json', 'Lineage graph (JSON)'], ['events.jsonl', 'Run log (JSONL)'],
   ['run-manifest.json', 'Manifest (JSON)']].forEach(function (x) {
    items += '<a role="menuitem" href="/runs/' + id + '/files/' + x[0] + '" download>' + ic('download', 'sm') + esc(x[1]) + '</a>';
  });
  items += '<hr><button type="button" role="menuitem" data-copy-root="1">' + ic('copy', 'sm') + 'Copy integrity root</button>' +
    '<p class="note">Share report.html: it names files by alias and needs no network.</p>';
  $('#pop-export').innerHTML = items;
}
function renderBottom() {
  $('#btn-logs').innerHTML = ic('terminal', 'sm') + 'Logs';
  $('#btn-logs').setAttribute('aria-pressed', String(S.logs));
  $('#btn-back').innerHTML = ic('undo', 'sm'); $('#btn-fwd').innerHTML = ic('redo', 'sm');
  $('#btn-back').disabled = S.hi <= 0; $('#btn-fwd').disabled = S.hi >= S.hist.length - 1;
  var f = S.view ? S.view.figures : {findings: 0, warnings: 0};
  $('#btn-findings').className = 'btn findchip';
  $('#btn-findings').innerHTML = ic('shield', 'sm') + '<b>' + fmt(f.findings) + '</b> findings' + (f.warnings ? ' · <span class="w">' + f.warnings + ' warn</span>' : '');
  $('#btn-lock').innerHTML = ic(S.locked ? 'lock' : 'unlock', 'sm');
  $('#btn-lock').setAttribute('aria-pressed', String(S.locked));
  $('#btn-lock').setAttribute('aria-label', S.locked ? 'Unlock canvas' : 'Lock canvas');
  $('#btn-help2').innerHTML = ic('help', 'sm');
  var canvas = S.center === 'canvas';
  $$('.canvas-only').forEach(function (g) { g.hidden = !canvas; });
  $('#pop-zoom').innerHTML = [50, 75, 100, 125, 150].map(function (z) {
    return '<button type="button" role="menuitem" data-zoom="' + z + '">' + z + '%</button>';
  }).join('') + '<hr><button type="button" role="menuitem" data-zoom="fit">' + ic('fit', 'sm') + 'Fit to screen</button>';
}
function renderTop() {
  var v = S.view;
  $('#crumb-root').textContent = v ? (S.share ? 'Workspace' : v.run.source_name || 'Workspace') : 'Workspace';
  $('#crumb-run').innerHTML = '<span class="tile">' + ic('graph', 'sm') + '</span>' + (v ? esc(when(v.run.created_at)) + ' · ' + esc(v.run.command) : 'No run') + ic('chevd', 'sm');
  $('#count-findings').innerHTML = v ? ic('list', 'sm') + '<b>' + fmt(v.figures.findings) + '</b>' : '';
  $('#count-warn').innerHTML = v ? ic('alert', 'sm') + '<b>' + fmt(v.figures.warnings) + '</b>' : '';
  $('#btn-share').innerHTML = ic('eye');
  $('#btn-share').setAttribute('aria-pressed', String(S.share));
  $('#btn-help').innerHTML = ic('help');
  $('#btn-close-right').innerHTML = ic('x');
  $('#search-icon').innerHTML = ic('search', 'sm');
  $('#btn-new').innerHTML = ic('plus') + 'New analysis';
  [['graph', 'graph'], ['findings', 'list'], ['sources', 'file'], ['runs', 'history']].forEach(function (x) {
    $('#strip button[data-left="' + x[0] + '"]').innerHTML = ic(x[1]);
  });
  [['canvas', 'graph'], ['data', 'chart'], ['report', 'doc']].forEach(function (x) {
    $('#strip button[data-center="' + x[0] + '"]').innerHTML = ic(x[1]);
  });
}

/* ================= center views ================= */
function setCenter(c) {
  S.center = c;
  $('#viewport').hidden = c !== 'canvas';
  $('#dataview').hidden = c !== 'data';
  $('#reportview').hidden = c !== 'report';
  renderStrip(); renderToolbar(); renderBottom(); renderSelTool();
  if (c === 'data') { renderData(); }
  if (c === 'report') { renderReport(); }
  updateHash();
}
function colRows(t) {
  return t.columns.map(function (c) {
    var rng = c.sensitive || c.min == null ? '' : String(c.min).slice(0, 28) + ' … ' + String(c.max).slice(0, 28);
    var q = c.quantiles ? c.quantiles.map(function (x) { return Number(Number(x).toPrecision(4)); }).join(' / ') : '';
    return '<tr><td><code>' + esc(c.name) + '</code>' + (c.sensitive ? '<span class="tag">withheld</span>' : '') + '</td><td>' + esc(c.type) +
      '</td><td>' + fmt(c.null_count) + '</td><td>' + fmt(c.distinct_approx) + '</td><td>' + esc(rng) + '</td><td>' + esc(q) +
      '</td><td>' + (c.outliers == null ? '' : fmt(c.outliers)) + '</td></tr>';
  }).join('');
}
function renderData() {
  var v = S.view, el = $('#dataview');
  if (!v) { el.innerHTML = ''; return; }
  var selNode = S.sel && S.sel.kind === 'node' ? S.sel.id : null;
  var selPath = S.sel && S.sel.kind === 'source' ? S.sel.path : null;
  var cards = v.tables.map(function (t) {
    var on = selNode === t.node || selPath === t.path;
    return '<article class="dcard' + (on ? ' sel' : '') + '" data-node="' + esc(t.node) + '"><header><h3>' + esc(pathLabel(t.path)) + (t.sheet ? ' · ' + esc(t.sheet) : '') +
      '</h3><span>' + esc(t.format) + ' · ' + fmt(t.rows) + ' rows · ' + t.columns.length + ' columns</span></header><div class="charts">' +
      (t.charts.join('') || '<p class="hint">No chartable columns.</p>') + '</div><div class="tablewrap"><table class="cols"><thead><tr><th>Column</th><th>Type</th>' +
      '<th>Empty</th><th>Distinct</th><th>Range</th><th>p25 / p50 / p75</th><th>Outliers</th></tr></thead><tbody>' + colRows(t) + '</tbody></table></div></article>';
  }).concat(v.documents.map(function (d) {
    var on = selNode === d.node || selPath === d.path;
    var red = Object.keys(d.redactions).map(function (k) { return d.redactions[k] + ' ' + k; }).join(', ') || 'none';
    return '<article class="dcard' + (on ? ' sel' : '') + '" data-node="' + esc(d.node) + '"><header><h3>' + esc(pathLabel(d.path)) + '</h3><span>' + esc(d.format) +
      (d.pages ? ' · ' + d.pages + ' pages' : '') + ' · ' + fmt(d.words) + ' words · redacted: ' + esc(red) + '</span></header><div class="charts">' + d.charts.join('') +
      '</div><div class="tablewrap"><table class="cols"><thead><tr><th>Locator</th><th>Heading</th><th>Words</th><th>Excerpt (redacted)</th></tr></thead><tbody>' +
      d.sections.map(function (s) {
        return '<tr><td><code>' + esc(s.locator) + '</code></td><td>' + esc(s.heading) + '</td><td>' + fmt(s.words) + '</td><td>' + esc(s.excerpt.slice(0, 160)) + '</td></tr>';
      }).join('') + '</tbody></table></div></article>';
  }));
  el.innerHTML = '<div class="dcards">' + (cards.join('') || '<p class="empty">No tables or documents were extracted in this run.</p>') + '</div>';
  var cur = $('.dcard.sel', el);
  // Scroll only this panel: scrollIntoView would also scroll .main and move the toolbars.
  if (cur) { el.scrollTop = Math.max(0, cur.offsetTop - 8); }
}
function renderReport() {
  var el = $('#reportview');
  if (!S.view || !S.view.run.has_report_html) {
    el.innerHTML = '<p class="empty">This run has no report.html (inventory only). Run an analysis to create one.</p>';
    return;
  }
  var src = '/runs/' + encodeURIComponent(S.runId) + '/report.html';
  if (el.dataset.src !== src) {
    el.innerHTML = '<iframe title="Shareable report" sandbox="allow-scripts" src="' + esc(src) + '"></iframe>';
    el.dataset.src = src;
  }
}

/* ================= drawer: run log + timeline ================= */
var LANE_H = 26, RULER_H = 24;
var CLIP = {'run.started': 'start', 'memory.loaded': 'memory', 'sources.discovered': 'scan', 'extraction.verified': 'extract', 'cache.hit': 'cache',
  'extraction.quarantined': 'aside', 'profile.verified': 'extract', 'profile.quarantined': 'aside', 'sandbox.cleaned': 'clean',
  'batches.planned': 'batch', 'model.call': 'model', 'synthesis.done': 'merge', 'artifacts.written': 'write', 'sources.verified': 'hash',
  'run.committed': 'commit'};
function setLogs(open) {
  S.logs = open;
  $('#drawer').hidden = !open;
  $('#main').classList.toggle('logs-open', open);
  if (open) { renderDrawer(); } else { stopPlay(); setFrame(null); }
  renderBottom();
}
function renderDrawer() {
  var d = $('#drawer'), v = S.view;
  if (!v) { return; }
  d.innerHTML = '<div class="transport"><span class="title">Run log</span>' +
    '<button type="button" class="icon-btn" id="t-home" aria-label="First frame">' + ic('first', 'sm') + '</button>' +
    '<button type="button" class="icon-btn" id="t-back" aria-label="Previous frame">' + ic('chevl', 'sm') + '</button>' +
    '<button type="button" class="icon-btn" id="t-play" aria-label="Play">' + ic('play', 'sm') + '</button>' +
    '<button type="button" class="icon-btn" id="t-fwd" aria-label="Next frame">' + ic('chevr', 'sm') + '</button>' +
    '<button type="button" class="icon-btn" id="t-end" aria-label="Last frame">' + ic('last', 'sm') + '</button>' +
    '<button type="button" class="btn" id="t-live">Finished run</button>' +
    '<span class="counter2" id="t-count"></span><span class="what" id="t-what"></span>' +
    '<button type="button" class="icon-btn" id="t-close" aria-label="Close run log">' + ic('x', 'sm') + '</button></div>' +
    '<div class="lanes">' + v.lanes.map(function (l) { return '<div>' + esc(l) + '</div>'; }).join('') + '</div>' +
    '<div class="track" id="track" tabindex="0" role="slider" aria-label="Run timeline" aria-valuemin="1" aria-valuemax="' + v.events.length + '"><div class="inner" id="inner"></div></div>' +
    '<div class="hint-row"><span>Drag the ruler, or use ← → and Space</span><span id="t-elapsed"></span><span class="sr" id="t-live-region" aria-live="polite"></span></div>';
  paintTrack();
  $('#t-home').addEventListener('click', function () { stopPlay(); setFrame(0); });
  $('#t-back').addEventListener('click', function () { step(-1); });
  $('#t-fwd').addEventListener('click', function () { step(1); });
  $('#t-end').addEventListener('click', function () { stopPlay(); setFrame(v.events.length - 1); });
  $('#t-live').addEventListener('click', function () { stopPlay(); setFrame(null); });
  $('#t-play').addEventListener('click', togglePlay);
  $('#t-close').addEventListener('click', function () { setLogs(false); });
  var track = $('#track'), dragging = false;
  function at(e) {
    var r = track.getBoundingClientRect(), x = e.clientX - r.left + track.scrollLeft;
    stopPlay(); setFrame(clamp(Math.floor(x / S.fw), 0, v.events.length - 1));
  }
  track.addEventListener('pointerdown', function (e) { dragging = true; track.setPointerCapture(e.pointerId); at(e); });
  track.addEventListener('pointermove', function (e) { if (dragging) { at(e); } });
  track.addEventListener('pointerup', function () { dragging = false; });
  track.addEventListener('pointercancel', function () { dragging = false; });
}
function paintTrack() {
  var v = S.view, ev = v.events, n = ev.length, track = $('#track'), inner = $('#inner');
  if (!track) { return; }
  S.fw = Math.max(40, Math.floor(track.clientWidth / Math.max(n, 1)));
  inner.style.width = (n * S.fw) + 'px';
  inner.style.setProperty('--fw', S.fw + 'px');
  var html = '<div class="ruler">';
  for (var i = 0; i < n; i += Math.max(1, Math.round(60 / S.fw))) { html += '<span data-x="' + (i * S.fw) + '">' + (i + 1) + '</span>'; }
  html += '</div>';
  v.lanes.forEach(function (l, li) { html += '<div class="lane" data-y="' + (RULER_H + li * LANE_H) + '"></div>'; });
  ev.forEach(function (e, k) {
    var li = v.lanes.indexOf(e.lane);
    if (li < 0) { li = v.lanes.length - 1; }
    var label = CLIP[e.type] || e.type.replace('annex.', '');
    var bad = /quarantined|refused|rejected/.test(e.type);
    html += '<div class="clip l-' + esc(e.lane) + (bad ? ' bad' : '') + '" data-i="' + k + '" data-x="' + (k * S.fw + 2) + '" data-w="' + (S.fw - 4) +
      '" data-y="' + (RULER_H + li * LANE_H + 4) + '" title="' + esc(e.type) + '">' + esc(label) + '</div>';
  });
  html += '<div class="playhead" id="playhead"></div>';
  inner.innerHTML = html;
  place(inner);
  paintPlayhead();
}
function paintPlayhead() {
  var ev = S.view.events, n = ev.length, f = S.frame === null ? n - 1 : S.frame, ph = $('#playhead');
  if (!ph) { return; }
  ph.style.left = Math.round(f * S.fw + S.fw / 2 - 1) + 'px';
  ph.style.opacity = S.frame === null ? '.4' : '1';
  $$('.clip').forEach(function (c) { c.classList.toggle('past', S.frame !== null && +c.dataset.i > S.frame); });
  var e = ev[f], dt = Date.parse(e.at) - Date.parse(ev[0].at);
  $('#t-count').innerHTML = S.frame === null ? 'Finished · <b>' + n + '</b> frames' : 'Frame <b>' + (f + 1) + '</b> / ' + n;
  $('#t-what').textContent = e.type + (e.src ? ' · ' + pathLabel(e.src) : '');
  $('#t-elapsed').textContent = '+' + (isNaN(dt) ? 0 : dt) + ' ms';
  var track = $('#track');
  track.setAttribute('aria-valuenow', f + 1);
  track.setAttribute('aria-valuetext', 'Frame ' + (f + 1) + ' of ' + n + ', ' + e.type);
  var x = f * S.fw;
  if (x < track.scrollLeft || x + S.fw > track.scrollLeft + track.clientWidth) { track.scrollLeft = Math.max(0, x - track.clientWidth / 2); }
  $('#t-play').innerHTML = ic(S.playing ? 'pause' : 'play', 'sm');
  $('#t-play').setAttribute('aria-label', S.playing ? 'Pause' : 'Play');
}
function setFrame(i) {
  S.frame = i;
  if (!S.view) { return; }
  paintCanvas();
  if ($('#playhead')) { paintPlayhead(); }
  var lr = $('#t-live-region');
  if (lr && i !== null) { lr.textContent = 'Frame ' + (i + 1) + ': ' + S.view.events[i].type; }
}
function step(d) {
  stopPlay();
  var n = S.view.events.length, cur = S.frame === null ? n - 1 : S.frame;
  setFrame(clamp(cur + d, 0, n - 1));
}
function stopPlay() {
  if (S.timer) { clearInterval(S.timer); S.timer = null; }
  S.playing = false;
  if ($('#playhead')) { paintPlayhead(); }
}
function togglePlay() {
  if (S.playing) { stopPlay(); return; }
  var n = S.view.events.length;
  if (reduce.matches) { setFrame(n - 1); return; }
  if (S.frame === null || S.frame >= n - 1) { setFrame(0); }
  S.playing = true; paintPlayhead();
  S.timer = setInterval(function () {
    if (S.frame >= n - 1) { stopPlay(); return; }
    setFrame(S.frame + 1);
  }, 450);
}

/* ================= runs & actions ================= */
function updateHash() {
  if (S.runId) { history.replaceState(null, '', '#run=' + S.runId + '&view=' + S.center); }
}
function renderAll() {
  renderTop(); renderToolbar(); renderLeft(); renderCanvas(); renderDetails(); renderBottom();
  if (S.center === 'data') { renderData(); }
  if (S.center === 'report') { renderReport(); }
  if (S.logs) { renderDrawer(); }
}
function loadRun(id, keep) {
  stopPlay();
  return api('/api/runs/' + encodeURIComponent(id)).then(function (view) {
    var same = S.runId === id;
    S.runId = id; S.view = view;
    if (!keep) { S.sel = null; S.frame = null; S.verify = null; S.hist = [null]; S.hi = 0; S.tab = 'overview'; }
    if (S.sel && S.sel.kind === 'node' && !view.graph.columns.some(function (c) { return c.nodes.some(function (n) { return n.id === S.sel.id; }); })) { S.sel = null; }
    $('#reportview').dataset.src = '';
    indexGraph();
    renderAll();
    if (!keep || !same) { readable(); }
    $('#app').dataset.ready = '1';
    updateHash();
  }).catch(function (e) { toast('Could not load the run: ' + e.message, true); });
}
function validate() {
  if (!S.runId) { return; }
  var b = $('#btn-validate');
  b.disabled = true; b.innerHTML = ic('shield', 'sm') + 'Validating…';
  api('/api/runs/' + encodeURIComponent(S.runId) + '/verify', {}).then(function (r) {
    S.verify = r;
    toast(r.ok ? 'Verified: report root and every source match' : r.problems.length + ' problem(s) found', !r.ok);
    if (!S.sel) { S.tab = 'activity'; }
  }).catch(function (e) { toast(e.message, true); }).then(function () {
    b.disabled = false; renderToolbar(); renderDetails();
  });
}
function saveNote(target) {
  var ta = $('#note-text'), text = ta ? ta.value.trim() : '';
  if (!text) { toast('Write a note first', true); return; }
  $('#note-save').disabled = true;
  api('/api/runs/' + encodeURIComponent(S.runId) + '/notes', {target: target, text: text}).then(function () {
    toast('Note saved to the run annex');
    S.tab = 'notes';
    return loadRun(S.runId, true);
  }).catch(function (e) { toast(e.message, true); if ($('#note-save')) { $('#note-save').disabled = false; } });
}
function newAnalysis() {
  var dlg = $('#dlg-new');
  $('#new-log').hidden = true; $('#new-log').textContent = ''; $('#new-go').disabled = false;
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
        toast('Analysis complete');
        api('/api/runs').then(function (r) { S.runs = r.runs; return loadRun(j.run_id); });
      }).catch(function (e) { clearInterval(poll); log.textContent = e.message; go.disabled = false; });
    }, 500);
  }).catch(function (e) { log.textContent = e.message; go.disabled = false; });
}
function closePops(except) {
  [['#pop-export', '#btn-export'], ['#pop-zoom', '#btn-zoom']].forEach(function (p) {
    if (p[0] !== except) { $(p[0]).hidden = true; $(p[1]).setAttribute('aria-expanded', 'false'); }
  });
}
function togglePop(pop, btn) {
  var el = $(pop), open = el.hidden;
  closePops(pop);
  el.hidden = !open;
  $(btn).setAttribute('aria-expanded', String(open));
}

/* ================= wiring ================= */
function onLeftClick(e) {
  var g = e.target.closest('[data-grp]');
  if (g) { S.collapsed[g.dataset.grp] = g.getAttribute('aria-expanded') === 'true'; renderLeftBody(); return; }
  var r = e.target.closest('[data-run]');
  if (r) { loadRun(r.dataset.run); closeLeftOverlay(); return; }
  var n = e.target.closest('[data-node]');
  if (n) { select({kind: 'node', id: n.dataset.node}, {center: true}); closeLeftOverlay(); return; }
  var f = e.target.closest('[data-f]');
  if (f) { select({kind: 'finding', i: +f.dataset.f}, {center: true}); closeLeftOverlay(); return; }
  var s = e.target.closest('[data-src]');
  if (s) { select({kind: 'source', path: s.dataset.src}, {center: true}); closeLeftOverlay(); }
}
function closeLeftOverlay() { $('#app').classList.remove('left-open'); }
function setLeft(mode) {
  if (window.matchMedia('(max-width: 960px)').matches) {
    var app = $('#app');
    app.classList.toggle('left-open', !(app.classList.contains('left-open') && S.left === mode));
  }
  S.left = mode;
  renderLeft();
}
function wireCanvas() {
  var vp = $('#viewport'), drag = null;
  vp.addEventListener('pointerdown', function (e) {
    if (e.button !== 0) { return; }
    var card = e.target.closest('.card');
    drag = {x: e.clientX, y: e.clientY, ox: S.z.x, oy: S.z.y, moved: false, card: card};
    if (!card && !S.locked) { vp.setPointerCapture(e.pointerId); vp.classList.add('panning'); }
  });
  vp.addEventListener('pointermove', function (e) {
    if (!drag) { return; }
    var dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 4) { drag.moved = true; }
    if (!drag.card && !S.locked && drag.moved) { S.z.x = drag.ox + dx; S.z.y = drag.oy + dy; applyZoom(); }
  });
  function end() {
    if (!drag) { return; }
    if (!drag.moved) {
      if (drag.card) { select({kind: 'node', id: drag.card.dataset.id}); }
      else if (S.sel) { select(null); }
    }
    drag = null; vp.classList.remove('panning');
  }
  vp.addEventListener('pointerup', end);
  vp.addEventListener('pointercancel', function () { drag = null; vp.classList.remove('panning'); });
  vp.addEventListener('dblclick', function (e) {
    var card = e.target.closest('.card');
    if (card) { centerOn(card.dataset.id); }
  });
  vp.addEventListener('keydown', function (e) {
    var card = e.target.closest && e.target.closest('.card');
    if (card && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); select({kind: 'node', id: card.dataset.id}); }
  });
  vp.addEventListener('wheel', function (e) {
    e.preventDefault();
    if (S.locked) { return; }
    if (e.ctrlKey || e.metaKey) { zoomAt(S.z.s * Math.exp(-e.deltaY * 0.0022), e.clientX, e.clientY); }
    else { S.z.x -= e.deltaX; S.z.y -= e.deltaY; applyZoom(); }
  }, {passive: false});
  $('#viewport').classList.toggle('locked', S.locked);
}
function boot() {
  initTheme();
  wireCanvas();
  $('#left-body').addEventListener('click', onLeftClick);
  $('#right-body').addEventListener('click', function (e) {
    var t = e.target.closest('[data-tab]');
    if (t) { S.tab = t.dataset.tab; renderDetails(); return; }
    var c = e.target.closest('[data-copy]');
    if (c) { copy(c.dataset.copy, 'Id'); return; }
    var d = e.target.closest('[data-goto-data]');
    if (d) { setCenter('data'); return; }
    if (e.target.closest('#validate2')) { validate(); return; }
    var sv = e.target.closest('#note-save');
    if (sv) { saveNote(sv.dataset.target); return; }
    onLeftClick(e);
  });
  $('#left-tools').addEventListener('click', function (e) {
    var m = e.target.closest('[data-min]');
    if (m) { S.minSev = +m.dataset.min; renderLeft(); }
  });
  $('#strip').addEventListener('click', function (e) {
    var b = e.target.closest('button');
    if (!b) { return; }
    if (b.dataset.left) { setLeft(b.dataset.left); }
    if (b.dataset.center) { setCenter(b.dataset.center); }
  });
  $('#seg').addEventListener('click', function (e) { var b = e.target.closest('[data-center]'); if (b) { setCenter(b.dataset.center); } });
  $('#seltool').addEventListener('click', function (e) {
    var b = e.target.closest('[data-act]');
    if (!b) { return; }
    var a = b.dataset.act;
    if (a === 'center') { var t = selectionStart()[0]; if (t) { centerOn(t); } }
    if (a === 'copy') { copy(selId(), 'Id'); }
    if (a === 'raw') { S.raw = !S.raw; S.tab = 'overview'; setRight(true); renderDetails(); renderSelTool(); }
    if (a === 'clear') { select(null); }
  });
  $('#search').addEventListener('input', function (e) { S.query = e.target.value; renderLeftBody(); paintCanvas(); });
  $('#search').addEventListener('keydown', function (e) {
    if (e.key === 'Enter') {
      var first = $('#left-body [data-node], #left-body [data-f], #left-body [data-src], #left-body [data-run]');
      if (first) { first.click(); }
    }
    if (e.key === 'Escape') { e.target.value = ''; S.query = ''; renderLeftBody(); paintCanvas(); e.target.blur(); }
  });
  $('#crumb-run').addEventListener('click', function () { setLeft('runs'); $('#search').focus(); });
  $('#btn-share').addEventListener('click', function () { S.share = !S.share; if (S.view) { renderAll(); } toast(S.share ? 'Share view: file names shown as aliases' : 'Local view: real file names'); });
  $('#btn-theme').addEventListener('click', function () { setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'); });
  $('#btn-help').addEventListener('click', function () { $('#dlg-help').showModal(); });
  $('#btn-help2').addEventListener('click', function () { $('#dlg-help').showModal(); });
  $('#btn-close-right').addEventListener('click', function () { setRight(false); });
  $('#btn-validate').addEventListener('click', validate);
  $('#btn-export').addEventListener('click', function (e) { e.stopPropagation(); togglePop('#pop-export', '#btn-export'); });
  $('#pop-export').addEventListener('click', function (e) {
    if (e.target.closest('[data-copy-root]') && S.view) { copy(S.view.run.report_root, 'Integrity root'); }
    closePops();
  });
  $('#btn-zoom').addEventListener('click', function (e) { e.stopPropagation(); togglePop('#pop-zoom', '#btn-zoom'); });
  $('#pop-zoom').addEventListener('click', function (e) {
    var z = e.target.closest('[data-zoom]');
    if (z) { if (z.dataset.zoom === 'fit') { fit(true); } else { zoomAt(+z.dataset.zoom / 100, undefined, undefined, true); } }
    closePops();
  });
  document.addEventListener('click', function (e) { if (!e.target.closest('.pop-wrap')) { closePops(); } });
  $('#btn-logs').addEventListener('click', function () { setLogs(!S.logs); });
  $('#btn-back').addEventListener('click', function () { if (S.hi > 0) { S.hi--; select(S.hist[S.hi], {noHist: true, center: true}); } });
  $('#btn-fwd').addEventListener('click', function () { if (S.hi < S.hist.length - 1) { S.hi++; select(S.hist[S.hi], {noHist: true, center: true}); } });
  $('#btn-findings').addEventListener('click', function () { setLeft('findings'); });
  $('#btn-fit').addEventListener('click', function () { fit(true); });
  $('#btn-lock').addEventListener('click', function () {
    S.locked = !S.locked; $('#viewport').classList.toggle('locked', S.locked); renderBottom();
    toast(S.locked ? 'Canvas locked' : 'Canvas unlocked');
  });
  $('#btn-new').addEventListener('click', newAnalysis);
  $('#new-cancel').addEventListener('click', function () { $('#dlg-new').close(); });
  $('#form-new').addEventListener('submit', submitNew);
  document.addEventListener('keydown', function (e) {
    var tag = e.target.tagName;
    if (/INPUT|SELECT|TEXTAREA/.test(tag) || e.target.closest('dialog') || e.altKey || e.ctrlKey || e.metaKey) { return; }
    var k = e.key;
    if (k === '/') { e.preventDefault(); $('#search').focus(); return; }
    if (k === '?') { $('#dlg-help').showModal(); return; }
    if (!S.view) { return; }
    if (k === 'Escape') { closePops(); if (S.sel) { select(null); } return; }
    if (k === '1') { setCenter('canvas'); } else if (k === '2') { setCenter('data'); } else if (k === '3') { setCenter('report'); }
    else if (k === 'f' || k === 'F') { fit(true); }
    else if (k === '+' || k === '=') { zoomAt(S.z.s * 1.2, undefined, undefined, true); }
    else if (k === '-' || k === '_') { zoomAt(S.z.s / 1.2, undefined, undefined, true); }
    else if (k === '0') { zoomAt(1, undefined, undefined, true); }
    else if (k === 'l' || k === 'L') { setLogs(!S.logs); }
    else if (k === '[') { $('#btn-back').click(); } else if (k === ']') { $('#btn-fwd').click(); }
    else if (S.logs && k === 'ArrowRight') { e.preventDefault(); step(1); }
    else if (S.logs && k === 'ArrowLeft') { e.preventDefault(); step(-1); }
    else if (S.logs && k === 'Home') { e.preventDefault(); stopPlay(); setFrame(0); }
    else if (S.logs && k === 'End') { e.preventDefault(); stopPlay(); setFrame(S.view.events.length - 1); }
    else if (S.logs && k === ' ' && tag !== 'BUTTON') { e.preventDefault(); togglePlay(); }
  });
  var rs = null;
  window.addEventListener('resize', function () {
    clearTimeout(rs);
    rs = setTimeout(function () { if (S.view && S.logs) { paintTrack(); } }, 120);
  });

  var hash = {};
  location.hash.replace(/^#/, '').split('&').forEach(function (p) { var kv = p.split('='); if (kv[0]) { hash[kv[0]] = decodeURIComponent(kv[1] || ''); } });
  renderTop(); renderToolbar(); renderBottom(); renderLeft();
  if (/^(canvas|data|report)$/.test(hash.view || '')) { S.center = hash.view; }
  api('/api/runs').then(function (r) {
    S.runs = r.runs; S.roots = r.roots;
    renderLeftBody();
    var first = (hash.run && r.runs.some(function (x) { return x.run_id === hash.run; })) ? hash.run : (r.runs[0] && r.runs[0].run_id);
    if (!first) {
      $('#right-body').innerHTML = '<p class="empty">No runs yet in this workspace. Choose New analysis to create one.</p>';
      $('#app').dataset.ready = '1';
      return null;
    }
    return loadRun(first).then(function () { setCenter(S.center); });
  }).catch(function (e) { toast(e.message, true); });
}
boot();
}());
