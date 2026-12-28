-- NMG persistent option prediction research tables
create extension if not exists pgcrypto;
create table if not exists public.nmg_option_predictions (
 id uuid primary key default gen_random_uuid(),
 created_at timestamptz not null, market_date date not null,
 symbol text not null, option_type text not null check (option_type in ('CE','PE')), strike numeric not null,
 start_premium numeric not null, nifty_spot numeric, horizon_minutes integer[] not null default '{10,15}',
 target_10m_low numeric, target_10m_high numeric, target_15m_low numeric, target_15m_high numeric,
 feature_snapshot jsonb not null default '{}'::jsonb, rationale text, model_version text not null,
 status text not null default 'pending', created_by text,
 constraint nmg_positive_premium check (start_premium > 0)
);
create index if not exists nmg_predictions_created_idx on public.nmg_option_predictions(created_at desc);
create index if not exists nmg_predictions_status_idx on public.nmg_option_predictions(status,created_at);
create table if not exists public.nmg_option_prediction_evaluations (
 id uuid primary key default gen_random_uuid(),
 prediction_id uuid not null references public.nmg_option_predictions(id) on delete cascade,
 horizon_minutes integer not null check (horizon_minutes in (10,15)),
 evaluated_at timestamptz not null, actual_premium numeric, actual_change_pct numeric,
 actual_nifty_spot numeric, target_hit boolean, direction_correct boolean,
 max_favorable_pct numeric, max_adverse_pct numeric, data_status text not null, notes text,
 unique(prediction_id,horizon_minutes)
);
create index if not exists nmg_evaluations_prediction_idx on public.nmg_option_prediction_evaluations(prediction_id);
alter table public.nmg_option_predictions enable row level security;
alter table public.nmg_option_prediction_evaluations enable row level security;
-- No public/client policies: server-side service-role access only.

-- Explicit server-side access for the GitHub Actions evaluator and app backend.
-- RLS remains enabled; no anon/authenticated policies are added.
grant usage on schema public to service_role;
grant select, insert, update, delete on table public.nmg_option_predictions to service_role;
grant select, insert, update, delete on table public.nmg_option_prediction_evaluations to service_role;


-- Allow WAIT research snapshots. WAIT rows store the NIFTY index quote as
-- their reference price; they are never treated as CE/PE trade recommendations.
alter table public.nmg_option_predictions
  drop constraint if exists nmg_option_predictions_option_type_check;
alter table public.nmg_option_predictions
  add constraint nmg_option_predictions_option_type_check
  check (option_type in ('CE','PE','WAIT'));
