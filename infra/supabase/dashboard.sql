-- Immutable, compressed dashboard datasets. Only the publisher may write.
create table public.dashboard_releases (
  id text primary key,
  sha256 text not null,
  chunks integer not null check (chunks > 0),
  published_at timestamptz not null default now()
);
create table public.dashboard_chunks (
  release_id text not null references public.dashboard_releases(id),
  ordinal integer not null check (ordinal >= 0),
  content text not null,
  primary key (release_id, ordinal)
);
create table public.dashboard_current (
  id integer primary key check (id = 1),
  release_id text not null references public.dashboard_releases(id)
);
alter table public.dashboard_releases enable row level security;
alter table public.dashboard_chunks enable row level security;
alter table public.dashboard_current enable row level security;
revoke all on public.dashboard_releases, public.dashboard_chunks, public.dashboard_current from anon, authenticated;
grant select on public.dashboard_releases, public.dashboard_chunks, public.dashboard_current to anon, authenticated;
grant all on public.dashboard_releases, public.dashboard_chunks, public.dashboard_current to service_role;
create policy "Read published releases" on public.dashboard_releases for select to anon, authenticated using (true);
create policy "Read published dataset" on public.dashboard_chunks for select to anon, authenticated using (true);
create policy "Read current release" on public.dashboard_current for select to anon, authenticated using (true);
