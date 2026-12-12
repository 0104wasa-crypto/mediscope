-- Transaction rolls back all test changes. No live website access.
begin;
do $$
declare v record;
begin
  if exists(select 1 from public.recruitment_sources_v49 s where not exists (select 1 from public.recruitment_source_evidence_v49 e where e.facility_id=s.facility_id and e.url=s.url)) then raise exception 'missing evidence'; end if;
  if has_table_privilege('anon','public.recruitment_sources_v49','SELECT') or has_table_privilege('authenticated','public.recruitment_sources_v49','SELECT') or has_table_privilege('anon','public.recruitment_sources_due_v49','SELECT') or has_table_privilege('authenticated','public.recruitment_sources_due_v49','SELECT') then raise exception 'client grant drift'; end if;
  if has_table_privilege('service_role','public.recruitment_source_evidence_v49','UPDATE') or has_table_privilege('service_role','public.recruitment_source_checks_v49','DELETE') then raise exception 'history grant drift'; end if;
  select * into v from public.recruitment_sources_v49 s where s.source_state='verified_page' and s.policy_state='unreviewed' and not exists (select 1 from public.hospital_live_denied_hosts d where regexp_replace(lower(d.host),'^www\.','')=s.host) limit 1;
  if not found then raise exception 'no fixture available'; end if;
  begin
    update public.recruitment_sources_v49 set policy_state='approved',policy_checked_at=now(),policy_evidence='rollback fixture',next_check_at=now(),policy_expires_at=null where facility_id=v.facility_id and url=v.url;
    raise exception 'null approval expiry accepted';
  exception when check_violation then null;
  end;
  update public.recruitment_sources_v49 set policy_state='approved',policy_checked_at=now(),policy_expires_at=now()+interval '1 day',policy_evidence='rollback fixture only',next_check_at=now()-interval '1 minute' where facility_id=v.facility_id and url=v.url;
  if not exists (select 1 from public.recruitment_sources_due_v49 where facility_id=v.facility_id and url=v.url) then raise exception 'due worklist missing approved fixture'; end if;
  update public.recruitment_sources_v49 set policy_expires_at=now()-interval '1 second',policy_checked_at=now()-interval '1 day' where facility_id=v.facility_id and url=v.url;
  if exists (select 1 from public.recruitment_sources_due_v49 where facility_id=v.facility_id and url=v.url) then raise exception 'expired approval leaked'; end if;
end $$;
rollback;