"""Read-only, currency-separated cash activity from saved investment events."""
import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from .investments import money_minor


FLOW_LABELS = {
    'deposit': 'Money added', 'withdrawal': 'Money withdrawn',
    'dividend': 'Cash dividends', 'interest': 'Cash interest',
    'buy': 'Purchases', 'sell': 'Sales', 'reinvestment': 'Reinvestments',
    'fee': 'Fees & taxes', 'transfer': 'Unclear transfers', 'internal': 'Between investment accounts', 'other': 'Other activity',
}


def cash_transfer(tx, security):
    """A transfer's value/sign alone does not establish a cash movement."""
    if tx.get('subtype') in ('split', 'spin off', 'merger', 'exercise', 'assignment', 'expire'):
        return False
    if security.get('type') == 'cash':
        return True
    if security.get('type'):
        return False
    try:
        zero_units = tx.get('quantity') is not None and Decimal(str(tx['quantity'])) == 0
    except (InvalidOperation, ValueError):
        zero_units = False
    description = tx.get('name') or ''
    # Some brokers supply neither a cash security nor quantity. These descriptors
    # explicitly say cash funding/withdrawal; never match a generic "transfer".
    explicit = re.search(r'\bdebit card funding\b|\b(?:cash|ach|bank) (?:deposit|withdrawal)\b|\btransfer of (?:\$|USD\s)\d', description, re.I)
    if tx.get('security_id') and not explicit:
        return False
    return zero_units or bool(explicit) or tx.get('subtype') in ('deposit', 'withdrawal', 'contribution', 'distribution')


def flow_category(tx, security=None):
    kind, subtype = tx.get('type'), tx.get('subtype') or ''
    # A contribution can include a security purchase; it is not a cash deposit.
    if kind == 'buy':
        return 'reinvestment' if subtype in ('dividend reinvestment', 'interest reinvestment', 'long-term capital gain reinvestment', 'short-term capital gain reinvestment') else 'buy'
    if kind == 'sell':
        return 'sell'
    if kind == 'transfer' or (kind == 'cash' and subtype == 'transfer'):
        amount = money_minor(tx.get('amount'), tx.get('iso_currency_code'))
        if amount and cash_transfer(tx, security or {}):
            return 'deposit' if amount < 0 else 'withdrawal'
        return 'transfer'
    if kind == 'cash':
        if subtype in ('deposit', 'contribution'):
            return 'deposit'
        if subtype in ('withdrawal', 'distribution'):
            return 'withdrawal'
        if subtype in ('dividend', 'qualified dividend', 'non-qualified dividend'):
            return 'dividend'
        if subtype == 'interest':
            return 'interest'
        if subtype == 'transfer':
            return 'transfer'
    if kind == 'fee' or (kind == 'cash' and (subtype.endswith('fee') or subtype in ('tax', 'tax withheld', 'non-resident tax', 'margin expense'))):
        return 'fee'
    return 'other'


def internal_transfers(records, accounts):
    """Require an explicit peer reference and a unique reciprocal cash amount.

    Amount/date alone is not enough to silently remove external contributions.
    Work across saved dates so a period boundary cannot split a known pair.
    """
    names = [owner['name'].casefold() for owner in accounts.values()]
    masks = [owner.get('mask') for owner in accounts.values()]

    def mentions(tx, peer):
        description = (tx.get('name') or '').casefold()
        name = peer['name'].casefold()
        mask = peer.get('mask') or ''
        return (len(name) >= 8 and names.count(name) == 1 and name in description) or (len(mask) >= 4 and masks.count(mask) == 1 and bool(re.search(r'(?<!\d)'+re.escape(mask)+r'(?!\d)', description)))

    candidates = {}
    for row, tx, security in records:
        if flow_category(tx, security) not in ('deposit', 'withdrawal'):
            continue
        amount = money_minor(tx.get('amount'), tx.get('iso_currency_code'))
        if amount:
            candidates[row['id']] = (row, tx, amount)
    index = {}
    for key, (row, tx, amount) in candidates.items():
        index.setdefault((tx.get('iso_currency_code'), amount), []).append(key)
    matches = {key: [] for key in candidates}
    for key, (row, tx, amount) in candidates.items():
        for other_key in index.get((tx.get('iso_currency_code'), -amount), []):
            peer_row, peer_tx, peer_amount = candidates[other_key]
            if row['account_id'] == peer_row['account_id'] or amount != -peer_amount or tx.get('iso_currency_code') != peer_tx.get('iso_currency_code'):
                continue
            if abs((date.fromisoformat(row['date'])-date.fromisoformat(peer_row['date'])).days) > 3:
                continue
            if mentions(tx, accounts[peer_row['account_id']]) or mentions(peer_tx, accounts[row['account_id']]):
                matches[key].append(other_key)
    return {key: peers[0] for key, peers in matches.items() if len(peers) == 1 and matches[peers[0]] == [key]}


