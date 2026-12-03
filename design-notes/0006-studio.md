# 0006 — The Studio (local dashboard)

- **Status:** Accepted, implemented (`dataown studio`)
- **Date:** 2026-12-03

## What it is

A local, single-user dashboard over committed runs, laid out like a video editor
(Remotion's Studio was the reference for the shape, not the code):

| Region | Content |
|---|---|
| Left rail | Runs (newest first) and the sources of the selected run |
| Centre | Tabs: **Lineage** (layered graph), **Findings**, **Tables & documents** (charts and column tables), **Report** (the shareable `report.html`, framed) |
| Right | Inspector: run figures and integrity root, or the selected finding, node or source with what it rests on |
| Bottom | Frame timeline: one clip per event, in lanes (Discover, Extract, Batch, Synthesize, Commit, Actions), a draggable playhead, transport controls, frame counter |

Selecting a finding, node or source lights everything it derives from. Scrubbing the
timeline hides every node that did not exist yet at that frame, so a run can be replayed
frame by frame. "Share view" swaps real file names for the aliases used in `report.html`.
"New analysis" runs `analyze` on a folder inside the configured roots.

## Decisions

### Standard library server and no build step

Options: FastAPI plus React/Vite (the original plan), or `http.server` plus plain
JavaScript. Chosen: **standard library plus plain JavaScript**.

- Zero new dependencies and no Node toolchain. `uvx dataown studio` works as is.
- The dashboard is a view model (`application/studio_view.py`, tested in Python) plus
  about 600 lines of rendering code, so a framework buys little.
- React, TypeScript generated from `schemas/` and a build step remain an option if the
  Studio gains editing. Nothing here blocks that.

### The server can start analyses, so it is treated as privileged

| Control | Why |
|---|---|
| Binds `127.0.0.1` only | Not reachable from the network |
| Per-launch token, delivered as an `HttpOnly; SameSite=Strict` cookie after opening the printed link | Other local web pages and processes cannot call the API |
| `Host` header must be the loopback address and port | Defeats DNS rebinding |
| POST needs `Content-Type: application/json` and a matching `Origin` | Defeats cross-site form posts |
| Analysis paths must resolve inside `--root` folders (`application/roots.py`, shared with MCP) | The Studio cannot read or write elsewhere |
| One analysis at a time | Bounded resource use |
| Page CSP: scripts and styles from this server only, no inline code or style attributes, `frame-ancestors 'none'` | An injection has nothing to execute |
| `report.html` served with `Content-Security-Policy: sandbox allow-scripts` and framed in a sandboxed iframe | The report cannot reach the Studio's cookies or API |

The strict policy was tested for real: the first version used `style=""` attributes
for timeline positions and the browser blocked them. Positions are now applied through
the CSSOM, which the policy allows.

### What the Studio does not do

- It cannot approve or execute an irreversible action. Approval stays in
  `dataown approve` (terminal) and MCP elicitation, so a web page can never click it
  through. Proposals and decisions appear in the timeline's Actions lane.
- It does not show raw rows. It shows what the run contains: aggregates, redacted excerpts,
  findings and lineage. Local mode shows real file names, as `REPORT.md` does.
- Not multi-user. Sharing means sending `report.html`.

## Validation

- `tests/test_studio.py`: token and cookie rules, Host and Origin checks, root confinement,
  run-id traversal, sandboxed report headers, verify on a changed source, a real analysis
  job, no inline code in the shipped files, loopback binding.
- `scripts/check_studio_browser.py` drives Edge: no console errors; finding trace lights
  its ancestors; scrubbing hides later nodes; keyboard stepping; play; 12 charts render;
  report framed in a sandbox; verify says "verified"; share view aliases names; no
  horizontal overflow at 1440 and 900 px. CI runs it.
- A geometry audit at 1440, 1100 and 900 px found one real flaw (the canvas ran under the
  timeline when the banner wrapped), fixed with a flex layout.

## Update 2026-12-03: editor redesign

The owner supplied a reference screenshot of an architecture-diagram editor. The Studio
now follows its layout, with DataOwn's content:

| Reference | Studio |
|---|---|
| Icon strip | Lineage, Findings, Sources, Runs; Canvas, Data, Report |
| Searchable component library with groups | Searchable library: lineage stages, findings (severity filter), sources by kind, runs (`/` focuses search) |
| Dotted canvas, cards with ports | One card per node: kicker, title, description, footer meta, ports, arrowed edges. Pan by dragging or the wheel, zoom with Ctrl+wheel or the zoom menu |
| Validate, Export | Validate runs `verify`; Export opens `report.html` or downloads allowlisted artifacts |
| "1 selected" toolbar | Center, copy id, raw JSON, clear |
| Component details with tabs | Details: Overview (fields, columns, charts), Lineage (rests on, used by, findings), Notes |
| Bottom bar: logs, undo/redo, findings, overview, lock, zoom, help | Run log drawer with the frame timeline, selection history, findings count, fit, lock, zoom, shortcuts |

Selecting a node lights what it rests on (solid) and what was built from it (dashed).
Light and dark themes follow the system and can be toggled.

**Notes** are the Studio's only write. They are appended to the run's hash-chained annex
(`application/studio_view.add_note`): text cleaned and capped at 2,000 characters, the
target must be a node, a finding or the run. Committed artifacts and the report root never
change, and `verify` still passes (tested).

**Downloads** come from an allowlist: `REPORT.md`, `graph.json`, `findings.json`,
`events.jsonl`, `run-manifest.json`. They are served as attachments and need the token.

Problems found by looking at screenshots, and fixed:

- At the first fit the whole graph was 45%, so the cards were unreadable. The first view now
  uses a readable 85% from the left edge when fitting would shrink the cards below 72%.
- A file set aside during extraction still said "read-only, hashed" on its source card.
  The card now says extraction failed (tested).
- Chart axes printed `4.825e+04`. They now print `48,250` and `1.23M` (tested).
- The Data view's selection used `scrollIntoView`, which also scrolled the canvas container.
  It now scrolls only its own panel.
- Fit and zoom controls showed in the Data and Report views, where they do nothing; hidden there.
- Toasts stacked without limit; at most three now.
