create table if not exists public.discovery_results (
 facility_id text primary key references public.facilities(facility_id) on delete cascade,
 input_url text not null,
 resolved_url text,
 status text not null check (status in ('doctor_candidate','recruitment_candidate','not_found','blocked','error')),
 candidates jsonb not null default '[]'::jsonb,
 error_detail text,
 elapsed_ms integer not null check(elapsed_ms>=0),
 checked_at timestamptz not null default now()
);
alter table public.discovery_results enable row level security;
revoke all on public.discovery_results from anon, authenticated;
grant select,insert,update on public.discovery_results to service_role;
grant select on public.facilities to service_role;
create index if not exists discovery_results_status_idx on public.discovery_results(status);