"""Exercise the built desktop or staged iOS UI against a disposable demo database."""
import argparse
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ios/src"))
from band4band.runtime import serve, start


def accounts(route):
    response = route.fetch()
    data = response.json()
    rows = data.get("accounts", []) if isinstance(data, dict) else []
    if rows and "include_in_net_worth" in rows[0]:
        sample = next(row for row in rows if row["include_in_net_worth"])
        rows.extend(dict(sample, id=9000+i, name=f"Long example savings account {i}") for i in range(25))
    route.fulfill(response=response, json=data)


def check_width(page, width, state):
    # Portaled pickers can be visible before WebKit finishes positioning them.
    layout = page.evaluate("""async () => {
        await document.fonts.ready
        const root = document.documentElement
        const deadline = performance.now() + 2000
        let stable = 0
        do {
            await new Promise(requestAnimationFrame)
            stable = root.scrollWidth <= innerWidth ? stable + 1 : 0
            if (stable >= 3) return null
        } while (performance.now() < deadline)
        const outside = [...document.querySelectorAll('body *')]
            .filter(el => el.getBoundingClientRect().right > innerWidth)
            .slice(0, 10).map(el => [el.tagName, el.getAttribute('class'), el.getBoundingClientRect().right])
        return {theme: root.dataset.theme, innerWidth, scrollWidth: root.scrollWidth, outside}
    }""")
    assert layout is None, (width, state, layout)


def check(page, url, mobile, width, output):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/api/**?month=*", accounts)
    page.goto(url)
    picker = page.locator(".account-picker-trigger")
    expect(picker).to_be_visible()
    expect(picker).to_contain_text("31")
    expect(page.locator('meta[name="band4band-ios"]')).to_have_count(int(mobile))
    if not mobile:
        assert page.request.get(url + "ios-preview.js").status == 404
        assert page.request.post(url + "api/ios-preview/control", headers={"X-Finance-Request": "1"},
                                 data={"action": "start"}).status in (404, 405)

    status = "**/api/app-lock/status"
    if mobile:
        attempts = []

        def resume(route):
            attempts.append(route.request.method)
            if len(attempts) < 3:
                route.abort()
            else:
                route.continue_()

        page.route(status, resume)
        page.evaluate("window.dispatchEvent(new Event('band4band-resumed'))")
        expect(page.locator(".app-lock-screen")).to_be_visible()
        expect(picker).to_be_visible()
        assert attempts == ["GET"] * 3
        page.unroute(status, resume)

    page.route(status, lambda route: route.fulfill(json={
        "enabled": True, "locked": True, "unavailable": False, "retry_after": 0}))
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator(".app-lock-screen")).to_be_visible()
    expect(picker).to_have_count(0)
    page.unroute(status)
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(picker).to_be_visible()

    initial = page.locator("html").get_attribute("data-theme")
    for theme in range(2):
        if theme:
            page.locator(".theme-toggle").first.click()
            expect(page.locator("html")).to_have_attribute("data-theme", "dark" if initial == "light" else "light")
        details = page.locator(".workspace-info")
        for state in ("expanded", "collapsed", "accounts"):
            if state == "accounts":
                picker.click()
                expect(page.locator(".account-options").get_by_text("Long example savings account 24")).to_be_visible()
            elif details.evaluate("e => e.open") != (state == "expanded"):
                details.locator("summary").click()
            expect(page.get_by_text("Start USB live reload")).to_have_count(int(mobile))
            check_width(page, width, state)
            if output:
                page.wait_for_timeout(350)
                page.screenshot(path=output / f"{width}-{theme}-{state}.png")
        page.keyboard.press("Escape")
    point = page.locator(".chart-point").first
    point.press("Enter")
    expect(page.locator(".chart-readout")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".chart-readout")).to_have_count(0)
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ios", action="store_true")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        if args.ios:
            sys.path.insert(0, str(ROOT / "ios/stage"))
            url, server, thread = start(Path(folder))
            url += "#preview=" + server.config.app.state.preview.token
        else:
            sys.path.insert(0, str(ROOT))
            os.environ["APP_MODE"] = "demo"
            from finance import db
            db.DATABASE = Path(folder) / "data/finance.db"
            from finance.api import app
            url, server, thread = serve(app)
        try:
            browser = pw.webkit.launch() if args.ios or sys.platform == "darwin" else pw.chromium.launch(channel="msedge")
            for width in (1440, 390):
                page = browser.new_page(viewport={"width": width, "height": 844})
                page.set_default_timeout(6000)
                check(page, url, args.ios, width, args.screenshots)
                page.close()
            browser.close()
            print("Render, platform isolation, lock, long accounts and keyboard checks passed")
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
