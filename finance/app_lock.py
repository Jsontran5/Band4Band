"""Optional local app access gate. Does not encrypt financial files."""
from contextlib import suppress
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
from tempfile import NamedTemporaryFile
import threading
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool


def pin_value(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{6,12}', value):
        raise HTTPException(422, 'Use a PIN with 6–12 digits.')
    return value


class AppLock:
    def __init__(self, database):
        self.path = database.with_suffix('.pin-lock.json')
        self.cookie = 'finance_unlock_' + hashlib.sha256(str(database.resolve()).encode()).hexdigest()[:12]
        self.guard = threading.RLock()
        self.sessions = set()
        self.failures = 0
        self.retry_at = 0
        self.broken = False
        try:
            value = json.loads(self.path.read_text(encoding='utf-8'))
            if value.get('version') != 1 or len(bytes.fromhex(value['salt'])) != 16 or len(bytes.fromhex(value['hash'])) != 32:
                raise ValueError('Invalid lock configuration')
            self.config = value
        except FileNotFoundError:
            self.config = None
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.config = None
            self.broken = True  # Never expose data because a lock file is damaged.

    @property
    def enabled(self):
        return self.broken or self.config is not None

    def allowed(self, request):
        with self.guard:
            return not self.enabled or request.cookies.get(self.cookie) in self.sessions

    def status(self, request):
        with self.guard:
            return {'enabled': self.enabled, 'locked': not self.allowed(request),
                    'unavailable': self.broken, 'retry_after': max(0, int(self.retry_at-time.monotonic()+.999))}

    @staticmethod
    def digest(pin, salt):
        return hashlib.scrypt(pin.encode('ascii'), salt=salt, n=16384, r=8, p=1, dklen=32).hex()

    def verify(self, pin):
        if self.broken:
            raise HTTPException(503, 'App lock settings cannot be read. Use the local PIN reset command after stopping the app.')
        remaining = self.retry_at-time.monotonic()
        if remaining > 0:
            raise HTTPException(429, 'Too many attempts. Try again shortly.', headers={'Retry-After': str(int(remaining)+1)})
        valid = self.config and hmac.compare_digest(self.digest(pin, bytes.fromhex(self.config['salt'])), self.config['hash'])
        if not valid:
            self.failures += 1
            if self.failures >= 5:
                self.retry_at = time.monotonic()+min(300, 30*2**min(self.failures-5, 4))
            raise HTTPException(401, 'Incorrect PIN.')
        self.failures = 0
        self.retry_at = 0

    def session_response(self):
        token = secrets.token_urlsafe(32)
        self.sessions.add(token)
        response = JSONResponse({'enabled': True, 'locked': False, 'unavailable': False, 'retry_after': 0})
        # Loopback HTTP; the cookie is not readable by frontend scripts and has
        # no persistent expiration. Server restart discards every session.
        response.set_cookie(self.cookie, token, httponly=True, samesite='strict', path='/api')
        return response

    def unlock(self, pin):
        with self.guard:
            if not self.enabled:
                raise HTTPException(409, 'PIN lock is not enabled.')
            self.verify(pin)
            return self.session_response()

    def lock(self):
        with self.guard:
            self.sessions.clear()
            response = JSONResponse({'enabled': self.enabled, 'locked': self.enabled,
                                     'unavailable': self.broken, 'retry_after': 0})
            response.delete_cookie(self.cookie, path='/api', httponly=True, samesite='strict')
            return response

    def configure(self, request, pin, confirmation, current):
        with self.guard:
            if self.enabled:
                if not self.allowed(request):
                    raise HTTPException(401, 'Unlock the app first.')
                self.verify(pin_value(current))
            if pin != confirmation:
                raise HTTPException(422, 'The new PINs do not match.')
            salt = secrets.token_bytes(16)
            config = {'version': 1, 'salt': salt.hex(), 'hash': self.digest(pin, salt)}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.path.parent, delete=False) as handle:
                    temporary = Path(handle.name)
                    os.chmod(temporary, 0o600)
                    json.dump(config, handle)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, self.path)
            except OSError:
                raise HTTPException(503, 'Could not save the PIN. Your previous lock settings are unchanged.') from None
            finally:
                if temporary:
                    with suppress(FileNotFoundError):
                        temporary.unlink()
            self.config = config
            self.sessions.clear()
            return self.session_response()

    def disable(self, request, current):
        with self.guard:
            if not self.enabled or not self.allowed(request):
                raise HTTPException(401, 'Unlock the app first.')
            self.verify(current)
            try:
                self.path.unlink()
            except OSError:
                raise HTTPException(503, 'Could not remove the PIN. Lock remains enabled.') from None
            self.config = None
            return self.lock()


def lock_router(lock):
    router = APIRouter(prefix='/api/app-lock')

    async def body(request):
        # Do not echo validation inputs (PINs) in error responses.
        try:
            raw = await request.body()
            value = json.loads(raw) if len(raw) <= 2048 else None
        except (ValueError, UnicodeError):
            value = None
        if not isinstance(value, dict):
            raise HTTPException(422, 'Check the PIN fields and try again.')
        return value

    @router.get('/status')
    def status(request: Request):
        return lock.status(request)

    @router.post('/unlock')
    async def unlock(request: Request):
        data = await body(request)
        return await run_in_threadpool(lock.unlock, pin_value(data.get('pin')))

    @router.post('/lock')
    def lock_now():
        return lock.lock()

    @router.post('/configure')
    async def configure(request: Request):
        data = await body(request)
        return await run_in_threadpool(lock.configure, request, pin_value(data.get('pin')),
                                      pin_value(data.get('confirmation')), data.get('current_pin'))

    @router.post('/disable')
    async def disable(request: Request):
        data = await body(request)
        return await run_in_threadpool(lock.disable, request, pin_value(data.get('current_pin')))

    return router


def main():
    import argparse
    from .db import DATABASE
    from .instance import instance_lock
    parser = argparse.ArgumentParser(description='Reset the local app PIN without changing financial data.')
    parser.add_argument('action', choices=['reset'])
    parser.parse_args()
    with instance_lock() as owner:
        if not owner:
            parser.exit(1, 'Stop Finance before resetting the PIN.\n')
        from .app_config import active_database
        active_database(DATABASE).with_suffix('.pin-lock.json').unlink(missing_ok=True)
    print('Local app PIN removed. Financial data is unchanged. Start Finance to set a new PIN.')


if __name__ == '__main__':
    main()
