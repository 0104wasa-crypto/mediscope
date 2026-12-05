create table if not exists public.hospital_live_review_v0821 (
 facility_id text primary key references public.hospital_review_v082(facility_id),
 priority integer not null check(priority in (1,2)),
 source_hash text not null,
 status text not null default 'pending' check(status in ('pending','live_positive_candidate','needs_review','historical_or_closed','no_evidence','unavailable')),
 checked_at timestamptz,
 reason text,
 pages jsonb not null default '[]'::jsonb,
 manual_leads jsonb not null default '[]'::jsonb,
 requests integer not null default 0
);
create table if not exists public.hospital_live_denied_hosts (
 host text primary key, reason text not null, recorded_at timestamptz not null default now()
);
alter table public.hospital_live_review_v0821 enable row level security;
alter table public.hospital_live_denied_hosts enable row level security;
revoke all on public.hospital_live_review_v0821,public.hospital_live_denied_hosts from public,anon,authenticated;
grant select,insert,update on public.hospital_live_review_v0821,public.hospital_live_denied_hosts to service_role;
create index if not exists hospital_live_review_v0821_pending_idx on public.hospital_live_review_v0821(priority,status,facility_id);
insert into public.hospital_live_review_v0821(facility_id,priority,source_hash)
select facility_id,case when status='active_candidate' then 1 else 2 end,source_hash
from public.hospital_review_v082
where status='active_candidate' or (status='needs_review' and exists(select 1 from jsonb_array_elements(pages) p where jsonb_array_length(coalesce(p->'blocks','[]'::jsonb))>0))
on conflict do nothing;