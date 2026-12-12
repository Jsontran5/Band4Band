from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
import json
import os
import socket
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from unittest import TestCase
from unittest.mock import Mock, patch
from types import SimpleNamespace

from finance import instance, windows_protocol
from finance.__main__ import main


class LauncherTests(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.state = self.root / 'running-app.json'
        original_path = list(sys.path)
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), original_path))

    def test_uri_rejects_parameters_paths_quotes_and_other_actions(self):
        for uri in ['personalfinance://open?cmd=bad', 'personalfinance://delete',
                    'personalfinance://open/../', 'personalfinance://open#bad',
                    'https://open', 'personalfinance://open" & anything',
                    'personalfinance://open\n', 'personalfinance://open/%20']:
            with self.subTest(uri=uri), patch.object(windows_protocol.subprocess, 'Popen') as spawn:
                with self.assertRaises(ValueError):
                    windows_protocol.activate(uri)
                spawn.assert_not_called()

    def test_registry_roundtrip_and_foreign_registration_are_safe(self):
        entries = {}
        @contextmanager
        def opened(hive, path):
            self.assertEqual(hive, 'current-user')
            if path not in entries:
                raise FileNotFoundError()
            yield path
        @contextmanager
        def created(hive, path):
            self.assertEqual(hive, 'current-user')
            current = windows_protocol.KEY
            entries.setdefault(current, {})
            for part in path[len(current):].strip('\\').split('\\'):
                if part:
                    current += '\\' + part
                    entries.setdefault(current, {})
            yield path
        def queried(path, name):
            if name not in entries[path]:
                raise FileNotFoundError()
            return entries[path][name], 1
        registry = SimpleNamespace(HKEY_CURRENT_USER='current-user', REG_SZ=1,
            OpenKey=opened, CreateKey=created, QueryValueEx=queried,
            SetValueEx=lambda path, name, reserved, kind, value: entries[path].update({name: value}),
            DeleteKey=lambda hive, path: entries.pop(path))
        with patch.dict(sys.modules, {'winreg': registry}), patch.object(windows_protocol, 'command', return_value='quoted executable'), patch('sys.stdout', new_callable=StringIO):
            windows_protocol.install()
            self.assertEqual(entries[windows_protocol.KEY]['URL Protocol'], '')
            self.assertEqual(entries[windows_protocol.KEY + r'\shell\open\command'][''], 'quoted executable')
            windows_protocol.uninstall()
            self.assertFalse(entries)
            entries[windows_protocol.KEY] = {'': 'other program'}
            with self.assertRaises(RuntimeError):
                windows_protocol.install()
            self.assertEqual(entries[windows_protocol.KEY], {'': 'other program'})

    def test_valid_handler_uses_fixed_argv_no_shell_and_reopens_existing(self):
        python = self.root / '.venv/Scripts/python.exe'
        python.parent.mkdir(parents=True)
        python.touch()
        (self.root / 'dist').mkdir()
        (self.root / 'dist/index.html').touch()
        with patch.object(windows_protocol, 'ROOT', self.root), patch('finance.instance.running_url', return_value=None), patch.object(windows_protocol.subprocess, 'Popen') as spawn, patch.object(subprocess, 'CREATE_NEW_CONSOLE', 16, create=True):
            windows_protocol.activate('personalfinance://open')
            args, kwargs = spawn.call_args
            self.assertEqual(args[0], [str(python), '-m', 'finance'])
            self.assertFalse(kwargs['shell'])
            self.assertEqual(kwargs['cwd'], self.root)
        with patch.object(windows_protocol, 'ROOT', self.root), patch('finance.instance.running_url', return_value='http://127.0.0.1:12345/'), patch('webbrowser.open') as browser, patch.object(windows_protocol.subprocess, 'Popen') as spawn:
            windows_protocol.activate('PERSONALFINANCE://OPEN/')
            browser.assert_called_once_with('http://127.0.0.1:12345/')
            spawn.assert_not_called()

    def test_instance_discovery_requires_matching_header_and_never_redirects(self):
        identity = 'a' * 32
        class Handler(BaseHTTPRequestHandler):
            status = 200
            marker = identity
            def do_GET(self):
                self.send_response(self.status)
                self.send_header(instance.INSTANCE_HEADER, self.marker)
                self.send_header('Location', 'https://example.invalid/')
                self.end_headers()
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            self.state.write_text(json.dumps({'port': server.server_port, 'identity': identity}))
            url = f'http://127.0.0.1:{server.server_port}/'
            self.assertEqual(instance.running_url(self.state), url)
            Handler.marker = 'b' * 32
            self.assertIsNone(instance.running_url(self.state))
            Handler.marker = identity
            Handler.status = 302
            self.assertIsNone(instance.running_url(self.state))
            self.state.write_text(json.dumps({'port': True, 'identity': identity}))
            self.assertIsNone(instance.running_url(self.state))
            self.state.write_text('[]')
            self.assertIsNone(instance.running_url(self.state))
            self.state.write_text('x' * 1025)
            self.assertIsNone(instance.running_url(self.state))
        finally:
            server.shutdown()
            server.server_close()
            worker.join()

    def test_lifetime_lock_contends_between_processes_and_recovers(self):
        script = 'from pathlib import Path; from finance.instance import instance_lock; import sys\nwith instance_lock(Path(sys.argv[1])) as owner: print(int(owner))'
        with instance.instance_lock(self.state) as first:
            self.assertTrue(first)
            result = subprocess.check_output([sys.executable, '-c', script, str(self.state)], text=True)
            self.assertEqual(result.strip(), '0')
        with instance.instance_lock(self.state) as second:
            self.assertTrue(second)

    def test_second_launch_does_not_initialize_app(self):
        @contextmanager
        def occupied(*args):
            yield False
        factory = Mock()
        with patch('finance.__main__.instance_lock', occupied), patch('finance.__main__.open_existing', return_value=True) as browser:
            main(state=self.state, app_factory=factory)
            factory.assert_not_called()
            browser.assert_called_once_with(self.state)

    def test_default_port_is_fixed_and_bound_only_to_loopback(self):
        from finance.__main__ import PORT
        listener=Mock()
        listener.getsockname.return_value=('127.0.0.1',PORT)
        with patch('finance.__main__.socket.socket') as sockets, patch('finance.__main__.uvicorn.Server') as server, patch('finance.__main__.threading.Thread'), patch('sys.stdout',new_callable=StringIO):
            sockets.return_value.__enter__.return_value=listener
            server.return_value.run.side_effect=KeyboardInterrupt
            main(state=self.state,app_factory=Mock())
            listener.bind.assert_called_once_with(('127.0.0.1',38473))
            self.assertEqual(server.call_args.args[0].port,38473)
        self.assertFalse(self.state.exists())

    def test_occupied_port_does_not_start_app_or_open_other_service(self):
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1',0))
            occupied.listen()
            port=occupied.getsockname()[1]
            factory=Mock()
            with patch('finance.__main__.open_existing') as browser, patch('finance.__main__.uvicorn.Server') as server:
                with self.assertRaisesRegex(SystemExit,'port may be in use or reserved'):
                    main(state=self.state,app_factory=factory,port=port)
                factory.assert_not_called()
                server.assert_not_called()
                browser.assert_not_called()
            self.assertFalse(self.state.exists())

    def test_owner_publishes_instance_identity_and_cleans_up(self):
        app = Mock()
        with patch('finance.__main__.uvicorn.Server') as server, patch('finance.__main__.threading.Thread') as thread, patch('sys.stdout', new_callable=StringIO):
            def run(**kwargs):
                saved = json.loads(self.state.read_text())
                self.assertGreater(saved['port'], 0)
                self.assertEqual(len(saved['identity']), 32)
                config = server.call_args.args[0]
                self.assertIn((instance.INSTANCE_HEADER, saved['identity']), config.headers)
                raise KeyboardInterrupt
            server.return_value.run.side_effect = run
            main(state=self.state, app_factory=lambda: app, port=0)
            thread.return_value.start.assert_called_once()
        self.assertFalse(self.state.exists())

    def test_real_loopback_server_reopens_instead_of_second_startup(self):
        script = '''from contextlib import asynccontextmanager
from pathlib import Path
import sys
from unittest.mock import patch
from fastapi import FastAPI
from finance.__main__ import main
marker=Path(sys.argv[2])
@asynccontextmanager
async def lifespan(app):
    marker.write_text(marker.read_text()+'startup\\n' if marker.exists() else 'startup\\n')
    yield
app=FastAPI(lifespan=lifespan)
@app.get('/')
def home(): return {'fixture':True}
with patch('finance.instance.webbrowser.open',return_value=True):
    main(state=Path(sys.argv[1]),app_factory=lambda:app,port=0)
'''
        marker = self.root / 'starts.txt'
        process = subprocess.Popen([sys.executable, '-c', script, str(self.state), str(marker)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and not instance.running_url(self.state):
                time.sleep(.05)
            self.assertIsNotNone(instance.running_url(self.state))
            with patch('finance.instance.webbrowser.open', return_value=True) as browser:
                main(state=self.state, app_factory=Mock(side_effect=AssertionError('Second startup')))
                browser.assert_called_once()
            self.assertEqual(marker.read_text(), 'startup\n')
        finally:
            process.terminate()
            process.wait(timeout=10)
        # Force-termination may leave stale metadata, but the OS releases its lock.
        self.assertIsNone(instance.running_url(self.state))
        with instance.instance_lock(self.state) as owner:
            self.assertTrue(owner)
