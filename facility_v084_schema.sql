-- Mediscope v0.8.4: derived search layer, source tables untouched.
-- Data dictionary is derived from the imported 2026-06-01 snapshot, not
-- a separately verified government code dictionary.
-- All views use invoker security; no browser/public access is granted.

create view public.specialty_dictionary_v084 with (security_invoker=true) as
select specialty_code, min(btrim(normalize(specialty_name,NFKC))) as canonical_name,
       count(*) as valid_source_rows
from public.facility_specialties
where specialty_code ~ '^[0-9]{5}$'
  and substring(specialty_code from 3 for 1)<>'9'
  and specialty_name not like '%�%'
  and nullif(btrim(specialty_name),'') is not null
group by specialty_code
having count(distinct btrim(normalize(specialty_name,NFKC)))=1;

-- Only exact, explicitly approved aliases. Related specialties are NOT merged
-- (e.g. nephrology is not dialysis; gastroenterology is not endoscopy).
create view public.specialty_aliases_v084 with (security_invoker=true) as
select * from (values
 ('耳鼻咽喉科','耳鼻いんこう科'),
 ('小児耳鼻咽喉科','小児耳鼻いんこう科'),
 ('一般内科','一般内科'),
 ('総合内科','総合内科'),
 ('総合診療科','総合診療科'),
 ('家庭医療','家庭医療'),
 ('膠原病内科','膠原病内科'),
 ('リウマチ内科','リウマチ内科'),
 ('リウマチ膠原病内科','リウマチ膠原病内科'),
 ('膠原病リウマチ内科','膠原病リウマチ内科'),
 ('一般外科','一般外科'),
 ('乳腺内科','乳腺内科'),
 ('乳腺科','乳腺科'),
 ('消化器内視鏡内科','消化器内視鏡内科'),
 ('消化器内視鏡外科','消化器内視鏡外科'),
 ('消化器内視鏡科','消化器内視鏡科'),
 ('消化器科','消化器科'),
 ('胃腸科','胃腸科'),
 ('循環器科','循環器科'),
 ('呼吸器科','呼吸器科'),
 ('人工透析外科','人工透析外科'),
 ('透析内科','透析内科'),
 ('透析外科','透析外科'),
 ('透析科','透析科'),
 ('腎臓・透析科','腎臓・透析科'),
 ('透析・血管外科','透析・血管外科'),
 ('内視鏡科','内視鏡科'),
 ('甲状腺内科','甲状腺内科'),
 ('甲状腺外科','甲状腺外科'),
 ('肛門内科','肛門内科'),
 ('肛門科','肛門科'),
 ('気管食道科','気管食道科'),
 ('小児神経内科','小児神経内科'),
 ('小児神経科','小児神経科'),
 ('小児循環器内科','小児循環器内科'),
 ('小児腎臓内科','小児腎臓内科'),
 ('小児整形外科','小児整形外科'),
 ('小児アレルギー科','小児アレルギー科'),
 ('女性泌尿器科','女性泌尿器科'),
 ('頭部皮膚科','頭部皮膚科'),
 ('美容内科','美容内科'),
 ('老年神経内科','老年神経内科'),
 ('高齢者内科','高齢者内科'),
 ('緩和ケア科','緩和ケア科'),
 ('糖尿病科','糖尿病科'),
 ('精神神経科','精神神経科'),
 ('児童精神科','児童精神科'),
 ('思春期精神科','思春期精神科'),
 ('感染症科','感染症科'),
 ('健診科','健診科')
) t(alias,canonical_name);

create view public.facility_specialty_source_v084 with (security_invoker=true) as
with src as (
 select s.facility_id,s.specialty_code,s.specialty_name as raw_name,
        s.specialty_source_date,
        btrim(replace(normalize(s.specialty_name,NFKC),'(改行)','、')) as clean_name,
        d.canonical_name as code_name
 from public.facility_specialties s
 left join public.specialty_dictionary_v084 d using(specialty_code)
)
select *,case
 when code_name is not null and raw_name like '%�%' then 'corrected_from_code'
 when code_name is not null and clean_name=code_name then 'standard_code'
 when substring(specialty_code from 3 for 1)<>'9' then 'unresolved_code'
 when raw_name like '%�%' then 'corrupted_free_text'
 when clean_name in ('なし','その他','0','標榜科目以外','診療なし','診療科目該当なし','特になし。','診療は行っていません','診療は行っていません。','診療は行っておりません。','診療を行っていません') then 'placeholder_or_no_specialty'
 else 'free_text'
 end as source_quality
from src;

-- Tokens are deliberately conservative: do not break parenthetical expressions,
-- compound specialties using 中黒, or prose containing negative statements.
create view public.facility_specialty_tokens_v084 with (security_invoker=true) as
select s.facility_id,s.specialty_code,s.raw_name,s.specialty_source_date,
       s.source_quality,s.clean_name,btrim(tok.token) as token
