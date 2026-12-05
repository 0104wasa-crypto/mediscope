-- Mediscope v0.8.5. Separate queue; preserve master and all previous discovery.
create table public.clinic_discovery_v085 (
 facility_id text primary key references public.facilities(facility_id),
 priority smallint not null check(priority between 1 and 4),
 prefecture text not null,
 queue_order integer not null,
 input_url text,
 official_url text,
 official_status text not null default 'uninvestigated' check(official_status in ('uninvestigated','verified_name_match','uncertain','unavailable','missing_url')),
 status text not null default 'pending' check(status in ('pending','doctor_candidate','recruitment_found','manual_review','not_found','blocked','error','needs_official_url')),
 checked_at timestamptz,
 reason text,
 recruitment_pages jsonb not null default '[]'::jsonb,
 manual_leads jsonb not null default '[]'::jsonb,
 requests integer not null default 0 check(requests>=0),
 batch_id text
);
alter table public.clinic_discovery_v085 enable row level security;
revoke all on public.clinic_discovery_v085 from public,anon,authenticated;
grant select,insert,update on public.clinic_discovery_v085 to service_role;
create index clinic_discovery_v085_queue_idx on public.clinic_discovery_v085(status,priority,queue_order,facility_id);
insert into public.clinic_discovery_v085(facility_id,priority,prefecture,queue_order,input_url,official_status,status,reason)
with candidates as (
 select f.facility_id,f.prefecture,f.website,f.website_url_valid,
 case when function_candidate_keys @> array['dialysis_related'] then 1
      when specialty_labels && array['消化器内科','内視鏡内科','消化器内視鏡内科'] or function_candidate_keys @> array['endoscopy_related'] then 2
      when specialty_labels && array['腎臓内科','内科','一般内科','総合内科','総合診療科'] then 3
      else 4 end priority
 from public.facility_map_search_v084 f where facility_type='clinic'
), ranked as (
 select *, row_number() over(partition by priority,prefecture order by facility_id)::integer as queue_order
 from candidates
)
select facility_id,priority,prefecture,queue_order,website,
 case when website_url_valid and nullif(btrim(website),'') is not null then 'uninvestigated' else 'missing_url' end,
 case when website_url_valid and nullif(btrim(website),'') is not null then 'pending' else 'needs_official_url' end,
 case when website_url_valid and nullif(btrim(website),'') is not null then null else 'missing_or_invalid_master_url' end
from ranked;
create view public.clinic_progress_v085 with(security_invoker=true) as
select priority,prefecture,status,count(*) as facilities,sum(requests) as requests
from public.clinic_discovery_v085 group by 1,2,3;
revoke all on public.clinic_progress_v085 from public,anon,authenticated;
grant select on public.clinic_progress_v085 to service_role;
do $$
begin
 if (select count(*) from public.clinic_discovery_v085)<>(select count(*) from public.facilities where facility_type='clinic') then raise exception 'Clinic cohort mismatch'; end if;
 if exists(select 1 from public.clinic_discovery_v085 q join public.facilities f using(facility_id) where f.facility_type<>'clinic') then raise exception 'Wrong facility type'; end if;
end $$;