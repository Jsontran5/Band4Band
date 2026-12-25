from contextlib import redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from finance.multi_bank import initialize_combined
from financial_advisor import period, reader
from financial_advisor import __main__ as cli


class AdvisorTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test #1.db"
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            initialize_combined(db, production=True)
            db.executemany("""INSERT INTO accounts(id,name,type,currency,current_minor,source,checked_at)
                              VALUES(?,?,?,?,?,'manual','2025-01-01')""", [
                ("a", "Cash", "depository", "USD", 40000),
                ("b", "Loan", "loan", "USD", 0),
                ("c", "Excluded", "depository", "USD", 50000),
                ("d", "Invest", "investment", "USD", 10000),
                ("e", "Other currency", "depository", "EUR", 60000),
                ("f", "Unknown", "credit", "USD", None),
                ("g", "Card", "credit", "USD", -1500),
            ])
            db.execute("INSERT INTO connection_accounts(account_id,included) VALUES ('c',0)")
            db.execute("""INSERT INTO manual_debt_mirror VALUES
                ('b','{"apr_percent":4.25,"principal_balance_minor":5000,"notes":"private-note"}',NULL)""")
            db.execute("""INSERT INTO investment_holdings VALUES
                ('d','hidden-security','{"iso_currency_code":"USD","institution_value":95}',
                 '{"ticker_symbol":"TEST"}','2025-01-02')""")
            db.execute("INSERT INTO connection(id,item_id,token) VALUES(1,'hidden-id','secret-token')")
            db.executemany("""INSERT INTO transactions(id,account_id,date,name,amount_minor,currency,kind,pending,removed)
                               VALUES(?,'a','2025-01-01','Sample store',?,'USD',?,?,?)""", [
                ("a", 10000, "income", 0, 0), ("b", 4000, "expense", 0, 0),
                ("c", -1000, "refund", 0, 0), ("d", 850, "expense", 1, 0),
                ("e", 7500, "expense", 0, 1), ("f", 1000, "credit", 0, 0),
                ("g", 3500, "transfer", 0, 0), ("h", 4000, "investment", 0, 0)])
            db.commit()
        finally:
            db.close()

    def render(self, *args):
        stream = StringIO()
        with patch.object(cli, "DATABASE", self.path), patch.object(cli, "PROFILE", self.path.with_suffix(".md")), \
                patch("sys.argv", ["advisor", *args]), redirect_stdout(stream):
            cli.main()
        return stream.getvalue()

    def test_authorizer_rejects_mutation_and_secrets(self):
        with reader(self.path) as db:
            for sql in ("UPDATE accounts SET name='changed'", "CREATE TABLE x(n)", "DROP TABLE accounts",
                        "PRAGMA query_only=OFF", "ATTACH ':memory:' AS other", "SELECT token FROM connection",
                        "SELECT * FROM multi_connections", "SELECT * FROM multi_sessions", "SELECT load_extension('x')"):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.DatabaseError):
                    db.execute(sql)
        missing = self.path.with_name("absent.db")
        with self.assertRaises(FileNotFoundError), reader(missing):
            self.fail("Should never create a database")
        self.assertFalse(missing.exists())

    def test_brief_reloads_profile_and_balances_between_requests(self):
        profile = self.path.with_suffix(".md")
        profile.write_text("Private test goal", encoding="utf-8")
        before = self.path.read_bytes()
        summary = self.render()
        self.assertIn("Net worth $485.00", summary)
        self.assertIn("Principal field differs", summary)
        self.assertIn("4 of 7 accounts", summary)
        self.assertNotIn("Private test goal", summary)
        brief = self.render("brief")
        self.assertIn("Private test goal", brief)
        self.assertNotIn("private-note", brief)
        self.assertNotIn("secret-token", brief)
        self.assertEqual(before, self.path.read_bytes())
        with sqlite3.connect(self.path) as writer:
            writer.execute("UPDATE accounts SET current_minor=-2000 WHERE id='b'")
        writer.close()
        self.assertEqual(profile.read_text(), "Private test goal")
        profile.write_text("Revised test goal", encoding="utf-8")
        for report in ("profile", "brief", "refresh"):
            with self.subTest(report=report):
                current = self.render(report)
                self.assertIn("Revised test goal", current)
                self.assertNotIn("Private test goal", current)
                if report != "profile":
                    self.assertIn("Net worth $465.00", current)
                    self.assertNotIn("Net worth $485.00", current)
        self.assertEqual(profile.read_text(), "Revised test goal")

    def test_example_is_never_used_as_personal_data(self):
        self.assertEqual(cli.PROFILE, Path(cli.__file__).resolve().with_name("PROFILE.md"))
        example = self.path.with_suffix(".example.md")
        example.write_text("Fictional goal", encoding="utf-8")
        output = self.render("brief")
        self.assertIn("No private profile provided", output)
        self.assertNotIn("Fictional goal", output)

    def test_refresh_proposes_without_saving(self):
        directory = self.path.parent
        profile = directory / "PROFILE.md"
        profile.write_text("# Test\n\n## Goals\n\nOld goal", encoding="utf-8")
        before = {p.name: p.read_bytes() for p in directory.iterdir()}
        out = StringIO()
        with patch.object(cli, "DATABASE", self.path), patch.object(cli, "PROFILE", profile), \
                patch("sys.argv", ["advisor", "refresh"]), redirect_stdout(out):
            cli.main()
        self.assertIn("Account list revision", out.getvalue())
        self.assertIn("Old goal", out.getvalue())
        self.assertEqual(before, {p.name: p.read_bytes() for p in directory.iterdir()})

    def test_spending_and_goal(self):
        summary = self.render("spending", "--quarter", "2025-Q1", "--goal", "80")
        self.assertIn("Net spending $30.00 | Cash flow $70.00", summary)
        self.assertIn("Gap vs posted cash flow $10.00", summary)
        self.assertIn("posts unchanged: $18.50", summary)
        self.assertIn("awaiting review: 1", summary)
        self.assertNotIn("Sample store", summary)
        self.assertIn("Sample store", self.render("spending", "--month", "2025-01", "--merchants"))
        self.assertIn("Uncategorized spending $30.00", self.render("budget", "--month", "2025-01"))

    def test_holdings_are_separate(self):
        output = self.render("investments")
        self.assertIn("TEST: $95.00", output)
        self.assertIn("Balances minus holdings $5.00", output)
        self.assertNotIn("hidden-security", output)

    def test_custom_categories_budget_and_private_notes(self):
        writer = sqlite3.connect(self.path)
        try:
            writer.execute("""INSERT INTO preview_edits
                SELECT 'b','Store','expense',id,'private-note' FROM preview_categories WHERE name='Dining'""")
            writer.execute("""INSERT INTO preview_budgets
                SELECT '2025-01',id,5500 FROM preview_categories WHERE name='Dining'""")
            writer.commit()
        finally:
            writer.close()
        self.assertIn("Dining (needs): $40.00 of $55.00", self.render("budget", "--month", "2025-01"))
        output = self.render("spending", "--month", "2025-01")
        self.assertIn("Dining: $40.00", output)
        self.assertNotIn("private-note", output)

    def test_read_only_uri_survives_removal_of_other_guards(self):
        with reader(self.path) as db:
            db.set_authorizer(None)
            db.execute("PRAGMA query_only=OFF")
            with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
                db.execute("UPDATE accounts SET name='changed'")

    def test_calendar_boundaries(self):
        today = date(2024, 3, 5)
        self.assertEqual(period(today, last_quarter=True), (date(2023, 10, 1), date(2023, 12, 31)))
        self.assertEqual(period(today, month="2024-02")[1], date(2024, 2, 29))
        self.assertEqual(period(today, quarter="2024-Q1")[1], today)
        with self.assertRaises(ValueError):
            period(today, month="2024-04")
