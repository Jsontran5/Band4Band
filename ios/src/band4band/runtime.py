"""Launch the desktop API inside the app, without its desktop process manager."""
from http.client import HTTPConnection, HTTPException
import importlib.util
import os
from pathlib import Path
import socket
import sys
import threading
import time


def start(data_dir: Path):
    os.environ["APP_MODE"] = "demo"
    if "finance.api" in sys.modules:
        raise RuntimeError("The app must start in a fresh interpreter")

    # The API constructs its singleton at import time. Keep static assets and
    # schema in the read-only bundle, and move only the database to app storage.
    from finance import db
    db.DATABASE = data_dir / "data" / "finance.db"
    from finance.api import app

    # Uvicorn's CLI imports multiprocessing, unavailable on iOS. Load just
    # the server modules without executing its CLI-exporting package initializer.
    spec = importlib.util.find_spec("uvicorn")
    sys.modules["uvicorn"] = importlib.util.module_from_spec(spec)
    from uvicorn.config import Config
    sys.modules["uvicorn"].Config = Config
    from .preview import install
    install(app)
    return serve(app)


def serve(app):
    from uvicorn.config import Config
    from uvicorn.server import Server

    listener = socket.socket()
    if sys.platform == "ios":
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    from .preview import PORT
    listener.bind(("127.0.0.1", PORT if sys.platform == "ios" else 0))
    port = listener.getsockname()[1]
    server = Server(Config(app, host="127.0.0.1", port=port, loop="asyncio",
                           http="h11", ws="none", proxy_headers=False,
                           access_log=False, log_config=None))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            server.should_exit = True
            listener.close()
            raise RuntimeError("Local API failed to start")
        time.sleep(0.05)
    return f"http://127.0.0.1:{port}/", server, thread


def recover(url, server, thread):
    # Probe the actual listener. A running thread alone doesn't prove that
    # iOS kept its listening socket alive when the scene was suspended.
    for _ in range(3):
        if not thread.is_alive():
            break
        conn = HTTPConnection("127.0.0.1", server.config.port, timeout=1)
        try:
            conn.request("GET", "/api/app-lock/status")
            response = conn.getresponse()
            response.read()
            if response.status == 200:
                return url, server, thread
        except (OSError, HTTPException):
            pass
        finally:
            conn.close()
        time.sleep(0.2)

    server.should_exit = True
    thread.join(timeout=4)
    if thread.is_alive():
        raise RuntimeError("Previous API is still shutting down")
    # Reuse the same FastAPI instance, lock and SQLite location.
    return serve(server.config.app)
