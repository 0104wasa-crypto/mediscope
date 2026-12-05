-- Conservative exact filters from individual physician blocks only.
-- Unparsed/ambiguous values are retained in fields but not asserted as exact matches.
create view public.physician_job_search_v086 with (security_invoker=true) as
select b.*,
 array(select distinct btrim(normalize(x->>'value',NFKC)) from jsonb_array_elements(coalesce(b.fields->'employment','[]')) x
       where btrim(normalize(x->>'value',NFKC)) in ('常勤','非常勤','スポット') and nullif(btrim(x->>'quote'),'') is not null order by 1) employment_labels,
 array(select distinct d.canonical_name from jsonb_array_elements(coalesce(b.fields->'specialty','[]')) x
       join (select distinct canonical_name from public.specialty_dictionary_v084 union select distinct canonical_name from public.specialty_aliases_v084) d
       on btrim(normalize(x->>'value',NFKC))=d.canonical_name
       where nullif(btrim(x->>'quote'),'') is not null order by 1) job_specialty_labels,
 array(select distinct w.day_label from jsonb_array_elements(coalesce(b.fields->'weekday','[]')) x
       cross join (values ('月','月曜'),('火','火曜'),('水','水曜'),('木','木曜'),('金','金曜'),('土','土曜'),('日','日曜')) w(ch,day_label)
       where nullif(btrim(x->>'quote'),'') is not null
       and btrim(normalize(x->>'value',NFKC)) ~ '^([月火水木金土日](曜日|曜)?[、,・ /]*)+$'
       and strpos(btrim(normalize(x->>'value',NFKC)),w.ch)>0
       -- Do not match 日 inside 曜日 for another weekday.
       and strpos(regexp_replace(btrim(normalize(x->>'value',NFKC)),'曜日|曜','','g'),w.ch)>0
       order by 1) weekday_labels
from public.physician_job_blocks_v086 b;
revoke all on public.physician_job_search_v086 from public,anon,authenticated;
grant select on public.physician_job_search_v086 to service_role;