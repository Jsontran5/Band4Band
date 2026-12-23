"""Filtered, read-only reports; shared across Manual, Sandbox and Live."""
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query

from .db import connect
from .spending import previous_month, spending_report

Month = Annotated[str, Query(pattern=r'^[0-9]{4}-(0[1-9]|1[0-2])$')]


def analytics_router(database, transactions, initialize=lambda: None):
    router = APIRouter()

    @router.get('/analytics')
    def report(month: Month, measure: Literal['spending', 'income', 'cashflow'] = 'spending',
               comparison: Month | None = None, account: Annotated[list[int] | None, Query()] = None,
               category: str = 'all', status: Literal['posted', 'pending', 'all'] = 'posted',
               start: date | None = None, end: date | None = None, all_time: bool = False):
        if month.startswith('0000') or comparison and comparison.startswith('0000'):
            raise HTTPException(422, 'Choose a valid reporting month.')
        if category not in {'all', 'uncategorized'} and (not category.isdecimal() or int(category) < 1):
            raise HTTPException(422, 'Choose a valid category.')
        if comparison and comparison >= month:
            raise HTTPException(422, 'Choose a comparison month before the reporting month.')
        if all_time and (start or end) or bool(start) != bool(end):
            raise HTTPException(422, 'Choose both start and end dates, or all time.')
        if start and (start > end or (end-start).days > 36600):
            raise HTTPException(422, 'Choose an ordered date range up to 100 years.')
        if comparison and (start or all_time):
            raise HTTPException(422, 'Date ranges compare with the preceding period automatically.')
        initialize()
        prior = comparison or previous_month(month)

        def selected(rows):
            return [tx for tx in rows if (not account or tx['account_id'] in account)
                    and (category == 'all' or (tx.get('category_id') is None if category == 'uncategorized'
                                              else tx.get('category_id') == int(category)))]

        with connect(database) as db:
            if start or all_time:
                rows = selected(transactions(db, None))
                if all_time:
                    saved_dates = [date.fromisoformat(tx['date']) for tx in rows]
                    end = max(saved_dates, default=date.today())
                    start = min(saved_dates, default=end)
                    if (end-start).days > 36600:
                        raise HTTPException(422, 'Saved history exceeds 100 years. Choose a narrower custom range.')
                result = spending_report(rows, [] if all_time else rows, month, date.today(), measure=measure, status=status, start=start, end=end)
                if all_time:
                    result.update(previous_minor=None, change_minor=None, change_percent=None, comparison_start=None, comparison_end=None, comparison_days=0)
            else:
                rows = selected(transactions(db, month))
                result = spending_report(rows, selected(transactions(db, prior)) if prior else [], month, date.today(), measure=measure, comparison_month=prior, status=status)
            ids = set(result['eligible_ids'])
            result['transactions'] = [tx for tx in rows if tx['id'] in ids]
            if measure == 'cashflow':
                # Same category defaults as the plan, without loading funding or changing it.
                buckets = {}
                if db.execute("SELECT 1 FROM sqlite_schema WHERE name='budget_categories'").fetchone():
                    buckets = dict(db.execute('SELECT category_id,bucket FROM budget_categories'))
                result['budget_buckets'] = {
                    tx['category_id']: buckets.get(tx['category_id'], 'needs')
                    for tx in result['transactions'] if tx.get('category_id') and tx['kind'] != 'income'
                }
            return result

    return router
