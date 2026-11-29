import json
import sqlite3
from unittest import TestCase

from finance.investments import initialize_investments, save_activity
from finance.investment_cash_flow import flow_category, project_cash_flow


class InvestmentCashFlowTests(TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.db.execute('CREATE TABLE accounts (id TEXT PRIMARY KEY,name TEXT,type TEXT,active INTEGER)')
        self.db.executemany('INSERT INTO accounts VALUES (?,?,?,?)', [
            ('broker', 'Test brokerage', 'investment', 1), ('second', 'Second account', 'investment', 1),
            ('closed', 'Closed account', 'investment', 0), ('checking', 'Checking', 'depository', 1)])
        initialize_investments(self.db)
        self.addCleanup(self.db.close)

    def seed(self, identifier, kind='cash', subtype='deposit', amount=-100, currency='USD', account='broker', date='2026-11-20', **extra):
        tx = {'investment_transaction_id': identifier, 'account_id': account, 'date': date,
              'type': kind, 'subtype': subtype, 'amount': amount, 'iso_currency_code': currency,
              'name': 'Synthetic ' + subtype, **extra}
        self.db.execute('INSERT INTO investment_activity VALUES (?,?,?,?,?,0)',
                        (identifier, account, date, json.dumps(tx), '{}'))

    def test_classification_respects_trade_and_transfer_semantics(self):
        for kind, subtype, expected in [
            ('cash', 'deposit', 'deposit'), ('cash', 'contribution', 'deposit'),
            ('buy', 'contribution', 'buy'), ('sell', 'distribution', 'sell'),
            ('cash', 'distribution', 'withdrawal'), ('cash', 'withdrawal', 'withdrawal'),
            ('cash', 'qualified dividend', 'dividend'), ('cash', 'non-qualified dividend', 'dividend'),
            ('cash', 'dividend', 'dividend'), ('cash', 'interest', 'interest'),
            ('buy', 'dividend reinvestment', 'reinvestment'), ('buy', 'interest reinvestment', 'reinvestment'),
            ('cash', 'account fee', 'fee'), ('fee', 'management fee', 'fee'), ('cash', 'tax withheld', 'fee'),
            ('transfer', 'deposit', 'transfer'), ('transfer', 'split', 'transfer'),
            ('cash', 'pending credit', 'other'), ('cash', 'adjustment', 'other'),
            ('cash', 'long-term capital gain', 'other'), (None, None, 'other')]:
            with self.subTest(kind=kind, subtype=subtype):
                self.assertEqual(flow_category({'type': kind, 'subtype': subtype}), expected)

    def test_full_scope_totals_pagination_currency_and_list_filters(self):
        for index in range(30):
            self.seed(str(index), amount=-10)
        self.seed('div', subtype='dividend', amount=-12)
        self.seed('reversal', subtype='dividend', amount=2)
        self.seed('reinvest', kind='buy', subtype='dividend reinvestment', amount=12)
        self.seed('withdraw', subtype='withdrawal', amount=50)
        self.seed('interest', subtype='interest', amount=-3)
        self.seed('eur', amount=-200, currency='EUR')
        self.seed('jpy', amount=-1000, currency='JPY')
        self.seed('transfer', kind='transfer', subtype='transfer', amount=-5000)
        self.seed('buy', kind='buy', subtype='contribution', amount=80, fees=2)
        result = project_cash_flow(self.db)
        self.assertEqual(len(result['rows']), 25)
        self.assertEqual(result['totals']['USD']['deposit']['amount_minor'], 30000)
        self.assertEqual(result['totals']['USD']['dividend']['amount_minor'], 1000)
        self.assertEqual(result['totals']['USD']['withdrawal']['amount_minor'], -5000)
        self.assertEqual(result['totals']['USD']['interest']['amount_minor'], 300)
        self.assertEqual(result['totals']['USD']['reinvestment']['amount_minor'], -1200)
        self.assertEqual(result['totals']['USD']['buy']['amount_minor'], -8000)
        self.assertEqual(result['totals']['EUR']['deposit']['amount_minor'], 20000)
        self.assertEqual(result['totals']['JPY']['deposit']['amount_minor'], 1000)
        filtered = project_cash_flow(self.db, category='dividend', search='reversal', currency='USD')
        self.assertEqual(filtered['total'], 0)  # Names do not contain the source ID.
        filtered = project_cash_flow(self.db, category='dividend', currency='USD')
        self.assertEqual(filtered['total'], 2)
        self.assertEqual(filtered['totals'], result['totals'])
        self.assertEqual(project_cash_flow(self.db, page=2)['totals'], result['totals'])
        self.assertEqual(project_cash_flow(self.db, search='SYNTHETIC DEPOSIT', currency='EUR')['total'], 1)

    def test_scope_removals_cancellations_missing_amounts_and_read_only(self):
        self.seed('old', date='2025-01-01')
        self.seed('second', account='second')
        self.seed('closed', account='closed')
        self.seed('checking', account='checking')
        self.seed('missing', subtype='interest', amount=None)
        self.seed('unknown', currency=None, unofficial_currency_code='BTC')
        self.seed('replaced')
        self.seed('cancelled')
        save_activity(self.db, [({'investment_transaction_id': 'cancel', 'account_id': 'broker',
            'date': '2026-11-20', 'type': 'cancel', 'cancel_transaction_id': 'cancelled'}, {})],
            '2026-11-20', '2026-11-20', '2026-11-20T00:00:00Z', scope=[])
        self.db.execute("UPDATE investment_activity SET removed=1 WHERE id='replaced'")
        before = self.db.total_changes
        result = project_cash_flow(self.db, account='broker', start='2026-11-01', end='2026-11-30')
        self.assertEqual(result['total'], 2)
        self.assertEqual(result['excluded_currency'], 1)
        self.assertEqual(result['totals']['USD']['interest']['missing'], 1)
        self.assertEqual(result['totals']['USD']['deposit']['count'], 0)
        self.assertEqual(self.db.total_changes, before)
        self.assertEqual(project_cash_flow(self.db, account="broker' OR 1=1--")['total'], 0)
        self.assertEqual(project_cash_flow(self.db, account='second')['total'], 1)
        self.assertEqual(project_cash_flow(self.db, end='2025-12-31')['total'], 1)

    def test_cash_funding_descriptors_do_not_reclassify_securities(self):
        self.seed('debit', kind='transfer', subtype='transfer', amount=-10.44,
                  name='Debit card funding of 10.44 into Robinhood Brokerage account ending in 0000 - TRANSFER')
        self.seed('out', kind='transfer', subtype='transfer', amount=2,
                  name='Transfer of $2.00 from Robinhood Brokerage account. - TRANSFER')
        self.seed('known-cash', kind='transfer', subtype='transfer', amount=-20, security_id='usd')
        self.db.execute("UPDATE investment_activity SET security=? WHERE id='known-cash'", (json.dumps({'type':'cash'}),))
        self.seed('securities', kind='transfer', subtype='transfer', amount=-100, quantity=2, security_id='stock', name='Debit card funding')
        self.db.execute("UPDATE investment_activity SET security=? WHERE id='securities'", (json.dumps({'type':'equity'}),))
        self.seed('split', kind='transfer', subtype='split', amount=-100, quantity=0)
        self.seed('unknown', kind='transfer', subtype='transfer', amount=-100)
        self.seed('missing-security-metadata', kind='transfer', subtype='transfer', amount=-5,
                  security_id='usd', name='Debit card funding of 5.00')
        result=project_cash_flow(self.db)
        self.assertEqual(result['totals']['USD']['deposit']['amount_minor'],3544)
        self.assertEqual(result['totals']['USD']['withdrawal']['amount_minor'],-200)
        self.assertEqual(result['totals']['USD']['transfer']['count'],3)

    def test_explicit_unique_internal_pairs_and_period_edges(self):
        self.seed('from',kind='transfer',subtype='transfer',amount=100,quantity=0,
                  name='Cash transfer to Second account',date='2026-10-31')
        self.seed('to',kind='cash',subtype='deposit',amount=-100,account='second',date='2026-11-01')
        result=project_cash_flow(self.db,start='2026-11-01')
        self.assertEqual(result['totals']['USD']['deposit']['count'],0)
        self.assertEqual(result['totals']['USD']['internal']['count'],1)
        self.assertEqual(result['rows'][0]['paired_activity_id'],'from')
        scoped=project_cash_flow(self.db,account='second')
        self.assertEqual(scoped['totals']['USD']['deposit']['amount_minor'],10000)
        self.assertEqual(scoped['totals']['USD']['internal']['count'],0)
        # A matching amount/date without an explicit peer reference is insufficient.
        self.seed('external-out',kind='transfer',subtype='transfer',amount=200,quantity=0)
        self.seed('external-in',amount=-200,account='second')
        # Multiple candidate receipts are ambiguous even with an explicit reference.
        self.seed('ambiguous-out',amount=300,subtype='withdrawal',name='Cash transfer to Second account')
        self.seed('ambiguous-a',amount=-300,account='second')
        self.seed('ambiguous-b',amount=-300,account='second')
        result=project_cash_flow(self.db)
        self.assertEqual(result['totals']['USD']['internal']['count'],2)
        self.assertEqual(result['totals']['USD']['deposit']['amount_minor'],80000)
        self.assertEqual(result['totals']['USD']['withdrawal']['amount_minor'],-50000)
