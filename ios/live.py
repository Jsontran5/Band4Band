"""Send Vite builds through Apple Mobile Device Service. No LAN server."""
from contextlib import contextmanager
from http.client import HTTPConnection
import json
from pathlib import Path
import plistlib
import socket
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

IOS = Path(__file__).resolve().parent
PORT = 38474


def mux(message, **fields):
    sock = socket.create_connection(("127.0.0.1", 27015), timeout=8)
    try:
        payload = plistlib.dumps(dict(MessageType=message, ProgName="Band4Band",
                                      ClientVersionString="Band4Band 1", kLibUSBMuxVersion=3, **fields))
        sock.sendall(struct.pack("<4I", len(payload) + 16, 1, 8, 1) + payload)
        with sock.makefile("rb") as stream:
            length, version, kind, tag = struct.unpack("<4I", stream.read(16))
            if not 16 < length < 1024 * 1024 or (version, kind, tag) != (1, 8, 1):
                raise RuntimeError("Unexpected Apple Mobile Device Service response")
            return sock, plistlib.loads(stream.read(length - 16))
    except BaseException:
        sock.close()
        raise


def connect():
    sock, response = mux("ListDevices")
    sock.close()
    devices = [d for d in response["DeviceList"] if d["Properties"]["ConnectionType"] == "USB"]
    if len(devices) != 1:
        raise RuntimeError("Connect exactly one unlocked iPhone by USB and trust this computer.")
    sock, result = mux("Connect", DeviceID=devices[0]["DeviceID"], PortNumber=socket.htons(PORT))
    if result.get("Number") != 0:
        sock.close()
        raise RuntimeError("Open the updated Band4Band demo on the connected iPhone.")
    return sock


def send(sock, data, code):
    client = HTTPConnection("127.0.0.1", PORT, timeout=8)
    client.sock = sock
    try:
        client.request("POST", "/api/ios-preview/publish", data,
                       {"X-Preview-Code": code, "X-Finance-Request": "1",
                        "Content-Type": "application/json", "Connection": "close"})
        response = client.getresponse()
        body = response.read()
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}. Unlock the demo, stop and restart live reload, then pair again.")
        return json.loads(body)["version"]
    finally:
        client.close()


def main():
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else IOS.parent
    if not (root / "frontend/main.tsx").is_file():
        raise SystemExit("Expected a Band4Band source folder")
    print(f"Watching {root}")
    code = input("On the phone expand Demo data, start USB live reload and enter its 8 digits here: ").strip()
    if not (code.isascii() and code.isdigit() and len(code) == 8):
        raise SystemExit("Expected eight digits.")
    with watch_preview(root) as process:
        for line in process.stdout:
            if not line.startswith(b"{"):
                continue
            while True:
                try:
                    version = send(connect(), line, code)
                    print(f"Preview {version} delivered. Save UI changes to refresh. Ctrl+C to stop.")
                    break
                except (OSError, RuntimeError) as exc:
                    print(exc)
                    code = input("Press Enter to retry, or enter the new pairing code: ").strip() or code
        raise SystemExit("Watcher exited. Check the Vite output above.")


@contextmanager
def watch_preview(root):
    # Rollup watch can write even with Vite write=False. Never target the app's dist.
    with TemporaryDirectory(prefix="band4band-preview-") as output:
        command = ["node", str(IOS / "watch.mjs"), str(root), output]
        process = subprocess.Popen(command, stdout=subprocess.PIPE)
        try:
            yield process
        finally:
            process.terminate()
            process.wait()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
