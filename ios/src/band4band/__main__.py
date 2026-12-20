import asyncio
import os
import traceback

import toga

from band4band.runtime import start


class Band4Band(toga.App):
    def startup(self):
        self.main_window = toga.MainWindow(title=self.formal_name)
        self.main_window.content = toga.Label("Opening Band4Band demo…")
        self.main_window.show()

    async def on_running(self):
        try:
            url, self.server, self.thread = await asyncio.to_thread(start, self.paths.data)
            browser = toga.WebView()
            self.main_window.content = browser
            browser.url = url
            if os.getenv("B4B_SMOKE"):
                for _ in range(120):
                    await asyncio.sleep(0.5)
                    if await browser.evaluate_javascript(
                        "Boolean(document.querySelector('#root')?.innerText.includes('Net worth')"
                        " || document.querySelector('#root')?.innerText.includes('Net Worth'))"
                    ):
                        print("B4B_RENDER_OK", flush=True)
                        return
                raise RuntimeError("Overview did not render")
        except Exception as exc:
            traceback.print_exc()
            self.main_window.content = toga.Label(f"Demo startup failed ({type(exc).__name__})")


Band4Band().main_loop()
