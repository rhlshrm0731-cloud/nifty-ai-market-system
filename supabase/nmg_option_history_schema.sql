-- NMG rolling 30-trading-day NIFTY option candle store
create table if not exists public.nmg_option_candles (
  symbol text not null,
  candle_at timestamptz not null,
  option_type text not null check (option_type in ('CE','PE')),
  strike numeric not null,
  expiry text,
  open numeric, high numeric, low numeric, close numeric,
  volume numeric, open_interest numeric,
  source text not null default 'FYERS_HISTORY',
  fetched_at timestamptz not null default now(),
  primary key (symbol, candle_at)
);
create index if not exists nmg_option_candles_time_idx on public.nmg_option_candles(candle_at desc);
create index if not exists nmg_option_candles_type_idx on public.nmg_option_candles(option_type, candle_at desc);
alter table public.nmg_option_candles enable row level security;
-- Server-side service-role access only. No client policies.


-- Ensure the server-side service role can write through PostgREST.
-- This does not create any public/client access; RLS remains enabled.
grant usage on schema public to service_role;
grant select, insert, update, delete on table public.nmg_option_candles to service_role;
