# NMG NIFTY Option Research — Operations Runbook

This document describes the current implementation and the checks required before relying on it. It is a research/monitoring system only; it does not place orders and does not provide guaranteed predictions.

## 1. Current architecture

- **Streamlit app**: simple mobile-first interface with Supabase email/password login, welcome screen, and only two user reports: Daily NIFTY and 30-minute NIFTY.
- **Access model**: email verification plus explicit Admin approval is required. The Admin panel lists verified pending accounts. Users see forecast and market outcome only; prediction history, accuracy and diagnostics are Admin-only.
- **FYERS**: source for live NIFTY option-chain quotes and historical option candles.
- **Supabase**: stores the shared FYERS access token in the admin user's `app_metadata.nmg_fyers_access_token`, rolling option candles in `nmg_option_candles`, and prediction/evaluation records in their respective tables.
- **GitHub Actions — history collector**: scheduled every 5 minutes during the configured weekday UTC window; it checks the NSE session before collecting.
- **GitHub Actions — prediction evaluator**: scheduled every 5 minutes during the configured weekday UTC window; it evaluates due 10- and 15-minute prediction checkpoints.
- **GitHub Actions — 30-minute forecast engine**: collects FYERS NIFTY/option-chain snapshots approximately every 5 minutes, issues a new 30-minute forecast near each half-hour boundary, then compares the forecast with the first available actual spot at/after its target time.

## 2. Required secrets

### Streamlit Cloud → App → Settings → Secrets

Required by the current app authentication/session code:

- `SUPABASE_URL`
- `SUPABASE_ANON_KEY` (Supabase publishable/anon key; used for login, signup, refresh and logout)
- `SUPABASE_SERVICE_ROLE_KEY` (server-side admin operations and shared FYERS token storage; never expose it)
- `NMG_COOKIE_PASSWORD` (at least 32 random characters; encrypts the persistent browser refresh-token cookie)

Required for FYERS connection:

- `FYERS_APP_ID`
- `FYERS_SECRET_ID`
- `FYERS_REDIRECT_URI` — must exactly match the redirect URI registered in the FYERS developer app.
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`

Optional app features:

- `OPENAI_API_KEY` (optional; preferred AI engine. When present, AI Chat, on-demand daily report, and news-impact analysis use ChatGPT Astra through the OpenAI Responses API.)
- `OPENAI_MODEL` (optional; defaults to `gpt-6.3-astra`)
- `GEMINI_API_KEY` (optional fallback for AI Chat/news/report if OpenAI key is not configured; dashboard and option-chain features can still run without either AI key)

**Important billing note:** ChatGPT Plus/Pro subscription does not include API usage. Create an API key in the OpenAI API platform and enable billing/credits separately, then add it only in Streamlit Cloud Secrets as `OPENAI_API_KEY`. Never paste the key into chat or commit it. The app uses Astra for on-demand AI actions and, when a completed 30-minute option-chain comparison exists, requests one Astra explanation per half-hour window while the Live Option Chain page is open. The scheduled cloud monitor uses Astra for news impact and next-session analysis when the Actions secret is present. Gemini remains a fallback for cloud news analysis when OpenAI is not configured.

### GitHub repository → Settings → Secrets and variables → Actions

- `FYERS_APP_ID`
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`

For scheduled Astra news-impact and next-session analysis, also add `OPENAI_API_KEY` under GitHub Actions Secrets. `OPENAI_MODEL` may be added under Actions Variables; default is `gpt-6.3-astra`. The Streamlit secret store and GitHub Actions secret store are separate. Adding a secret to one does not add it to the other. Never commit secrets, paste them into issues, or include them in screenshots. Rotate any credential that has been exposed.

### Supabase Auth public signup settings

- Enable email confirmations before allowing public registration.
- Configure the Site URL and allowed redirect URLs for the Streamlit app and Android WebView login flow.
- Keep password minimum length and rate limits enabled; configure a trusted SMTP sender before inviting a large public audience.
- Email verification and Admin approval are both required before a user can access the two reports. Keep the Supabase service-role key server-side; never expose it in the client or Android package.

## 3. FYERS connection

1. Confirm the Streamlit secrets above are present and valid.
2. Confirm `FYERS_REDIRECT_URI` exactly matches the registered FYERS redirect URL, including scheme, hostname, path, and trailing slash if configured.
3. Open the admin NIFTY Option Chain Intelligence page.
4. Complete FYERS OAuth/PIN/2FA when the app requests it.
5. Confirm the app reports that the shared connection is saved and that the live option chain displays current quotes during market hours.

FYERS access tokens may expire. If live requests begin failing with authentication errors, the admin must reconnect. A previously saved-token success message alone does not prove that the token is still valid.

## 4. Supabase tables

Apply the SQL files in the Supabase SQL Editor:

- `supabase/nmg_option_history_schema.sql` creates `public.nmg_option_candles`.
- `supabase/nmg_option_prediction_schema.sql` creates `public.nmg_option_predictions` and `public.nmg_option_prediction_evaluations`.

