create table public.bql_audience_jour (
  jour date primary key,
  sessions bigint not null default 0
);
alter table public.bql_audience_jour enable row level security;
revoke all on public.bql_audience_jour from anon, authenticated;
grant select on public.bql_audience_jour to service_role;

create function public.bql_compter_session()
returns void
language sql
security definer
set search_path = ''
as $$
  insert into public.bql_audience_jour as audience (jour, sessions)
  values ((now() at time zone 'Europe/Paris')::date, 1)
  on conflict (jour) do update set sessions = audience.sessions + 1;
$$;
revoke all on function public.bql_compter_session() from public;
grant execute on function public.bql_compter_session() to anon, authenticated;
