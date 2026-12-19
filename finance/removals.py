"""Keep a local, reversible record of bank-feed removals."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .db import connect


def initialize_removals(db):
    db.execute("""CREATE TABLE IF NOT EXISTS removal_events(
    id INTEGER PRIMARY KEY, transaction_id TEXT NOT NULL,
    action TEXT NOT NULL, recorded_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS removal_lookup ON removal_events(transaction_id,id)")
    # Older versions did not record why or when these entries disappeared.
    db.execute("""INSERT INTO removal_events(transaction_id,action,recorded_at)
        SELECT t.id,'legacy',? FROM transactions t
        WHERE removed=1 AND pending=0 AND account_id NOT LIKE 'm:%'
        AND NOT EXISTS (SELECT 1 FROM removal_events e WHERE e.transaction_id=t.id)""", (stamp(),))


def stamp():
    return datetime.now(timezone.utc).isoformat()


def log(db, key, action):
    db.execute("INSERT INTO removal_events(transaction_id,action,recorded_at) VALUES (?,?,?)",
               (key, action, stamp()))


def latest(db, key):
    row = db.execute("SELECT action FROM removal_events WHERE transaction_id=? AND action!='replay' ORDER BY id DESC LIMIT 1",
                     (key,)).fetchone()
    return row[0] if row else None


def candidates(db, key):
    return [dict(row) for row in db.execute("""
        SELECT b.rowid AS id,b.name,b.date,b.pending FROM transactions a JOIN transactions b
        ON a.account_id=b.account_id AND a.currency=b.currency AND a.amount_minor=b.amount_minor
        WHERE a.id=? AND b.id<>a.id AND b.removed=0
        AND abs(julianday(a.date)-julianday(b.date))<=7 ORDER BY b.date,b.id
    """, (key,))]


def reconcile_sync(db, imported, superseded, removed):
    """Run after the whole feed update, inside the cursor transaction."""
    gone = set(superseded) | {item['transaction_id'] for item in removed}
    for key in set(imported) - gone:
        if latest(db, key) not in (None, 'returned'):
            log(db, key, 'returned')
    for key in sorted(gone):
        row = db.execute("SELECT pending FROM transactions WHERE id=?", (key,)).fetchone()
        if row is None:
            continue
        if row[0]:
            db.execute("UPDATE transactions SET removed=1 WHERE id=?", (key,))
            log(db, key, 'superseded' if key in superseded else 'pending_removed')
        else:
            # A bank removal alone is insufficient evidence to discard a posted entry.
            # Preserve explicit decisions even when sync replays a removal.
            prior = latest(db, key)
            decided = prior in ('dismissed', 'restored', 'kept', 'possible_duplicate')
            db.execute("UPDATE transactions SET removed=? WHERE id=?",
                       (int(prior in ('dismissed', 'possible_duplicate')), key))
            log(db, key, 'replay' if decided else 'review')
    # A replacement may arrive in a later sync. Only quarantine strong matches.
    for key, name, hidden in db.execute("""SELECT t.id,t.name,t.removed FROM transactions t
        JOIN removal_events e ON e.id=(SELECT max(id) FROM removal_events
            WHERE transaction_id=t.id AND action!='replay')
        WHERE e.action IN ('review','possible_duplicate') AND t.pending=0""").fetchall():
        # Two removed records cannot corroborate each other.
        matches = db.execute("""SELECT b.name FROM transactions a JOIN transactions b
            ON a.account_id=b.account_id AND a.currency=b.currency AND a.amount_minor=b.amount_minor
            WHERE a.id=? AND b.id<>a.id AND b.removed=0 AND b.pending=0
            AND abs(julianday(a.date)-julianday(b.date))<=7
            AND coalesce((SELECT action FROM removal_events WHERE transaction_id=b.id
                AND action!='replay' ORDER BY id DESC LIMIT 1),'returned')='returned'""", (key,))
        duplicate = any(m[0].casefold() == name.casefold() for m in matches)
        if duplicate != bool(hidden):
            db.execute("UPDATE transactions SET removed=? WHERE id=?", (int(duplicate), key))
            log(db, key, 'possible_duplicate' if duplicate else 'review')


def balance_check(db, account, currency, first):
    """Compare two signed balance snapshots with posted cash movements between dates."""
    query = """SELECT s.date,b.balance_minor FROM preview_snapshot_accounts b
        JOIN preview_snapshots s ON s.id=b.snapshot_id
        WHERE b.account_id=? AND b.currency=? AND b.balance_minor IS NOT NULL """
    start = db.execute(query + "AND s.date<? ORDER BY s.date DESC,s.id DESC LIMIT 1",
                       (account, currency, first)).fetchone()
    end = db.execute(query + "ORDER BY s.date DESC,s.id DESC LIMIT 1", (account, currency)).fetchone()
    if not start or not end or end[0] < first:
        return None
    other, flagged = db.execute("""SELECT
        coalesce(sum(CASE WHEN e.action IS NULL OR e.action='returned' THEN t.amount_minor ELSE 0 END),0),
        coalesce(sum(CASE WHEN e.action IS NOT NULL AND e.action!='returned' THEN t.amount_minor ELSE 0 END),0)
        FROM transactions t LEFT JOIN removal_events e
        ON e.id=(SELECT max(id) FROM removal_events WHERE transaction_id=t.id AND action!='replay')
        WHERE t.account_id=? AND t.currency=? AND t.pending=0 AND t.date>? AND t.date<=?
        AND (t.removed=0 OR e.action IS NOT NULL)""", (account, currency, start[0], end[0])).fetchone()
    gap = start[1] - end[1] - other
    return dict(start=start[0], end=end[0], without=abs(gap), including=abs(gap-flagged))


def records(db):
    items = []
    checks = {}
    for row in db.execute("""SELECT t.rowid AS id,t.id AS key,t.date,t.name,t.amount_minor,t.currency,
            a.name AS account,t.account_id,a.type,t.removed,e.action,e.id AS version
        FROM transactions t JOIN accounts a ON a.id=t.account_id
        JOIN removal_events e ON e.id=(SELECT max(id) FROM removal_events WHERE transaction_id=t.id AND action!='replay')
        WHERE t.pending=0 AND e.action!='returned' ORDER BY t.date,t.id"""):
        item = dict(row)
        key = item.pop('key')
        account = item.pop('account_id')
        scope = (account, item['currency'])
        if item.pop('type') in ('depository', 'credit') and scope not in checks:
            checks[scope] = balance_check(db, *scope, item['date'])
        check = checks.get(scope)
        item['balance'] = check if check and item['date'] <= check['end'] else None
        item['matches'] = candidates(db, key)
        items.append(item)
    return items[::-1]


class Decision(BaseModel):
    version: int
    action: Literal['restore', 'keep', 'dismiss']
    confirm_duplicate: bool = False


def removal_router(path, initialize):
    router = APIRouter(prefix='/removals')

    @router.get('')
    def review():
        initialize()
        with connect(path) as db:
            events = [dict(row) for row in db.execute("""SELECT e.id,e.recorded_at,e.action,t.name,t.date,
                a.name AS account,t.amount_minor,t.currency FROM removal_events e
                JOIN transactions t ON t.id=e.transaction_id JOIN accounts a ON a.id=t.account_id
                ORDER BY e.id DESC LIMIT 100""")]
            return dict(items=records(db), events=events)

    @router.post('/{row_id}')
    def decide(row_id: int, decision: Decision):
        initialize()
        with connect(path, write=True) as db:
            row = db.execute("""SELECT t.id,t.removed,e.action FROM transactions t JOIN removal_events e
                ON e.id=(SELECT max(id) FROM removal_events WHERE transaction_id=t.id AND action!='replay')
                WHERE t.rowid=? AND e.id=? AND t.pending=0 AND e.action!='returned'""",
                (row_id, decision.version)).fetchone()
            if not row or (decision.action == 'restore' and not row[1]) or (
                decision.action == 'keep' and row[1]
            ):
                raise HTTPException(409, 'This entry changed. Refresh the review.')
            if decision.action != 'dismiss' and candidates(db, row[0]) and not decision.confirm_duplicate:
                raise HTTPException(409, 'Check the matching transactions before including this entry.')
            db.execute("UPDATE transactions SET removed=? WHERE id=?", (int(decision.action=='dismiss'), row[0]))
            log(db, row[0], {'dismiss':'dismissed', 'keep':'kept', 'restore':'restored'}[decision.action])
            return {'ok': True}

    return router
