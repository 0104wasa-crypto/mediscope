select count(*) as total, count(distinct facility_id) as unique_ids,
 count(*) filter (where coordinate_valid) as mapped,
 count(*) filter (where website_url_valid) as url_candidates
from public.facilities;
select prefecture, facility_type, count(*) as facilities
from public.facilities group by 1,2 order by 1,2;
select relrowsecurity as rls_enabled from pg_class where oid = 'public.facilities'::regclass;
