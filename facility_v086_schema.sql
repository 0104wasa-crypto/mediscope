-- Mediscope 0.8.6: private unified facility, page and physician-block read models.
-- Source records are immutable. Links with incomplete attribution remain leads.
create view public.recruitment_pages_v086 with (security_invoker=true) as
with sources as (
 select c.facility_id,'clinic_v085'::text source_layer,c.checked_at observed_at,
        c.status facility_status,p.page,p.ord
 from public.clinic_discovery_v085 c
 cross join lateral jsonb_array_elements(c.recruitment_pages) with ordinality p(page,ord)
 union all
 select l.facility_id,'hospital_live_v0821',l.checked_at,l.status,p.page,p.ord
 from public.hospital_live_review_v0821 l
 cross join lateral jsonb_array_elements(l.pages) with ordinality p(page,ord)
 union all
 select r.facility_id,'hospital_cached_v082',r.source_checked_at,r.status,p.page,p.ord
 from public.hospital_review_v082 r
 cross join lateral jsonb_array_elements(r.pages) with ordinality p(page,ord)
 union all
 select h.facility_id,'hospital_initial_v08',h.checked_at,h.status,p.page,p.ord
 from public.hospital_discovery_v08 h
 cross join lateral jsonb_array_elements(h.candidates) with ordinality p(page,ord)
 where p.page->>'kind' in ('doctor_candidate','recruitment_candidate','historical_or_closed','manual_review')
   and p.page->>'page_decision' is not null
), typed as (
 select facility_id,source_layer,observed_at,facility_status,page,ord,
        page->>'url' url,coalesce(page->>'page_status',page->>'status',page->>'page_decision') page_status,
        nullif(page->>'facility_name_match','') is not null name_matched,
        case
         when source_layer='clinic_v085' then 'recruitment_text_observed'
         when source_layer='hospital_live_v0821' and (jsonb_array_length(coalesce(page->'blocks','[]'))>0 or jsonb_array_length(coalesce(page->'closure_quotes','[]'))>0) then 'physician_text_observed'
         when source_layer='hospital_cached_v082' then 'cached_fragment'
         when source_layer='hospital_initial_v08' then 'initial_link_candidate'
         else 'other_page_checked'
        end page_evidence
 from sources
 where page->>'url' ~* '^https?://[^/@[:space:]?#]+([/?#][^[:space:]]*)?$'
)
select facility_id,source_layer,observed_at,facility_status,ord,
       source_layer||':'||facility_id||':'||ord::text as evidence_id,url,page_status,
       name_matched,page_evidence,
       case when name_matched and source_layer in ('clinic_v085','hospital_live_v0821') and page_evidence in ('recruitment_text_observed','physician_text_observed') then 'name_matched_observed'
            when source_layer in ('clinic_v085','hospital_live_v0821') then 'scope_or_content_unconfirmed'
            else 'historical_observation_or_candidate' end link_status,
       page
from typed;

create view public.recruitment_links_v086 with (security_invoker=true) as
-- One URL per facility; choose strongest observation, not simply newest fragment.
select distinct on (facility_id,url) facility_id,url,evidence_id,source_layer,observed_at,link_status,page_status,page_evidence
from public.recruitment_pages_v086
where page_evidence<>'other_page_checked'
order by facility_id,url,case link_status when 'name_matched_observed' then 0 when 'scope_or_content_unconfirmed' then 1 else 2 end,observed_at desc nulls last,source_layer,ord;

create view public.recruitment_manual_leads_v086 with (security_invoker=true) as
select c.facility_id,'clinic_v085'::text source_layer,c.checked_at observed_at,x->>'url' url,coalesce(x->>'reason','manual_review') reason
from public.clinic_discovery_v085 c cross join lateral jsonb_array_elements(c.manual_leads) x
where x->>'url' ~* '^https?://[^/@[:space:]?#]+([/?#][^[:space:]]*)?$'
union all
select h.facility_id,'hospital_live_v0821',h.checked_at,x->>'url',coalesce(x->>'reason','manual_review')
from public.hospital_live_review_v0821 h cross join lateral jsonb_array_elements(h.manual_leads) x
where x->>'url' ~* '^https?://[^/@[:space:]?#]+([/?#][^[:space:]]*)?$'
union all
select h.facility_id,'hospital_initial_v08',h.checked_at,x->>'url',coalesce(x->>'error',x->>'kind')
from public.hospital_discovery_v08 h cross join lateral jsonb_array_elements(h.candidates) x
where x->>'kind' in ('manual_review','unverified','official_search_lead') and x->>'page_decision' is null
and x->>'url' ~* '^https?://[^/@[:space:]?#]+([/?#][^[:space:]]*)?$';

