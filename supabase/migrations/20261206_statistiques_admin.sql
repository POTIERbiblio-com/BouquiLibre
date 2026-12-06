create function public.bql_statistiques_admin()
returns jsonb
language sql stable
set search_path = ''
as $$
  select jsonb_build_object(
    'sessions', (select coalesce(sum(sessions), 0) from public.bql_audience_jour),
    'lectures', (select coalesce(sum(lectures), 0) from public.bql_compteurs),
    'telechargements', (select coalesce(sum(telechargements), 0) from public.bql_compteurs)
  );
$$;
revoke all on function public.bql_statistiques_admin() from public, anon, authenticated;
grant execute on function public.bql_statistiques_admin() to service_role;
