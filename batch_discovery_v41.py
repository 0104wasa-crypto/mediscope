"""One-run 200-facility discovery batch, with separate development and fresh cohorts.
No independent labels enter discovery. No employer vacancy or production publication.
Checkpoints are private and resumable; stopped/denied sites are never retried by resume.
"""
import argparse,collections,copy,csv,gzip,hashlib,json,os,time,zipfile
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
from pilot_v15 import blind_meta
from pilot_v33 import guarded_api
from pilot_discovery_v40 import load_rows as load_development
from clinic_rollout import HostLocks
from identity_recovery_v391 import SKIP
import clinic_discovery as clinic
import hospital_live_review as live
import discover
import discovery_review_v39 as dr
from integrated_capture_v41 import Transport,capture,public_lead,RAW_LIMIT,MAX_BODY
from organization_leads_v35 import valid_https,norm as org_norm
from triage_v393 import run as triage

PRIOR_SHA='be98e97a7021c3bb6845eb131fe750021e2097877d3669b6bcab9bb33e5a3d59'
FRESH=Path('validation/v41_batch_cohort.json')
REGISTRY=Path('validation/organization_registry_review_v35.json')
PREFS=('東京都','神奈川県','埼玉県','千葉県')
WORKERS=8

def digest(b):return hashlib.sha256(b).hexdigest()
def read_json(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def write_json(p,obj):
    p=Path(p);tmp=p.with_suffix(p.suffix+'.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(p)
def load_cohorts():
    dev=load_development();d=read_json(FRESH);fresh=[blind_meta(f) for f in d['facilities']]
    excluded=set();hosts=set()
    for v in (17,19,25,28,30,33,40):
        p=read_json('validation/v%d_holdout_cohort.json'%v)
        excluded.update(p.get('excluded_prior_ids',[]));excluded.update(f['facility_id'] for f in p['facilities'])
        hosts.update(p.get('excluded_previous_master_hosts',[]));hosts.update(live.host(f['website']) for f in p['facilities'])
    ids={f['facility_id'] for f in fresh};hs={live.host(f['website']) for f in fresh}
    if len(fresh)!=160 or len(ids)!=160 or len(hs)!=160 or '' in hs or ids&excluded or hs&hosts or not excluded<=set(d['excluded_prior_ids']) or not hosts<=set(d['excluded_previous_master_hosts']):raise ValueError('fresh cohort drift')
    if collections.Counter((f['prefecture'],f['facility_type']) for f in fresh)!={(p,k):20 for p in PREFS for k in ('hospital','clinic')}:raise ValueError('cohort imbalance')
    return dev,fresh

def load_prior(path,dev):
    b=Path(path).read_bytes()
    if digest(b)!=PRIOR_SHA:raise ValueError('prior observation hash drift')
    rs=[json.loads(l) for l in b.splitlines()];by={r['facility']['facility_id']:r for r in rs}
    if len(rs)!=40 or len(by)!=40 or set(by)!={r['facility_id'] for r in dev}:raise ValueError('prior cohort drift')
    if any(by[f['facility_id']]['facility']!=f for f in dev):raise ValueError('prior master drift')
    return by

def policy_stop(o):
    r=str(o.get('result',{}).get('reason','')).lower()
    return o.get('capture_status')=='not_retried' or any(x in r for x in ('denied','blocked','robots','restriction','terms','http 401','http 403','http 429'))

def enrich(o):
    """Keep historical observed anchors and manual review routes. Never use them
    as authorization for a request. Drop session-bearing URLs from CSV evidence."""
    o=copy.deepcopy(o);ps=[]
    for p in o['pages']:
        if not public_lead(p['url']):continue
        for k in ('observed_links','pdf_links'):
            p[k]=[e for e in p.get(k,[]) if e.get('from_url')==p['url'] and public_lead(e.get('url',''))]
        ps.append(p)
    o['pages']=ps
    by={p['url']:p for p in ps}
    candidates=[]
    for e in o.get('result',{}).get('manual_leads',[]):
        if e.get('link_label'):
            candidates.append((e.get('from_url'),e.get('url'),e.get('link_label')))
    for e in o.get('route_triage',[]):
        if e.get('authorized_for_fetch') is False and e.get('label'):
            candidates.append((e.get('source_url'),e.get('destination_url'),e.get('label')))
    for source,u,label in candidates:
        if source not in by or not public_lead(u):continue
        p=by[source]
        if not any(x['url']==u and x.get('link_label')==label for x in p['observed_links']):
            p['observed_links'].append(dict(url=u,from_url=source,link_label=label,provenance='historical_observed_manual_lead'))
    o['pdf_documents']=[d for d in o.get('pdf_documents',[]) if public_lead(d['url'])]
    return o

def blank(f,reason,*,attempted=False):
    return dict(facility=f,capture_status='not_retried',result=dict(reason=reason,requests=0),pages=[],pdf_documents=[],identity_strength='unresolved',snapshots=[],issues=[],remaining_urls=0,transport_trace=[],raw_bytes=0,attempted=attempted,verified_vacancy=False,auto_publish=False)

def merge_observations(old,new):
    n=enrich(new)
    if old is None:return n
    o=enrich(old)
    # Preserve dated historical evidence; prefer fresh observations when the
    # exact URL and date match. No historical link seeds are used for crawling.
    for field in ('pages','pdf_documents'):
        by={(p['url'],p['checked_at']):p for p in o.get(field,[])}
        by.update({(p['url'],p['checked_at']):p for p in n.get(field,[])})
        n[field]=list(by.values())
    n['archive_present']=bool(o['pages'] or o.get('pdf_documents'))
    if n['pages'] and n['capture_status']!='observed':n['capture_status']='partial_review'
    return n

def registry_routes(fs,registry):
    """Reviewed portal mapping is manual navigation only. It is not an exact
    physician page match, verified workplace, or permission to crawl."""
    routes=[]
    for r in registry:
        if not all(valid_https(r.get(k,'')) for k in ('organization_source','portal_root','membership_directory')) or not r.get('source_link_label') or not r.get('review_date'):continue
        for f in fs:
            n=org_norm(f['name']);aliases=[org_norm(a) for a in r.get('legal_name_aliases',[]) if org_norm(a).startswith(('医療法人','社会医療法人','公益財団法人','一般社団法人'))]
            exact=any(n.startswith(a+' ') for a in aliases)
            possible=any(n.startswith(a) and len(n)>len(a) for a in aliases)
            if not (exact or possible):continue
            routes.append(dict(facility_id=f['facility_id'],name=f['name'],organization_id=r['organization_id'],portal_root=r['portal_root'],membership_directory=r['membership_directory'],evidence_url=r['organization_source'],evidence_quote=r['source_link_label'],reviewed_at=r['review_date'],mapping_reason='explicit_separated_legal_name' if exact else 'unseparated_legal_prefix_review',authorized_for_fetch=False,facility_mapping_verified=False,verified_vacancy=False,auto_publish=False))
    return routes

def csv_read(p):
    with Path(p).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def export(obs,out,dev_ids,*,registry=None,fresh_label='fresh_160'):
    out=Path(out);out.mkdir(exist_ok=False)
    obs=[enrich(o) for o in obs];byobs={o['facility']['facility_id']:o for o in obs}
    urls,fs,issues=dr.build(obs)
    urls=[r for r in urls if public_lead(r['review_url']) and not dr.third_party(r['review_url'])]
    by=collections.defaultdict(list)
    for r in urls:
        o=byobs[r['facility_id']]
        # Keep high-priority factual page evidence from historical captures;
        # a freshly observed but unattributed master must remain medium.
        if o.get('identity_strength')=='unresolved' and not o.get('archive_present'):
            r['priority']=min(1,r['priority']);r['classification']=dr.LEVELS[r['priority']]
        r['source_scope']+=' / '+str(o.get('identity_strength','historical_capture'))
        by[r['facility_id']].append(r)
    for f in fs:
        o=byobs[f['facility_id']];rs=sorted(by[f['facility_id']],key=lambda x:(-x['priority'],x['source_acquisition']!='原文取得済み',x['review_url']))
        p=rs[0]['priority'] if rs else 0
        f.update(priority=p,classification=dr.LEVELS[p] if p else ('調査不能・要確認' if f['capture_stop_reason'] else '確認範囲内で未発見'),candidate_urls=len(rs),physician_related_urls=sum(r['priority']>=2 for r in rs),recruitment_entry_url=rs[0]['review_url'] if rs else '',review_urls=' | '.join(r['review_url'] for r in rs[:5]),cohort='development_40' if f['facility_id'] in dev_ids else fresh_label,identity_strength=o.get('identity_strength','historical_capture'),attempted=bool(o.get('attempted',False)),new_requests=o.get('result',{}).get('requests',0) if 'attempted' in o else 0,remaining_urls=o.get('remaining_urls',0),fresh_observed_documents=len(o.get('snapshots',[])))
    urls.sort(key=lambda r:(-r['priority'],r['facility_id'],r['review_url']))
    dr.write_csv(out/'all_facilities.csv',fs,list(fs[0]))
    fields=list(urls[0]) if urls else ['facility_id','review_url','priority','proofs','verified_vacancy','auto_publish','recruitment_status']
    dr.write_csv(out/'muse_urls.csv',urls,fields)
    z=out/'triage_input.zip'
    with zipfile.ZipFile(z,'w',compression=zipfile.ZIP_DEFLATED) as f:
        for n in ('all_facilities.csv','muse_urls.csv'):f.write(out/n,'v392_live/'+n)
    triage(z,out/'handoff')
    hand=csv_read(out/'handoff/all_facilities.csv');primary=csv_read(out/'handoff/muse_primary_urls.csv')
    org=registry_routes(fs,read_json(REGISTRY) if registry is None else registry)
    org_fields=['facility_id','name','organization_id','portal_root','membership_directory','evidence_url','evidence_quote','reviewed_at','mapping_reason','authorized_for_fetch','facility_mapping_verified','verified_vacancy','auto_publish']
    dr.write_csv(out/'organization_routes.csv',org,org_fields)
    grouped=collections.defaultdict(list)
    for r in org:grouped[r['organization_id']].append(r)
    group_rows=[dict(organization_id=k,portal_root=v[0]['portal_root'],membership_directory=v[0]['membership_directory'],facilities=len(v),facility_ids=' | '.join(x['facility_id'] for x in v),facility_names=' | '.join(x['name'] for x in v),evidence_url=v[0]['evidence_url'],reviewed_at=v[0]['reviewed_at'],authorized_for_fetch=False,facility_mapping_verified=False) for k,v in sorted(grouped.items())]
    group_fields=['organization_id','portal_root','membership_directory','facilities','facility_ids','facility_names','evidence_url','reviewed_at','authorized_for_fetch','facility_mapping_verified']
    dr.write_csv(out/'organization_group_review.csv',group_rows,group_fields)
    external=[r for r in primary if not dr.same_host(r['website'],r['review_url'])]
    dr.write_csv(out/'external_review_urls.csv',external,list(primary[0]) if primary else fields+['handoff_queue'])
    groups_by=collections.defaultdict(list)
    for r in org:groups_by[r['facility_id']].append(r['portal_root'])
    dispatch=[]
    for r in hand:
        x=dict(r,organization_portal_review_urls=' | '.join(sorted(set(groups_by[r['facility_id']]))))
        x['dispatch_reason']='採用関連候補' if r['handoff_queue'] in ('doctor_priority','general_review') else '調査不能・別途確認' if r['handoff_queue']=='unresolved' else '法人ポータル候補・別途確認' if groups_by[r['facility_id']] else '別枠・確認範囲内未発見'
        dispatch.append(x)
    all_fields=list(dispatch[0])
    use=[r for r in dispatch if r['dispatch_reason']!='別枠・確認範囲内未発見']
    dr.write_csv(out/'muse_dispatch.csv',use,all_fields)
    dr.write_csv(out/'muse_deferred.csv',[r for r in dispatch if r['dispatch_reason']=='別枠・確認範囲内未発見'],all_fields)
    write_json(out/'issues.json',issues+[dict(facility_id=o['facility']['facility_id'],**i) for o in obs for i in o.get('issues',[])])
    def stats(rs):
        ids={r['facility_id'] for r in rs}
        os=[byobs[fid] for fid in ids]
        return dict(facilities=len(rs),queues=dict(collections.Counter(r['handoff_queue'] for r in rs)),primary_facilities=sum(r['handoff_queue'] in ('doctor_priority','general_review') for r in rs),dispatch_facilities=sum(r['facility_id'] in ids for r in use),primary_urls=sum(r['facility_id'] in ids for r in primary),acquired_primary_urls=sum(r['facility_id'] in ids and r['source_acquisition']=='原文取得済み' for r in primary),observed_html=sum(p.get('source_kind','html')=='html' for o in os for p in o['pages']),observed_pdf=sum(len(o.get('pdf_documents',[])) for o in os),fresh_snapshots=sum(len(o.get('snapshots',[])) for o in os),attempted=sum(bool(o.get('attempted',False)) for o in os),requests=sum(o.get('result',{}).get('requests',0) for o in os if 'attempted' in o),unattempted_budget=sum(o.get('result',{}).get('reason')=='time_budget_unattempted' for o in os),organization_manual_facilities=len({r['facility_id'] for r in org if r['facility_id'] in ids}))
    s=dict(total=stats(hand),development_40=stats([r for r in hand if r['facility_id'] in dev_ids]),**{fresh_label:stats([r for r in hand if r['facility_id'] not in dev_ids])},organization_groups=len(group_rows),external_review_urls=len(external),published=False,ai_calls=0,independent_accuracy_verified=False)
    write_json(out/'summary.json',s);print(json.dumps(s,ensure_ascii=False),flush=True);return s

def record_path(state,fid):return state/'records'/(digest(fid.encode())[:24]+'.json')
def verify_record(r,f,state):
    if r['facility']!=f or r['auto_publish'] is not False or r['verified_vacancy'] is not False:raise ValueError('checkpoint record drift')
    for s in r.get('snapshots',[]):
        p=(state/s['raw_file']).resolve()
        if not p.is_relative_to((state/'raw').resolve()) or not p.is_file():raise ValueError('invalid raw path')
        with gzip.open(p,'rb') as fp:b=fp.read(MAX_BODY+1)
        if len(b)>MAX_BODY or len(b)!=s['bytes'] or digest(b)!=s['sha256']:raise ValueError('raw snapshot hash drift')

def freeze_checkpoint(state,rows,cohort_path=FRESH,prior_sha=PRIOR_SHA):
    files={}
    for p in sorted((state/'records').glob('*.json'))+sorted((state/'raw').rglob('*.gz')):
        files[str(p.relative_to(state))]=digest(p.read_bytes())
    m=dict(cohort_sha256=digest(Path(cohort_path).read_bytes()),prior_sha256=prior_sha,facility_count=len(rows),files=files)
    write_json(state/'manifest.json',m)
def validate_checkpoint(state,rows,cohort_path=FRESH,prior_sha=PRIOR_SHA):
    m=read_json(state/'manifest.json')
    if m['cohort_sha256']!=digest(Path(cohort_path).read_bytes()) or m['prior_sha256']!=prior_sha or m['facility_count']!=len(rows):raise ValueError('checkpoint provenance drift')
    actual={}
    for p in sorted((state/'records').glob('*.json'))+sorted((state/'raw').rglob('*.gz')):
        actual[str(p.relative_to(state))]=digest(p.read_bytes())
    if actual!=m['files']:raise ValueError('checkpoint file digest drift')

def batch(rows,prior,state,*,minutes=50,resume=False,cohort_path=FRESH,prior_sha=PRIOR_SHA,capture_fn=capture,extra_denied=()):
    state=Path(state);state.mkdir(exist_ok=resume);(state/'records').mkdir(exist_ok=True);(state/'raw').mkdir(exist_ok=True)
    if resume:validate_checkpoint(state,rows,cohort_path,prior_sha)
    results={};todo=[]
    for f in rows:
        fid=f['facility_id'];p=record_path(state,fid)
        if p.exists():
            r=read_json(p);verify_record(r,f,state)
            if r['result']['reason']!='time_budget_unattempted':results[fid]=r;continue
        todo.append(f)
    api=guarded_api(discover.api);denied=clinic.denied_hosts(api);denied.update(extra_denied);locks=HostLocks();deadline=time.monotonic()+minutes*60
    discover.UA='MediscopePilot/1.6'
    def task(f):
        fid=f['facility_id'];o=prior.get(fid)
        with locks.get(f['website']):
            if fid in SKIP or live.host(f['website']) in denied or (o is not None and policy_stop(o)):
                return blank(f,'prior_policy_or_robots_stop_no_retry')
            if time.monotonic()>=deadline-30:return blank(f,'time_budget_unattempted')
            try:
                rs=api('facilities',{'select':'facility_id,facility_type,name,address,website,website_url_valid,phone,prefecture','facility_id':'eq.'+fid})
                if len(rs)!=1 or blind_meta(rs[0])!=f or not rs[0]['website_url_valid']:return blank(f,'master_changed_review')
                t=Transport(api,denied,f['website'],deadline)
                r=capture_fn(rs[0],t,state/'raw');r['attempted']=True
                verify_record(r,f,state);return r
            except Exception as e:
                # Never report a parser/transport failure as no recruitment.
                return blank(f,'capture_error:'+type(e).__name__,attempted=True)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures={pool.submit(task,f):f for f in todo}
        for future in as_completed(futures):
            f=futures[future];r=future.result();fid=f['facility_id']
            verify_record(r,f,state);write_json(record_path(state,fid),r);results[fid]=r
            print(json.dumps(dict(facility_id=fid,completed=len(results),total=len(rows),reason=r['result']['reason'],requests=r['result']['requests'],snapshots=len(r['snapshots'])),ensure_ascii=False),flush=True)
    if len(results)!=len(rows):raise ValueError('batch incomplete')
    freeze_checkpoint(state,rows,cohort_path,prior_sha)
    return [merge_observations(prior.get(f['facility_id']),results[f['facility_id']]) for f in rows]

def main():
    p=argparse.ArgumentParser();p.add_argument('--prior',required=True);p.add_argument('--out',required=True);p.add_argument('--state',default='v41_checkpoint');p.add_argument('--prepare-only',action='store_true');p.add_argument('--resume',action='store_true');a=p.parse_args()
    dev,fresh=load_cohorts();prior=load_prior(a.prior,dev);dev_ids=set(prior)
    if a.prepare_only:
        export([prior[f['facility_id']] for f in dev],a.out,dev_ids)
        return
    if os.getenv('V41_FREE_CONFIRMED')!='yes':p.error('confirm remaining free allowance and disabled paid overage')
    obs=batch(dev+fresh,prior,a.state,resume=a.resume)
    export(obs,a.out,dev_ids)
if __name__=='__main__':main()
