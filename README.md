# NIFTY AI Market System

Public Streamlit NIFTY report application with email/password login and free access for verified accounts.

## Documentation

- [NMG Operations Runbook](docs/NMG_OPERATIONS_RUNBOOK.md) — architecture, required secrets, FYERS connection, Supabase tables, collector/evaluator behavior, Monday live-verification checklist, troubleshooting, and security.

## Public access

- Supabase email/password sign-up is enabled. Users must verify their email before signing in.
- Public mode: every email-verified account receives free access to the Daily NIFTY and 30-minute reports. The Admin account alone can manage the shared FYERS connection and view private forecast diagnostics; the service-role key remains server-side.
- Users see only Daily NIFTY and 30-minute reports. Forecast evaluation history, accuracy, and system diagnostics are Admin-only.
- The Android app opens the in-app authenticated NMG experience; it no longer exposes the old unauthenticated cached dashboard.

## Important operating notes

- Live FYERS option-chain data is displayed only when the shared FYERS token is valid and the market/API is available.
- The historical collector is currently configured for up to 24 near-ATM contracts, 1-minute candles, and a 5-minute best-effort GitHub Actions schedule during NSE hours. It is not a full-chain or 24×7 archive.
- The **30-minute report** is forecast-first: the engine uses NIFTY spot and returned-strike Call/Put OI snapshots, publishes a directional/range estimate, then evaluates it against the actual spot after 30 minutes. Detailed forecast/evaluation history is encrypted with a key derived from the server-only Supabase service-role secret; only the latest simple result is shown to users and decrypted history is Admin-only. GitHub Actions polls approximately every five minutes during NSE hours. A valid shared FYERS token and Supabase service-role secrets are required.
- CE/PE percentages are directional model weights, not statistically calibrated win probabilities or actual exchange order counts. Actual Call/Put OI is reported separately where available. The 30-minute engine is experimental and its accuracy must be measured over a meaningful sample.
- A green GitHub Actions run does not prove that rows were written. Inspect job logs and verify the Supabase tables.
- This application is for market research/monitoring and does not execute orders or guarantee returns.

See the runbook for the full operational checklist and known limitations.
