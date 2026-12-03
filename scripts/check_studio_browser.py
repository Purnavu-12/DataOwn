"""Start the Studio on a workspace, drive every control in a real browser, assert, screenshot.

Usage: uv run --with playwright python scripts/check_studio_browser.py <workspace> [shots dir]

<workspace> must contain Report-DataOwn/ (see scripts/make_demo.py). Uses the installed
Microsoft Edge or Chrome. Exit code 0 only when every check passes and the console
stayed free of errors (including Content-Security-Policy violations).
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from typing import Any

from dataown.interfaces.studio.server import create_server, launch_url


def main(workspace: Path, shots: Path) -> int:
    from playwright.sync_api import sync_playwright

    shots.mkdir(parents=True, exist_ok=True)
    server, state = create_server([workspace])
    threading.Thread(target=server.serve_forever, daemon=True).start()
    out: dict[str, Any] = {}
    errors: list[str] = []
    checks: dict[str, bool] = {}

    def check(name: str, ok: bool) -> None:
        checks[name] = bool(ok)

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
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, color_scheme="light")
        ctx.grant_permissions(["clipboard-read", "clipboard-write"])
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(launch_url(state))
        page.wait_for_selector("#app[data-ready='1']")
        page.wait_for_selector("#world .card")
        page.wait_for_timeout(350)
        page.screenshot(path=str(shots / "01-overview.png"))
        cards = page.locator("#world .card").count()
        check("cards drawn", cards >= 10)
        check("edges drawn", page.locator("#world .edge").count() >= 8)
        check("left lineage groups", page.locator("#left-body .grp-h").count() == 5)
        check("run overview has figures", page.locator("#right-body .figs div").count() == 6)
        out["cards"] = cards

        # select a card on the canvas
        page.locator("#world .card.st-fact").first.click()
        page.wait_for_timeout(150)
        check("card selected", page.locator("#world .card.sel").count() == 1)
        check("ancestors lit", page.locator("#world .card.on").count() >= 2)
        check("descendants marked", page.locator("#world .card.down").count() >= 1)
        check("selection toolbar", page.locator("#seltool").is_visible())
        hero = page.locator("#right-body .hero").inner_text().lower()
        check("details hero", "table" in hero or "document" in hero)
        check(
            "readable first zoom", int(page.locator("#btn-zoom").inner_text().rstrip("%\n ")) >= 70
        )
        page.screenshot(path=str(shots / "02-selected-card.png"))
        page.click("#right-body [data-tab=lineage]")
        check("lineage tab lists rests-on", page.locator("#right-body .trail li").count() >= 1)
        page.screenshot(path=str(shots / "03-lineage-tab.png"))

        # notes round trip
        page.click("#right-body [data-tab=notes]")
        page.fill("#note-text", "Checked against the ledger export.")
        page.click("#note-save")
        page.wait_for_selector("#right-body .notes li")
        check(
            "note saved and shown",
            "ledger export" in page.locator("#right-body .notes").inner_text(),
        )

        # findings in the left panel
        page.click("#strip [data-left=findings]")
        page.click("#left-tools [data-min='2']")
        warn_items = page.locator("#left-body .item.f").count()
        check("warning filter", warn_items >= 1)
        page.locator("#left-body .item.f").first.click()
        page.wait_for_timeout(400)
        check("finding traced", page.locator("#world .card.on").count() >= 2)
        check(
            "finding details",
            "warning" in page.locator("#right-body .hero .k").inner_text().lower(),
        )
        page.screenshot(path=str(shots / "04-finding.png"))

        # search
        page.keyboard.press("Escape")
        page.keyboard.press("/")
        page.keyboard.type("orders")
        page.wait_for_timeout(150)
        check("search matches cards", page.locator("#world .card.match").count() >= 1)
        page.click("#strip [data-left=graph]")
        check("search filters library", page.locator("#left-body .item").count() >= 1)
        page.fill("#search", "")
        page.dispatch_event("#search", "input")

        # zoom, fit, lock
        page.click("#viewport", position={"x": 30, "y": 300})
        before = page.locator("#btn-zoom").inner_text()
        page.keyboard.press("+")
        page.wait_for_timeout(350)
        check("zoom in", page.locator("#btn-zoom").inner_text() != before)
        page.click("#btn-zoom")
        page.click("#pop-zoom [data-zoom='100']")
        page.wait_for_timeout(350)
        check("zoom menu 100%", page.locator("#btn-zoom").inner_text().startswith("100%"))
        page.click("#btn-fit")
        page.click("#btn-lock")
        check("lock", page.locator("#viewport.locked").count() == 1)
        page.click("#btn-lock")

        # run log / timeline
        page.click("#btn-logs")
        page.wait_for_selector("#drawer .clip")
        clip = page.locator("#drawer .clip[data-i='5']").bounding_box()
        page.mouse.click(clip["x"] + clip["width"] / 2, clip["y"] + clip["height"] / 2)
        check("scrub to frame 6", "Frame 6" in page.locator("#t-count").inner_text())
        check("later nodes hidden", page.locator("#world .card.later").count() >= 1)
        page.keyboard.press("ArrowRight")
        check("keyboard step", "Frame 7" in page.locator("#t-count").inner_text())
        page.screenshot(path=str(shots / "05-run-log.png"))
        page.click("#t-play")
        page.wait_for_timeout(1000)
        page.click("#t-play")
        page.click("#t-live")
        check("back to finished run", "Finished" in page.locator("#t-count").inner_text())
        page.click("#btn-logs")
        page.wait_for_timeout(350)  # the toolbar slides back down over 0.2 s

        # data view
        page.click("#seg [data-center=data]")
        page.wait_for_selector("#dataview figure.chart")
        check("charts in data view", page.locator("#dataview figure.chart").count() >= 3)
        bar = page.locator("#bottombar").bounding_box()
        check("toolbar stays at the bottom", bar is not None and bar["y"] + bar["height"] >= 860)
        page.screenshot(path=str(shots / "06-data.png"))

        # report view
        page.click("#seg [data-center=report]")
        frame = page.frame_locator("#reportview iframe")
        frame.locator("h1").wait_for()
        check(
            "report sandboxed",
            page.locator("#reportview iframe").get_attribute("sandbox") == "allow-scripts",
        )
        page.screenshot(path=str(shots / "07-report.png"))
        page.click("#seg [data-center=canvas]")

        # validate + export
        page.click("#btn-validate")
        page.wait_for_selector("#btn-validate.validate-ok")
        check("validate", "Verified" in page.locator("#btn-validate").inner_text())
        page.click("#btn-export")
        check("export menu", page.locator("#pop-export a").count() >= 5)
        with page.expect_download() as dl:
            page.click("#pop-export a[href$='REPORT.md']")
        check("download REPORT.md", dl.value.suggested_filename.endswith("REPORT.md"))
        page.screenshot(path=str(shots / "08-export.png"))
        page.keyboard.press("Escape")

        # share view, history, runs
        page.click("#btn-share")
        page.click("#strip [data-left=sources]")
        check("share view aliases", "source-" in page.locator("#left-body").inner_text())
        page.click("#btn-share")
        page.click("#btn-back")
        check("history back", page.locator("#btn-fwd").is_enabled())
        page.click("#crumb-run")
        check("runs list", page.locator("#left-body .item.run").count() >= 1)

        # dark theme
        page.keyboard.press("Escape")
        page.click("#btn-theme")
        check("dark theme", page.evaluate("document.documentElement.dataset.theme") == "dark")
        page.click("#strip [data-left=graph]")
        page.locator("#world .card.st-batch").first.click()
        page.wait_for_timeout(200)
        page.screenshot(path=str(shots / "09-dark.png"))
        page.click("#btn-theme")

        # help dialog
        page.keyboard.press("?")
        check("help dialog", page.locator("#dlg-help[open]").count() == 1)
        page.keyboard.press("Escape")

        for width in (1440, 1180, 960):
            page.set_viewport_size({"width": width, "height": 860})
            page.wait_for_timeout(250)
            ov = page.evaluate(
                "document.documentElement.scrollWidth - document.documentElement.clientWidth"
            )
            check(f"no overflow at {width}", ov <= 0)
        page.screenshot(path=str(shots / "10-narrow.png"))
        browser.close()
    server.shutdown()
    out["checks"] = checks
    out["console_errors"] = errors
    print(json.dumps(out, indent=2))
    ok = all(checks.values()) and not errors
    print("PASS" if ok else "FAIL: " + ", ".join(k for k, v in checks.items() if not v))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), Path(sys.argv[2] if len(sys.argv) > 2 else "shots")))
