"""Exercise the real watch/build/publish path without requiring a phone."""
from pathlib import Path
import shutil
import socket
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

import live

ios = Path(__file__).resolve().parent
sys.path[:0] = [str(ios / "src"), str(ios / "stage")]
from band4band.runtime import start

with TemporaryDirectory(dir=ios.parent) as tmp, sync_playwright() as pw:
    root = Path(tmp)
    shutil.copytree(ios.parent / "frontend", root / "frontend")
    shutil.copyfile(ios.parent / "index.html", root / "index.html")
    url, server, thread = start(root)
    preview = server.config.app.state.preview
    port = urlsplit(url).port
    browser = pw.chromium.launch(channel="msedge", headless=True)
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.on("pageerror", lambda error: print("Browser error", error))
    page.set_default_timeout(10000)
    dist = root / "dist"
    shutil.copytree(ios.parent / "dist", dist)

    def snapshot():
        return {path: (path.stat().st_mtime_ns, path.read_bytes())
                for path in dist.rglob("*") if path.is_file()}

    original = snapshot()
    assert any(path.suffix == ".js" and content for path, (_, content) in original.items())

    def deliver(code, data):
        return live.send(socket.create_connection(("127.0.0.1", port)), data, code)

    def build(watch):
        for line in watch.stdout:
            if line.startswith(b"{"):
                return line
        raise RuntimeError("Build failed")

    def verify_preview(watch):
        page.goto(url + "#preview=" + preview.token)
        page.locator(".workspace-info summary").click()
        page.get_by_text("Start USB live reload").click()
        page.get_by_text("Stop live reload").wait_for()
        code = preview.code

        data = build(watch)
        for wrong, body, status in [("invalid", b"{}", "403"), (code, b'{"index.html":"","../bad":""}', "400")]:
            try:
                deliver(wrong, body)
                raise AssertionError("Invalid build accepted")
            except RuntimeError as exc:
                assert status in str(exc)
        assert preview.version == 0
        with page.expect_event("load"):
            assert deliver(code, data) == 1
        page.locator(".workspace-info summary").wait_for()
        with (root / "frontend/main.tsx").open("a") as f:
            f.write("\ndocument.documentElement.style.setProperty('--preview-test','1')\n")
        with page.expect_event("load"):
            assert deliver(code, build(watch)) == 2
        page.wait_for_function("document.documentElement.style.getPropertyValue('--preview-test') === '1'")
        page.locator(".workspace-info summary").click()
        with page.expect_event("load"):
            page.get_by_text("Stop live reload").click()
        page.locator(".workspace-info summary").wait_for()
        assert not page.evaluate("document.documentElement.style.getPropertyValue('--preview-test')")
        assert not preview.files and not preview.code

    try:
        with live.watch_preview(root) as watch:
            verify_preview(watch)
        assert snapshot() == original
        # Reproduce an abrupt stop just after Rollup emits the preview.
        with live.watch_preview(root) as watch:
            build(watch)
        assert snapshot() == original
        print("Preview pairing, validation, automatic rebuild, reload, rollback and dist isolation passed")
    finally:
        browser.close()
        server.should_exit = True
        thread.join(timeout=10)
