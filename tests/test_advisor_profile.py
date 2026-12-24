"""Synthetic-only checks for profile edits, ledger signals and history."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from financial_advisor import __main__ as cli, maintenance as m
from financial_advisor.refresh import account_list, ledger_review


class ProfileTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.profile = self.root / "PROFILE.md"
        self.history = self.root / "PROFILE_HISTORY.md"
        self.today = date(2025, 4, 1)
        self.before = ("# Notes\n\n## Savings rate\n\nAs of 2025-03-01 | Review every 30 days | Source Owner\n\n"
                       "Old rate\n\n## Trip\n\nAs of 2025-03-01 | Review every 90 days | Source Owner | Target 2025-03-31\n\nGoal\n")
        self.profile.write_text(self.before, encoding="utf-8")
        self.change = dict(section="Savings rate", text="New rate", days=30, source="Owner")
        self.payload = dict(revision=m.digest(self.before), changes=[self.change])

    def run_cli(self, *args):
        out = StringIO()
        with patch.object(cli, "PROFILE", self.profile), patch.object(cli, "DATABASE", self.root / "missing.db"), \
                patch("sys.argv", ["advisor", *args]), patch("sys.stdin", StringIO(json.dumps(self.payload))), \
                redirect_stdout(out), redirect_stderr(StringIO()):
            cli.main()
        return out.getvalue()

    def test_dated_sections_and_legacy_notes(self):
        review = m.review(self.before, self.today)
        self.assertTrue(any("Savings rate: review due" in line for line in review))
        self.assertTrue(any("Trip: target reached" in line for line in review))
        self.assertIn("no verification date", m.review("## Legacy\nNotes", self.today)[-1])

    def test_preview_save_private_history_and_stale_revision(self):
        self.assertIn("New rate", self.run_cli("update"))
        self.assertEqual(m.read_private(self.profile), self.before)
        self.assertFalse(self.history.exists())
        self.run_cli("update", "--apply")
        updated = self.run_cli("profile")
        self.assertIn("New rate", updated)
        self.assertIn("Target 2025-03-31", updated)
        self.assertNotIn("Old rate", updated)
        history = self.run_cli("history")
        self.assertIn("-Old rate", history)
        self.assertIn("+New rate", history)
        with self.assertRaises(SystemExit):
            self.run_cli("update", "--apply")
        self.assertEqual(history, self.run_cli("history"))
        self.assertEqual(set(self.root.iterdir()), {self.profile, self.history})

    def test_add_retire_and_preserve_goal_date(self):
        self.change.update(section="Trip", text="New goal")
        self.payload["changes"].append(dict(section="Rent", days=30, source="Owner", text="New home"))
        after = m.edit(self.before, m.Request(**self.payload), self.today)
        self.assertIn("Target 2025-03-31", after)
        self.assertIn("## Rent", after)
        result = m.edit(after, m.Request(revision=m.digest(after), changes=[dict(section="Trip", retire=True)]), self.today)
        self.assertNotIn("## Trip", result)
        self.assertIn("## Rent", result)

    def test_reject_unsafe_input(self):
        for bad in [dict(text="hi\n## New"), dict(section=m.CHECKPOINT),
                    dict(days=0), dict(source="Owner\n## Extra"), dict(as_of="2999-01-01"),
                    dict(path="another.md")]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                m.edit(self.before, m.Request(revision=m.digest(self.before), changes=[self.change | bad]), self.today)
        self.history.hardlink_to(self.profile)
        with self.assertRaises(m.ProfileError):
            m.save(self.profile, self.before, "different", self.today)

    def test_failed_profile_replace_restores_history(self):
        self.history.write_text("Previous history", encoding="utf-8")
        original = m.replace_private

        def fail(path, text):
            if path == self.profile:
                raise OSError("interrupted")
            original(path, text)

        with patch.object(m, "replace_private", fail), self.assertRaises(OSError):
            m.save(self.profile, self.before, "new", self.today)
        self.assertEqual(m.read_private(self.profile), self.before)
        self.assertEqual(m.read_private(self.history), "Previous history")
        self.assertEqual(len(list(self.root.iterdir())), 2)

    def test_reviewed_list_and_loan_status(self):
        rows = [dict(name="A", type="loan", balance_minor=-100)]
        ledger = account_list(rows)
        req = m.Request(revision=m.digest(self.before), ledger=m.digest(ledger))
        after = m.edit(self.before, req, self.today, ledger)
        self.assertIn("No changes", ledger_review(after, rows, [], self.today)[1])
        rows[0]["balance_minor"] = 0
        rows.append(dict(name="B", type="credit", balance_minor=0))
        flags = "\n".join(ledger_review(after, rows, [], self.today))
        self.assertIn("zero recorded", flags)
        self.assertIn("credit: B", flags)
        with self.assertRaises(m.ProfileError):
            m.edit(self.before, req, self.today, account_list(rows))

    def test_recurring_and_pay_changes_skip_pending_and_transfers(self):
        rows = []
        for month, amount in enumerate([5000, 5000, 8000], 1):
            row = dict(date=f"2025-0{month}-02", amount_minor=amount, currency="USD", merchant="Service",
                       kind="expense", needs_review=False, pending=False)
            rows += [row, dict(row, kind="income", category_name="Payroll"),
                     dict(row, merchant="Hidden", pending=True), dict(row, merchant="Hidden", transfer_pair_id=1)]
        flags = "\n".join(ledger_review("", [], rows, self.today))
        self.assertIn("service (changed)", flags)
        self.assertIn("prior median", flags)
        self.assertNotIn("hidden", flags)

    def test_payroll_split_between_accounts_is_one_pay_period(self):
        payroll = dict(currency="USD", kind="income", category_name="Paycheck", pending=False, needs_review=False)
        rows = [dict(payroll, date=stamp, amount_minor=value) for stamp, value in
                [("2025-02-01", 10000), ("2025-02-15", 10000), ("2025-03-01", 500), ("2025-03-02", 9500)]]
        flags = "\n".join(ledger_review("", [], rows, self.today))
        self.assertNotIn("prior median", flags)
        self.assertNotIn("too few", flags)
