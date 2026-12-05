-- v1.0 invited trial access. Original master/discovery tables remain private.
create table public.trial_members_v10 (
 user_id uuid primary key references auth.users(id) on delete cascade,
 enabled boolean not null default true,
 added_at timestamptz not null default now()
);
alter table public.trial_members_v10 enable row level security;
revoke all on public.trial_members_v10 from public,anon,authenticated;
grant select on public.trial_members_v10 to authenticated;
grant select,insert,update,delete on public.trial_members_v10 to service_role;
create policy trial_self_read on public.trial_members_v10 for select to authenticated
 using ((select auth.uid())=user_id and enabled);
create table public.trial_manifest_v10 (
 id integer primary key check(id=1),
 snapshot_id uuid not null,
 total_parts integer not null check(total_parts between 1 and 200),
 metadata jsonb not null,
 published_at timestamptz not null default now()
);
create table public.trial_chunks_v10 (
 snapshot_id uuid not null,
 part integer not null check(part between 0 and 199),
 payload text not null check(length(payload) between 1 and 1500000),
 primary key(snapshot_id,part)
);
alter table public.trial_manifest_v10 enable row level security;
alter table public.trial_chunks_v10 enable row level security;
revoke all on public.trial_manifest_v10,public.trial_chunks_v10 from public,anon,authenticated;
grant select on public.trial_manifest_v10,public.trial_chunks_v10 to authenticated;
grant select,insert,update,delete on public.trial_manifest_v10,public.trial_chunks_v10 to service_role;
create policy invited_manifest_read on public.trial_manifest_v10 for select to authenticated
 using ((select exists(select 1 from public.trial_members_v10 m where m.user_id=(select auth.uid()) and m.enabled)));
create policy invited_active_chunks_read on public.trial_chunks_v10 for select to authenticated
 using ((select exists(select 1 from public.trial_members_v10 m where m.user_id=(select auth.uid()) and m.enabled))
 and snapshot_id=(select m.snapshot_id from public.trial_manifest_v10 m where m.id=1));
-- Empty membership is deny-by-default. No anonymous or authenticated write access.
