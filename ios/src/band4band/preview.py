"""In-memory, demo-only preview of Vite output sent over Apple's USB tunnel."""
import base64
import binascii
import hmac
import json
from pathlib import Path
import re
import secrets

from fastapi import HTTPException, Request, Response
from starlette.staticfiles import StaticFiles

PORT = 38474
LIMIT = 8 * 1024 * 1024
TYPES = {"html": "text/html", "css": "text/css", "js": "text/javascript", "woff2": "font/woff2"}


def shell(html):
    return html.replace(b"<head>", b'<head><meta name="band4band-ios" content="demo">'
                        b'<script defer src="/ios-preview.js"></script>', 1)


class Preview(StaticFiles):
    def __init__(self, directory):
        super().__init__(directory=directory, html=True)
        self.token = secrets.token_urlsafe(32)
        self.code = None
        self.files = {}
        self.attempts = 0
        self.version = 0
        self.index = shell((Path(directory) / "index.html").read_bytes())

    async def get_response(self, path, scope):
        name = Path(path).as_posix()
        if name == "ios-preview.js":
            return Response(Path(__file__).with_name("preview.js").read_bytes(), media_type=TYPES["js"])
        if name in (".", "index.html"):
            return Response(self.files.get("index.html", self.index), media_type=TYPES["html"])
        if name in self.files:
            return Response(self.files[name], media_type=TYPES[name.rsplit(".", 1)[1]])
        return await super().get_response(path, scope)

    async def control(self, request: Request):
        # Only the native WebView gets this launch token in its URL fragment.
        if not hmac.compare_digest(request.headers.get("x-preview-token", "").encode(), self.token.encode()):
            raise HTTPException(403)
        action = request.query_params.get("action")
        if action == "start":
            if request.app.state.app_lock.enabled:
                raise HTTPException(409, "Use USB preview only in a demo without a PIN.")
            self.code = f"{secrets.randbelow(100_000_000):08d}"
            self.attempts = 0
        elif action == "stop":
            self.code = None
            self.files = {}
            self.version += 1
        return {"code": self.code, "version": self.version}

    async def publish(self, request: Request):
        code = self.code
        if not code or self.attempts >= 5:
            raise HTTPException(403)
        if not hmac.compare_digest(request.headers.get("x-preview-code", "").encode(), code.encode()):
            self.attempts += 1
            raise HTTPException(403)
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > LIMIT:
                raise HTTPException(413)
            raw.extend(chunk)
        try:
            payload = json.loads(raw)
            if not isinstance(payload, dict) or "index.html" not in payload:
                raise ValueError
            files = {}
            for name, value in payload.items():
                if name != "index.html" and not re.fullmatch(r"assets/[\w.-]+\.(?:js|css|woff2)", name):
                    raise ValueError
                files[name] = base64.b64decode(value, validate=True)
            files["index.html"] = shell(files["index.html"])
        except (ValueError, TypeError, binascii.Error):
            raise HTTPException(400, "Invalid frontend build") from None
        if code != self.code or not request.app.state.app_lock.allowed(request):
            raise HTTPException(403)
        self.files = files
        self.version += 1
        return {"version": self.version}


def install(app):
    # Keep the original FastAPI lock, host, origin and CSP middleware in front.
    mount = app.router.routes.pop()
    assert mount.name == "frontend" and isinstance(mount.app, StaticFiles)
    preview = Preview(mount.app.directory)
    app.post("/api/ios-preview/control")(preview.control)
    app.post("/api/ios-preview/publish")(preview.publish)
    app.mount("/", preview, name="frontend")
    app.state.preview = preview
