alter table public.facilities add column if not exists phone_source_date date;
create table if not exists public.facility_specialties (
 facility_id text not null references public.facilities(facility_id) on delete cascade,
 specialty_code text not null,
 specialty_name text not null,
 specialty_source_date date not null,
 primary key(facility_id,specialty_code)
);
create index if not exists facility_specialties_name_idx on public.facility_specialties(specialty_name);
alter table public.facility_specialties enable row level security;
revoke all on public.facility_specialties from anon, authenticated;