The tables use Row Level Security with no public/client policies. Server-side service-role access is required; keep the service-role key private.

## 5. Collector behavior and limits

Current collector settings in `nmg_option_history_collector.py`:

- NSE weekdays, 09:15–15:30 IST only. Outside this session the script exits without collecting.
- Runs on a 5-minute best-effort schedule (GitHub Actions schedule is UTC).
- Selects up to 24 option contracts within approximately ±300 NIFTY points of spot from the returned chain.
- Requests 1-minute historical candles and retains approximately 45 calendar days.
- Uses upsert on `(symbol, candle_at)` to avoid duplicate candle rows.
- The manual backfill input requests a 45-calendar-day range and is now allowed to run outside NSE hours. It still needs the FYERS token and a successful option-chain response to discover the symbols to backfill; if FYERS does not return an option chain outside market hours, run the manual backfill during market hours. The normal scheduled incremental collector remains restricted to NSE hours.

This is **not** a full-chain archive, not a 24×7 feed, and not a guaranteed every-minute collector. The 5-minute schedule is best-effort and GitHub Actions can start late. Historical collection is limited to the contracts selected from the current option-chain response and to FYERS API availability/limits. The separate 30-minute engine forecasts first and evaluates later; its CE/PE percentages are model weights, not calibrated win probabilities or order counts.

## 6. Prediction and evaluation behavior

- The in-app rule-based premium predictor uses the currently returned chain and a near-ATM subset. It may output WAIT when liquidity or signal confirmation is insufficient.
- A prediction record is saved only when the admin/user invokes the analysis action and the Supabase insert succeeds.
- The evaluator checks pending predictions during the NSE session.
- It records 10- and 15-minute checkpoint outcomes when available. The 5-minute scheduler is best-effort; a missed checkpoint is marked rather than silently substituted with a later or next-session quote.
- A checkpoint quote is not proof that a target was touched at any point during the interval. The current implementation does not calculate intrainterval maximum favorable/adverse excursion.
- These are research measurements, not a statistically validated model or a claim of 90%/guaranteed accuracy.

## 7. Monday live-verification checklist

Perform these checks during NSE market hours:

1. Open the Streamlit app and confirm the admin shared FYERS connection is present.
2. Confirm NIFTY spot and CE/PE rows have current timestamps/values; check OI, volume, bid/ask and PCR are populated.
3. Leave the Live Option Chain page open for at least 30 minutes to allow the in-memory comparison window to form. A lost Streamlit session/reload resets this in-session UI history. The report compares NIFTY spot, returned-strike CE/PE OI and PCR, plus median premium percentage changes for contracts present in both snapshots.
4. Open GitHub Actions → **NMG 1-minute Option History Collector**. Open the latest scheduled run and inspect the `Collect active NIFTY option candles` step. A green workflow alone is insufficient; inspect its log for `contracts` and `rows_upserted`.
5. Refresh Supabase Table Editor → `nmg_option_candles`. Confirm rows exist and `candle_at` values correspond to the current trading date.
6. Open the **NMG Option Prediction Evaluator** workflow and inspect its run logs. It may have no work until a prediction has been saved and its horizons become due.
7. From the live app, run one research analysis only if desired. Confirm a row appears in `nmg_option_predictions`; after the 10- and 15-minute windows, check `nmg_option_prediction_evaluations`.
8. Check Streamlit logs and GitHub job logs for authentication, rate-limit, schema, or API errors.

## 8. Known items not yet proven

- No successful end-to-end evidence has yet been established that the collector wrote candle rows to Supabase.
- The empty `nmg_option_candles` table means historical storage is not yet verified.
- The saved FYERS connection banner does not by itself prove the token is currently valid; live quotes are the stronger check.
- The current collector's 24-contract/5-minute-schedule scope is narrower than a complete option-chain history product. The live 30-minute report is session-memory based and does not survive a lost session.
- The app's live chain refresh depends on an open Streamlit session; it is not a standalone 24×7 quote stream.

## 9. Troubleshooting

- **No candle rows**: inspect the collector job log. For scheduled runs, an outside-session skip is expected. For manual backfill, confirm the run was dispatched with `backfill=true`, then check whether FYERS returned option-chain symbols and historical candles. Check GitHub secrets and whether the FYERS token is still valid.
- **FYERS auth error**: admin reconnects via the Streamlit app; verify App ID, Secret ID, and exact registered redirect URI.
- **Supabase 401/403**: verify the GitHub Actions `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`; do not expose the key.
- **Schema/table error**: re-check the relevant SQL file was applied to the same Supabase project.
- **No evaluator rows**: a prediction must first be saved; evaluator only runs during NSE session and may mark late/missed checkpoints explicitly.

## 10. Security

Keep the Supabase service-role key and FYERS Secret ID private. Use separate secret stores for Streamlit and GitHub Actions. Rotate exposed keys immediately. Do not commit tokens or credentials to the repository.
