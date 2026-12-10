"""V2.9.4 evidence join, V3.0 core review export. No status/workplace promotion.
Run only after frozen V2.5 pipeline predict has validated the complete Muse answers.
No independent reference labels enter prediction.
"""
import argparse,collections,csv,hashlib,json,re,zipfile,unicodedata
from pathlib import Path
from condition_rows_v293 import collect,n
OPEN={'open_wording','conditional_open'}
TRAIN=re.compile(r'研修医|専攻医|修練医|フェロー|レジデント|研修プログラム|修練プログラム')
ACTIVE=re.compile(r'募集中|募集(?:を)?(?:して|行って)(?:います|おります)|募集いたします|随時募集|応募(?:を)?(?:随時)?受け付け(?:ております|ています|中)|応募(?:を)?受付中|(?:ご)?応募[、, ]*お待ちしております|(?:ご)?応募[、, ]*お待ちしています|興味を持たれた方は是非ご連絡ください|履歴書.{0,60}(?:お送りください|ご送付ください)|応募下さい|応募ください|ご応募ください')
STOP=re.compile(r'募集(?:を|は)?(?:終了|停止|休止|締め切|締切)|募集(?:していません|しておりません|はありません|なし)|受付終了|充足|採用予定なし')
def flags(job):
    raw=job['raw']; cited=job['axes']['citations'];role=[n(cited[x]['text']) for x in raw['role_refs']];status=[n(cited[x]['text']) for x in raw['status_refs']]
    if raw['status'] not in OPEN:return []
    out=[]
    if any(TRAIN.search(t) for t in role):out.append('training_role_review')
    if not any(ACTIVE.search(t) for t in status):out.append('current_recruitment_wording_review')
    return out
def require(ok,msg):
    if not ok:raise ValueError(msg)
def load_capture(path):
    with zipfile.ZipFile(path) as z:
        files=[x for x in z.namelist() if x.endswith('observations.jsonl')];require(len(files)==1,'capture ambiguity');return [json.loads(x) for x in z.read(files[0]).splitlines()]
def load_packets(path):
    fs={}
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if not re.fullmatch(r'audit_\d+\.json',Path(name).name):continue
            for f in json.loads(z.read(name))['facilities']:
                fid=f['facility']['facility_id']
                if fid in fs:
                    prev=fs[fid];require(all(prev.get(k)==f.get(k) for k in set(prev)|set(f) if k not in ('sources','partial_facility_audit')),'split packet metadata mismatch');require(prev.get('partial_facility_audit') and f.get('partial_facility_audit'),'unexpected duplicate packet facility');prev['sources'].extend(f['sources'])
                else:fs[fid]=f
    return fs
def evidence_index(f,pages):
    out={}; pi={p['page_id']:p for p in f['page_index']};require(len(pi)==len(f['page_index']),'duplicate page ID')
    for s in f['sources']:
        pm=pi[s['page_id']];p=pages.get(pm['url']);require(p is not None and s['url']==p['url'] and pm['checked_at']==p['checked_at'],'source page/time drift')
        for e in s['evidence']:
            ref=s['source_id']+':'+e['id'];require(ref not in out,'duplicate evidence reference')
            i=e['source_index'];require(isinstance(i,int) and 0<=i<len(p['units']),'unit index invalid')
            u=p['units'][i];require(e['text']==u['text'],'unit text mismatch')
            out[ref]=(p,i,u,s,pm)
    return out
def bound_job(j,idx):
    r=j['raw'];a=j['axes'];refs=set(x for k in ('role_refs','field_refs','status_refs','scope_refs','conflict_refs') for x in r.get(k,[]))
    require(a['facility_id']==j['facility_id'],'job facility drift')
    for x in refs:
        require(x in idx and x in a['citations'],'missing proof citation')
        p,i,u,s,pm=idx[x];c=a['citations'][x];require(c['url']==p['url'] and c['text']==u['text'] and c['observation_date']==s['observation_date'],'proof citation drift')
    return r,a
def anchor_indices(c):
    if c['kind']=='shared_employment_table':return {c['role_unit_index'],c['employment_unit_index']}
    if c['kind']=='specialty_table_row':return {c['source_units'][-1]['index']}
    if c['kind']=='explicit_employment_block':return set(c.get('core_indices') or [x['index'] for x in c['source_units'][1:]])
    raise ValueError('unknown condition type')
