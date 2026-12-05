-- Integration assertions for the all-facility snapshot and evidence contracts.
do $$
begin
 if (select count(*) from public.facility_search_v086)<>25997 then raise exception '01 cohort'; end if;
 if (select count(distinct facility_id) from public.facility_search_v086)<>25997 then raise exception '02 unique IDs'; end if;
 if (select count(*) from public.facility_search_v086 where facility_type='clinic')<>24476 then raise exception '03 clinics'; end if;
 if (select count(*) from public.facility_search_v086 where facility_type='hospital')<>1521 then raise exception '04 hospitals'; end if;
 if (select count(*) from public.facility_search_v086 where coordinate_valid)<>25330 then raise exception '05 map points'; end if;
 if (select count(*) from public.facility_search_v086 where not coordinate_valid)<>667 then raise exception '06 missing coordinates retained'; end if;
 if (select count(*) from public.facility_search_v086 where discovery_status='needs_official_url' and facility_type='clinic')<>6860 then raise exception '07 missing URL retained'; end if;
 if exists(select 1 from public.facility_search_v086 f where f.map_evidence_state='recent_positive_candidate' and not exists(select 1 from public.physician_job_blocks_v086 b where b.facility_id=f.facility_id and b.evidence_state='recent_positive_candidate')) then raise exception '08 candidate traceability'; end if;
 if exists(select 1 from public.physician_job_blocks_v086 b where evidence_state='recent_positive_candidate' and (source_layer not in ('clinic_v085','hospital_live_v0821') or link_status<>'name_matched_observed' or status_quote is null or observed_at<now()-interval '7 days')) then raise exception '09 current candidate evidence'; end if;
 if exists(select facility_id,url from public.recruitment_links_v086 group by 1,2 having count(*)>1) then raise exception '10 unique displayed URLs'; end if;
 if exists(select 1 from public.recruitment_links_v086 where link_status='name_matched_observed' and source_layer not in ('clinic_v085','hospital_live_v0821')) then raise exception '11 no cached proof'; end if;
 if exists(select 1 from public.recruitment_links_v086 where url !~* '^https?://[^/@[:space:]?#]+([/?#][^[:space:]]*)?$') then raise exception '12 invalid URL'; end if;
 if (select count(*) from public.physician_job_blocks_v086)<>(select count(*) from public.physician_job_search_v086) then raise exception '13 block coverage'; end if;
 if exists(select block_id from public.physician_job_search_v086 group by 1 having count(*)>1) then raise exception '14 no block merging'; end if;
 if exists(select 1 from public.physician_job_search_v086 b cross join lateral unnest(employment_labels) v where not exists(select 1 from jsonb_array_elements(coalesce(b.fields->'employment','[]')) x where btrim(normalize(x->>'value',NFKC))=v and nullif(btrim(x->>'quote'),'') is not null)) then raise exception '15 employment provenance'; end if;
 if exists(select 1 from public.physician_job_search_v086 b cross join lateral unnest(job_specialty_labels) v where not exists(select 1 from jsonb_array_elements(coalesce(b.fields->'specialty','[]')) x where btrim(normalize(x->>'value',NFKC))=v and nullif(btrim(x->>'quote'),'') is not null)) then raise exception '16 no master specialty inference'; end if;
 if exists(select 1 from public.physician_job_search_v086 b where cardinality(weekday_labels)>0 and not exists(select 1 from jsonb_array_elements(coalesce(b.fields->'weekday','[]')) x where btrim(normalize(x->>'value',NFKC)) ~ '^([月火水木金土日](曜日|曜)?[、,・ /]*)+$' and nullif(btrim(x->>'quote'),'') is not null)) then raise exception '17 no days inferred from weekly counts'; end if;
 if exists(select 1 from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relname like '%v086' and c.relkind='v' and (has_table_privilege('anon',c.oid,'SELECT') or has_table_privilege('authenticated',c.oid,'SELECT') or not has_table_privilege('service_role',c.oid,'SELECT') or not coalesce('security_invoker=true'=any(c.reloptions),false))) then raise exception '18 access'; end if;
end $$;
select 'PASS' status,18 integration_checks;