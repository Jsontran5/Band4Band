"""Per-checkout process ownership and authenticated loopback discovery."""
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
import json
import os
import re
import time
import webbrowser

from .db import ROOT

STATE = ROOT / 'data' / 'running-app.json'
INSTANCE_HEADER = 'X-Finance-Instance'


@contextmanager
def instance_lock(state=STATE):
    state.parent.mkdir(parents=True, exist_ok=True)
    with state.with_suffix('.lock').open('a+b') as handle:
        if handle.seek(0, 2) == 0:
            handle.write(b'\0')
            handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def running_url(state=STATE):
    connection = None
    try:
        if state.stat().st_size > 1024:
            return None
        saved = json.loads(state.read_text(encoding='utf-8'))
        port, identity = saved['port'], saved['identity']
        if type(port) is not int or not 1 <= port <= 65535 or not isinstance(identity, str) or not re.fullmatch('[a-f0-9]{32}', identity):
            return None
        # Direct loopback request: no proxy, supplied hostname or redirects.
        connection = HTTPConnection('127.0.0.1', port, timeout=.5)
        connection.request('GET', '/')
        response = connection.getresponse()
        if response.status == 200 and response.getheader(INSTANCE_HEADER) == identity:
            return f'http://127.0.0.1:{port}/'
    except (OSError, ValueError, KeyError, TypeError, HTTPException):
        pass
    finally:
        if connection:
            connection.close()
    return None


def open_existing(state=STATE, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        url = running_url(state)
        if url:
            webbrowser.open(url)
            return True
        time.sleep(.1)
    return False
