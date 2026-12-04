begin;
create table if not exists public.facilities (
  facility_id text primary key,
  source_id text not null,
  id_method text not null,
  facility_type text not null check (facility_type in ('hospital','clinic')),
  prefecture text not null check (prefecture in ('東京都','神奈川県','埼玉県','千葉県')),
  name text not null,
  address text not null,
  website text,
  phone text,
  latitude double precision,
  longitude double precision,
  website_url_valid boolean not null,
  coordinate_valid boolean not null,
  source_snapshot date not null,
  check ((coordinate_valid and latitude is not null and longitude is not null and latitude between -90 and 90 and longitude between -180 and 180) or (not coordinate_valid and latitude is null and longitude is null))
);
create index if not exists facilities_pref_type_idx on public.facilities(prefecture,facility_type);
alter table public.facilities enable row level security;
revoke all on public.facilities from anon, authenticated;
commit;
