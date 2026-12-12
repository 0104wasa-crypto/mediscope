-- V4.9 private source inventory. Does not change legacy listings.
create table public.recruitment_sources_v49 (
  facility_id text not null references public.facilities(facility_id),
  url text not null check (octet_length(url)<=1800 and url ~ '^https?://[A-Za-z0-9.-]+(/[^[:space:]#]*)?$' and url !~* '[?&](token|key|session(id)?|sid|signature|password|auth|code|state|access_token|api_key)=' and url !~* '%25' and position(chr(92) in url)=0),
  host text generated always as (regexp_replace(lower(substring(url from '^https?://([^/]+)')), '^www\.', '')) stored,
  first_seen_at timestamptz not null,
  last_seen_at timestamptz not null check(last_seen_at>=first_seen_at),
  source_state text not null default 'candidate' check(source_state in ('candidate','verified_page','excluded')),
  official_evidence_url text,
  role_quote text,
  workplace_quote text,
  reviewed_at timestamptz,
  reviewed_by text,
  policy_state text not null default 'unreviewed' check(policy_state in ('unreviewed','approved','blocked','manual_only')),
  policy_checked_at timestamptz,
  policy_expires_at timestamptz,
  policy_evidence text,
  next_check_at timestamptz,
  last_checked_at timestamptz,
  check_interval_days integer not null default 30 check(check_interval_days between 1 and 365),
  created_at timestamptz not null default now(),
  primary key(facility_id,url),
  check(source_state<>'verified_page' or (coalesce(official_evidence_url,'') ~ '^https?://' and nullif(btrim(role_quote),'') is not null and nullif(btrim(workplace_quote),'') is not null and reviewed_at is not null and nullif(btrim(reviewed_by),'') is not null)),
  check(policy_state<>'approved' or (source_state='verified_page' and policy_checked_at is not null and policy_expires_at>policy_checked_at and nullif(btrim(policy_evidence),'') is not null and next_check_at is not null))
);
create table public.recruitment_source_evidence_v49 (
  facility_id text not null,
  url text not null,
  evidence_key text not null check(evidence_key ~ '^[a-f0-9]{32,64}$'),
  source_layer text not null,
  origin_ref text not null,
  observed_at timestamptz not null,
  evidence_kind text not null check(evidence_kind in ('legacy_candidate','legacy_recruitment_body','legacy_historical','observed_navigation','doctor_body_review','manual_review','official_directory','independent_reference')),
  evidence_url text,
  evidence_quote text,
  workplace_quote text,
  document_sha256 text check(document_sha256 is null or document_sha256 ~ '^[a-f0-9]{64}$'),
  metadata jsonb not null default '{}'::jsonb,
  imported_at timestamptz not null default now(),
  primary key(facility_id,url,evidence_key),
  foreign key(facility_id,url) references public.recruitment_sources_v49(facility_id,url)
);
create table public.recruitment_source_checks_v49 (
  facility_id text not null,
  url text not null,
  check_id uuid not null default gen_random_uuid(),
  checked_at timestamptz not null,
  result text not null check(result in ('unchanged','changed','not_found','redirect_review','policy_stop','unavailable','manual_review')),
  http_status integer check(http_status between 100 and 599),
  document_sha256 text check(document_sha256 is null or document_sha256 ~ '^[a-f0-9]{64}$'),
  notes text,
  primary key(facility_id,url,check_id),
  foreign key(facility_id,url) references public.recruitment_sources_v49(facility_id,url)
);
create index recruitment_sources_v49_due on public.recruitment_sources_v49(next_check_at) where source_state='verified_page' and policy_state='approved';
create index recruitment_sources_v49_host on public.recruitment_sources_v49(host);
create index recruitment_source_evidence_v49_observed on public.recruitment_source_evidence_v49(observed_at);
create index recruitment_source_checks_v49_checked on public.recruitment_source_checks_v49(facility_id,checked_at desc);
alter table public.recruitment_sources_v49 enable row level security;
alter table public.recruitment_source_evidence_v49 enable row level security;
alter table public.recruitment_source_checks_v49 enable row level security;
revoke all on public.recruitment_sources_v49,public.recruitment_source_evidence_v49,public.recruitment_source_checks_v49 from public,anon,authenticated,service_role;
grant select,insert,update on public.recruitment_sources_v49 to service_role;
grant select,insert on public.recruitment_source_evidence_v49,public.recruitment_source_checks_v49 to service_role;
create view public.recruitment_sources_due_v49 with (security_invoker=true) as
select s.facility_id,s.url,s.host,s.next_check_at,s.last_checked_at,s.check_interval_days
from public.recruitment_sources_v49 s
where s.source_state='verified_page' and s.policy_state='approved'
and s.policy_checked_at<=now() and s.policy_expires_at>now() and s.next_check_at<=now()
and not exists(select 1 from public.hospital_live_denied_hosts d where regexp_replace(lower(d.host),'^www\.','')=s.host);
revoke all on public.recruitment_sources_due_v49 from public,anon,authenticated,service_role;
grant select on public.recruitment_sources_due_v49 to service_role;
comment on table public.recruitment_sources_v49 is 'Private source inventory. Verified page is not a verified current vacancy. No automatic approval from import.';
comment on table public.recruitment_source_evidence_v49 is 'Append-only evidence with provenance. Review candidates are not confirmed recruitment or vacancy.';
comment on view public.recruitment_sources_due_v49 is 'Dry-run worklist; crawler must recheck current robots, terms, network scope and denial registry before requests.';

alter table public.recruitment_sources_v49 add constraint recruitment_sources_v49_approval_expiry_present check (policy_state<>'approved' or policy_expires_at is not null);