create view public.physician_job_blocks_v086 with (security_invoker=true) as
select p.facility_id,p.evidence_id||':'||b.ord::text block_id,p.evidence_id,p.source_layer,p.url,p.observed_at,
 p.link_status,p.page_status,p.facility_status,b.ord block_ordinal,
 b.block->>'anchor' anchor,b.block->>'status_quote' status_quote,
 b.block->>'status' raw_block_status,coalesce(b.block->'fields','{}') fields,
 coalesce(p.page->'agency_refusal_quotes','[]') agency_refusal_quotes,
 case
 when p.link_status='name_matched_observed'
   and p.page_status='live_positive_candidate'
   and p.facility_status in ('doctor_candidate','live_positive_candidate')
   and b.block->>'status'='live_positive_candidate'
   and nullif(b.block->>'status_quote','') is not null
   and p.observed_at is not null
   and p.observed_at>=now()-interval '7 days'
   and p.observed_at<=now()
 then 'recent_positive_candidate'
 when p.link_status='name_matched_observed' and p.page_status='historical_or_closed' then 'historical_or_closed'
 when p.link_status='name_matched_observed' and b.block->>'status'='live_positive_candidate' and p.observed_at<now()-interval '7 days' then 'stale_candidate'
 else 'needs_review' end evidence_state
from public.recruitment_pages_v086 p
cross join lateral jsonb_array_elements(coalesce(p.page->'blocks','[]')) with ordinality b(block,ord)
where nullif(b.block->>'anchor','') is not null;

-- Compact facility list: no JSON page bodies in list query.
-- All raw statuses and timestamps stay available, no "closed facility" marker.
create view public.facility_search_v086 with (security_invoker=true) as
select f.*, coalesce(c.status,h.status,'uninvestigated') discovery_status,
       r.status hospital_cached_status,l.status hospital_live_status,
       coalesce(c.checked_at,l.checked_at,h.checked_at) last_checked_at,
       case
        when f.facility_type='clinic' and c.official_status='verified_name_match' and c.official_url ~* '^https?://[^/@[:space:]?#]+([/?#][^[:space:]]*)?$' then c.official_url
        else null end name_matched_homepage_url,
       case when f.facility_type='clinic' then c.official_status
            when h.homepage_url is not null then 'hospital_homepage_candidate'
            when h.status='needs_official_url' then 'missing_url'
            when h.status in ('blocked','error') then 'unavailable'
            else 'uninvestigated' end homepage_status,
       case when h.homepage_url ~* '^https?://[^/@[:space:]?#]+([/?#][^[:space:]]*)?$' then h.homepage_url else null end hospital_homepage_candidate,
       case
        when c.status='doctor_candidate' and c.checked_at>=now()-interval '7 days' and c.checked_at<=now() then 'recent_positive_candidate'
        when l.status='live_positive_candidate' and l.checked_at>=now()-interval '7 days' and l.checked_at<=now() then 'recent_positive_candidate'
        when c.status in ('doctor_candidate','recruitment_found','manual_review') or l.status in ('live_positive_candidate','needs_review','historical_or_closed','unavailable') or r.status in ('active_candidate','needs_review','historical_or_closed') then 'needs_review'
        when c.status='not_found' or r.status='no_evidence' then 'no_evidence_in_scope'
        else 'unknown_or_unavailable' end map_evidence_state,
       case when f.facility_type='clinic' then jsonb_array_length(coalesce(c.recruitment_pages,'[]')) else null end clinic_page_record_count,
       coalesce(c.reason,l.reason,r.reason,h.decision_reason) discovery_reason
from public.facility_map_search_v084 f
left join public.clinic_discovery_v085 c using(facility_id)
left join public.hospital_discovery_v08 h using(facility_id)
left join public.hospital_review_v082 r using(facility_id)
left join public.hospital_live_review_v0821 l using(facility_id);

revoke all on public.recruitment_pages_v086,public.recruitment_links_v086,public.recruitment_manual_leads_v086,public.physician_job_blocks_v086,public.facility_search_v086 from public,anon,authenticated;
grant select on public.recruitment_pages_v086,public.recruitment_links_v086,public.recruitment_manual_leads_v086,public.physician_job_blocks_v086,public.facility_search_v086 to service_role;
do $$
begin
 if (select count(*) from public.facility_search_v086)<>(select count(*) from public.facilities) then raise exception 'facility coverage mismatch'; end if;
 if exists(select facility_id from public.facility_search_v086 group by facility_id having count(*)<>1) then raise exception 'duplicate facilities'; end if;
 if exists(select 1 from public.physician_job_blocks_v086 where evidence_state='recent_positive_candidate' and (link_status<>'name_matched_observed' or status_quote is null)) then raise exception 'unsupported positive block'; end if;
end $$;