def match(c,j,idx):
    if j['facility_id']!=c['facility_id']:return None
    r,a=j['raw'],j['axes'];purl=c['page_url'];time=c['checked_at'];required=anchor_indices(c)
    refs=[x for x in dict.fromkeys(r['role_refs']+r['field_refs']) if idx[x][0]['url']==purl and idx[x][0]['checked_at']==time]
    if not required<={idx[x][1] for x in refs}:return None
    p=idx[refs[0]][0];u=p['units'][max(required)];hp=u.get('heading_path',[])
    anchor=hp[:-1] if c['kind']=='shared_employment_table' else hp
    status=[]
    for x in r['status_refs']:
        q,i,v,s,pm=idx[x]
        if q['url']!=purl or q['checked_at']!=time or not anchor or v.get('heading_path',[])[:len(anchor)]!=anchor:continue
        if c['kind']=='explicit_employment_block':
            block_indices=[x['index'] for x in c['source_units'][1:]]
            if not min(block_indices)<=i<=max(block_indices):continue
        if s.get('fallback_mode')!='none' or pm.get('review_only_form_page'):continue
        if ACTIVE.search(n(v['text'])) and not STOP.search(n(v['text'])):status.append(x)
    conflict=bool(r.get('conflict_refs') or any(STOP.search(n(v['text'])) for v in p['units']))
    issues=flags(j) if r['status'] in OPEN else []
    if not status:issues.append('no_same_section_active_wording')
    if conflict:issues.append('closure_or_conflict_review')
    if j.get('form_used'):issues.append('form_evidence_review')
    if r['status'] not in OPEN:issues.append('non_open_status_claim')
    if a.get('status_grade')!='open_evidence_supported':issues.append('status_grade_review')
    good=not issues
    tier='condition_linked_status_scope_review'
    if good and j['legacy_supported']:tier='condition_linked_legacy_supported_review'
    elif good and (j['detail_review'] or j['graph_review']):tier='condition_linked_corroborated_scope_review'
    elif good:tier='condition_linked_scope_review'
    return {'parent_record_id':a['record_id'],'parent_job_index':j['job_index'],'parent_status_claim':r['status'],'parent_scope_claim':a['scope_claim'],'parent_scope_grade':a['scope_grade'],'parent_status_grade':a['status_grade'],'parent_legacy_supported':j['legacy_supported'],'parent_graph_review':j['graph_review'],'parent_detail_review':j['detail_review'],'condition_refs':[x for x in refs if idx[x][1] in required],'same_section_status_refs':status,'same_section_status_quotes':[a['citations'][x]['text'] for x in status],'scope_refs':r['scope_refs'],'scope_evidence':[a['citations'][x] for x in r['scope_refs']],'review_flags':sorted(set(issues)),'tier':tier,'status_evidence_scope':'parent_section_only' if status else 'unverified','workplace_verified':False,'open_status_verified':False,'verified_vacancy':False,'auto_publish':False}
def integrate(obs,fs,jobs):
    by={o['facility']['facility_id']:o for o in obs};require(len(by)==len(obs),'duplicate capture facility')
    idx={};jby=collections.defaultdict(list);ids=set()
    for fid,f in fs.items():
        require(fid in by and f['facility']==by[fid]['facility'],'packet metadata mismatch')
        pages={p['url']:p for p in by[fid]['pages']};require(len(pages)==len(by[fid]['pages']),'duplicate capture URL');idx[fid]=evidence_index(f,pages)
    for j in jobs:
        fid=j['facility_id'];require(fid in idx,'job not in packet');bound_job(j,idx[fid]);rid=j['axes']['record_id'];require(rid not in ids,'duplicate parent record');ids.add(rid);jby[fid].append(j)
    out=[]
    for c in collect(obs):
        fid=c['facility_id'];matches=[m for j in jby[fid] if (m:=match(c,j,idx[fid])) is not None]
        row={**c,'candidate_id':hashlib.sha256(json.dumps(c,ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:24],'tier':'condition_only_review','parent_matches':matches,'auto_publish':False,'verified_vacancy':False}
        if len(matches)==1:row.update({k:v for k,v in matches[0].items() if k!='parent_matches'})
        elif len(matches)>1:row['tier']='ambiguous_parent_review'
        out.append(row)
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument('--capture',required=True);p.add_argument('--packets',required=True);p.add_argument('--proofs',required=True);p.add_argument('--out',required=True);a=p.parse_args();out=Path(a.out);out.mkdir(parents=True,exist_ok=False)
    obs=load_capture(a.capture);fs=load_packets(a.packets);jobs=json.loads(Path(a.proofs).read_text());rows=integrate(obs,fs,jobs)
    (out/'search_review_candidates.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    fields=['candidate_id','facility_id','name','role_literal','employment_class','tier','parent_record_id','parent_status_claim','parent_scope_claim','parent_scope_grade','page_url','checked_at','review_flags','status_evidence_scope','verified_vacancy','auto_publish']
    with (out/'search_review_candidates.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
        for r in rows:w.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in r.items()})
    used={m['parent_record_id'] for r in rows for m in r['parent_matches']};unmatched=[j for j in jobs if j['axes']['record_id'] not in used]
    (out/'unlinked_parent_reviews.json').write_text(json.dumps(unmatched,ensure_ascii=False,indent=2),encoding='utf-8')
    # Keep all old direct-pair proofs and all parent reviews separately; never manufacture a Cartesian product.
    (out/'direct_pair_reviews.json').write_text(json.dumps([j for j in jobs if j.get('filter_pair_candidate')],ensure_ascii=False,indent=2),encoding='utf-8')
    summary={'facilities':len(obs),'pages':sum(len(o['pages']) for o in obs),'parent_jobs':len(jobs),'condition_candidates':len(rows),'tiers':dict(collections.Counter(r['tier'] for r in rows)),'linked_parent_records':len(used),'unlinked_parent_records':len(unmatched),'direct_pair_reviews':sum(bool(j.get('filter_pair_candidate')) for j in jobs),'unique_vacancy_verified':0,'auto_publish':False,'independent_accuracy_verified':False,'input_sha256':{k:hashlib.sha256(Path(v).read_bytes()).hexdigest() for k,v in [('capture',a.capture),('packets',a.packets),('proofs',a.proofs)]}}
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
