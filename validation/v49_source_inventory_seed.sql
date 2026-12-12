-- Idempotent legacy seed: no promotions; only exact query-free links with candidate/history labels.
with eligible as (
 select l.*,f.facility_id as matched_id from public.recruitment_links_v086 l join public.facilities f using(facility_id)
 where l.page_status in ('live_positive_candidate','needs_review','historical_or_closed','active_candidate')
 and l.url ~ '^https?://[A-Za-z0-9.-]+(/[^[:space:]?#]*)?$'
 and l.url !~* '%25' and position(chr(92) in l.url)=0 and octet_length(l.url)<=1800 and l.observed_at is not null
)
insert into public.recruitment_sources_v49(facility_id,url,first_seen_at,last_seen_at,policy_state)
select facility_id,url,min(observed_at),max(observed_at),
case when exists(select 1 from public.hospital_live_denied_hosts d where regexp_replace(lower(d.host),'^www\.','')=regexp_replace(lower(substring(url from '^https?://([^/]+)')),'^www\.','')) then 'blocked' else 'unreviewed' end
from eligible group by facility_id,url
on conflict(facility_id,url) do nothing;
insert into public.recruitment_source_evidence_v49(facility_id,url,evidence_key,source_layer,origin_ref,observed_at,evidence_kind,evidence_url,evidence_quote,metadata)
select l.facility_id,l.url,md5(jsonb_build_array('v086',l.facility_id,l.url,l.evidence_id,l.source_layer,l.observed_at,l.page_status,l.link_status,l.page_evidence)::text),
coalesce(l.source_layer,'unknown'),coalesce(l.evidence_id,'legacy:no-id'),l.observed_at,
case when l.page_status='historical_or_closed' then 'legacy_historical' when l.page_status='live_positive_candidate' and l.link_status='name_matched_observed' then 'legacy_recruitment_body' else 'legacy_candidate' end,
l.url,left(l.page_evidence,2000),jsonb_build_object('legacy_page_status',l.page_status,'legacy_link_status',l.link_status,'legacy_table','recruitment_links_v086')
from public.recruitment_links_v086 l join public.recruitment_sources_v49 s on s.facility_id=l.facility_id and s.url=l.url
where l.page_status in ('live_positive_candidate','needs_review','historical_or_closed','active_candidate')
and l.url ~ '^https?://[A-Za-z0-9.-]+(/[^[:space:]?#]*)?$' and l.observed_at is not null
on conflict(facility_id,url,evidence_key) do nothing;

-- Append literal legacy role evidence, not a verified workplace or current vacancy.
insert into public.recruitment_source_evidence_v49(facility_id,url,evidence_key,source_layer,origin_ref,observed_at,evidence_kind,evidence_url,evidence_quote,metadata)
select distinct p.facility_id,p.url,
md5(jsonb_build_array('v086_body',p.facility_id,p.url,p.evidence_id,p.observed_at,b.value->>'status_quote')::text),
coalesce(p.source_layer,'unknown'),coalesce(p.evidence_id,'legacy:no-id'),p.observed_at,'legacy_recruitment_body',p.url,left(b.value->>'status_quote',2000),
jsonb_build_object('legacy_page_status',p.page_status,'scope',p.page->>'scope','legacy_verification',p.page->>'verification','workplace_verified',false)
from public.recruitment_pages_v086 p join public.recruitment_sources_v49 s on s.facility_id=p.facility_id and s.url=p.url
cross join lateral jsonb_array_elements(case when jsonb_typeof(p.page->'blocks')='array' then p.page->'blocks' else '[]'::jsonb end) b
where p.page_status='live_positive_candidate' and p.name_matched=true and p.observed_at is not null and b.value->>'status'='live_positive_candidate'
and nullif(btrim(b.value->>'status_quote'),'') is not null
and (b.value->>'status_quote') ~ '医師|医員|ドクター'
and (b.value->>'status_quote') ~ '募集|採用|求人'
on conflict(facility_id,url,evidence_key) do nothing;
