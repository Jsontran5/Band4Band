"""Run from the repository root with python -B -m financial_advisor."""
import argparse
from datetime import date
import re
import sqlite3
import sys

from . import (DATABASE, PROFILE, accounts, balance_report, budget, cashflow,
               investments, period, preview_transactions, reader)
from .maintenance import ProfileError, Request, difference, edit, read_private, review, save
from .refresh import account_list, ledger_review


def maintain(command, apply, today):
    if command == "history":
        return read_private(PROFILE.with_name("PROFILE_HISTORY.md")) or "No recorded profile changes."
    before = read_private(PROFILE)
    if command == "profile":
        return "\n".join([*review(before, today), before])
    if sys.stdin.isatty():
        raise ProfileError("Pipe a JSON change request to update on standard input.")
    request = Request.model_validate_json(sys.stdin.read())
    ledger = None
    if request.ledger is not None:
        with reader(DATABASE) as db:
            ledger = account_list(accounts(db))
    after = edit(before, request, today, ledger)
    diff = difference(before, after)
    if not diff:
        return "No profile changes."
    if not apply:
        return "Preview only. Nothing saved.\n" + diff
    save(PROFILE, before, after, today)
    return "Saved the private profile and recorded the changes in private history."


def main():
    parser = argparse.ArgumentParser(description="Read-only ledger reports and private profile maintenance.",
                                     allow_abbrev=False)
    parser.add_argument("report", nargs="?", default="snapshot",
                        choices=["snapshot", "brief", "spending", "budget", "debt", "investments",
                                 "profile", "refresh", "history", "update"])
    parser.add_argument("--apply", action="store_true", help="Save an explicit update from JSON on stdin")
    dates = parser.add_mutually_exclusive_group()
    dates.add_argument("--month", metavar="YYYY-MM")
    dates.add_argument("--quarter", metavar="YYYY-QN")
    dates.add_argument("--last-quarter", action="store_true")
    parser.add_argument("--goal", help="Cash surplus target in USD for the selected period")
    parser.add_argument("--merchants", action="store_true", help="Also show the ten largest merchant totals")
    args = parser.parse_args()
    today = date.today()
    if args.apply and args.report != "update":
        parser.error("--apply is only valid with update")
    if args.report != "spending" and (args.merchants or args.goal or args.quarter or args.last_quarter):
        parser.error("Use spending for quarter, goal and merchant options.")
    if args.month and args.report not in ("spending", "budget"):
        parser.error("--month applies to spending or budget. Account balances are always the latest saved.")
    goal = None
    if args.goal is not None:
        if not re.fullmatch(r"[0-9]{1,10}(?:[.][0-9]{1,2})?", args.goal):
            parser.error("Use a nonnegative dollar amount, for example 500.00")
        whole, _, cents = args.goal.partition(".")
        goal = int(whole) * 100 + int(cents.ljust(2, "0"))
    try:
        start, end = period(today, args.month, args.quarter, args.last_quarter)
    except (ValueError, OverflowError):
        parser.error("Choose a current or past month (YYYY-MM) or quarter (YYYY-Q1 to YYYY-Q4).")

    lines = [f"# Band4Band private report | {today}", "Saved production data only. No bank refresh."]
    try:
        if args.report in ("profile", "history", "update"):
            print(maintain(args.report, args.apply, today))
            return
        personal = args.report in ("brief", "refresh")
        with reader(DATABASE) as db:
            if personal or args.report in ("snapshot", "debt"):
                balances = accounts(db)
                lines.extend(balance_report(balances, args.report == "debt"))
            if args.report == "investments":
                lines.extend(investments(db))
            if personal or args.report in ("snapshot", "spending", "budget"):
                rows = preview_transactions(db, None)
                if args.report != "budget":
                    lines.extend(cashflow(rows, start, end, today, goal, args.merchants))
                if personal or args.report == "budget":
                    lines.extend(budget(db, rows, start, end))
        if personal:
            text = read_private(PROFILE)
            lines.extend(review(text, today))
            if args.report == "refresh":
                lines.extend(ledger_review(text, balances, rows, today))
            lines.extend(["", text or "No private profile provided."])
    except ProfileError as exc:
        parser.error(str(exc))
    except (OSError, sqlite3.Error, ValueError, KeyError, ArithmeticError, TypeError, OverflowError):
        if args.report == "update":
            parser.error("Could not process private update. Check JSON, dates, profile and history.")
        parser.error("Cannot read the saved report. Check the production database, schema and local profile. No repair attempted.")

    print("\n".join(lines))


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8-sig")
    sys.stdout.reconfigure(encoding='utf-8')
    main()
