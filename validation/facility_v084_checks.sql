-- Read-only integration checks for the imported 2026-06-01 cohort.
-- Run with an administrative or service-role connection.
do $$
declare n integer;
begin
 if (select count(*) from public.facilities)<>25997 then raise exception '01 cohort size'; end if;
 if (select count(*) from public.facility_specialties)<>86257 then raise exception '02 source count'; end if;
 if (select count(*) from public.facility_map_search_v084)<>25997 then raise exception '03 search coverage'; end if;
 if (select sum(specialty_source_rows) from public.facility_search_v084)<>86257 then raise exception '04 source coverage'; end if;
 if (select count(*) from public.specialty_dictionary_v084)<>114 then raise exception '05 dictionary coverage'; end if;
 if (select count(*) from public.facility_specialty_terms_v084 where evidence_method='corrected_from_code')<>8 then raise exception '06 repair count'; end if;
 if (select count(*) from public.facility_specialty_source_v084 where source_quality='corrupted_free_text')<>1 then raise exception '07 unresolved encoding'; end if;
 if exists(select 1 from public.facility_specialty_terms_v084 where normalized_specialty like '%�%' or normalized_specialty in ('なし','その他','0','標榜科目以外')) then raise exception '08 invalid labels'; end if;
 if exists(select 1 from public.facility_function_evidence_v084 where matched_label in ('腎臓内科','消化器内科','胃腸内科') or verification<>'candidate_not_verified') then raise exception '09 function inference'; end if;
 if exists(select 1 from public.facility_function_evidence_v084 where function_key='hemodialysis_named' and matched_label<>'血液透析') then raise exception '10 modality separation'; end if;
 if exists(select 1 from public.facility_specialty_terms_v084 where raw_name='内科、人工透析内科、循環器内科' and normalized_specialty not in ('内科','人工透析内科','循環器内科')) or not exists(select 1 from public.facility_specialty_terms_v084 where raw_name='内科、人工透析内科、循環器内科' and normalized_specialty='人工透析内科') then raise exception '11 free label split'; end if;
 if (select count(*) from public.facility_map_search_v084 where specialty_labels @> array['消化器内科'] and prefecture='神奈川県' and facility_type='clinic')<>798 then raise exception '12 combined specialty filter'; end if;
 if (select count(*) from public.facility_map_search_v084 where function_candidate_keys @> array['dialysis_related'] and prefecture='神奈川県')<>119 then raise exception '13 function filter'; end if;
 if (select count(*) from public.facility_search_v084 where specialty_labels @> array['腎臓内科'] and not ('dialysis_related'=any(function_candidate_keys)))<>590 then raise exception '14 nephrology without dialysis signal'; end if;
 if (select count(*) from public.facility_search_v084 where quality_status='needs_review')<>88 then raise exception '15 unknowns retained'; end if;
 if exists(select 1 from pg_class c join pg_namespace ns on ns.oid=c.relnamespace where ns.nspname='public' and c.relname like '%v084' and c.relkind in ('r','v') and (has_table_privilege('anon',c.oid,'SELECT') or has_table_privilege('authenticated',c.oid,'SELECT') or not has_table_privilege('service_role',c.oid,'SELECT') or (c.relkind='r' and not c.relrowsecurity) or (c.relkind='v' and not coalesce('security_invoker=true'=any(c.reloptions),false)))) then raise exception '16 permissions'; end if;
end $$;
select 'PASS' as status,16 as integration_checks;
