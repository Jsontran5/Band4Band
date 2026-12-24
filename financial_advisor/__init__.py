"""Local, read-only Band4Band reporting. Never import finance.api or run startup."""
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
import sqlite3

from finance.budgeting import config, overview_budgets
from finance.category_management import catalog
from finance.investments import money_minor
from finance.ledger import monthly_activity, totals
from finance.sandbox_preview import preview_transactions
from finance.spending import spending_report

ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / "data/finance.plaid-live.db"
PROFILE = ROOT / "context_docs/financial_advisor/PROFILE.md"

TABLES = frozenset("""
    accounts connection_accounts manual_debt_mirror liability_details
    transactions transaction_details preview_edits transfer_links preview_categories
    budget_categories budget_settings budget_targets preview_budgets category_lifecycle
    investment_holdings
""".split())


def authorize(action, table, column, schema, source):
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and schema == "main" and table in TABLES:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and column in {"coalesce", "abs", "json_extract"}:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


@contextmanager
def reader(path):
    # One consistent view, including committed WAL changes. Never create or migrate a DB.
    db = sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True, timeout=3)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        db.set_authorizer(authorize)
        yield db
    finally:
        db.close()


def label(value):
    # Treat imported names as data, including terminal controls and Markdown pipes.
    return " ".join("".join(c if c.isprintable() else " " for c in str(value)).split()).replace("|", "/")[:120]


def money(cents):
    if cents is None:
        return "unknown"
    return ("-" if cents < 0 else "") + f"${abs(cents) // 100:,}.{abs(cents) % 100:02d}"


def local_day(stamp):
    if not stamp:
        return "unknown"
    if len(stamp) == 10:
        return date.fromisoformat(stamp).isoformat()
    return datetime.fromisoformat(stamp).astimezone().date().isoformat()


def accounts(db):
    # Same active accounts, signed balances and inclusion rule as preview_accounts.
    # Skip its freshness helper because it reads the entire connection record.
    return [dict(row) for row in db.execute("""
        SELECT a.name, a.type, a.subtype, a.currency, a.current_minor AS balance_minor,
               a.checked_at, a.source, coalesce(m.included,1) AS include_in_net_worth,
               coalesce(json_extract(d.payload,'$.apr_percent'),
                        json_extract(l.payload,'$.interest_rate_percentage'),
                        json_extract(l.payload,'$.interest_rate.percentage')) AS apr,
               json_extract(d.payload,'$.principal_balance_minor') AS principal
        FROM accounts a LEFT JOIN connection_accounts m ON m.account_id=a.id
        LEFT JOIN manual_debt_mirror d ON d.account_id=a.id
        LEFT JOIN liability_details l ON l.account_id=a.id
        WHERE a.active=1 ORDER BY a.type,a.name
    """)]


def balance_report(rows, debt_only=False):
    included = [r for r in rows if r["include_in_net_worth"] and r["currency"] == "USD"
                and r["balance_minor"] is not None]
    summary = totals(rows)
    lines = ["## Latest saved balances (USD)"]
    if not debt_only:
        lines += [f"Assets {money(summary['assets_minor'])} | Liabilities {money(summary['liabilities_minor'])}"
                  f" | Net worth {money(summary['net_worth_minor'])}"]
    for kind, title in (("depository", "Deposits"), ("investment", "Investments"),
                        ("loan", "Loans"), ("credit", "Cards")):
        if debt_only and kind not in ("loan", "credit"):
            continue
        group = [r for r in included if r["type"] == kind]
        if group:
            lines.append(f"- {title} (signed): {money(sum(r['balance_minor'] for r in group))}")
    lines += ["", "Account | Type | Signed balance | Saved locally on | Source | APR / check",
              "---|---|---:|---|---|---"]
    for row in rows:
        if debt_only and row["type"] not in ("loan", "credit"):
            continue
        amount = row["balance_minor"]
        note = "" if row["apr"] is None else f"{Decimal(str(row['apr'])):.2f}%"
        if row["type"] == "loan" and amount is not None and row["principal"] not in (None, -amount):
            note += " Principal field differs. Verify with servicer."
        if row not in included:
            note += " Excluded from totals."
        value = money(amount) if row["currency"] == "USD" else "non-USD"
        lines.append(" | ".join(map(label, [row["name"], row["type"], value,
                                           local_day(row["checked_at"]), row["source"], note or "-"])))
    lines += ["", "Only included active USD accounts with known balances count. "
              "Manual entries can be stale. Saved balances are not payoff quotes."]
    if len(included) != len(rows) or not included:
        lines.append(f"Coverage: {len(included)} of {len(rows)} accounts counted. Totals may be incomplete.")
    return lines


