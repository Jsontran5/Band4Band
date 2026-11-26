import json
import socket
import threading
from uuid import uuid4

import uvicorn

from .instance import INSTANCE_HEADER, STATE, instance_lock, open_existing

HOST = "127.0.0.1"


def main(*, state=STATE, app_factory=None):
    with instance_lock(state) as owner:
        if not owner:
            if not open_existing(state):
                print('Finance is already starting or stopping. Wait a moment and open it again.')
            return
        # Only the owner initializes the app and its startup maintenance.
        if app_factory is None:
            from .api import app
        else:
            app = app_factory()
        identity = uuid4().hex
        with socket.socket() as listener:
            listener.bind((HOST, 0))
            port = listener.getsockname()[1]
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


