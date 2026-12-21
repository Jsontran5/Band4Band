"""Check the staged app in an isolated Python process, without a desktop server."""
from datetime import date
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

ios = Path(__file__).resolve().parent
sys.path[:0] = [str(ios / "src"), str(ios / "stage")]
from band4band.runtime import recover, start

with TemporaryDirectory() as folder:
    url, server, thread = start(Path(folder))

    def get(path):
        with urlopen(url + path, timeout=15) as response:
            return json.load(response)

    try:
        assert b'id="root"' in urlopen(url, timeout=10).read()
        assert get("api/app-config")["demo"]
        assert get("api/overview?month=" + date.today().strftime("%Y-%m"))["accounts"]
        new = "light" if get("api/appearance")["theme"] == "dark" else "dark"
        request = Request(url + "api/appearance", json.dumps({"theme": new}).encode(),
                          {"Content-Type": "application/json", "X-Finance-Request": "1"},
                          method="PUT")
        with urlopen(request, timeout=10) as response:
            assert response.status == 200
        assert get("api/appearance")["theme"] == new
        assert (Path(folder) / "data/demo/data/finance.db").exists()
        assert not (ios / "stage/data").exists()
        assert recover(url, server, thread)[1] is server
        server.should_exit = True
        thread.join(timeout=10)
        assert not thread.is_alive()
        url, server, thread = recover(url, server, thread)
        assert not get("api/app-lock/status")["locked"]
        assert get("api/appearance")["theme"] == new
        print("Listener recovery passed")
        print("Demo startup, static UI, accounts, preference write and isolation passed")
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        assert not thread.is_alive()
