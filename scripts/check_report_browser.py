"""Drive a generated report.html in a real browser and assert how it behaves.

Usage: uv run --with playwright python scripts/check_report_browser.py <report.html> [shots dir]

Uses the installed Microsoft Edge or Chrome (no browser download). Checks, with
network access blocked:

- no console errors and no CSP violations;
- clicking a finding lights its ancestors and the readout reports sources;
- the timeline scrubber reaches the first frame and hides later nodes;
- no horizontal overflow at 390 px, outside the scrollable lineage panel;
- light and dark color schemes both render.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main(report: Path, shots: Path) -> int:
    from playwright.sync_api import sync_playwright

    shots.mkdir(parents=True, exist_ok=True)
    url = report.resolve().as_uri()
    results: dict[str, object] = {}
    with sync_playwright() as p:
        browser = None
        for channel in ("msedge", "chrome"):
            try:
                browser = p.chromium.launch(channel=channel)
                break
            except Exception:  # noqa: S112 - try the next installed browser
                continue
        if browser is None:
            print("no installed Edge or Chrome found")
            return 2
        for scheme in ("light", "dark"):
            ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, color_scheme=scheme)
            ctx.route(
                "**/*",
                lambda route: (
                    route.continue_() if route.request.url.startswith("file:") else route.abort()
                ),
            )
            page = ctx.new_page()
            errors: list[str] = []
            page.on(
                "console", lambda m, errs=errors: errs.append(m.text) if m.type == "error" else None
            )
            page.on("pageerror", lambda e, errs=errors: errs.append(str(e)))
            page.goto(url)
            page.wait_for_timeout(300)
            page.screenshot(path=str(shots / f"{scheme}-1440.png"), full_page=True)
            if scheme == "light":
                first = page.locator("ol.findings li").first
                first.click()
                lit = page.locator(".lineage .node.on").count()
                readout = page.locator("#lin-readout").inner_text()
                page.screenshot(
                    path=str(shots / "traced.png"),
                    full_page=False,
                    clip={"x": 0, "y": 0, "width": 1440, "height": 1000},
                )
                page.locator("#scrub").fill("0")
                page.locator("#scrub").dispatch_event("input")
                later = page.locator(".lineage .node.later").count()
                frame = page.locator("#frame").inner_text()
                page.set_viewport_size({"width": 390, "height": 900})
                page.wait_for_timeout(200)
                overflow = page.evaluate(
                    "document.documentElement.scrollWidth - document.documentElement.clientWidth"
                )
                page.screenshot(path=str(shots / "light-390.png"), full_page=True)
                results.update(
                    {
                        "lit_nodes": lit,
                        "readout": readout,
                        "hidden_at_frame_1": later,
                        "frame": frame,
                        "overflow_px_at_390": overflow,
                    }
                )
            bg = page.evaluate("getComputedStyle(document.documentElement).backgroundColor")
            results[f"{scheme}_errors"] = errors
            results[f"{scheme}_background"] = bg
            ctx.close()
        browser.close()
    print(json.dumps(results, indent=2))
    ok = (
        not results["light_errors"]
        and not results["dark_errors"]
        and int(results["lit_nodes"]) > 1
        and "source file" in str(results["readout"])  # type: ignore[call-overload]
        and int(results["hidden_at_frame_1"]) > 0
        and int(results["overflow_px_at_390"]) <= 0  # type: ignore[call-overload]
        and results["light_background"] != results["dark_background"]
    )
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), Path(sys.argv[2] if len(sys.argv) > 2 else "shots")))