from public.facility_specialty_source_v084 s
cross join lateral unnest(
 case
  when s.source_quality in ('standard_code','corrected_from_code') then array[s.code_name]
  when s.source_quality='free_text' and s.clean_name !~ '[()]'
   and s.clean_name !~ '行っていな|行っておりま|診療なし|できません|行わない|ではない|対象外|非対応|実施なし'
  then regexp_split_to_array(s.clean_name,'[、,;；[:space:]]+')
  when s.source_quality='free_text' then array[s.clean_name]
  else array[]::text[]
 end
) as tok(token)
where btrim(tok.token)<>'';

create view public.facility_specialty_terms_v084 with (security_invoker=true) as
with dict as (
 select distinct canonical_name from public.specialty_dictionary_v084
), mapped as (
 select t.*,coalesce(a.canonical_name,d.canonical_name) as normalized_specialty
 from public.facility_specialty_tokens_v084 t
 left join dict d on d.canonical_name=t.token
 left join public.specialty_aliases_v084 a on a.alias=t.token
)
select distinct facility_id,specialty_code,raw_name,specialty_source_date,
       normalized_specialty,
       case when source_quality in ('standard_code','corrected_from_code') then source_quality
            when token=clean_name then 'exact_free_label'
            else 'split_free_label' end as evidence_method
from mapped where normalized_specialty is not null;

-- Function signals from the specialty source are *candidates*, not proof
-- of equipment, actual treatment provision, service availability or vacancies.
-- A named blood/peritoneal dialysis label is separated from generic dialysis.
create view public.facility_function_rules_v084 with (security_invoker=true) as
select * from (values
 ('人工透析内科','dialysis_related','department_label'),
 ('人工透析外科','dialysis_related','department_label'),
 ('透析内科','dialysis_related','department_label'),
 ('透析外科','dialysis_related','department_label'),
 ('透析科','dialysis_related','department_label'),
 ('腎臓・透析科','dialysis_related','department_label'),
 ('透析・血管外科','dialysis_related','department_label'),
 ('人工透析','dialysis_related','function_named'),
 ('透析','dialysis_related','function_named'),
 ('その他(人工透析)','dialysis_related','function_named'),
 ('泌尿器科(人工透析)','dialysis_related','function_named'),
 ('血液透析','dialysis_related','function_named'),
 ('血液透析','hemodialysis_named','function_named'),
 ('腹膜透析','dialysis_related','function_named'),
 ('腹膜透析','peritoneal_dialysis_named','function_named'),
 ('内視鏡内科','endoscopy_related','department_label'),
 ('内視鏡外科','endoscopy_related','department_label'),
 ('内視鏡科','endoscopy_related','department_label'),
 ('消化器内視鏡内科','endoscopy_related','department_label'),
 ('消化器内視鏡外科','endoscopy_related','department_label'),
 ('消化器内視鏡科','endoscopy_related','department_label'),
 ('消化器内科(内視鏡)','endoscopy_related','department_label'),
 ('消化器外科(内視鏡)','endoscopy_related','department_label'),
 ('外科(内視鏡)','endoscopy_related','department_label'),
 ('内視鏡','endoscopy_related','function_named'),
 ('内視鏡検査','endoscopy_related','function_named'),
 ('内視鏡検査','endoscopy_exam_named','function_named'),
 ('胃大腸内視鏡検査','endoscopy_related','function_named'),
 ('胃大腸内視鏡検査','endoscopy_exam_named','function_named'),
 ('上部消化管内視鏡検査','endoscopy_related','function_named'),
 ('上部消化管内視鏡検査','endoscopy_exam_named','function_named'),
 ('訪問診療','home_visit_named','function_named'),
 ('在宅診療','home_visit_named','function_named'),
 ('在宅医療(訪問診療)','home_visit_named','function_named'),
 ('往診・訪問診療','home_visit_named','function_named'),
 ('健診','health_check_named','function_named'),
 ('健診のみ','health_check_named','function_named'),
 ('健診科','health_check_named','department_label'),
 ('健診事業','health_check_named','function_named'),
 ('健診業務のみ','health_check_named','function_named'),
 ('健康診断','health_check_named','function_named'),
 ('人間ドック','health_check_named','function_named'),
 ('人間ドック等健診施設','health_check_named','function_named'),
 ('検診・健診専門の医療機関','health_check_named','function_named'),
 ('巡回検診','health_check_named','function_named')
) t(token,function_key,evidence_kind);

create view public.facility_function_evidence_v084 with (security_invoker=true) as
select distinct t.facility_id,t.specialty_code,t.raw_name,t.specialty_source_date,
       r.function_key,r.evidence_kind,t.token as matched_label,
       'candidate_not_verified'::text as verification
from public.facility_specialty_tokens_v084 t
join public.facility_function_rules_v084 r using(token);

