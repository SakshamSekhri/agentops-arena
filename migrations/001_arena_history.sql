-- Single-owner MVP. Browser clients never receive database credentials.
create table if not exists public.arena_runs (
    id text primary key check (id ~ '^[a-f0-9]{32}$'),
    started_at timestamptz not null,
    payload jsonb not null check (jsonb_typeof(payload) = 'object')
);
create index if not exists arena_runs_started_at_idx on public.arena_runs(started_at desc);
alter table public.arena_runs enable row level security;
revoke all on public.arena_runs from anon, authenticated;
grant select, insert, update on public.arena_runs to service_role;
-- No public policies: the trusted backend uses the service role or DB connection.
