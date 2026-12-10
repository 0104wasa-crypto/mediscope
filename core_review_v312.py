"""Development-only literal core condition candidates from already verified job proofs.
Never assumes that page banners or separate options prove a pair. No network or publication.
"""
import argparse,csv,hashlib,json,re
from pathlib import Path
from integrate_v30 import load_capture,load_packets,evidence_index,bound_job,require
from muse_audit_v18 import compact,CLOSE,NON_EMPLOY,stale_asof
from v22_proofs import employment_values
OPEN={'open_wording','conditional_open'}
TARGET={'explicit_target','contextual_target','explicit_option'}
TRAIN=re.compile(r'研修医|専攻医|修練医|歯科医師|医師事務|医師補助|国内留学|研修プログラム|医師以外')
ROLE=re.compile(r'(?:[一-龯々ぁ-んァ-ヶー・]{0,24}(?:内科|外科|診療科|救急科|放射線科|精神科|眼科|皮膚科|小児科|麻酔科|婦人科|泌尿器科|耳鼻咽喉科|整形外科|病理診断科|人工透析|緩和ケア|集中治療|リハビリ科|リハビリテーション科))(?:医師|専門医|医)?')
EMP_HEADING=re.compile(r'(?:【[^】]{1,60}】|\[[^\]]{1,60}\])?(常勤|非常勤)医師(?:募集|採用)')
LIST_HEADING={'対象職種','募集職種','募集診療科','募集科目'}
LIST_PARENT={'募集対象','募集要項','募集職種','募集診療科'}
ACTIVE=re.compile(r'募集(?:を)?(?:して|行って)(?:います|おります)|募集します|募集中|随時募集|募集いたします|応募受付中')
def safe_text(t,day):
    return not (CLOSE.search(t) or NON_EMPLOY.search(t) or TRAIN.search(t) or stale_asof(t,day))
def safe_ref(idx,ref):
    p,i,u,s,m=idx[ref]
    return (p.get('fallback_mode')=='none' and p.get('structure_integrity') is True and p.get('truncated') is False and p.get('unit_count')==len(p['units']) and s.get('fallback_mode')=='none' and s.get('source_order_verified') is not False and not m.get('review_only_form_page') and safe_text(compact(u['text']),s['observation_date']))
def parenthetical(t,sp,em):
    t=compact(t);sp=compact(sp);em=compact(em)
    if em not in ('常勤','非常勤') or not ROLE.fullmatch(sp) or employment_values(t)!={em}:return False
    if not ACTIVE.search(t) or CLOSE.search(t) or TRAIN.search(t) or NON_EMPLOY.search(t):return False
    return bool(re.search(re.escape(sp)+r'(?:医師|専門医|医)\('+em+r'(?:[、,](?:若干名|[1-9]\d*名))?\)',t))
def heading_pair(p,i,sp,heading_indices):
    u=p['units'][i];t=compact(u['text']);h=u.get('heading_path',[]);names=[compact(x['text']) for x in h]
    if u['kind']!='text' or t!=compact(sp) or not ROLE.fullmatch(t) or len(names)<3 or names[-1] not in LIST_HEADING or names[-2] not in LIST_PARENT:return None
    if any(TRAIN.search(x) or CLOSE.search(x) for x in names):return None
    match=EMP_HEADING.fullmatch(names[-3])
    if not match:return None
    em=match.group(1);prefix=h[:-2];hi=heading_indices.get(prefix[-1]['id']);li=heading_indices.get(h[-1]['id'])
    if hi is None or li is None or not hi<li<i:return None
    end=i+1
    while end<len(p['units']) and p['units'][end].get('heading_path',[])==h:end+=1
    block=p['units'][li+1:end]
    if not block or any(v.get('heading_path')!=h or v.get('kind')!='text' or not ROLE.fullmatch(compact(v['text'])) for v in block):return None
    if len({compact(v['text']) for v in block})!=len(block):return None
    if any(employment_values(compact(v['text'])) or CLOSE.search(compact(v['text'])) for v in block):return None
    return em,hi,li

def extract(j,idx):
    raw,a=j['raw'],j['axes'];out=[]
    if raw['status'] not in OPEN or not j['raw_target_open'] or raw.get('conflict_refs') or j.get('form_used') or a.get('status_grade')!='open_evidence_supported' or a.get('option_issues'):return out
    bound_job(j,idx)
    for sp in a['specialty_options']:
        for em in a['employment_options']:
            if raw['option_relation']!='single' or len(a['specialty_options'])!=1 or len(a['employment_options'])!=1:continue
            for r in sorted(set(sp['refs'])&set(em['refs'])&set(raw['status_refs'])):
                if not safe_ref(idx,r):continue
                p,i,u,s,m=idx[r]
                if parenthetical(u['text'],sp['value'],em['value']):out.append((sp['value'],em['value'],p,'parenthetical_explicit_pair',[r],[i]))
        for r in sp['refs']:
            if not safe_ref(idx,r):continue
            p,i,u,s,m=idx[r]
            hi={v['heading_path'][-1]['id']:k for k,v in enumerate(p['units']) if v['kind']=='heading' and v.get('heading_path')}
            proof=heading_pair(p,i,sp['value'],hi)
            if not proof:continue
            emp,anchor,listidx=proof
            roles=[x for x in set(raw['role_refs']+raw['status_refs']) if safe_ref(idx,x) and idx[x][0] is p and idx[x][1]==anchor]
            if not roles:continue
            out.append((sp['value'],emp,p,'explicit_employment_heading_list',[*sorted(roles),r],[anchor,listidx,i]))
    rows=[]
    for sp,em,p,kind,refs,indices in out:
        rows.append({'facility_id':j['facility_id'],'parent_record_id':a['record_id'],'specialty_literal':sp,'employment_class':em,'kind':kind,'page_url':p['url'],'checked_at':p['checked_at'],'source_refs':refs,'source_units':[{'index':i,'text':p['units'][i]['text']} for i in indices],'parent_scope_grade':a['scope_grade'],'parent_status_grade':a['status_grade'],'parent_legacy_supported':j['legacy_supported'],'review_only':True,'verified_vacancy':False,'auto_publish':False})
    return rows

def run(capture,packets,proofs):
    obs=load_capture(capture);fs=load_packets(packets);by={o['facility']['facility_id']:o for o in obs};indexes={}
    for fid,f in fs.items():
        require(f['facility']==by[fid]['facility'],'master drift');indexes[fid]=evidence_index(f,{p['url']:p for p in by[fid]['pages']})
    result=[];seen=set()
    for j in json.loads(Path(proofs).read_text()):
        for r in extract(j,indexes[j['facility_id']]):
            k=(r['facility_id'],r['parent_record_id'],r['specialty_literal'],r['employment_class'],r['page_url'])
            if k not in seen:seen.add(k);result.append(r)
    return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--capture',required=True);p.add_argument('--packets',required=True);p.add_argument('--proofs',required=True);p.add_argument('--out',required=True);a=p.parse_args();r=run(a.capture,a.packets,a.proofs);Path(a.out).write_text(json.dumps(r,ensure_ascii=False,indent=2));print('review candidates',len(r))
