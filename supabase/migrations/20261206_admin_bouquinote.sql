drop policy "Ajouter un ouvrage prioritaire" on public.bql_priorites_pdf;
drop policy "Retirer une priorité PDF" on public.bql_priorites_pdf;
revoke insert (livre_id), delete on public.bql_priorites_pdf from authenticated;
drop function public.bql_est_admin();

-- Le compte de Bouquinote est vérifié par la fonction bouquilibre-admin.
grant select, insert, delete on public.bql_priorites_pdf to service_role;
