import re
from muse_audit_v18 import compact,CLOSE,NON_EMPLOY,stale_asof
from v22_proofs import employment_values
def index(f):return {s["source_id"]+":"+e["id"]:(s,e) for s in f["sources"] for e in s["evidence"]}
def table_pair(f,j,sp,em):
 ref=index(f)
 for x in sp['refs']:
  for y in em['refs']:
   sx,ex=ref[x];sy,ey=ref[y];a,b=ex['structure'],ey['structure']
   if not a['structure_integrity'] or not b['structure_integrity'] or not a['table_id'] or a['table_id']!=b['table_id'] or a['page_url']!=b['page_url'] or a['checked_at']!=b['checked_at'] or a['heading_path']!=b['heading_path']:continue
   if sx.get('source_order_verified') is False or sy.get('source_order_verified') is False or sx.get('fallback_mode')!='none' or sy.get('fallback_mode')!='none':continue
   if ex['unit_kind']!='table_row' or ey['unit_kind']!='table_row' or x==y:continue
   cs=lambda e:[compact(c['text']) for c in e['structure']['cells']]
   v,w=cs(ex),cs(ey)
   if len(v)!=2 or len(w)!=2 or v[0] not in ('職種','募集職種','募集科目','診療科','募集診療科') or w[0] not in ('雇用形態','勤務形態') or v[1] not in (compact(sp['value'])+'医師',compact(sp['value'])+'医',compact(sp['value'])+'専門医') or w[1]!=compact(em['value']):continue
   # Exact table extent from all captured units, not just cited rows.
   rows={e['source_index']:e for s in f['sources'] if s['url']==a['page_url'] for e in s['evidence'] if e['structure']['table_id']==a['table_id'] and e['structure']['checked_at']==a['checked_at']}
   if not rows or any(not e['structure']['structure_integrity'] or e['structure']['heading_path']!=a['heading_path'] or any(c['rowspan']!=1 or c['colspan']!=1 for c in e['structure'].get('cells',[])) for e in rows.values()):continue
   labels=[cs(e)[0] for e in rows.values() if cs(e)]
   if sum(l in ('職種','募集職種','募集科目','診療科','募集診療科') for l in labels)!=1 or sum(l in ('雇用形態','勤務形態') for l in labels)!=1:continue
   if sorted(e['structure']['row_index'] for e in rows.values())!=list(range(1,len(rows)+1)):continue
   return [x,y]
 return []

def direct_pair(f,j,sp,em):
 ref=index(f);sv=compact(sp['value']);ev=compact(em['value'])
 if ev not in ('常勤','非常勤','定期非常勤','正社員','正職員'):return []
 for x in sorted(set(sp['refs']+j['role_refs']+j['status_refs']+j['field_refs']) & set(em['refs']+j['role_refs']+j['status_refs']+j['field_refs'])):
  s,e=ref[x];t=compact(e['text']);p=next(p for p in f['page_index'] if p['page_id']==s['page_id'])
  if s.get('fallback_mode')!='none' or s.get('source_order_verified') is False or p.get('review_only_form_page') or employment_values(t)!={ev} or CLOSE.search(t) or NON_EMPLOY.search(t) or stale_asof(t,s['observation_date']):continue
  if sv not in t:continue
  # Exact named specialty with unambiguous employment in same physician phrase or explicit labeled record.
  direct= re.search(re.escape(sv)+r'(?:の|外来・勤務)?(?:医師|医)?(?:募集|募集中)?[（(]?'+re.escape(ev)+r'(?:医師|[）)]|$)',t) or re.search(re.escape(ev)+r'(?:医師募集|医師|募集)[（(]?'+re.escape(sv)+r'(?=[)）]|医師|医|$)',t)
  label='職種:医師' in t and '雇用形態:'+ev in t and '募集科目:'+sv in t
  if direct or label:return [x]
 return []
