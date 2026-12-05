create table if not exists public.monitor_v083 (
 target_id text primary key,
 facility_id text not null references public.facilities(facility_id),
 url text not null,
 root_url text not null,
 priority integer not null check(priority in (1,2)),
 baseline jsonb not null,
 baseline_hash text not null,
 last_checked_at timestamptz,
 next_check_at timestamptz not null default now(),
 health text not null default 'pending' check(health in ('pending','ok','needs_review','unavailable','paused')),
 last_error text,
 events jsonb not null default '[]'::jsonb,
 unique(facility_id,url)
);
create index if not exists monitor_v083_due_idx on public.monitor_v083(health,next_check_at,priority,target_id);
alter table public.monitor_v083 enable row level security;
revoke all on public.monitor_v083 from public,anon,authenticated;
grant select,insert,update on public.monitor_v083 to service_role;
create table if not exists public.monitor_events_v083 (
 event_id text primary key,
 target_id text not null references public.monitor_v083(target_id),
 facility_id text not null references public.facilities(facility_id),
 detected_at timestamptz not null,
 event_type text not null check(event_type in ('new_candidate','conditions_changed','closure_candidate','needs_review')),
 event jsonb not null,
 notification_status text not null default 'pending' check(notification_status in ('pending','sent','dismissed'))
);
alter table public.monitor_events_v083 enable row level security;
revoke all on public.monitor_events_v083 from public,anon,authenticated;
grant select,insert,update on public.monitor_events_v083 to service_role;
create table if not exists public.monitor_budget_v083 (
 run_id text primary key, reserved_at timestamptz not null default now(),
 minutes integer not null check(minutes between 1 and 15)
);
alter table public.monitor_budget_v083 enable row level security;
revoke all on public.monitor_budget_v083 from public,anon,authenticated;
grant select,insert on public.monitor_budget_v083 to service_role;