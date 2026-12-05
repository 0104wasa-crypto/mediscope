begin;
insert into public.trial_manifest_v10(id,snapshot_id,total_parts,metadata)
values (1,'11111111-1111-4111-8111-111111111111',1,'{"test":true}');
insert into public.trial_chunks_v10(snapshot_id,part,payload)
values ('11111111-1111-4111-8111-111111111111',0,'test-only');
set local role authenticated;
select set_config('request.jwt.claims','{"sub":"22222222-2222-4222-8222-222222222222","role":"authenticated"}',true);
do $$
begin
 if (select count(*) from public.trial_members_v10)<>0 then raise exception 'uninvited member access'; end if;
 if (select count(*) from public.trial_manifest_v10)<>0 then raise exception 'uninvited manifest access'; end if;
 if (select count(*) from public.trial_chunks_v10)<>0 then raise exception 'uninvited payload access'; end if;
 if has_table_privilege('authenticated','public.trial_chunks_v10','INSERT') then raise exception 'uninvited write'; end if;
 if has_table_privilege('anon','public.trial_chunks_v10','SELECT') then raise exception 'anonymous access'; end if;
end $$;
rollback;
select 'PASS' as status,5 as negative_checks,(select count(*) from public.trial_manifest_v10) as remaining_manifests,(select count(*) from public.trial_chunks_v10) as remaining_chunks;