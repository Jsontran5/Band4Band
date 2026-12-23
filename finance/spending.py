"""Read-only spending projections shared by manual and imported ledgers."""
from calendar import monthrange
from datetime import date, timedelta


def eligible_spending(tx):
    return (tx['currency'] == 'USD' and not tx.get('pending') and not tx.get('needs_review') and not tx.get('transfer_pair_id')
            and tx['kind'] in {'expense', 'refund'})


def cash_flow_buckets(db, transactions):
    """Use the plan's default for assigned categories without explicit settings."""
    buckets = {}
    if db.execute("SELECT 1 FROM sqlite_schema WHERE name='budget_categories'").fetchone():
        buckets = dict(db.execute('SELECT category_id,bucket FROM budget_categories'))
    return {tx['category_id']: buckets.get(tx['category_id'], 'needs')
            for tx in transactions if tx.get('category_id') and tx['kind'] != 'income'}


def previous_month(month):
    first = date.fromisoformat(month + '-01')
    return (first - timedelta(days=1)).isoformat()[:7] if first > date.min else None


def spending_report(transactions, previous, month, today, *, measure='spending', comparison_month=None, status='posted', start=None, end=None):
    first = date.fromisoformat(month + '-01')
    days = monthrange(first.year, first.month)[1]
    through = days if month < today.isoformat()[:7] else today.day if month == today.isoformat()[:7] else 0
    prior_month = comparison_month or previous_month(month)
    prior_days = monthrange(int(prior_month[:4]), int(prior_month[5:]))[1] if prior_month else 0
    comparison_days = min(through, prior_days) if month >= today.isoformat()[:7] else prior_days
    range_mode = start is not None
    prior_start = prior_end = None
    if range_mode:
        first = start
        through = (end - start).days + 1
        days = through
        if start > date.min and start.toordinal() > through:
            prior_end = start - timedelta(days=1)
            prior_start = prior_end - timedelta(days=through - 1)
        comparison_days = through if prior_start else 0
    def eligible(tx):
        return (tx['currency'] == 'USD' and (status == 'all' or bool(tx.get('pending')) == (status == 'pending')) and not tx.get('needs_review')
                and not tx.get('removed') and not tx.get('transfer_pair_id') and tx['kind'] in (
                    {'income'} if measure == 'income' else {'income', 'expense', 'refund'} if measure == 'cashflow' else {'expense', 'refund'}))

    current = [tx for tx in transactions if eligible(tx) and (start.isoformat() <= tx['date'] <= end.isoformat() if range_mode else tx['date'][:7] == month)]
    # Saved bank entries can be dated ahead of the local calendar. A selected
    # month includes those entries without manufacturing activity on later days.
    plotted_through = through if range_mode else max([through, *[int(tx['date'][8:]) for tx in current]])
    if not range_mode and month >= today.isoformat()[:7]:
        comparison_days = min(plotted_through, prior_days)
    prior = [tx for tx in previous if eligible(tx) and (bool(prior_start) and prior_start.isoformat() <= tx['date'] <= prior_end.isoformat() if range_mode else tx['date'][:7] == prior_month and int(tx['date'][8:]) <= comparison_days)]

    def signed(tx):
        return tx['amount_minor'] * (-1 if (tx['kind'] == 'expense' if measure == 'cashflow' else tx['kind'] == 'refund') else 1)

    def breakdown(source):
        groups = {}
        for tx in current:
            if source == 'merchant':
                label = ' '.join(tx['merchant'].split()) or 'Unknown merchant'
                key = label.casefold()
            elif source == 'bank':
                raw = tx.get('bank_category')
                key = raw or 'uncategorized'
                label = raw.replace('_', ' ').capitalize() if raw else 'Uncategorized'
            else:
                key = str(tx.get('category_id') or 'uncategorized')
                label = tx.get('category_name') or 'Uncategorized'
            group = groups.setdefault(key, {'key': key, 'label': label, 'purchases_minor': 0,
                                            'refunds_minor': 0, 'net_minor': 0, 'transaction_ids': [], 'purchase_transaction_ids': [], 'pending_count': 0, 'pending_purchase_count': 0})
            group['refunds_minor' if tx['kind'] == 'refund' else 'purchases_minor'] += tx['amount_minor']
            group['pending_count'] += int(bool(tx.get('pending')))
            group['pending_purchase_count'] += int(bool(tx.get('pending')) and tx['kind'] != 'refund')
            group['net_minor'] += signed(tx)
            group['transaction_ids'].append(tx['id'])
            if tx['kind'] != 'refund':
                group['purchase_transaction_ids'].append(tx['id'])
        return sorted(groups.values(), key=lambda group: (-abs(group['net_minor']), group['label']))

    cumulative = prior_cumulative = 0
    daily = []
    monthly_points = range_mode and days > 93
    if monthly_points:
        dates = []
        cursor = start.replace(day=1)
        while cursor <= end:
            dates.append(max(cursor, start))
            if cursor.month == 12:
                cursor = date(cursor.year + 1, 1, 1)
            else:
                cursor = cursor.replace(month=cursor.month + 1)
    else:
        dates = [first + timedelta(days=i) for i in range(days)]
    by_date = {}
    for tx in current:
        key = tx['date'][:7] if monthly_points else tx['date']
        by_date.setdefault(key, []).append(tx)
    prior_by_day = {}
    for tx in prior:
        index = (date.fromisoformat(tx['date']) - prior_start).days + 1 if range_mode else int(tx['date'][8:])
        prior_by_day.setdefault(index, []).append(tx)
    for number, day_date in enumerate(dates, 1):
        entries = by_date.get(day_date.isoformat()[:7] if monthly_points else day_date.isoformat(), [])
        purchases = sum(tx['amount_minor'] for tx in entries if tx['kind'] in {'expense', 'income'})
        refunds = sum(tx['amount_minor'] for tx in entries if tx['kind'] == 'refund')
        day_net = sum(signed(tx) for tx in entries)
        cumulative += day_net
        prior_cumulative += sum(signed(tx) for tx in prior_by_day.get(number, []))
        point_date = min(end, day_date.replace(day=monthrange(day_date.year, day_date.month)[1])) if monthly_points else day_date
        daily.append({'day': number, 'date': point_date.isoformat(), 'purchases_minor': purchases,
                      'refunds_minor': refunds, 'net_minor': day_net if number <= plotted_through else None,
                      'cumulative_minor': cumulative if number <= plotted_through else None,
                      'previous_cumulative_minor': prior_cumulative if prior and number <= comparison_days and not monthly_points else None,
                      'pending_count': sum(bool(tx.get('pending')) for tx in entries),
                      'transaction_ids': [tx['id'] for tx in entries]})
    purchases = sum(tx['amount_minor'] for tx in current if tx['kind'] in {'expense', 'income'})
    refunds = sum(tx['amount_minor'] for tx in current if tx['kind'] == 'refund')
    net = sum(signed(tx) for tx in current)
    previous_net = sum(signed(tx) for tx in prior) if prior else None
    comparison = []
    running = 0
    if prior and not monthly_points:
        for number in range(1, comparison_days + 1):
            running += sum(signed(tx) for tx in prior_by_day.get(number, []))
            comparison.append({'day': number, 'cumulative_minor': running})
    periods = {}
    for tx in current:
        bucket = periods.setdefault(tx['date'][:7], {'month': tx['date'][:7], 'net_minor': 0, 'income_minor': 0, 'spending_minor': 0, 'transaction_ids': []})
        bucket['net_minor'] += signed(tx)
        bucket['income_minor'] += tx['amount_minor'] if tx['kind'] == 'income' else 0
        bucket['spending_minor'] += tx['amount_minor'] * (-1 if tx['kind'] == 'refund' else 1) if tx['kind'] in {'expense', 'refund'} else 0
        bucket['transaction_ids'].append(tx['id'])
    return {'range_start': start.isoformat() if range_mode else first.isoformat(),
            'range_end': end.isoformat() if range_mode else f'{month}-{days:02}', 'is_range': range_mode,
            'point_interval': 'month' if monthly_points else 'day', 'elapsed_days': through,
            'comparison_start': prior_start.isoformat() if prior_start else None,
            'comparison_end': prior_end.isoformat() if prior_end else None,
            'periods': sorted(periods.values(), key=lambda row: row['month']),
            'status': status, 'posted_minor': sum(signed(tx) for tx in current if not tx.get('pending')),
            'pending_minor': sum(signed(tx) for tx in current if tx.get('pending')),
            'posted_count': sum(not tx.get('pending') for tx in current), 'pending_count': sum(bool(tx.get('pending')) for tx in current),
            'measure': measure, 'kind_ids': {kind: [tx['id'] for tx in current if tx['kind'] == kind] for kind in ('income', 'expense', 'refund')},
            'income_minor': sum(tx['amount_minor'] for tx in current if tx['kind'] == 'income'),
            'spending_minor': sum(tx['amount_minor'] * (-1 if tx['kind'] == 'refund' else 1) for tx in current if tx['kind'] in {'expense', 'refund'}),
            'month': month, 'days': len(dates), 'through_day': through, 'comparison_month': prior_month if not range_mode else None,
            'comparison_days': 0 if monthly_points else comparison_days, 'purchases_minor': purchases, 'refunds_minor': refunds,
            'net_minor': net, 'average_minor': round(net / through) if through else None,
            'previous_minor': previous_net, 'change_minor': net - previous_net if previous_net is not None else None,
            'change_percent': (net - previous_net) / previous_net * 100 if previous_net and previous_net > 0 else None,
            'daily': daily, 'comparison_daily': comparison, 'eligible_ids': [tx['id'] for tx in current],
            'categories': breakdown('local'), 'bank_categories': breakdown('bank'), 'merchants': breakdown('merchant')}
