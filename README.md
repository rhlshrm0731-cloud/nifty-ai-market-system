# NIFTY AI Market System

Public Streamlit-based NIFTY market monitoring and options research application. All users create an account and verify their email; market signals and analysis are free for registered users.

## Documentation

- [NMG Operations Runbook](docs/NMG_OPERATIONS_RUNBOOK.md) — architecture, required secrets, FYERS connection, Supabase tables, collector/evaluator behavior, Monday live-verification checklist, troubleshooting, and security.

## Public access

- Self-service Supabase email/password sign-up is enabled; admin approval is not required.
- Email verification must be enabled in Supabase Auth before public launch.
- All registered, verified users receive the same free market signals and analysis. Admin-only diagnostics and shared FYERS connection management remain restricted.
- The Android app opens the in-app authenticated NMG experience; it no longer exposes the old unauthenticated cached dashboard.

## Important operating notes

- Live FYERS option-chain data is displayed only when the shared FYERS token is valid and the market/API is available.
- The historical collector is currently configured for up to 24 near-ATM contracts, 1-minute candles, and a 5-minute best-effort GitHub Actions schedule during NSE hours. It is not a full-chain or 24×7 archive.
- The **30-minute Market Scenario** screen is generated automatically by GitHub Actions from persistent FYERS option-chain snapshots (best-effort about every five minutes during NSE hours). It compares NIFTY spot, returned-strike CE/PE OI, PCR, and median CE/PE premium changes for matching contracts. Users do not need to keep the app open or ask the AI a question. A valid shared FYERS token and Supabase service-role secrets are required.
- The prediction evaluator records best-effort 10- and 15-minute checkpoint observations; these are not exact intraminute target-touch measurements. The separate live 30-minute report is a measured snapshot comparison, not a validated forecast.
- A green GitHub Actions run does not prove that rows were written. Inspect job logs and verify the Supabase tables.
- This application is for market research/monitoring and does not execute orders or guarantee returns.

See the runbook for the full operational checklist and known limitations.
