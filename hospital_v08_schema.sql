create table if not exists public.hospital_discovery_v08 (
 facility_id text primary key references public.facilities(facility_id),
 status text not null default 'pending' check(status in ('pending','doctor_candidate','recruitment_candidate','not_found','blocked','error','needs_official_url')),
 checked_at timestamptz,
 homepage_url text,
 job_decision text,
 decision_reason text,
 review_type text,
 candidates jsonb not null default '[]'::jsonb,
 ai_context jsonb not null default '[]'::jsonb,
 elapsed_ms integer,
 error_detail text,
 batch_id text
);
alter table public.hospital_discovery_v08 enable row level security;
revoke all on public.hospital_discovery_v08 from public, anon, authenticated;
grant select,insert,update on public.hospital_discovery_v08 to service_role;
insert into public.hospital_discovery_v08(facility_id)
select facility_id from public.facilities where facility_type='hospital' on conflict do nothing;
create index if not exists hospital_discovery_v08_status_idx on public.hospital_discovery_v08(status,facility_id);