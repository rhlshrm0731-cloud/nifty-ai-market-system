# NIFTY AI Market System

Streamlit-based NIFTY market monitoring and options research application.

## Documentation

- [NMG Operations Runbook](docs/NMG_OPERATIONS_RUNBOOK.md) — architecture, required secrets, FYERS connection, Supabase tables, collector/evaluator behavior, Monday live-verification checklist, troubleshooting, and security.

## Important operating notes

- Live FYERS option-chain data is displayed only when the shared FYERS token is valid and the market/API is available.
- The historical collector is currently configured for up to 24 near-ATM contracts, 1-minute candles, and a 15-minute GitHub Actions schedule during NSE hours. It is not a full-chain or 24×7 archive.
- The prediction evaluator records best-effort 10- and 15-minute checkpoint observations; these are not exact intraminute target-touch measurements.
- A green GitHub Actions run does not prove that rows were written. Inspect job logs and verify the Supabase tables.
- This application is for market research/monitoring and does not execute orders or guarantee returns.

See the runbook for the full operational checklist and known limitations.
