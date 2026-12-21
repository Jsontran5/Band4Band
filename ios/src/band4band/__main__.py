import asyncio
import os
import traceback

import toga

from band4band.runtime import recover, start


class Band4Band(toga.App):
    def startup(self):
        # A plain iOS Window uses the status-bar-safe root without a navigation bar.
        self.main_window = toga.Window(title=self.formal_name)
        self.main_window.content = toga.Label("Opening Band4Band demo…")
        self.main_window.show()

    async def on_running(self):
        try:
            url, self.server, self.thread = await asyncio.to_thread(start, self.paths.data)
            browser = toga.WebView()
            self.main_window.content = browser
            self.browser = browser
            self.url = url
            self.recovering = False
            self.main_window.on_gain_focus = self.resume
            browser.url = url + "#preview=" + self.server.config.app.state.preview.token
            if os.getenv("B4B_SMOKE"):
                for _ in range(120):
                    await asyncio.sleep(0.5)
                    if await browser.evaluate_javascript(
                        "Boolean(document.querySelector('#net-worth-title') && "
                        "document.querySelector('.workspace-info')?.textContent.includes('Start USB live reload'))"
                    ):
                        print("B4B_RENDER_OK", flush=True)
                        return
                raise RuntimeError("Overview did not render")
        except Exception as exc:
            traceback.print_exc()
            self.main_window.content = toga.Label(f"Demo startup failed ({type(exc).__name__})")

    async def resume(self, window, **kwargs):
        if self.recovering:
            return
        self.recovering = True
        try:
            original = self.server
            self.url, self.server, self.thread = await asyncio.to_thread(
                recover, self.url, self.server, self.thread
            )
            if self.server is not original:
                self.browser.url = self.url + "#preview=" + self.server.config.app.state.preview.token
            else:
                await self.browser.evaluate_javascript(
                    "window.dispatchEvent(new Event('band4band-resumed'))"
                )
            if os.getenv("B4B_SMOKE"):
                await asyncio.sleep(2)
                if await self.browser.evaluate_javascript(
                    "Boolean(document.querySelector('#net-worth-title') && "
                    "!document.querySelector('.app-lock-screen'))"
                ):
                    print("B4B_RESUME_OK", flush=True)
        except Exception:
            traceback.print_exc()
        finally:
            self.recovering = False


Band4Band().main_loop()