-- One row per facility for fast filter combinations (including unknowns).
-- Snapshot materialization is explicit and versioned, no source overwrite.
create table public.facility_search_v084 (
 facility_id text primary key references public.facilities(facility_id),
 specialty_labels text[] not null,
 raw_specialty_labels text[] not null,
 unresolved_labels text[] not null,
 function_candidate_keys text[] not null,
 specialty_source_rows integer not null,
 specialty_source_date date,
 corrected_rows integer not null,
 quality_status text not null check(quality_status in ('indexed','partial_review','needs_review','no_source')),
 built_at timestamptz not null default now()
);
alter table public.facility_search_v084 enable row level security;
revoke all on public.facility_search_v084 from public,anon,authenticated;
grant select,insert,update on public.facility_search_v084 to service_role;
create index facility_search_v084_specialty_idx on public.facility_search_v084 using gin(specialty_labels);
create index facility_search_v084_function_idx on public.facility_search_v084 using gin(function_candidate_keys);
create index facility_search_v084_quality_idx on public.facility_search_v084(quality_status);

insert into public.facility_search_v084
 (facility_id,specialty_labels,raw_specialty_labels,unresolved_labels,function_candidate_keys,
 specialty_source_rows,specialty_source_date,corrected_rows,quality_status)
with terms as (
 select facility_id,array_agg(distinct normalized_specialty order by normalized_specialty) labels
 from public.facility_specialty_terms_v084 group by facility_id
), funcs as (
 select facility_id,array_agg(distinct function_key order by function_key) keys
 from public.facility_function_evidence_v084 group by facility_id
), coverage as (
 select s.facility_id,s.specialty_code,
        bool_and(t.token is not null and (d.canonical_name is not null or a.canonical_name is not null or r.token is not null)) all_tokens_known
 from public.facility_specialty_source_v084 s
 left join public.facility_specialty_tokens_v084 t using(facility_id,specialty_code)
 left join (select distinct canonical_name from public.specialty_dictionary_v084) d on t.token=d.canonical_name
 left join public.specialty_aliases_v084 a on t.token=a.alias
 left join (select distinct token from public.facility_function_rules_v084) r on t.token=r.token
 group by s.facility_id,s.specialty_code
), src as (
 select s.facility_id,count(*)::int n,max(s.specialty_source_date) source_date,
        count(*) filter(where s.source_quality='corrected_from_code')::int corrected,
        array_agg(distinct s.raw_name order by s.raw_name) raw_labels,
        coalesce(array_agg(distinct s.raw_name order by s.raw_name) filter(where not coalesce(c.all_tokens_known,false)),array[]::text[]) unresolved
 from public.facility_specialty_source_v084 s
 left join coverage c using(facility_id,specialty_code)
 group by s.facility_id
)
select f.facility_id,coalesce(t.labels,array[]::text[]),
       coalesce(s.raw_labels,array[]::text[]),coalesce(s.unresolved,array[]::text[]),
       coalesce(u.keys,array[]::text[]),coalesce(s.n,0),s.source_date,coalesce(s.corrected,0),
       case when s.n is null then 'no_source'
            when t.labels is null then 'needs_review'
            when cardinality(s.unresolved)>0 then 'partial_review'
            else 'indexed' end
from public.facilities f
left join terms t using(facility_id)
left join funcs u using(facility_id)
left join src s using(facility_id);

-- Read model includes master fields with indexed search attributes.
create view public.facility_map_search_v084 with (security_invoker=true) as
select f.facility_id,f.name,f.facility_type,f.prefecture,f.address,f.website,f.website_url_valid,
       f.phone,f.phone_source_date,f.latitude,f.longitude,f.coordinate_valid,f.source_snapshot,
       s.specialty_labels,s.raw_specialty_labels,s.unresolved_labels,s.function_candidate_keys,
       s.specialty_source_rows,s.specialty_source_date,s.corrected_rows,s.quality_status,s.built_at
from public.facilities f join public.facility_search_v084 s using(facility_id);

revoke all on public.specialty_dictionary_v084,public.specialty_aliases_v084,
 public.facility_specialty_source_v084,public.facility_specialty_tokens_v084,
 public.facility_specialty_terms_v084,public.facility_function_rules_v084,
 public.facility_function_evidence_v084,public.facility_map_search_v084 from public,anon,authenticated;
grant select on public.specialty_dictionary_v084,public.specialty_aliases_v084,
 public.facility_specialty_source_v084,public.facility_specialty_tokens_v084,
 public.facility_specialty_terms_v084,public.facility_function_rules_v084,
 public.facility_function_evidence_v084,public.facility_map_search_v084 to service_role;

-- The migration itself fails safely if completeness or non-inference invariants fail.
do $$
begin
 if (select count(*) from public.facility_search_v084)<>(select count(*) from public.facilities) then raise exception 'Facility coverage mismatch'; end if;
 if (select sum(specialty_source_rows) from public.facility_search_v084)<>(select count(*) from public.facility_specialties) then raise exception 'Specialty source coverage mismatch'; end if;
 if exists(select 1 from public.facility_function_evidence_v084 where matched_label in ('腎臓内科','消化器内科','胃腸内科') or verification<>'candidate_not_verified') then raise exception 'Unsafe function inference'; end if;
 if exists(select 1 from public.facility_specialty_terms_v084 where normalized_specialty like '%�%' or normalized_specialty in ('なし','その他','0','標榜科目以外')) then raise exception 'Invalid search label'; end if;
end $$;