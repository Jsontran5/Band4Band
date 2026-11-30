# band4band: bank connections

band4band runs locally on Windows and macOS. Connecting banks is optional; manual accounts and the offline Demo work without Plaid credentials. See [README](README.md) for installation and the complete feature list.

## Choose a mode

- `APP_MODE=demo` loads fictional sample data with no bank access. Its data, PIN, settings and backups are separate from Production.
- `APP_MODE=production` uses your saved accounts and enables bank features when configured.

Stop the app and restart it after changing `.env`. Switching modes preserves your saved connections and does not require reconnecting them. The older `APP_ENV` and `PLAID_LIVE_ENABLED` settings are ignored when `APP_MODE` is present.

## Connect your accounts

1. Configure your own Plaid credentials privately in `.env`:

   ```dotenv
   APP_MODE=production
   PLAID_CLIENT_ID=replace_with_your_client_id
   PLAID_PRODUCTION_SECRET=replace_with_your_production_secret
   APP_STARTUP_ENABLED=true
   ```

   Replace the placeholders with real values. Use the Production secret, rather than the Sandbox secret, and the same Plaid project used for existing connections. Optional settings are documented in [.env.example](.env.example). Terminal environment variables override file settings.
2. Start the app and open **Bank sync**. Complete the required **Setup details** using the product access and connection allowance shown in your Plaid Dashboard.
3. Find your institution and choose the supported banking or investment products you want to connect. Finish authorization in the Plaid browser page, then return to the app to check completion.
4. Sync and compare the saved balances and transactions with your institution. Availability and history vary by institution and product.

For an existing connection, use its manage/reconnect flow when needed. Avoid creating duplicate connections to troubleshoot a temporary sync failure. Check your Plaid Dashboard for current plan usage and limits.

## Refresh and maintain your data

Startup maintenance defaults to enabled in Production: it backs up when due, syncs existing connections and saves a balance snapshot. Set `APP_STARTUP_ENABLED=false` to skip it; manual sync remains available. Demo always skips startup maintenance.

Use **Refresh all** or the individual controls in **Bank sync** for manual updates. Check update times and sync details when information looks stale. Provider data may arrive later than the underlying bank activity.

Use **Backup & restore** regularly. **Back up all accounts** saves Manual and Connected bundles; keep both. For recovery, restore Manual first, then Connected. For moving between Windows and macOS, follow the encrypted migration instructions in the README rather than copying databases alone.

## Privacy and troubleshooting

Keep credentials, financial files, backups and migration exports private. The optional startup/manual PIN lock hides the app and restricts app access; it does not encrypt financial files. There is no inactivity auto-lock.

If setup or sync fails, check the configured mode, credentials, product access and the message in **Bank sync**. Never share your secrets or authorization tokens when requesting help. Existing saved data remains available when a provider request fails.
