"""Built-in fictional data. Never imports test fixtures or copies real workspaces."""
from datetime import date, datetime, timedelta, timezone
import json

from fastapi import HTTPException

from .db import connect, initialize, database_lock


def no_bank_access(*args, **kwargs):
    raise HTTPException(409, 'Bank connections and sync are disabled in Demo mode.')


def prepare_demo(database):
    # This function is called only with the isolated path chosen by active_database.
    root = database.parent.parent
    root.mkdir(parents=True, exist_ok=True)
    settings = root / '.env'
    if settings.exists():
        if settings.read_text(encoding='utf-8') != 'APP_MODE=demo\n':
            raise RuntimeError('Demo directory contains unexpected configuration; it was left unchanged.')
    else:
        with settings.open('x', encoding='utf-8') as handle:
            handle.write('APP_MODE=demo\n')
    initialize(database)
    with database_lock(database):
        with connect(database, write=True) as db:
            if (root / '.demo-seeded').exists():
                return
            if db.execute('SELECT 1 FROM accounts').fetchone():
                raise RuntimeError('Demo seed requires an empty isolated workspace.')
            today = date.today()
            months = [today.replace(day=1)]
            for _ in range(3):
                months.append((months[-1]-timedelta(days=1)).replace(day=1))
            accounts = {}
            for name, kind, balance in [('Demo checking', 'checking', 450000), ('Demo emergency savings', 'savings', 1200000),
                                        ('Demo everyday card', 'credit', 65000), ('Demo brokerage', 'investment', 1250000),
                                        ('Demo retirement', 'investment', 600000), ('Demo student loan', 'loan', 900000)]:
                identifier = db.execute('INSERT INTO accounts(name,kind,currency,include_in_net_worth) VALUES (?,?,?,1)', (name, kind, 'USD')).lastrowid
                accounts[name] = identifier
                db.execute('INSERT INTO balance_snapshots(account_id,effective_date,balance_minor,transaction_cutoff) VALUES (?,?,?,0)',
                           (identifier, months[-1].isoformat(), -balance if kind in {'credit', 'loan'} else balance))
            db.execute('UPDATE settings SET primary_account_id=?', (accounts['Demo checking'],))
            categories = {row['name']: row['id'] for row in db.execute('SELECT id,name FROM categories')}
            for month in months:
                for day, merchant, amount, kind, category, owner in [
                    (1, 'Demo payroll', 380000, 'income', 'Paycheck', 'Demo checking'),
                    (2, 'Demo apartment rent', 125000, 'expense', 'Housing', 'Demo checking'),
                    (6, 'Demo grocery market', 18640, 'expense', 'Groceries', 'Demo everyday card'),
                    (10, 'Demo fuel station', 4800, 'expense', 'Transportation', 'Demo everyday card'),
                    (14, 'Demo neighborhood cafe', 3250, 'expense', 'Dining', 'Demo everyday card'),
                    (18, 'Demo internet service', 6500, 'expense', 'Utilities', 'Demo checking'),
                    (20, 'Demo grocery refund', 1290, 'refund', 'Groceries', 'Demo everyday card')]:
                    stamp = month.replace(day=min(day, today.day) if month == months[0] else day)
                    db.execute('INSERT INTO transactions(account_id,category_id,kind,amount_minor,date,merchant) VALUES (?,?,?,?,?,?)',
                               (accounts[owner], categories[category], kind, amount, stamp.isoformat(), merchant))
                for category, limit in [('Housing', 130000), ('Groceries', 45000), ('Dining', 20000), ('Transportation', 15000)]:
                    db.execute('INSERT INTO monthly_budgets VALUES (?,?,?)', (month.isoformat()[:7], categories[category], limit))
            from .ledger import record_net_worth, account_balances, totals
            observations = []
            for stamp in [*reversed(months), today]:
                observed = account_balances(db, stamp)
                cutoff = db.execute('SELECT COALESCE(MAX(id),0) FROM transactions').fetchone()[0]
                for account in observed:
                    db.execute('INSERT INTO balance_snapshots(account_id,effective_date,balance_minor,transaction_cutoff) VALUES (?,?,?,?)',
                               (account['id'], stamp.isoformat(), account['balance_minor'], cutoff))
                record_net_worth(db, stamp)
                observations.append((stamp.isoformat(), observed, totals(observed)))
        from .live_setup import initialize_live
        source = database.with_suffix('.plaid-live.db')
        with connect(source, write=True) as db:
            initialize_live(db)
        from .manual_mirror import refresh_manual
        refresh_manual(database, source, include_all=True)
        from .investments import save_activity
        now = datetime.now(timezone.utc).isoformat()
        with connect(source, write=True) as db:
            for month in months:
                for name, limit in [('Housing', 130000), ('Groceries', 45000), ('Dining', 20000), ('Transportation', 15000)]:
                    local = db.execute('SELECT local_id FROM category_sync WHERE manual_id=?', (categories[name],)).fetchone()[0]
                    db.execute('INSERT INTO preview_budgets VALUES (?,?,?)', (month.isoformat()[:7], local, limit))
            for stamp, observed, summary in observations:
                snapshot = db.execute('INSERT INTO preview_snapshots(recorded_at,date,assets_minor,liabilities_minor) VALUES (?,?,?,?)',
                                      (stamp+'T12:00:00', stamp, summary['assets_minor'], summary['liabilities_minor'])).lastrowid
                for account in observed:
                    db.execute('INSERT INTO preview_snapshot_accounts VALUES (?,?,?,?,?,?,?)',
                               (snapshot, 'm:'+str(account['id']), account['name'], account['currency'], account['balance_minor'], 'manual', stamp))
            for owner, security, name, value, basis, units in [
                ('Demo brokerage', 'demo-fund', 'Demo broad market fund', 11000, 9500, 50),
                ('Demo brokerage', 'demo-cash', 'US Dollar', 1500, None, 1500),
                ('Demo retirement', 'demo-retirement', 'Demo retirement index fund', 6000, 5200, 40)]:
                account = 'm:' + str(accounts[owner])
                payload = {'account_id': account, 'security_id': security, 'institution_value': value, 'cost_basis': basis,
                           'quantity': units, 'institution_price': value/units, 'iso_currency_code': 'USD', 'institution_price_as_of': today.isoformat()}
                details = {'security_id': security, 'name': name, 'ticker_symbol': 'DEMO' if basis else 'USD', 'type': 'etf' if basis else 'cash'}
                db.execute('INSERT INTO investment_holdings VALUES (?,?,?,?,?)', (account, security, json.dumps(payload), json.dumps(details), now))
            activity = []
            for index, month in enumerate(months):
                for suffix, kind, subtype, amount in [('funding', 'transfer', 'transfer', -500), ('dividend', 'cash', 'dividend', -18), ('buy', 'buy', 'buy', 300)]:
                    tx = {'investment_transaction_id': f'demo-{index}-{suffix}', 'account_id': 'm:'+str(accounts['Demo brokerage']),
                          'date': month.isoformat(), 'name': 'Demo bank deposit' if suffix == 'funding' else 'Demo '+subtype,
                          'type': kind, 'subtype': subtype, 'amount': amount, 'quantity': 0 if kind != 'buy' else 1,
                          'iso_currency_code': 'USD', 'security_id': 'demo-fund' if kind == 'buy' else None}
                    activity.append((tx, {'name': 'Demo broad market fund', 'type': 'etf'} if kind == 'buy' else {}))
            save_activity(db, activity, months[-1].isoformat(), today.isoformat(), now)
            db.execute('INSERT OR IGNORE INTO investment_state(id) VALUES (1)')
            db.execute('UPDATE investment_state SET holdings_at=? WHERE id=1', (now,))
    (root / '.demo-seeded').write_text('1\n', encoding='ascii')
