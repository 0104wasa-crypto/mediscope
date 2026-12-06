-- Baseline audit only: saved observations, not independently verified vacancies.
with evidence as (
 select f.facility_id,f.facility_type,f.map_evidence_state old_state,
 f.discovery_reason reason, f.discovery_status,
 case when f.facility_type='clinic' then coalesce(c.recruitment_pages,'[]'::jsonb)
      else coalesce(l.pages,'[]'::jsonb) end pages,
 case when f.facility_type='clinic' then coalesce(c.manual_leads,'[]'::jsonb)
      else coalesce(l.manual_leads,'[]'::jsonb) end leads,
 coalesce(r.pages,'[]'::jsonb) cached_pages
 from public.facility_search_v086 f
 left join public.clinic_discovery_v085 c using(facility_id)
 left join public.hospital_live_review_v0821 l using(facility_id)
 left join public.hospital_review_v082 r using(facility_id)
), flags as (
 select e.*,
 exists(select 1 from jsonb_array_elements(pages) p where coalesce(p->>'facility_name_match','')<>''
 and exists(select 1 from jsonb_array_elements(coalesce(p->'blocks','[]')) b)) matched_blocks,
 exists(select 1 from jsonb_array_elements(pages||cached_pages) p where jsonb_array_length(coalesce(p->'blocks','[]'))>0) any_blocks,
 exists(select 1 from jsonb_array_elements(pages) p where coalesce(p->>'facility_name_match','')<>'' and
 coalesce(p->>'page_status',p->>'status')='historical_or_closed' and
 (jsonb_array_length(coalesce(p->'closure_quotes','[]'))+jsonb_array_length(coalesce(p->'historical_quotes','[]'))+jsonb_array_length(coalesce(p->'deadline_expired_quotes','[]')))>0) closed_page,
 exists(select 1 from jsonb_array_elements(pages) p where coalesce(p->>'facility_name_match','')='') unmatched,
 exists(select 1 from jsonb_array_elements(pages) p cross join lateral jsonb_array_elements_text(coalesce(p->'recruitment_evidence','[]')) q
 where q ~ '(看護師|准看護師|医療事務|受付スタッフ|薬剤師|理学療法士|作業療法士|臨床工学技士|臨床検査技師|放射線技師|看護助手|歯科医師|研修医|専攻医|介護職)' and q ~ '(募集|求人|採用)') other_quote,
 exists(select 1 from jsonb_array_elements(pages) p cross join lateral jsonb_array_elements_text(coalesce(p->'recruitment_evidence','[]')) q
 where regexp_replace(q,'歯科医師|研修医師|医師事務|医師補助','', 'g') ~ '医師|診察医|読影医') doctor_quote
 from evidence e
), classified as (
 select facility_id,facility_type,old_state,
 case
 when old_state='recent_positive_candidate' then 'physician_observed'
 when old_state='no_evidence_in_scope' then 'no_evidence_in_scope'
 when old_state='unknown_or_unavailable' then 'source_unavailable'
 when coalesce(reason,'') ~* 'robots|HTTP |redirect|timeout|unavailable|blocked|terms_not_checked|non_html|error|denied|restriction' then 'access_or_technical'
 when any_blocks or doctor_quote then 'physician_possible'
 when closed_page and jsonb_array_length(leads)=0 and not unmatched and
 not exists(select 1 from jsonb_array_elements(pages) p where coalesce(p->>'page_status',p->>'status','')<>'historical_or_closed') then 'physician_history'
 when coalesce(reason,'') ~ 'attribution_uncertain|host_mismatch' then 'identity_unresolved'
 when jsonb_array_length(leads)>0 or unmatched then 'discovery_incomplete'
 when facility_type='clinic' and other_quote and not doctor_quote and jsonb_array_length(pages)>0 and
 not exists(select 1 from jsonb_array_elements(pages) p where coalesce(p->>'page_status',p->>'status','')<>'no_evidence') then 'other_role_evidence_only'
 when jsonb_array_length(pages)>0 then 'role_unresolved'
 else 'discovery_incomplete' end review_v12
 from flags
)
select facility_type,old_state,review_v12,count(*) n
from classified group by 1,2,3 order by 1,2,n desc;