def period(today, month=None, quarter=None, last_quarter=False):
    if last_quarter:
        prev = today.replace(month=1 + 3 * ((today.month - 1) // 3), day=1) - timedelta(days=1)
        quarter = f"{prev.year}-Q{(prev.month-1)//3+1}"
    if quarter:
        year, q = quarter.split("-Q")
        if q not in ("1", "2", "3", "4") or len(year) != 4:
            raise ValueError("invalid quarter")
        start = date(int(year), 3 * int(q) - 2, 1)
        months = 3
    else:
        start = date.fromisoformat((month or today.isoformat()[:7]) + "-01")
        months = 1
    if start > today or (month is not None and start.isoformat()[:7] != month):
        raise ValueError("invalid month")
    n = start.month - 1 + months
    end = date(start.year + n // 12, n % 12 + 1, 1) - timedelta(days=1)
    return start, min(end, today)


def cashflow(rows, start, end, today, goal=None, merchants=False):
    month = start.isoformat()[:7]

    def report(measure, status="posted"):
        return spending_report(rows, [], month, today, measure=measure, status=status, start=start, end=end)

    posted = report("cashflow")
    pending = report("spending", "pending")
    spend = report("spending")
    net = posted["net_minor"]
    review = sum(1 for r in rows if start.isoformat() <= r["date"] <= end.isoformat()
                 and r["needs_review"] and not r["pending"])
    latest = max((r["date"] for r in rows if r["date"] <= today.isoformat()), default="none")
    lines = [f"## Cash flow {start} through {end} (USD)",
             f"Posted income {money(posted['income_minor'])} | Net spending {money(spend['net_minor'])}"
             f" | Cash flow {money(net)}",
             f"Pending net spending {money(pending['net_minor'])} excluded. "
             f"Posted items awaiting review: {review}. Latest ledger entry overall: {latest}.",
             "Refunds reduce spending. Transfers and investment activity are excluded."]
    if not posted["posted_count"]:
        lines.append("No eligible posted activity. Check coverage before drawing conclusions.")
    if goal is not None:
        gap = max(0, goal - net)
        lines += [f"Cash surplus target {money(goal)} | Gap vs posted cash flow {money(gap)}",
                  f"Gap if pending spending posts unchanged: {money(max(0, goal-net+pending['net_minor']))}.",
                  "This measures a surplus target, not extra savings vs a baseline. "
                  "It excludes future bills and paychecks. Past purchases cannot be cut retroactively."]
    if start.month != end.month or start.year != end.year:
        for p in posted["periods"]:
            lines.append(f"- {p['month']}: income {money(p['income_minor'])}, "
                         f"spending {money(p['spending_minor'])}, net {money(p['net_minor'])}")
    lines.append("### Posted income by custom category")
    for item in report("income")["categories"]:
        lines.append(f"- {label(item['label'])}: {money(item['net_minor'])}")
    for key, title in [("categories", "Spending by custom category"), ("bank_categories", "Bank classification of the same spending"),
                       ("merchants", "Largest merchant totals")]:
        if key == "merchants" and not merchants:
            continue
        lines.append(f"### {title}")
        for item in spend[key][:10 if key == "merchants" else None]:
            lines.append(f"- {label(item['label'])}: {money(item['net_minor'])}")
    return lines


def budget(db, rows, start, end):
    month = start.isoformat()[:7]
    selected = [r for r in rows if start.isoformat() <= r["date"] <= end.isoformat()]
    income, _, actual = monthly_activity(selected)
    limits = dict(db.execute("SELECT category_id,limit_minor FROM preview_budgets WHERE month=?", (month,)))
    categories = [dict(c, actual_minor=actual.get(c["id"], 0), limit_minor=limits.get(c["id"]))
                  for c in catalog(db, True) if c["kind"] == "expense"]
    plans, method = overview_budgets(db, True, month, categories)
    lines = [f"## Budget {month} ({method}) through {end}", "Posted spending vs monthly limits or targets. Not available funds."]
    if method == "ratio":
        ratios = config(db)["ratios"]
        lines.append("Guide (needs / wants / savings): " + " / ".join(f"{n}%" for n in ratios))
    lines.append(f"Posted income {money(income)} | Uncategorized spending {money(actual.get(None, 0))}")
    buckets = dict(db.execute("SELECT category_id,bucket FROM budget_categories"))
    planned = {row["id"] for row in plans}
    for row in plans + [c for c in categories if c["id"] not in planned and c["actual_minor"]]:
        limit = row.get("target_minor") if method != "categories" else row["limit_minor"]
        amount = row["actual_minor"]
        if amount or limit is not None:
            bucket = label(buckets.get(row["id"], "needs"))
            lines.append(f"- {label(row['name'])} ({bucket}): {money(amount)}" +
                         (f" of {money(limit)} (difference {money(limit-amount)})" if limit is not None else ""))
    return lines


def investments(db):
    groups = {}
    missing = 0
    for row in db.execute("""
        SELECT coalesce(json_extract(h.security,'$.ticker_symbol'),json_extract(h.security,'$.name')) AS label,
               json_extract(h.payload,'$.iso_currency_code') AS currency,
               json_extract(h.payload,'$.institution_value') AS value, h.retrieved_at
        FROM investment_holdings h JOIN accounts a ON a.id=h.account_id
        LEFT JOIN connection_accounts m ON m.account_id=a.id
        WHERE a.active=1 AND a.type='investment' AND a.currency='USD' AND coalesce(m.included,1)=1
    """):
        value = money_minor(row["value"], "USD") if row["currency"] == "USD" else None
        if value is None:
            missing += 1
            continue
        key = row["label"] or "Unnamed"
        amount, stamp = groups.get(key, (0, local_day(row["retrieved_at"])))
        groups[key] = amount + value, min(stamp, local_day(row["retrieved_at"]))
    total = sum(amount for amount, _ in groups.values())
    balance = sum(a["balance_minor"] for a in accounts(db) if a["type"] == "investment"
                  and a["include_in_net_worth"] and a["currency"] == "USD" and a["balance_minor"] is not None)
    lines = [f"## Reported USD holdings {money(total)}",
             f"Investment account balances {money(balance)} | Balances minus holdings {money(balance-total)}",
             f"Missing or non-USD positions skipped: {missing}. "
             "Weights use reported positions only. Do not add these values to account balances."]
    for key, (value, stamp) in sorted(groups.items(), key=lambda pair: -pair[1][0]):
        weight = f" ({value/total:.1%})" if total > 0 else ""
        lines.append(f"- {label(key)}: {money(value)}{weight}, oldest retrieval {stamp}")
    return lines
