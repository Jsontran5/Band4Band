# iPhone demo development

The installed demo runs the packaged React UI and local Python API offline. Use only fictional data. The preview accepts JavaScript, so pair only with your own trusted PC and source tree.

## Preview saved UI edits

1. Connect one unlocked, trusted iPhone by USB to Windows. Keep the app in the foreground. This requires Apple Mobile Device Service, Node 22, Python 3.13 and a demo without a PIN.
2. In Overview, expand **Demo data · Local storage**. Tap **Start USB live reload**.
3. Run **ios/Live Reload.cmd** from the same checkout of `main` you are editing. Type the eight digits from the phone into that window.
4. Edit the frontend in this worktree. Vite rebuilds on save. The entire page reloads, so finish forms first. SQLite data stays on the device.
5. Press Ctrl+C in the terminal and tap **Stop live reload** on the phone. Force-quitting also discards all preview content. Unplugging alone leaves the last preview in memory.

To preview another trusted Band4Band checkout, pass its root folder as an argument to the launcher. Its node_modules must already exist. Its UI must work with the installed API.

The preview sends compiled HTML, JavaScript, CSS and fonts through the Windows USB service to the phone's loopback port 38474. It does not start a LAN listener. Never put secrets in frontend code. Preview is disabled by default and requires pairing on each new launch. After five bad codes, stop and restart preview.

A new IPA is still needed for permanent bundled changes, Python or native code. Use the same signing account and bundle identifier for updates. The free provisioning refresh is independent of live reload.

## Verification

Use a clean checkout with an activated Python 3.13 environment and Node 22.
The UI tests use disposable demo databases. Stage once per clean checkout so
the iOS tests run against the current Python code and web assets.

```sh
python -m pip install -r requirements-dev.txt playwright
python -m playwright install webkit
npm ci
npm run build
python -m unittest discover -s tests
python -I tests/check_platforms.py
python ios/stage.py
python -I ios/smoke.py
python -I tests/check_platforms.py --ios
```

On Windows with Edge installed, also run `python ios/check_charts.py` and
`python ios/check_preview.py`. The second check interrupts a preview and
compares a disposable copy of the desktop build byte for byte. Use
`--screenshots .venv/screens` with either platform check to inspect both
themes and widths. Real USB pairing still needs a device test.