def project_cash_flow(db, account=None, start=None, end=None, search='', category=None, currency=None, page=1):
    where = ["t.removed=0", "a.active=1", "a.type='investment'", "COALESCE(json_extract(t.payload,'$.type'),'')!='cancel'"]
    args = []
    for clause, value in [('t.account_id=?', account)]:
        if value:
            where.append(clause)
            args.append(value)
    source = db.execute('SELECT t.*,a.name AS account_name FROM investment_activity t JOIN accounts a ON a.id=t.account_id WHERE '
                        + ' AND '.join(where) + ' ORDER BY t.date DESC,t.id', args)
    records = [(row, json.loads(row['payload']), json.loads(row['security'])) for row in source]
    owners = {row['id']: dict(row) for row in db.execute("SELECT * FROM accounts WHERE active=1 AND type='investment'")}
    internal = internal_transfers(records, owners)
    totals, rows = {}, []
    excluded_currency = 0
    needle = search.casefold()
    for record, tx, security in records:
        if (start and record['date'] < start) or (end and record['date'] > end):
            continue
        code = tx.get('iso_currency_code')
        amount = money_minor(tx.get('amount'), code)
        group = 'internal' if record['id'] in internal else flow_category(tx, security)
        if code:
            bucket = totals.setdefault(code, {key: {'amount_minor': 0, 'count': 0, 'missing': 0} for key in FLOW_LABELS})
        else:
            excluded_currency += 1
            bucket = None
        if bucket is not None:
            bucket[group]['count'] += 1
            if amount is None:
                bucket[group]['missing'] += 1
            else:
                # Plaid: negative amounts are cash inflows. Preserve reversals.
                bucket[group]['amount_minor'] -= amount
        if category and category != group:
            continue
        if currency and currency != code:
            continue
        if needle and needle not in ' '.join(str(value or '') for value in
                (tx.get('name'), security.get('name'), security.get('ticker_symbol'), record['account_name'])).casefold():
            continue
        rows.append({'id': record['id'], 'account_id': record['account_id'], 'account_name': record['account_name'],
                     'date': record['date'], 'name': tx.get('name') or FLOW_LABELS[group],
                     'category': group, 'type': tx.get('type'), 'subtype': tx.get('subtype'),
                     'paired_activity_id': internal.get(record['id']),
                     'currency': code or tx.get('unofficial_currency_code'), 'amount_minor': amount,
                     'security_name': security.get('name'), 'ticker': security.get('ticker_symbol'),
                     'quantity': tx.get('quantity'), 'price': tx.get('price'),
                     'fees_minor': money_minor(tx.get('fees'), code), 'provider': tx, 'security': security})
    state = db.execute('SELECT activity_at,activity_start,activity_end FROM investment_state WHERE id=1').fetchone()
    return {'totals': totals, 'excluded_currency': excluded_currency, 'total': len(rows),
            'rows': rows[(page-1)*25:page*25], 'page': page, 'page_size': 25,
            'state': dict(state) if state else None}
