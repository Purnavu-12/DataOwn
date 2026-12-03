"""Start the Studio on a workspace, drive it in a real browser, assert and screenshot.

Usage: uv run --with playwright python scripts/check_studio_browser.py <workspace> [shots dir]

<workspace> must contain Report-DataOwn/ (see scripts/make_demo.py). Uses the installed
Microsoft Edge or Chrome. Checks: no console errors, the run list and inspector fill in,
selecting a finding traces its ancestors, scrubbing the timeline hides later nodes,
the report tab frames report.html in a sandbox, verify reports "verified", and the
layout has no horizontal overflow at 1440 and 900 px.
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

from dataown.interfaces.studio.server import create_server, launch_url


def main(workspace: Path, shots: Path) -> int:
    from playwright.sync_api import sync_playwright

    shots.mkdir(parents=True, exist_ok=True)
    server, state = create_server([workspace])
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = launch_url(state)
    out: dict[str, object] = {}
    errors: list[str] = []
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
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        page.wait_for_selector("#app[data-ready='1']")
        page.wait_for_selector("#lin .node")
        page.screenshot(path=str(shots / "1-overview.png"))
        out["runs_listed"] = page.locator("#runs li").count()
        out["nodes"] = page.locator("#lin .node").count()
        out["inspector_has_root"] = len(page.locator("#inspector .root").inner_text()) == 64

        # trace a finding
        page.click("#tabs button[data-tab=findings]")
        page.locator("ol.findings li button").first.click()
        page.click("#tabs button[data-tab=lineage]")
        out["lit_after_finding"] = page.locator("#lin .node.on").count()
        out["trace_note"] = page.locator("#lin-note").inner_text()
        page.screenshot(path=str(shots / "2-traced-finding.png"))

        # scrub the timeline to frame 6
        page.locator("#inspector").scroll_into_view_if_needed()
        clip = page.locator(".clip[data-i='5']").bounding_box()
        assert clip is not None
        page.mouse.click(clip["x"] + clip["width"] / 2, clip["y"] + clip["height"] / 2)
        out["counter_after_scrub"] = page.locator("#t-count").inner_text()
        out["later_nodes_at_frame"] = page.locator("#lin .node.later").count()
        page.screenshot(path=str(shots / "3-scrubbed.png"))
        page.keyboard.press("ArrowRight")
        out["counter_after_key"] = page.locator("#t-count").inner_text()

        # play to the end, then back to the finished run
        page.click("#t-home")
        page.click("#t-play")
        page.wait_for_function("document.querySelector('#t-count').innerText.includes('/')")
        page.click("#t-play")
        page.click("#t-live")
        out["live_counter"] = page.locator("#t-count").inner_text()

        # tables and charts
        page.click("#tabs button[data-tab=tables]")
        page.wait_for_selector(".card figure.chart")
        out["charts"] = page.locator(".card figure.chart").count()
        page.screenshot(path=str(shots / "4-tables.png"))

        # report in a sandboxed iframe
        page.click("#tabs button[data-tab=report]")
        frame_el = page.locator("iframe.frame")
        out["iframe_sandbox"] = frame_el.get_attribute("sandbox")
        inner = page.frame_locator("iframe.frame")
        inner.locator("h1").wait_for()
        out["report_h1"] = inner.locator("h1").inner_text()[:40]
        page.screenshot(path=str(shots / "5-report.png"))

        # verify and share view
        page.click("#btn-verify")
        page.wait_for_selector("#verify-chip.ok")
        out["verify_chip"] = page.locator("#verify-chip").inner_text()
        page.click("#tabs button[data-tab=lineage]")
        before = page.locator("#sources").inner_text()
        page.check("#share")
        after = page.locator("#sources").inner_text()
        out["share_changes_names"] = before != after and "source-" in after
        page.screenshot(path=str(shots / "6-share-view.png"))
        page.uncheck("#share")

        # layout at two widths
        for width in (1440, 900):
            page.set_viewport_size({"width": width, "height": 900})
            page.wait_for_timeout(250)
            out[f"overflow_{width}"] = page.evaluate(
                "document.documentElement.scrollWidth - document.documentElement.clientWidth"
            )
        page.set_viewport_size({"width": 900, "height": 900})
        page.screenshot(path=str(shots / "7-narrow.png"))
        browser.close()
    server.shutdown()
    out["console_errors"] = errors
    print(json.dumps(out, indent=2))
    ok = (
        not errors
        and out["runs_listed"]
        and out["inspector_has_root"]
        and int(out["lit_after_finding"]) > 1  # type: ignore[call-overload]
        and int(out["later_nodes_at_frame"]) > 0  # type: ignore[call-overload]
        and "Frame" in str(out["counter_after_scrub"])
        and out["verify_chip"] == "verified"
        and out["iframe_sandbox"] == "allow-scripts"
        and int(out["charts"]) >= 3  # type: ignore[call-overload]
        and out["share_changes_names"]
        and out["overflow_1440"] <= 0
        and out["overflow_900"] <= 0
    )  # type: ignore[operator]
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), Path(sys.argv[2] if len(sys.argv) > 2 else "shots")))
