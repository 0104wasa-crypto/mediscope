create table if not exists public.hospital_review_v082 (
 facility_id text primary key references public.hospital_discovery_v08(facility_id),
 source_checked_at timestamptz not null,
 source_hash text not null,
 reviewed_at timestamptz not null default now(),
 version text not null,
 status text not null check(status in ('active_candidate','needs_review','historical_or_closed','no_evidence','unavailable')),
 reason text not null,
 pages jsonb not null default '[]'::jsonb,
 next_action text not null
);
alter table public.hospital_review_v082 enable row level security;
revoke all on public.hospital_review_v082 from public,anon,authenticated;
grant select,insert,update on public.hospital_review_v082 to service_role;
create index if not exists hospital_review_v082_status_idx on public.hospital_review_v082(status,facility_id);