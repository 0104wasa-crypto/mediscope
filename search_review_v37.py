"""Offline search review index for one frozen observation set.
No reference labels, network, DB writes, publication, or vacancy confirmation.
Group only exact facility, source URL, specialty, employment; no cross-URL merge.
"""
import argparse,collections,csv,hashlib,json,re
from pathlib import Path
from python_core_v33 import load_capture,predict,compact,blocked_text
from core_bridge_v34 import candidates as bridge
from table_application_v37 import candidates as table
from pdf_evidence_v36 import review_pdf

TIERS=('active_wording_identity_review','application_instruction_identity_review','conditions_only_review','scope_or_status_review')
def canonical(v):
    return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def digest(v):
    return hashlib.sha256(canonical(v).encode()).hexdigest()
def check_flags(r,f):
    if r.get('auto_publish') is not False or r.get('verified_vacancy') is not False or r['facility_id']!=f['facility_id'] or r['name']!=f['name'] or r['employment'] not in ('','常勤','非常勤'):
        raise ValueError('candidate metadata or publication drift')
def html_validate(r,p,f):
    check_flags(r,f)
    if r['url']!=p['url'] or r['checked_at']!=p['checked_at'] or not r['evidence']:raise ValueError('unbound HTML source')
    for e in r['evidence']:
        i=e['unit_index']
        if type(i) is not int or not 0<=i<len(p['units']):raise ValueError('invalid HTML unit index')
        u=p['units'][i]
        if e['text']!=u['text'] or e['heading_path']!=u.get('heading_path',[]):raise ValueError('HTML source drift')
def pdf_validate(r,d,f):
    check_flags(r,f)
    if (r['url'],r['checked_at'],r['pdf_sha256'])!=(d['url'],d['checked_at'],d['pdf_sha256']) or not r['evidence']:raise ValueError('unbound PDF source')
    pages={p['page']:p['lines'] for p in d['pages']}
    for e in r['evidence']:
        i=e['line_index'];ls=pages[r['page']]
        if type(i) is not int or not 0<=i<len(ls) or e['quote']!=ls[i]:raise ValueError('PDF source drift')

def tier(r,source,kind):
    # Conservative page-wide contradiction screen; do not discard evidence.
    # These are observed wording tiers, not verified vacancies or assignment.
    if kind=='html':
        conflict=any(blocked_text(compact(u['text'])) for u in source['units'])
        body=source.get('identity',{}).get('body',{})
        strong=(r['scope']=='body_identity_support' and source.get('scope_outside_master_path') is False and source.get('root_provenance')=='master' and source.get('structure_integrity') is True and body.get('name') and (body.get('phone') or body.get('address')))
        if conflict or not strong or r['status'] not in ('active_wording','requirements_only'):return TIERS[3]
        if r['status']=='active_wording':return TIERS[0]
        if r.get('application_instruction_review') is True:return TIERS[1]
        return TIERS[2]
    conflict=any(blocked_text(compact(l)) for p in source['pages'] for l in p['lines'])
    if conflict or r['scope']!='explicit_workplace_contact_review':return TIERS[3]
    if r['status']=='pdf_active_wording_review':return TIERS[0]
    if r['status']=='pdf_application_instruction_review':return TIERS[1]
    if r['status']=='pdf_requirements_review':return TIERS[2]
    return TIERS[3]

def key(r):
    # No clinical synonym mapping; only normalize spacing and a terminal physician suffix.
    sp=re.sub(r'(?:医師|専門医|医)$','',compact(r['specialty']))
    return (r['facility_id'],r['url'],sp,r['employment'])

