# NMG — NIFTY AI Market System

A login-protected, free NIFTY market research app with two simple report views:
**Daily NIFTY** and **30 Minutes**.

## Open the app

https://nifty-ai-market-system-ahuxqxmjgfqynoc5mjj9aa.streamlit.app/

## Access

- Create an account with email and password.
- Verify the email using the Supabase verification link.
- Sign in. Every email-verified account receives the free reports and market analysis; manual admin approval is not required.
- The admin alone manages the shared FYERS OAuth connection and can inspect private forecast evaluation history.

## What is included

- Daily NIFTY overview, next-session directional context, support/resistance levels, market breadth, gainers/losers, and global-index context.
- A 30-minute NIFTY forecast based on available FYERS spot and option-chain snapshots, with later evaluation against observed spot.
- Shared FYERS live option chain for signed-in users when the admin's token is valid, including CE/PE contracts, OI, PCR, volume and available quote fields.
- CE/PE premium-move research predictor using the current FYERS chain.
- Scheduled market/news collection and report refresh through GitHub Actions.

## Data and operating limitations

- Yahoo Finance is used for the broad NIFTY constituent/global-market snapshot. It can be delayed, stale, rate-limited or unavailable; timestamps are shown in the app/reports.
- FYERS is used for live option-chain and the scheduled 30-minute scenario. The shared OAuth token expires and must be reconnected by the admin when FYERS rejects it.
- GitHub Actions schedules are best-effort, not guaranteed real-time streaming. The app refreshes visible data periodically; it does not run a guaranteed 24×7 exchange feed.
- The 30-minute model needs enough snapshots before publishing its first forecast. If it says “warming up”, it is collecting the initial comparison window.
- CE/PE percentages are directional model weights, not calibrated win probabilities. A signal can be WAIT/SIDEWAYS when evidence is insufficient.
- The app does not place trades or guarantee accuracy or profit. Treat all outputs as research, not an order instruction.

## Documentation

See [NMG Operations Runbook](docs/NMG_OPERATIONS_RUNBOOK.md) for configuration, secrets, Supabase schemas, FYERS setup, scheduled jobs and troubleshooting.
