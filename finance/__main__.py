import json
import socket
import threading
from uuid import uuid4

import uvicorn

from .instance import INSTANCE_HEADER, STATE, instance_lock, open_existing

HOST = "127.0.0.1"
PORT = 38473


def main(*, state=STATE, app_factory=None, port=PORT):
    with instance_lock(state) as owner:
        if not owner:
            if not open_existing(state):
                print('Finance is already starting or stopping. Wait a moment and open it again.')
            return
        with socket.socket() as listener:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                listener.bind((HOST, port))
            except OSError:
                raise SystemExit(f'Finance could not open http://{HOST}:{port}. The port may be in use or reserved. Close the other app using it, then try again.') from None
            port = listener.getsockname()[1]
            # Claim the port before initializing data or startup maintenance.
            if app_factory is None:
                from .api import app
            else:
                app = app_factory()
            identity = uuid4().hex
            state.write_text(json.dumps({'port': port, 'identity': identity}), encoding='utf-8')
            try:
                print(f'Finance is starting at http://{HOST}:{port}')
                threading.Thread(target=open_existing, args=(state,), daemon=True).start()
                config = uvicorn.Config(app, host=HOST, port=port, access_log=False,
                                        proxy_headers=False, headers=[(INSTANCE_HEADER, identity)])
                uvicorn.Server(config).run(sockets=[listener])
            except KeyboardInterrupt:
                pass  # Ctrl+C is normal shutdown.
            finally:
                state.unlink(missing_ok=True)


if __name__ == "__main__":
    main()


