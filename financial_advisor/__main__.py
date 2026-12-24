"""Run from the repository root with python -B -m financial_advisor."""
import argparse
from datetime import date
import re
import sqlite3
import sys

from . import (DATABASE, PROFILE, accounts, balance_report, budget, cashflow,
               investments, period, preview_transactions, reader)


def main():
    parser = argparse.ArgumentParser(description="Read-only USD reports from the local production ledger.")
    parser.add_argument("report", nargs="?", default="snapshot",
                        choices=["snapshot", "brief", "spending", "budget", "debt", "investments"])
    dates = parser.add_mutually_exclusive_group()
    dates.add_argument("--month", metavar="YYYY-MM")
    dates.add_argument("--quarter", metavar="YYYY-QN")
    dates.add_argument("--last-quarter", action="store_true")
    parser.add_argument("--goal", help="Cash surplus target in USD for the selected period")
    parser.add_argument("--merchants", action="store_true", help="Also show the ten largest merchant totals")
    args = parser.parse_args()
    today = date.today()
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
        with reader(DATABASE) as db:
            if args.report in ("brief", "snapshot", "debt"):
                lines.extend(balance_report(accounts(db), args.report == "debt"))
            if args.report == "investments":
                lines.extend(investments(db))
            if args.report in ("brief", "snapshot", "spending", "budget"):
                rows = preview_transactions(db, None)
                if args.report != "budget":
                    lines.extend(cashflow(rows, start, end, today, goal, args.merchants))
                if args.report in ("brief", "budget"):
                    lines.extend(budget(db, rows, start, end))
        if args.report == "brief":
            if PROFILE.is_symlink() or PROFILE.resolve() != PROFILE:
                parser.error("Private profile must be a regular local file.")
            lines.extend(["", PROFILE.read_text(encoding="utf-8") if PROFILE.is_file()
                          else "No private profile provided."])
    except (OSError, sqlite3.Error, ValueError, KeyError, ArithmeticError, TypeError):
        parser.error("Cannot read the saved report. Check the production database, schema and local profile. No repair attempted.")

    print("\n".join(lines))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding='utf-8')
    main()
