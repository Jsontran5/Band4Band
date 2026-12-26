# Band4Band - Personal Finance Tracker

A local-first personal finance app for tracking accounts, transactions, budgets, investments, debt, and net worth. Use manual accounts on their own or connect financial institutions with your own Plaid Free Trial credentials.

## Features

- **Overview:** net worth, cash flow, spending calendar, account composition, and budget progress.
- **Accounts:** connected and manual accounts in one view, local account names, balance history, and update timestamps.
- **Transactions:** search, filters, categories, bulk review, merchant rules, recurring-entry templates, and transfer/card-payment matching.
- **Spending reports:** income, spending, and cash flow with a shared header period for overview, reports, ledger and history charts; month, quarter, year, all-time and custom dates, category charts, comparisons, and transaction drilldowns. Budget assignments remain monthly.
- **Pending activity:** posted + pending totals, posted-only/pending-only filters, and distinct status badges. Pending income stays separate from assignable budget funds.
- **Budgeting:** a monthly percentage guide, custom percentages, category limits, and optional zero-based planning with assignments, rollover, savings goals, and card-payment reserves.
- **Category management:** create, edit, group, archive, restore, merge, or delete unused categories in one hub.
- **Investments:** holdings grouped by account, shares/units, allocation, broker-reported values, basis-derived average cost, unrealized gains/losses, position weights, per-holding transaction history, and a currency-separated cash flow view for money added/withdrawn, dividends and interest. Investment history defaults to all saved dates with its own period control.
- **Debt:** manual loan and credit-card balances, interest rates, repayment details, and notes.
- **[Personal advisor](#personal-advisor)** helps you compare financial decisions using your saved balances, spending, and goals.
- **History:** recorded balance snapshots and separately labeled banking estimates. New accounts join the graph without erasing earlier history.
- **Local backups:** backup previews, restore tools, and optional startup backup/sync/snapshot maintenance.
- **Optional app PIN:** startup lock and a manual Lock app button, with no inactivity timeout.
- **Interface:** light and dark themes, responsive navigation, keyboard support, tooltips, and page help.

## Personal advisor

**“Can I afford to move out this summer and still save for a trip?”**

Ask in plain English. The advisor can use your recent spending to estimate what you'd have left each month, compare rent options, and show how each one changes your savings timeline. It flags missing or outdated numbers so you know which estimates to double-check.

After [local setup](#run-locally), open this repository in Codex and start your question with `$advisor`. In Claude Code or Antigravity, use `/advisor`.

| What you're deciding | Try asking |
| --- | --- |
| Spending | `$advisor Where did I spend more last quarter, and what could I cut without giving up dinners with friends?` |
| Debt | `$advisor If I pay off my loan today, how much interest would I save and how many months of expenses would I have left?` |
| Retirement | `$advisor How would raising my 401(k) contribution from 6% to 10% change each paycheck?` |
| Investing | `$advisor How much of my portfolio is in one company, and how could I spread out future contributions?` |

To personalize answers, copy the [example profile](financial_advisor/PROFILE.example.md) to `financial_advisor/PROFILE.md` and add your goals, benefits, and living costs. See the [advisor guide](financial_advisor/ADVISOR.md) for profile updates and history.

**Privacy** — The advisor reads saved production data, even in demo mode. It can't change your ledger, sync banks, or move money. Profile edits require your approval. Reports run locally, but your AI agent may send their contents to its model provider.

## Run locally

1. Install **Python 3.13** and **Node.js 22.12 or later**.
2. Clone or download this repository. On **Windows**, run **Setup Finance.cmd**. On **macOS**, open Terminal in the project folder and run `bash "Setup Finance.command"`. Setup installs dependencies and builds the frontend.
3. Copy [.env.example](.env.example) to `.env`. Use `APP_MODE=production` for your own accounts, or `APP_MODE=demo` for isolated sample data. Manual accounts work without Plaid credentials.
4. Run **Start Finance.cmd** on Windows, or `bash "Start Finance.command"` on macOS. The app opens at **http://127.0.0.1:38473/** on both systems and listens only on your computer. Keep its console open while using it. If another app occupies that port, Finance shows an error instead of switching addresses.

You can also launch from PowerShell:

```powershell
& .\.venv\Scripts\python.exe -m finance
```

Press **Ctrl+C** in the running console to stop the app. Saved data remains available between launches. Local viewing and manual entry work offline; bank sync requires an internet connection.

On macOS, the equivalent Python command is `.venv/bin/python -m finance`. To skip startup maintenance for one launch, run `APP_STARTUP_ENABLED=false bash "Start Finance.command"`. Both Apple Silicon and Intel use the same setup; create a fresh virtual environment on each computer.

### Optional Windows browser bookmark

Run `& .\.venv\Scripts\python.exe -m finance.windows_protocol install` in PowerShell once, then create a Chrome bookmark with the URL `personalfinance://open`. Allow Chrome's external-app prompt when opening it. It starts the app in its own console or opens the existing instance; repeated clicks do not repeat startup sync. Keep the console open and use Ctrl+C to stop. Restart an app that was already running before installing this update once to enable instance detection.

Registration applies only to your Windows user and this checkout. Reinstall it after moving the folder; uninstall first from the old location with `& .\.venv\Scripts\python.exe -m finance.windows_protocol uninstall`. The handler accepts only the open action, without URL parameters. Normal desktop/taskbar shortcuts still work. This registration is optional and is not installed by setup or Git pull.

## Demo or your own data

Set just one line in `.env`, then stop and restart Finance:

```dotenv
APP_MODE=demo
```

Demo uses built-in fictional accounts, transactions, budgets and investments. No Plaid keys are needed. Bank access and startup maintenance are disabled, even if live credentials or old live-enable flags remain in your environment. Demo data, settings, PIN and backups are stored separately under `data/demo/`; your real data is neither copied nor shown. Demo edits persist between launches.

To return to your saved accounts:

```dotenv
APP_MODE=production
```

Production uses your existing data and PIN. Existing connected accounts and Plaid setup remain intact. `APP_STARTUP_ENABLED=false` remains an optional way to skip production startup maintenance. No account reconnect is needed to switch modes.

`APP_MODE` takes precedence over the older `APP_ENV` and `PLAID_LIVE_ENABLED` switches. Existing installations without `APP_MODE` keep their previous behavior. Environment variables set in the terminal take precedence over `.env`.

## Optional app PIN

Choose **Set up PIN** near the theme switch to enable a 6–12 digit PIN. Finance then opens locked whenever its server starts. **Lock app** immediately hides the screen and revokes unlocked sessions; open tabs in the same browser hide together. Use **PIN settings** beside the lock button to change or remove the PIN, using your current PIN. There is no inactivity auto-lock. Startup backups and bank sync can continue while locked.

This is a local privacy lock, not encryption for databases or backups. The PIN hash is stored separately under `data/`, and is not included in financial backups or migration exports. Set a PIN separately on each computer. Avoid saving your PIN in a browser password manager if others use that browser profile.

If you forget the PIN, stop Finance and run `.venv\Scripts\python.exe -m finance.app_lock reset` in PowerShell, or `.venv/bin/python -m finance.app_lock reset` on macOS. Start Finance again and set a new PIN. Resetting the PIN leaves financial data unchanged; anyone who can access your local files can also reset this light privacy lock.

## Optional bank connections

Set your own `PLAID_CLIENT_ID` and `PLAID_PRODUCTION_SECRET` in `.env`, use `APP_MODE=production`, and complete setup under **Bank sync**. Production connections require the appropriate Plaid access; supported accounts and data vary by institution.

**Refresh all** updates the applicable transactions, balances, holdings, and investment activity for existing connections. Provider data may be delayed or cached; account timestamps show when it was last retrieved. Manual entries and debt details remain under your control.

## Startup and backups

With `APP_STARTUP_ENABLED=true`, each production launch backs up local data if the automatic backup is due, syncs existing bank connections, and saves a balance snapshot. Set it to `false` to start without that maintenance. Reloading a browser tab does not trigger another startup run.

Data is stored locally in SQLite files under `data/`. Backup bundles are ZIP files under `backups/`, with automatic sets under `backups/automatic/`. The newest 14 complete automatic sets are retained. Use **Backup & restore** to create, inspect, or restore backups; keep an additional copy outside your computer.

Unified backups contain both Manual and Connected source files. Keep each pair together and restore **Manual first, then Connected** when recovering both. The supplied Git ignore rules exclude `.env`, local databases, and backups; do not publish them.

## Move between Windows and Mac

Bank tokens use Windows DPAPI or a macOS Keychain encryption key. Ordinary backups require the original OS user and vault; copying databases alone does not move bank access.

1. Update and run setup on both computers, then **stop the app on both**. On the original Windows computer, export from PowerShell:

   ```powershell
   & .\.venv\Scripts\python.exe -m finance.migration export "$HOME\Desktop\finance.finance-migration"
   ```

2. Enter a strong passphrase when prompted. The encrypted file includes saved workspaces, transactions, budgets, snapshots, chart selections and existing bank authorizations. It excludes `.env`, old backup archives and unfinished bank-link sessions. Transfer the file privately and keep its passphrase separately.
3. On a **fresh Mac clone after setup, before first app launch**, import:

   ```bash
   .venv/bin/python -m finance.migration import "$HOME/Desktop/finance.finance-migration"
   ```

4. Enter the passphrase, allow Finance access to your login Keychain if prompted, and configure `.env` privately with the **same Plaid project/environment credentials**. Start the app and check your accounts. Import makes no Plaid calls and retains existing Items and sync cursors; a bank can still require normal reauthentication later.

The same commands work in reverse using the appropriate Python executable. Import refuses existing workspace files; use a separate fresh clone rather than deleting your current data. Export leaves the original computer unchanged. Treat the migration file as sensitive, keep the passphrase safe, and remove transfer copies after verification. The import does not copy historical backup archives; start a new backup on the destination. Run one computer as your primary app to avoid diverging edits.

## Development

Use one checkout of `main` for Windows, macOS and iPhone. Shared screens live in
`frontend/` and shared financial logic in `finance/`. Keep Windows launch and
protocol integration, macOS launch and Keychain integration, and the iOS shell
platform-specific. Each installation owns its data. The iPhone build is a demo
with bank access disabled.

Run [the cross-platform checks](ios/README.md#verification) for shared changes.
The manual **Platform checks and iOS demo** workflow runs Windows and macOS
checks on a public repository. Select **package_ios** to also build the demo
and exercise the simulator after the checks pass. Ordinary pushes start no IPA build.

For advanced developer Sandbox testing, remove `APP_MODE` and set `APP_ENV=development` to expose separate Manual, Sandbox preview, and Live workspaces. Sandbox credentials in `.env.example` are for testing; changing the app mode does not enable real-bank connections automatically.

Rebuild the frontend after source changes:

```powershell
npm run build
```

Install the development dependencies and run the tests:

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
& .\.venv\Scripts\python.exe -m unittest discover -s tests
```

On macOS, replace `& .\.venv\Scripts\python.exe` with `.venv/bin/python` in the test commands.

The Chrome UI checks and synthetic previews use a separate system temporary folder per run. Exiting normally, failing a check, or stopping a preview with Ctrl+C removes its temporary files. To keep Chrome screenshots for review, set `FINANCE_QA_SCREENSHOTS` to a private folder outside the repository for that run. Only the images go into a new subfolder there.
