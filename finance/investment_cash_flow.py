"""Read-only, currency-separated cash activity from saved investment events."""
import json

from .investments import money_minor


FLOW_LABELS = {
    'deposit': 'Deposits & cash contributions', 'withdrawal': 'Withdrawals & cash distributions',
    'dividend': 'Cash dividends', 'interest': 'Cash interest',
    'buy': 'Purchases', 'sell': 'Sales', 'reinvestment': 'Reinvestments',
    'fee': 'Fees & taxes', 'transfer': 'Transfers', 'other': 'Other activity',
}


def flow_category(tx):
    kind, subtype = tx.get('type'), tx.get('subtype') or ''
    # A contribution can include a security purchase; it is not a cash deposit.
    if kind == 'buy':
        return 'reinvestment' if subtype in ('dividend reinvestment', 'interest reinvestment', 'long-term capital gain reinvestment', 'short-term capital gain reinvestment') else 'buy'
    if kind == 'sell':
        return 'sell'
    if kind == 'transfer':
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


def project_cash_flow(db, account=None, start=None, end=None, search='', category=None, currency=None, page=1):
    where = ["t.removed=0", "a.active=1", "a.type='investment'", "COALESCE(json_extract(t.payload,'$.type'),'')!='cancel'"]
    args = []
    for clause, value in [('t.account_id=?', account), ('t.date>=?', start), ('t.date<=?', end)]:
        if value:
            where.append(clause)
            args.append(value)
    source = db.execute('SELECT t.*,a.name AS account_name FROM investment_activity t JOIN accounts a ON a.id=t.account_id WHERE '
                        + ' AND '.join(where) + ' ORDER BY t.date DESC,t.id', args)
    totals, rows = {}, []
    excluded_currency = 0
    needle = search.casefold()
    for record in source:
        tx, security = json.loads(record['payload']), json.loads(record['security'])
        code = tx.get('iso_currency_code')
        amount = money_minor(tx.get('amount'), code)
        group = flow_category(tx)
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
                     'currency': code or tx.get('unofficial_currency_code'), 'amount_minor': amount,
                     'security_name': security.get('name'), 'ticker': security.get('ticker_symbol'),
                     'quantity': tx.get('quantity'), 'price': tx.get('price'),
                     'fees_minor': money_minor(tx.get('fees'), code), 'provider': tx, 'security': security})
    state = db.execute('SELECT activity_at,activity_start,activity_end FROM investment_state WHERE id=1').fetchone()
    return {'totals': totals, 'excluded_currency': excluded_currency, 'total': len(rows),
            'rows': rows[(page-1)*25:page*25], 'page': page, 'page_size': 25,
            'state': dict(state) if state else None}
