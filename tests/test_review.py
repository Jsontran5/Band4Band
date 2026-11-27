from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient

from finance.api import create_app
from finance.db import connect
from finance.plaid_sandbox import save_accounts, save_transactions


class ReviewTests(TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.database = Path(self.folder.name) / 'data/finance.db'
        self.client = TestClient(create_app(self.database), base_url='http://127.0.0.1', headers={'x-finance-request': '1'})
        self.client.__enter__()
        self.path = self.database.with_suffix('.plaid-sandbox.db')
        self.prefix = '/api/plaid/sandbox/preview/review'
        self.client.get('/api/plaid/sandbox/preview?month=2026-11')
        with connect(self.path, write=True) as db:
            save_accounts(db, [{'account_id': 'bank', 'name': 'Bank', 'type': 'depository', 'subtype': 'checking',
                                'balances': {'iso_currency_code': 'USD', 'current': 100}}], 'cached')
            save_transactions(db, [self.tx('purchase'), self.tx('credit', -20), self.tx('pending', pending=True)], [], [])

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.folder.cleanup()

    def tx(self, identifier, amount=10, pending=False):
        return {'transaction_id': identifier, 'account_id': 'bank', 'name': 'COFFEE SHOP', 'date': '2026-11-01',
                'amount': amount, 'iso_currency_code': 'USD', 'pending': pending}

    def rows(self):
        return self.client.get('/api/plaid/sandbox/preview?month=2026-11').json()['transactions']

    def apply(self, payload):
        preview = self.client.post(self.prefix + '/preview', json=payload)
        self.assertEqual(preview.status_code, 200, preview.text)
        return self.client.post(self.prefix + '/apply', json={**payload, 'preview_token': preview.json()['preview_token']})

    def test_existing_workspaces_upgrade_rule_direction_without_losing_rules(self):
        # Existing workspaces already have a current user_version, so their
        # normal initialization must still apply additive review migrations.
        for prefix, path in [
            ('/api/plaid/sandbox/preview', self.path),
            ('/api/plaid/combined-sandbox/preview', self.database.with_suffix('.plaid-combined-sandbox.db')),
            ('/api/plaid/investments-sandbox/preview', self.database.with_suffix('.plaid-investments-sandbox.db')),
            ('/api/plaid/live/preview', self.database.with_suffix('.plaid-live.db')),
        ]:
            with self.subTest(workspace=prefix):
                response = self.client.get(prefix, params={'month': '2026-11'})
                self.assertEqual(response.status_code, 200, response.text)
                with connect(path, write=True) as db:
                    db.execute("INSERT INTO merchant_rules(merchant,match_kind,kind,active) VALUES ('legacy','transfer','expense',1)")
                    db.execute('ALTER TABLE merchant_rules DROP COLUMN direction')
                    version = db.execute('PRAGMA user_version').fetchone()[0]
                review = self.client.get(prefix+'/review')
                self.assertEqual(review.status_code, 200, review.text)
                self.assertEqual(review.json()['rules'][0]['direction'], 'either')
                payload = {'action': {'kind': 'expense', 'rule': {'merchant': 'Venmo',
                    'match_kind': 'transfer', 'direction': 'out', 'future': True}}}
                preview = self.client.post(prefix+'/review/preview', json=payload)
                self.assertEqual(preview.status_code, 200, preview.text)
                saved = self.client.post(prefix+'/review/apply', json={**payload, 'preview_token': preview.json()['preview_token']})
                self.assertEqual(saved.status_code, 200, saved.text)
                with connect(path) as db:
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM merchant_rules').fetchone()[0], 2)
                    self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], version)
        from finance.db import initialize
        with connect(self.database, write=True) as db:
            db.execute("INSERT INTO merchant_rules(merchant,match_kind,kind) VALUES ('manual legacy','expense','expense')")
            db.execute('ALTER TABLE merchant_rules DROP COLUMN direction')
        initialize(self.database)
        initialize(self.database)
        review = self.client.get('/api/review')
        self.assertEqual(review.status_code, 200, review.text)
        self.assertEqual(review.json()['rules'][0]['direction'], 'either')

    def test_direction_rules_separate_venmo_and_future_imports(self):
        with connect(self.path, write=True) as db:
            save_transactions(db, [{**self.tx('venmo-out', 10), 'name': 'Venmo'},
                                   {**self.tx('venmo-in', -20), 'name': 'Venmo'}], [], [])
            db.execute("UPDATE transactions SET kind='transfer' WHERE id LIKE 'venmo-%'")
        def body(direction, kind):
            return {'action': {'kind': kind, 'rule': {'merchant': 'Venmo',
                'match_kind': 'transfer', 'direction': direction, 'future': True}}}
        outgoing = body('out', 'expense')
        incoming = body('in', 'income')
        for payload in [outgoing, incoming]:
            preview = self.client.post(self.prefix+'/preview', json=payload).json()
            self.assertEqual((preview['matched'], preview['applicable']), (1, 1))
            self.assertEqual(self.apply(payload).status_code, 200)
        self.assertEqual(self.apply(incoming).status_code, 409)
        rules = self.client.get(self.prefix).json()['rules']
        self.assertEqual({r['direction'] for r in rules}, {'in', 'out'})
        incoming_id = next(r['id'] for r in rules if r['direction'] == 'in')
        self.assertEqual(self.client.put(self.prefix+'/rules/'+str(incoming_id), json={'active': False}).status_code, 200)
        self.assertEqual(self.client.put(self.prefix+'/rules/'+str(incoming_id), json={'active': True}).status_code, 200)
        with connect(self.path, write=True) as db:
            save_transactions(db, [{**self.tx('future-out', 30), 'name': 'Venmo',
                                    'personal_finance_category': {'primary': 'TRANSFER_OUT'}},
                                   {**self.tx('future-in', -40), 'name': 'Venmo',
                                    'personal_finance_category': {'primary': 'TRANSFER_IN'}}], [], [])
            kinds = dict(db.execute("SELECT transaction_id,kind FROM preview_edits"))
        self.assertEqual(kinds['future-out'], 'expense')
        self.assertEqual(kinds['future-in'], 'income')
        invalid = body('sideways', 'expense')
        self.assertEqual(self.client.post(self.prefix+'/preview', json=invalid).status_code, 422)

    def test_legacy_rules_default_to_either_and_specific_direction_wins(self):
        from finance.review import initialize_review
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE merchant_rules(id INTEGER PRIMARY KEY,merchant TEXT NOT NULL,account_id TEXT,match_kind TEXT NOT NULL,kind TEXT NOT NULL,category_id INTEGER,active INTEGER NOT NULL DEFAULT 1)')
            db.execute("INSERT INTO merchant_rules(merchant,match_kind,kind) VALUES ('venmo','transfer','expense')")
            initialize_review(db)
            initialize_review(db)
            self.assertEqual(db.execute('SELECT direction FROM merchant_rules').fetchone()[0], 'either')
        broad = {'action': {'kind': 'expense', 'rule': {'merchant': 'Venmo',
            'match_kind': 'transfer', 'future': True}}}
        specific = {'action': {'kind': 'income', 'rule': {'merchant': 'Venmo',
            'match_kind': 'transfer', 'direction': 'in', 'future': True}}}
        self.assertEqual(self.apply(broad).status_code, 200)
        self.assertEqual(self.apply(specific).status_code, 200)
        with connect(self.path, write=True) as db:
            save_transactions(db, [{**self.tx('priority-in', -12), 'name': 'Venmo',
                'personal_finance_category': {'primary': 'TRANSFER_IN'}}], [], [])
            self.assertEqual(db.execute("SELECT kind FROM preview_edits WHERE transaction_id='priority-in'").fetchone()[0], 'income')

    def test_history_keeps_ledger_flow_for_all_merchants_and_directions(self):
        fixtures = [
            ('venmo-out', 41.16, 'Venmo', {}),
            ('venmo-in', -7.50, 'Venmo', {}),
            ('other-transfer', 37.42, 'External transfer', {}),
            ('purchase-flow', 14.50, 'Book shop', {'merchant_name': 'Book shop'}),
            ('payroll-flow', -900, 'Payroll', {'payment_meta': {'payer': 'Example employer'}}),
            ('zero-flow', 0, 'No movement', {}),
        ]
        with connect(self.path, write=True) as db:
            save_transactions(db, [{**self.tx(identifier, amount), 'name': name, **details}
                                   for identifier, amount, name, details in fixtures], [], [])
            db.execute("UPDATE transactions SET kind='transfer' WHERE id IN ('venmo-out','venmo-in','other-transfer')")
        monthly = {row['id']: row for row in self.rows()}
        history = self.client.get(self.prefix).json()['items']
        self.assertEqual({row['id'] for row in history}, set(monthly))
        for row in history:
            self.assertEqual(row['flow'], monthly[row['id']]['flow'])
            self.assertGreaterEqual(row['amount_minor'], 0)
            self.assertNotIn('_flow_payload', row)
            self.assertNotIn('_flow_amount_minor', row)
            self.assertNotIn('payload', row)
        by_name = {row['merchant']: row for row in history}
        outgoing = next(row for row in history if row['amount_minor'] == 4116)
        incoming = next(row for row in history if row['amount_minor'] == 750)
        self.assertEqual(outgoing['flow']['from'], 'Bank')
        self.assertEqual(outgoing['flow']['direction'], 'out')
        self.assertEqual(incoming['flow']['to'], 'Bank')
        self.assertEqual(incoming['flow']['direction'], 'in')
        self.assertEqual(by_name['Payroll']['flow']['from'], 'Example employer')
        self.assertEqual(by_name['External transfer']['flow']['to'], 'Destination not supplied')
        self.assertEqual(by_name['No movement']['flow']['direction'], 'none')

    def test_manual_history_keeps_transfer_destination_and_income_flow(self):
        account = self.client.post('/api/accounts', json={'name': 'Manual cash', 'kind': 'checking',
            'opening_balance_minor': 100000, 'date': '2024-01-01'}).json()['id']
        destination = self.client.post('/api/accounts', json={'name': 'Manual savings', 'kind': 'savings',
            'opening_balance_minor': 0, 'date': '2024-01-01'}).json()['id']
        for kind, target in [('transfer', destination), ('income', None), ('expense', None)]:
            response = self.client.post('/api/transactions', json={'account_id': account,
                'destination_id': target, 'kind': kind, 'date': '2024-01-15', 'amount_minor': 1200,
                'merchant': 'Manual '+kind})
            self.assertEqual(response.status_code, 201, response.text)
        monthly = self.client.get('/api/overview?month=2024-01').json()['transactions']
        history = self.client.get('/api/review').json()['items']
        self.assertEqual({row['id']: row['flow'] for row in history},
                         {row['id']: row['flow'] for row in monthly})
        transfer = next(row for row in history if row['kind'] == 'transfer')
        self.assertEqual(transfer['flow']['from'], 'Manual cash')
        self.assertEqual(transfer['flow']['to'], 'Manual savings')

    def test_backfill_is_not_blanket_review_and_marks_do_not_bypass_credit_classification(self):
        review = self.client.get(self.prefix).json()
        self.assertEqual(review['counts'], {'needs_review': 1, 'reviewed': 0, 'not_required': 2})
        self.assertEqual(review['uncategorized'], 3)
        ids = [row['id'] for row in self.rows()]
        result = self.apply({'ids': ids, 'action': {'operation': 'review'}})
        self.assertEqual(result.json(), {'applied': 1, 'skipped': 2})
        self.assertEqual(self.client.get(self.prefix).json()['counts']['needs_review'], 1)
        self.assertEqual(self.client.get('/api/review').json()['counts']['reviewed'], 0)
        purchase = next(row['id'] for row in self.rows() if not row['pending'] and not row['needs_review'])
        self.apply({'ids': [purchase], 'action': {'operation': 'flag'}})
        overview = self.client.get('/api/plaid/sandbox/preview?month=2026-11').json()
        self.assertEqual(overview['spending_minor'], 1000)
        self.assertEqual(self.client.get(self.prefix).json()['counts']['needs_review'], 2)

    def test_preview_is_required_and_stale_previews_are_rejected_atomically(self):
        purchase = next(row['id'] for row in self.rows() if not row['pending'] and not row['needs_review'])
        body = {'ids': [purchase], 'action': {'kind': 'expense', 'category_id': 1}}
        self.assertEqual(self.client.post(self.prefix + '/apply', json=body).status_code, 409)
        preview = self.client.post(self.prefix + '/preview', json=body).json()
        with connect(self.path, write=True) as db:
            db.execute("UPDATE transactions SET amount_minor=2000 WHERE id='purchase'")
        result = self.client.post(self.prefix + '/apply', json={**body, 'preview_token': preview['preview_token']})
        self.assertEqual(result.status_code, 409)
        with connect(self.path) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM preview_edits').fetchone()[0], 0)

    def test_rule_preview_preserves_individual_edits_and_applies_on_future_sync(self):
        purchase = next(row for row in self.rows() if not row['pending'] and not row['needs_review'])
        self.client.put('/api/plaid/sandbox/preview/transactions/' + str(purchase['id']), json={
            'merchant': 'My shop', 'kind': 'expense', 'category_id': 2, 'notes': 'Keep this',
        })
        body = {'action': {'kind': 'expense', 'category_id': 1, 'rule': {
            'merchant': ' coffee   SHOP ', 'match_kind': 'expense', 'future': True,
        }}}
        preview = self.client.post(self.prefix + '/preview', json=body).json()
        self.assertEqual(preview['applicable'], 0)
        self.assertEqual(self.apply(body).status_code, 200)
        with connect(self.path, write=True) as db:
            save_transactions(db, [self.tx('new')], [], [])
            save_transactions(db, [], [self.tx('new', 12)], [])
        rows = self.rows()
        new = next(row for row in rows if row['merchant'] == 'COFFEE SHOP' and row['amount_minor'] == 1200)
        self.assertEqual(new['category_id'], 1)
        old = next(row for row in rows if row['id'] == purchase['id'])
        self.assertEqual((old['merchant'], old['category_id'], old['notes']), ('My shop', 2, 'Keep this'))
        rule = self.client.get(self.prefix).json()['rules'][0]
        self.client.put(self.prefix + '/rules/' + str(rule['id']), json={'active': False})
        with connect(self.path, write=True) as db:
            save_transactions(db, [self.tx('disabled')], [], [])
            self.assertIsNone(db.execute("SELECT 1 FROM preview_edits WHERE transaction_id='disabled'").fetchone())

    def test_credit_classification_resolves_review_and_direction_mismatches_skip(self):
        credit = next(row['id'] for row in self.rows() if row['needs_review'])
        payload = {'ids': [credit], 'action': {'kind': 'expense', 'category_id': 1}}
        self.assertEqual(self.apply(payload).json()['applied'], 0)
        payload['action'] = {'kind': 'income', 'category_id': 9}
        self.assertEqual(self.apply(payload).json()['applied'], 1)
        self.assertEqual(self.client.get(self.prefix).json()['counts']['needs_review'], 0)
        self.assertEqual(self.client.get('/api/plaid/sandbox/preview?month=2026-11').json()['income_minor'], 2000)

    def test_pending_to_posted_preserves_local_review_metadata(self):
        payload = {'ids': [next(row['id'] for row in self.rows() if not row['pending'] and not row['needs_review'])], 'action': {'operation': 'flag'}}
        self.apply(payload)
        with connect(self.path, write=True) as db:
            posted = {**self.tx('posted'), 'pending_transaction_id': 'purchase'}
            save_transactions(db, [posted], [], [])
            self.assertEqual(db.execute("SELECT state FROM transaction_reviews WHERE transaction_id='posted'").fetchone()[0], 'flagged')

    def test_review_acknowledgement_alone_does_not_block_sandbox_categorization(self):
        purchase = next(row['id'] for row in self.rows() if not row['pending'] and not row['needs_review'])
        self.apply({'ids': [purchase], 'action': {'operation': 'review'}})
        payload = {'action': {'kind': 'expense', 'category_id': 1, 'rule': {'merchant': 'COFFEE SHOP', 'match_kind': 'expense'}}}
        self.assertEqual(self.apply(payload).json()['applied'], 1)

    def test_personal_rules_apply_to_new_uncategorized_entries_and_preserve_explicit_categories(self):
        client = self.client
        account = client.post('/api/accounts', json={'name': 'Personal', 'kind': 'checking', 'currency': 'USD',
                                                    'opening_balance_minor': 100000, 'date': '2026-01-01'}).json()['id']
        tx = {'account_id': account, 'kind': 'expense', 'amount_minor': 1000, 'merchant': 'Coffee shop', 'date': '2026-11-01'}
        first = client.post('/api/transactions', json=tx).json()['id']
        body = {'action': {'kind': 'expense', 'category_id': 1, 'rule': {'merchant': 'Coffee shop', 'match_kind': 'expense', 'future': True}}}
        preview = client.post('/api/review/preview', json=body).json()
        self.assertEqual(client.post('/api/review/apply', json={**body, 'preview_token': preview['preview_token']}).status_code, 200)
        new = client.post('/api/transactions', json=tx).json()['id']
        protected = client.post('/api/transactions', json={**tx, 'category_id': 2}).json()['id']
        rows = client.get('/api/overview?month=2026-11').json()['transactions']
        self.assertEqual({row['id']: row['category_id'] for row in rows}, {first: 1, new: 1, protected: 2})
        body = {'ids': [new], 'action': {'kind': 'transfer'}}
        result = client.post('/api/review/preview', json=body).json()
        self.assertEqual(result['applicable'], 0)
        self.assertIn('destination', result['rows'][0]['skip_reason'])

    def test_provider_direction_correction_invalidates_only_automatic_override(self):
        payload = {'action': {'kind': 'income', 'category_id': 9, 'rule': {
            'merchant': 'COFFEE SHOP', 'match_kind': 'refund', 'future': True,
        }}}
        self.assertEqual(self.apply(payload).json()['applied'], 1)
        with connect(self.path, write=True) as db:
            save_transactions(db, [], [self.tx('credit', 20)], [])
            self.assertIsNone(db.execute("SELECT 1 FROM preview_edits WHERE transaction_id='credit'").fetchone())
        overview = self.client.get('/api/plaid/sandbox/preview?month=2026-11').json()
        self.assertEqual(overview['income_minor'], 0)
        self.assertEqual(overview['spending_minor'], 3000)
