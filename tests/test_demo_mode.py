from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from finance.api import create_app
from finance.app_config import active_database, application_config, requested_mode, startup_enabled
from finance.db import connect, initialize
from finance.live_setup import production_credentials, settings
from finance.plaid_sandbox import credentials


class DemoModeTests(TestCase):
    def setUp(self):
        self.folder=TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root=Path(self.folder.name)
        self.database=self.root/'data/finance.db'
        initialize(self.database)
        with connect(self.database,write=True) as db:
            db.execute("INSERT INTO accounts(name,kind,currency,include_in_net_worth) VALUES ('Private sentinel','checking','USD',1)")
        self.original=self.database.read_bytes()
        self.database.with_suffix('.pin-lock.json').write_text('Private PIN sentinel')
        (self.root/'.env').write_text('APP_MODE=demo\nAPP_ENV=production\nPLAID_LIVE_ENABLED=true\nPLAID_PRODUCTION_SECRET=synthetic-secret\nPLAID_CLIENT_ID=synthetic-client\n')

    def client(self):
        client=TestClient(create_app(self.database),base_url='http://127.0.0.1',headers={'x-finance-request':'1'})
        client.__enter__()
        self.addCleanup(client.__exit__,None,None,None)
        return client

    def test_demo_is_offline_and_private_data_pin_and_backups_are_isolated(self):
        with patch('finance.plaid_sandbox.urlopen',side_effect=AssertionError('No bank calls allowed')) as network:
            client=self.client()
            self.assertTrue(client.get('/api/app-config').json()['demo'])
            self.assertFalse(client.get('/api/app-lock/status').json()['enabled'])
            month=date.today().isoformat()[:7]
            for path in ['/api/overview?month='+month,'/api/plaid/live/preview?month='+month]:
                result=client.get(path)
                self.assertEqual(result.status_code,200,result.text)
                self.assertEqual(len(result.json()['accounts']),6)
                self.assertTrue(result.json()['budgets'])
                self.assertTrue(result.json()['history'])
                self.assertNotIn('Private sentinel',result.text)
            self.assertEqual(len(client.get('/api/plaid/live/investments').json()['holdings']),3)
            self.assertGreater(client.get('/api/plaid/live/investments/cash-flow').json()['totals']['USD']['deposit']['amount_minor'],0)
            for method,path in [('GET','/api/plaid/live/institutions?query=bank'),('POST','/api/plaid/live/sync'),('POST','/api/plaid/live/preflight'),('POST','/api/plaid/live/investments/sync')]:
                self.assertEqual(client.request(method,path,json={}).status_code,409,path)
            self.assertFalse(client.get('/api/startup').json()['enabled'])
            backup=client.post('/api/backups',json={'workspace':'personal'})
            self.assertEqual(backup.status_code,201,backup.text)
            self.assertTrue((active_database(self.database).parent.parent/'backups').is_dir())
            self.assertFalse((self.root/'backups').exists())
            self.assertEqual(self.database.read_bytes(),self.original)
            self.assertEqual(self.database.with_suffix('.pin-lock.json').read_text(),'Private PIN sentinel')
            network.assert_not_called()

    def test_demo_edits_survive_relaunch_and_do_not_touch_production(self):
        client=self.client()
        before=client.get('/api/overview?month='+date.today().isoformat()[:7]).json()
        result=client.post('/api/accounts',json={'name':'Demo practice account','kind':'cash','currency':'USD','opening_balance_minor':1000,'date':date.today().isoformat()})
        self.assertEqual(result.status_code,201,result.text)
        again=self.client().get('/api/overview?month='+date.today().isoformat()[:7]).json()
        self.assertEqual(len(again['accounts']),len(before['accounts'])+1)
        self.assertEqual(len(again['transactions']),len(before['transactions']))
        self.assertEqual(self.database.read_bytes(),self.original)

    def test_single_mode_overrides_legacy_flags_and_keeps_legacy_compatibility(self):
        self.assertIsNone(production_credentials(self.root))
        self.assertIsNone(credentials(self.root))
        self.assertFalse(startup_enabled(self.root))
        with patch.dict('os.environ',{'APP_MODE':'production','APP_ENV':'development','PLAID_LIVE_ENABLED':'false','APP_STARTUP_ENABLED':'false'}):
            self.assertEqual(requested_mode(self.root),'production')
            self.assertTrue(application_config(self.root)['unified'])
            self.assertFalse(application_config(self.root)['demo'])
            self.assertEqual(settings(self.root)['PLAID_LIVE_ENABLED'],'true')
            self.assertIsNotNone(production_credentials(self.root))
            self.assertEqual(active_database(self.database),self.database)
        with patch.dict('os.environ',{'APP_MODE':'invalid'}):
            with self.assertRaises(ValueError):application_config(self.root)
        (self.root/'.env').write_text('APP_ENV=development\nPLAID_LIVE_ENABLED=false\n')
        self.assertFalse(application_config(self.root)['unified'])

    def test_unexpected_demo_configuration_is_not_overwritten(self):
        target=active_database(self.database)
        target.parent.parent.mkdir(parents=True)
        settings_file=target.parent.parent/'.env'
        settings_file.write_text('Unrelated configuration sentinel')
        with self.assertRaises(RuntimeError):create_app(self.database)
        self.assertEqual(settings_file.read_text(),'Unrelated configuration sentinel')
        self.assertEqual(self.database.read_bytes(),self.original)
