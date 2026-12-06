-- Additive, private refresh checkpoint. Original v0.8.x evidence is untouched.
create table public.monthly_refresh_v11 (
  facility_id text primary key references public.facilities(facility_id),
  attempted_at timestamptz not null,
  attempt jsonb not null,
  observation jsonb,
  run_id text not null
);
alter table public.monthly_refresh_v11 enable row level security;
revoke all on public.monthly_refresh_v11 from public,anon,authenticated;
grant select,insert,update on public.monthly_refresh_v11 to service_role;
create index monthly_refresh_v11_attempt_idx on public.monthly_refresh_v11(attempted_at,facility_id);

create view public.monthly_refresh_queue_v11 with (security_invoker=true) as
select f.facility_id, f.facility_type, f.name, f.website, f.website_url_valid,
       r.attempted_at,
       case when r.observation->>'status'='doctor_candidate'
                  or f.discovery_status='doctor_candidate'
                  or f.hospital_live_status='live_positive_candidate' then 1
            when f.map_evidence_state='needs_review' then 2 else 3 end priority
from public.facility_search_v086 f
left join public.monthly_refresh_v11 r using(facility_id)
where f.website_url_valid and nullif(btrim(f.website),'') is not null;
revoke all on public.monthly_refresh_queue_v11 from public,anon,authenticated;
grant select on public.monthly_refresh_queue_v11 to service_role;
