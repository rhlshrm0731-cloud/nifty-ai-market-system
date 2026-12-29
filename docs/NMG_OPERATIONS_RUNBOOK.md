# NMG Operations Runbook

## 1. Product scope

NMG is a login-protected, free NIFTY market research application. All email-verified accounts can access the two simple report views:
- **Daily NIFTY** — next-session market context, support/resistance, breadth, gainers/losers and global-index context.
- **30 Minutes** — a rolling FYERS-based NIFTY/option-chain forecast and subsequent evaluation when sufficient snapshots are available.

The 30-minute screen also includes the shared FYERS live option chain and CE/PE premium predictor. All signed-in users can read and analyse the shared connection. Only the admin can create or refresh the shared FYERS OAuth token.

The application is research-only. It does not place orders and does not guarantee signal accuracy or returns.

## 2. User access

1. A user creates an account with email and password in the Streamlit app.
2. Supabase sends the email verification link.
3. Once the email is verified, the user can sign in and access the free reports. There is no manual admin approval step.
4. The admin account is identified by the ADMIN_EMAIL constant in app.py; admin-only diagnostics and shared FYERS token management remain restricted.

Supabase email confirmation should remain enabled. Configure the Supabase Site URL and allowed redirect URLs for the Streamlit app.

## 3. Streamlit Cloud secrets

Required for authentication and persistent sessions:
- SUPABASE_URL
- SUPABASE_ANON_KEY
- SUPABASE_SERVICE_ROLE_KEY — server-side only; never expose it in the browser or Android package.
- NMG_COOKIE_PASSWORD — long random value used to protect the persistent refresh-token cookie.

Required for FYERS:
- FYERS_APP_ID
- FYERS_SECRET_ID
- FYERS_REDIRECT_URI — must exactly match the redirect URI registered in the FYERS developer app.

Optional:
- GEMINI_API_KEY — enables Gemini-backed AI news/report/chat features when free-tier quota is available. The core dashboard, deterministic technical analysis and FYERS option-chain features do not require a paid AI API.

Never paste API keys, access tokens, passwords, OTPs or service-role credentials into chat or commit them to GitHub.

## 4. GitHub Actions secrets

For the scheduled cloud market monitor and 30-minute FYERS scenario:
- SUPABASE_URL
- SUPABASE_SERVICE_ROLE_KEY
- FYERS_APP_ID

Optional:
- GEMINI_API_KEY — scheduled news-impact analysis.

The GitHub Actions secret store and Streamlit Cloud secret store are separate. Configure the values in both places where required.

## 5. Data sources and refresh behavior

- Broad NIFTY constituent and global-index snapshots use Yahoo Finance. Data may be delayed, stale, rate-limited or temporarily unavailable. Each report includes its source and timestamp.
- FYERS supplies the live NIFTY option chain and the scheduled 30-minute scenario.
- The Streamlit live option-chain page refreshes periodically while it is open.
- GitHub Actions schedules run approximately every five minutes during the configured weekday/session window, but start times are best-effort. This is not a guaranteed real-time feed or a 24×7 exchange stream.
- The 30-minute engine needs an initial comparison window. A warming_up status means snapshots are being collected; it is not a completed forecast.
- CE/PE percentages are directional model weights, not statistically calibrated win probabilities.

## 6. Option-chain history and prediction

The option-history collector selects a limited set of near-ATM contracts, requests 1-minute candles and stores them in Supabase when the FYERS token and API are available. It is not a full-chain archive.

The scheduled 30-minute scenario reads the admin's shared FYERS token from Supabase, fetches NIFTY spot and returned-strike CE/PE option-chain data, builds a forecast after enough snapshots exist, evaluates it against a later observed NIFTY spot, and stores detailed forecast/evaluation history encrypted using a key derived from the server-only Supabase service-role key.

A green workflow run only proves that the script completed. Inspect the report status and logs to confirm the expected data path actually ran.

## 7. FYERS connection

1. Open the app using the admin account.
2. In the 30 Minutes report, use the FYERS Connect / Reconnect control.
3. Complete the official FYERS OAuth/PIN/2FA process.
4. Confirm the app reports that the shared connection was saved.
5. During NSE market hours, verify that current NIFTY spot and CE/PE rows appear in the Live Option Chain tab.

A saved-token message alone does not prove the token is still valid. FYERS access tokens expire; reconnect when the API reports an authentication error. Do not share the token.

## 8. Supabase schemas

Apply the SQL files in the Supabase SQL Editor:
- supabase/nmg_option_history_schema.sql
- supabase/nmg_option_prediction_schema.sql

These tables are intended for server-side service-role access. Keep Row Level Security enabled and do not add public policies exposing private prediction data.

## 9. Current limitations

- Yahoo Finance data is indicative and can be delayed or unavailable.
- GitHub Actions scheduling is best-effort.
- FYERS access depends on a valid shared token and API availability.
- The option-history collector covers selected near-ATM contracts, not the complete chain.
- The 30-minute model is experimental and requires a meaningful evaluation sample before its accuracy can be assessed.
- No order is placed by the app. Users must independently verify data and manage risk.

## 10. Troubleshooting

- **Cannot sign in:** verify the email first; check Supabase URL/anon key and auth settings.
- **FYERS chain unavailable:** ask the admin to reconnect FYERS; check App ID, exact redirect URI and token validity.
- **30-minute status is warming up:** allow the collector to accumulate the required snapshots during NSE hours.
- **No option history rows:** inspect the option-history workflow logs and verify Supabase secrets, table schema and FYERS token.
- **AI news/report unavailable:** check GEMINI_API_KEY, free-tier quota and provider availability. Paid AI fallback is intentionally disabled.