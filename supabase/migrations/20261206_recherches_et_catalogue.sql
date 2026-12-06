create table public.bql_recherches (
  livre_id integer primary key check (livre_id > 0),
  ouvertures bigint not null default 0
);
alter table public.bql_recherches enable row level security;
revoke all on public.bql_recherches from anon, authenticated;
grant select on public.bql_recherches to anon, authenticated;
create policy "Lire les recherches agrégées"
on public.bql_recherches for select to anon, authenticated using (true);

create function public.bql_compter_recherche(p_livre integer)
returns void
language sql
security definer
set search_path = ''
as $$
  insert into public.bql_recherches as classement (livre_id, ouvertures)
  values (p_livre, 1)
  on conflict (livre_id) do update set ouvertures = classement.ouvertures + 1;
$$;
revoke all on function public.bql_compter_recherche(integer) from public;
grant execute on function public.bql_compter_recherche(integer) to anon, authenticated;

create table public.bql_priorites_pdf (
  livre_id integer primary key check (livre_id > 0),
  ajoute timestamptz not null default now()
);
alter table public.bql_priorites_pdf enable row level security;
revoke all on public.bql_priorites_pdf from anon, authenticated;
grant select on public.bql_priorites_pdf to anon, authenticated;
grant insert (livre_id), delete on public.bql_priorites_pdf to authenticated;
create policy "Lire les priorités PDF"
on public.bql_priorites_pdf for select to anon, authenticated using (true);

-- Compte administrateur vérifié dans Bouquinote. La valeur est le SHA-256 de son adresse normalisée.
create function public.bql_est_admin()
returns boolean language sql stable set search_path = '' as $$
  select coalesce((select auth.uid()) is not null
    and pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(
      pg_catalog.lower((select auth.jwt()) ->> 'email'), 'UTF8')), 'hex')
      = 'f4fc5b683d660b3513f0eb89c636b160cd4d5b9f26d51099e541b3ac85c96738', false);
$$;
revoke all on function public.bql_est_admin() from public;
grant execute on function public.bql_est_admin() to authenticated;
create policy "Ajouter un ouvrage prioritaire"
on public.bql_priorites_pdf for insert to authenticated with check ((select public.bql_est_admin()));
create policy "Retirer une priorité PDF"
on public.bql_priorites_pdf for delete to authenticated using ((select public.bql_est_admin()));