def build(obs):
    by={o['facility']['facility_id']:o for o in obs}
    if len(by)!=len(obs):raise ValueError('duplicate facility')
    fs,base=predict(obs);allrows=[];partial=[];groups=collections.defaultdict(list)
    for o in obs:
        f=o['facility'];pg={(p['url'],p['checked_at']):p for p in o['pages']}
        if len(pg)!=len(o['pages']):raise ValueError('duplicate source')
        html=[r for r in base if r['facility_id']==f['facility_id']]
        html.extend(r for p in o['pages'] for r in bridge(f,p))
        html.extend(r for p in o['pages'] for r in table(f,p))
        records=[]
        for r in html:
            p=pg[(r['url'],r['checked_at'])];html_validate(r,p,f);records.append((r,p,'html'))
        for d in o.get('pdf_documents',[]):
            for r in review_pdf(o,d):pdf_validate(r,d,f);records.append((r,d,'pdf'))
        for r,p,kind in records:
            t=tier(r,p,kind)
            item=dict(candidate_id=r['candidate_id'],facility_id=f['facility_id'],name=f['name'],url=r['url'],checked_at=r['checked_at'],specialty=r['specialty'],employment=r['employment'],source_type=kind,scope=r['scope'],status=r['status'],review_tier=t,evidence=r['evidence'],actual_workplace_verified=False,verified_vacancy=False,auto_publish=False)
            if kind=='pdf':item.update(pdf_sha256=r['pdf_sha256'],page=r['page'])
            if not r['specialty'] or not r['employment']:
                partial.append(item);continue
            k=key(r)
            if not k[2]:raise ValueError('empty normalized specialty')
            groups[k].append(item)
    index=[]
    for k,rs in sorted(groups.items()):
        fid,url,sp,emp=k;f=by[fid]['facility']
        # Never let a contradictory/dated record in the same source group become
        # active solely due to another candidate. Scope-only ambiguity remains visible.
        statuses={r['status'] for r in rs}
        conflict=any('conflict' in s or 'dated' in s or 'closed' in s or 'expired' in s or 'historical' in s for s in statuses)
        t=TIERS[3] if conflict else min((r['review_tier'] for r in rs),key=TIERS.index)
        # Repeated extractor proofs are preserved once, never counted as new jobs.
        proofs=list({digest(r):r for r in rs}.values());proofs.sort(key=lambda r:(TIERS.index(r['review_tier']),r['candidate_id']))
        index.append(dict(review_id=digest(k)[:24],facility_id=fid,name=f['name'],prefecture=f['prefecture'],address=f['address'],website=f['website'],url=url,specialty=sp,employment=emp,review_tier=t,checked_at=max(r['checked_at'] for r in rs),proof_count=len(proofs),proofs=proofs,actual_workplace_verified=False,verified_vacancy=False,auto_publish=False))
    facilities=[]
    for o in obs:
        f=o['facility'];rr=[r for r in index if r['facility_id']==f['facility_id']]
        facilities.append(dict(f,source_count=len(o['pages']),capture_status=o['capture_status'],capture_reason=o.get('result',{}).get('reason'),condition_rows=len(rr),review_counts=dict(collections.Counter(r['review_tier'] for r in rr)),absence_proven=False,auto_publish=False))
    return index,partial,facilities

def safe_cell(v):
    if isinstance(v,(dict,list)):v=canonical(v)
    if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')):return "'"+v
    return v

def main():
    a=argparse.ArgumentParser();a.add_argument('--capture',required=True);a.add_argument('--out',required=True);args=a.parse_args();out=Path(args.out);out.mkdir(exist_ok=False)
    obs=load_capture(args.capture);index,partial,facilities=build(obs)
    for n,data in [('search_review',index),('partial_review',partial),('facilities',facilities)]:
        (out/(n+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        fields=list(data[0]) if data else ['facility_id','url','specialty','employment','review_tier']
        # CSV excludes nested proof body; JSON is authoritative.
        fields=[k for k in fields if k not in ('proofs','evidence')]
        with (out/(n+'.csv')).open('w',encoding='utf-8-sig',newline='') as fp:
            w=csv.DictWriter(fp,fieldnames=fields);w.writeheader();w.writerows({k:safe_cell(r.get(k,'')) for k in fields} for r in data)
    s=dict(facilities=len(facilities),source_pages=sum(f['source_count'] for f in facilities),condition_review_rows=len(index),condition_review_facilities=len({r['facility_id'] for r in index}),partial_review_rows=len(partial),tier_counts=dict(collections.Counter(r['review_tier'] for r in index)),input_sha256=hashlib.sha256(Path(args.capture).read_bytes()).hexdigest(),index_sha256=hashlib.sha256((out/'search_review.json').read_bytes()).hexdigest(),published=False,live_requests=0,ai_calls=0,muse_calls=0)
    (out/'summary.json').write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(s,ensure_ascii=False))
if __name__=='__main__':main()
