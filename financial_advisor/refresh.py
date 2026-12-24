"""Compare the saved ledger to reviewed context without changing either."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import median
import re

from . import label, money
from .maintenance import CHECKPOINT, digest, sections


def account_list(accounts):
    # Keep names and loan status, never provider IDs, balances or transaction text.
    items = []
    for row in accounts:
        status = ""
        if row["type"] == "loan":
            amount = row["balance_minor"]
            status = " (unknown)" if amount is None else " (zero recorded)" if amount == 0 else " (nonzero)"
        items.append(f"- {label(row['type'])}: {label(row['name'])}{status}")
    return "\n".join(sorted(items))


def ledger_review(profile, accounts, rows, today):
    current = account_list(accounts)
    previous = sections(profile)[1].get(CHECKPOINT, "").partition("\n\n")[2]
    lines = ["## Ledger review"]
    if not current:
        lines.append("No active accounts. Check coverage before updating.")
    elif previous != current:
        lines.append(f"Account list revision {digest(current)}")
        if not previous:
            lines += ["No previous list. Proposed starting point", current]
        else:
            old, new = Counter(previous.splitlines()), Counter(current.splitlines())
            for prefix, changes in (("New or changed", new-old), ("Missing or changed", old-new)):
                lines += [f"{prefix} {item}" for item in changes.elements()]
    else:
        lines.append("No changes to reviewed account names or loan status.")
    lines.append("A rename can look like a new account. Zero recorded does not prove closure.")

    first = today.replace(day=1)
    months = []
    for _ in range(3):
        first = (first - timedelta(days=1)).replace(day=1)
        months.insert(0, first.isoformat()[:7])
    costs = defaultdict(Counter)
    checks = defaultdict(list)
    for row in rows:
        if (row["currency"] != "USD" or row["pending"] or row["needs_review"] or row["date"] > today.isoformat()
                or row.get("transfer_pair_id") or row.get("removed")):
            continue
        name = row.get("category_name") or ""
        month = row["date"][:7]
        if row["kind"] == "income" and re.search(r"paycheck|payroll|salary|wages", name, re.I):
            checks[name].append((row["date"], row["amount_minor"]))
        if month in months and row["kind"] in ("expense", "refund"):
            key = " ".join((row.get("merchant") or "").casefold().split())
            if key:
                costs[key][month] += row["amount_minor"] * (-1 if row["kind"] == "refund" else 1)

    lines.append("Possible changes only. Check partial coverage, reimbursements and one-offs.")
    for name, entries in checks.items():
        # Split payroll can reach different accounts on adjacent banking days.
        deposits = []
        for stamp, amount in sorted(entries):
            day = date.fromisoformat(stamp)
            if deposits and (day - deposits[-1][0]).days <= 1:
                deposits[-1][1] += amount
            else:
                deposits.append([day, amount])
        recent = deposits[-1]
        if len(deposits) < 3:
            lines.append(f"- {label(name)}: too few labeled deposits to establish a trend.")
        else:
            prior = round(median([value for _, value in deposits[-4:-1]]))
            if prior > 0 and abs(recent[1]-prior)*10 >= prior:
                lines.append(f"- {label(name)}: {money(recent[1])} on {recent[0]} vs prior median "
                             f"{money(prior)}. Verify pay frequency and deductions before inferring salary.")
    lines.append(f"Repeated merchant totals, {', '.join(months)} (complete calendar months, USD)")
    for name, amounts in sorted(costs.items()):
        a, b, c = [amounts[m] for m in months]
        if a <= 0 and b > 0 and c > 0:
            flag = "possibly new"
        elif a > 0 and b > 0 and abs(2*c-a-b) >= max(2000, (a+b)*0.2):
            flag = "changed"
        else:
            continue
        lines.append(f"- {label(name)} ({flag}): {money(a)}, {money(b)}, {money(c)}")
    return lines
