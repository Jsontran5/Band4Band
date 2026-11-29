import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from finance.api import create_app
from finance.app_lock import AppLock


class AppLockTests(TestCase):
    def setUp(self):
        self.folder=TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database=Path(self.folder.name)/'data/finance.db'
        self.client=self.client_for(create_app(self.database))

    def client_for(self, app):
        client=TestClient(app,base_url='http://127.0.0.1',headers={'x-finance-request':'1'})
        client.__enter__()
        self.addCleanup(client.__exit__,None,None,None)
        return client

    def enable(self, client=None):
        result=(client or self.client).post('/api/app-lock/configure',json={'pin':'246810','confirmation':'246810'})
        self.assertEqual(result.status_code,200,result.text)
        return result

    def test_optional_setup_hashed_storage_and_cookie(self):
        self.assertEqual(self.client.get('/api/app-lock/status').json()['enabled'],False)
        self.assertEqual(self.client.get('/api/overview?month=2026-11').status_code,200)
        result=self.enable()
        saved=AppLock(self.database).path.read_text()
        self.assertNotIn('246810',saved)
        self.assertEqual(set(json.loads(saved)),{'version','salt','hash'})
        cookie=result.headers['set-cookie'].lower()
        self.assertIn('httponly',cookie)
        self.assertIn('samesite=strict',cookie)
        self.assertNotIn('max-age',cookie)
        self.assertEqual(self.client.get('/api/app-lock/status').json()['locked'],False)
        self.assertEqual(self.client.get('/api/overview?month=2026-11').status_code,200)

    def test_manual_lock_blocks_reads_writes_backups_and_all_clients(self):
        self.enable()
        peer=self.client_for(self.client.app)
        self.assertEqual(peer.post('/api/app-lock/unlock',json={'pin':'246810'}).status_code,200)
        self.assertEqual(self.client.post('/api/app-lock/lock').status_code,200)
        for client in [self.client,peer]:
            self.assertTrue(client.get('/api/app-lock/status').json()['locked'])
            for path in ['/api/overview?month=2026-11','/api/app-config','/api/backups','/api/startup','/api/plaid/live/investments']:
                result=client.get(path)
                self.assertEqual(result.status_code,401,path)
                self.assertEqual(result.json()['code'],'app_locked')
                self.assertEqual(result.headers['cache-control'],'no-store')
            self.assertEqual(client.post('/api/backups',json={'workspace':'personal'}).status_code,401)
            self.assertEqual(client.post('/api/app-lock/disable',json={'current_pin':'246810'}).status_code,401)
        self.assertEqual(self.client.get('/api/appearance').status_code,200)
        self.assertEqual(self.client.post('/api/app-lock/unlock',json={'pin':'246810'}).status_code,200)
        self.assertEqual(self.client.get('/api/overview?month=2026-11').status_code,200)
        # Unlocking one independent client never revives a revoked session.
        self.assertEqual(peer.get('/api/overview?month=2026-11').status_code,401)

    def test_restart_revokes_previous_sessions_and_never_expires_for_inactivity(self):
        self.enable()
        with patch('finance.app_lock.time.monotonic',return_value=999999999):
            self.assertEqual(self.client.get('/api/overview?month=2026-11').status_code,200)
        restarted=self.client_for(create_app(self.database))
        restarted.cookies.update(self.client.cookies)
        self.assertTrue(restarted.get('/api/app-lock/status').json()['locked'])
        self.assertEqual(restarted.get('/api/overview?month=2026-11').status_code,401)
        self.assertEqual(restarted.post('/api/app-lock/unlock',json={'pin':'246810'}).status_code,200)
        self.assertFalse(self.client.get('/api/app-lock/status').json()['locked'])

    def test_pin_change_and_removal_require_current_pin(self):
        self.enable()
        peer=self.client_for(self.client.app)
        self.assertEqual(peer.post('/api/app-lock/unlock',json={'pin':'246810'}).status_code,200)
        wrong=self.client.post('/api/app-lock/configure',json={'pin':'135790','confirmation':'135790','current_pin':'000000'})
        self.assertEqual(wrong.status_code,401)
        changed=self.client.post('/api/app-lock/configure',json={'pin':'135790','confirmation':'135790','current_pin':'246810'})
        self.assertEqual(changed.status_code,200,changed.text)
        self.assertEqual(peer.get('/api/overview?month=2026-11').status_code,401)
        self.client.post('/api/app-lock/lock')
        self.assertEqual(self.client.post('/api/app-lock/unlock',json={'pin':'246810'}).status_code,401)
        self.assertEqual(self.client.post('/api/app-lock/unlock',json={'pin':'135790'}).status_code,200)
        self.assertEqual(self.client.post('/api/app-lock/disable',json={'current_pin':'000000'}).status_code,401)
        self.assertEqual(self.client.post('/api/app-lock/disable',json={'current_pin':'135790'}).status_code,200)
        self.assertFalse(AppLock(self.database).path.exists())
        self.assertFalse(self.client.get('/api/app-lock/status').json()['enabled'])

    def test_throttling_applies_across_clients_and_to_correct_pin_during_cooldown(self):
        self.enable()
        self.client.post('/api/app-lock/lock')
        peer=self.client_for(self.client.app)
        for index in range(5):
            self.assertEqual((peer if index%2 else self.client).post('/api/app-lock/unlock',json={'pin':'000000'}).status_code,401)
        result=peer.post('/api/app-lock/unlock',json={'pin':'246810'})
        self.assertEqual(result.status_code,429)
        self.assertGreater(int(result.headers['retry-after']),0)
        with patch('finance.app_lock.time.monotonic',return_value=self.client.app.state.app_lock.retry_at+1):
            self.assertEqual(peer.post('/api/app-lock/unlock',json={'pin':'246810'}).status_code,200)

    def test_validation_does_not_echo_pin_and_origin_protection_is_preserved(self):
        result=self.client.post('/api/app-lock/configure',json={'pin':'1234','confirmation':'1234'})
        self.assertEqual(result.status_code,422)
        self.assertNotIn('1234',result.text)
        self.assertEqual(self.client.post('/api/app-lock/configure',json={'pin':'246810','confirmation':'135790'}).status_code,422)
        self.assertFalse(AppLock(self.database).path.exists())
        for path in ['configure','unlock','lock','disable']:
            self.assertEqual(self.client.post('/api/app-lock/'+path,json={'pin':'246810'},headers={'origin':'https://example.com'}).status_code,403)
        self.assertEqual(self.client.post('/api/app-lock/configure',content='bad json',headers={'content-type':'application/json'}).status_code,422)

    def test_corrupt_lock_file_fails_closed_and_failed_write_keeps_previous_pin(self):
        self.enable()
        before=AppLock(self.database).path.read_bytes()
        with patch('finance.app_lock.os.replace',side_effect=OSError('synthetic')):
            result=self.client.post('/api/app-lock/configure',json={'pin':'135790','confirmation':'135790','current_pin':'246810'})
        self.assertEqual(result.status_code,503)
        self.assertEqual(AppLock(self.database).path.read_bytes(),before)
        AppLock(self.database).path.write_text('broken',encoding='utf-8')
        broken=self.client_for(create_app(self.database))
        self.assertTrue(broken.get('/api/app-lock/status').json()['unavailable'])
        self.assertEqual(broken.get('/api/overview?month=2026-11').status_code,401)
        self.assertEqual(broken.post('/api/app-lock/unlock',json={'pin':'246810'}).status_code,503)
