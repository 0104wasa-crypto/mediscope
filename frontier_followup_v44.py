"""Guarded live follow-up of the V4.4 archive-selected paths.

The archived plan is not an authorization. Re-fetch the unchanged master,
verify current name/contact, then follow exact live links along each path.
At most 3 paths and the existing 20 requests per facility. Never crawl a
different host or a previously stopped host. Preserve actual source and
destination evidence, no publication or confirmed vacancy status.
"""
import argparse,collections,csv,gzip,json,os,time
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
import discovery_review_v39 as dr
import discover,clinic_discovery as clinic,hospital_live_review as live
from clinic_rollout import HostLocks
from pilot_v33 import guarded_api
from pilot_v15 import blind_meta
from identity_recovery_v391 import SKIP,identity_evidence
from integrated_capture_v41 import Transport,scope,kind_of,terminal
from site_inventory_v38 import HTML,canonical,MAX_BODY
from frontier_review_v44 import eligible,contextual,STOP,digest,require
from role_review_v43 import Archive,load_records,write

def fresh_edges(u,text):
    parser=HTML(text)
    for href,label,k in parser.links:
        if parser.base_seen and not href.lower().startswith(('http://','https://')):continue
        v=canonical(u,href)
        if v and eligible(v,label):yield v,label

def current_doctor(u,p):
    return any(dr.classify_text(u,x.get('text',''),x.get('kind','text'),' '.join(h.get('text','') for h in x.get('heading_path',[])))[0]==3 for x in p.structure.units)

def follow(f,targets,t,out):
    fid=f['facility_id'];root=f['website'];results=[];docs={};rawdir=out/'raw'/digest(fid.encode())[:24];rawdir.mkdir(parents=True,exist_ok=True)
    def get(u,kind):
        if u in docs:return docs[u]
        dest,at,ct,b,txt,p=t.fetch(u,kind)
        if kind=='html':t.terms_check(dest,p)
        sha=digest(b);path=rawdir/(sha+'.gz')
        if not path.exists():path.write_bytes(gzip.compress(b,mtime=0))
        obj=dict(url=dest,at=at,ct=ct,sha=sha,raw_file=str(path.relative_to(out)),text=txt,page=p)
        docs[u]=obj;docs.setdefault(dest,obj);return obj
    def row(target,reason,**extra):
        return dict(facility_id=fid,name=f['name'],website=root,review_url=target['review_url'],archived_source=target['source_url'],archived_observed_at=target['observed_at'],result=reason,verified_vacancy=False,auto_publish=False,**extra)
    try:
        start=get(canonical(root,root),'html')
        if not identity_evidence(f,start['page'].all_text)['supported']:raise live.Deferred('fresh_identity_review')
    except (PermissionError,live.Deferred,ValueError,OSError,UnicodeError) as e:
        return [row(x,'root_stop:'+str(e)[:160]) for x in targets],t.requests
    stop=''
    for target in targets:
        if stop:results.append(row(target,'not_attempted_after_stop:'+stop));continue
        try:
            chain=json.loads(target['proposed_chain'])
            require(2<=len(chain)<=4 and chain[-1]==target['review_url'] and chain[-2]==target['source_url'] and len(set(chain))==len(chain),'invalid chain')
            if start['url']!=chain[0]:raise live.Deferred('fresh_root_changed_review')
            prev=start;incoming_doctor=False
            for i,u in enumerate(chain[1:],1):
                last=i==len(chain)-1
                ls=[label for v,label in fresh_edges(prev['url'],prev['text']) if v==u and scope(root,u,kind_of(u),label)]
                if not ls:raise live.Deferred('fresh_link_not_observed')
                source_context=current_doctor(prev['url'],prev['page']) or incoming_doctor
                label=max(ls,key=lambda l:(dr.classify_link(u,l,prev['url'])[0],contextual(u,l,prev['url'],source_context),len(l)))
                if last:
                    lv,reason=dr.classify_link(u,label,prev['url']);c=contextual(u,label,prev['url'],source_context)
                    if not lv and not c:raise live.Deferred('fresh_recruitment_context_missing')
                    source=prev;kind=kind_of(u)
                    dest=get(u,kind)
                    if kind=='html':
                        quotes=[x['text'] for x in dest['page'].structure.units if dr.classify_text(dest['url'],x.get('text',''),x.get('kind','text'),' '.join(h.get('text','') for h in x.get('heading_path',[])))[0]==3]
                    elif kind=='pdf':
                        quotes=[line for pp in dest['page'] for line in pp['lines'] if dr.classify_text(dest['url'],line)[0]==3]
                    else:quotes=[]
                    results.append(row(target,'doctor_body_review' if quotes else 'fresh_link_and_document_review',actual_url=dest['url'],source_url=source['url'],source_sha256=source['sha'],source_raw_file=source['raw_file'],link_label=label,source_at=source['at'],observed_at=dest['at'],document_sha256=dest['sha'],document_raw_file=dest['raw_file'],doctor_quotes=' | '.join(dict.fromkeys(quotes[:5])),contextual_link=c))
                else:
                    incoming_doctor=bool(dr.physician(dr.norm(label)) and dr.HIRING.search(dr.norm(label)) and dr.physician(dr.location(u)) and dr.HIRING.search(dr.location(u)))
                    prev=get(u,'html')
                    if prev['url']!=u:raise live.Deferred('intermediate_redirect_review')
        except (PermissionError,live.Deferred,ValueError,OSError,UnicodeError) as e:
            reason=str(e)[:160];results.append(row(target,reason))
            if terminal(e):stop=reason
        except Exception as e:
            reason='capture_error:'+type(e).__name__;results.append(row(target,reason));stop=reason
    return results,t.requests

def main():
    p=argparse.ArgumentParser();p.add_argument('--plan',required=True);p.add_argument('--checkpoint',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    if os.getenv('V44_FREE_CONFIRMED')!='yes':p.error('confirm free allowance')
    out=Path(a.out);out.mkdir(exist_ok=False)
    with Path(a.plan).open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    with Archive(a.checkpoint) as z:m,recs=load_records(z)
    grouped=collections.defaultdict(list)
    for r in rows:
        require(r['verified_vacancy']=='False' and r['auto_publish']=='False' and r['authorized_for_fetch']=='False','plan drift')
        grouped[r['facility_id']].append(r)
    require(all(1<=len(rs)<=3 for rs in grouped.values()),'target cap')
    api=guarded_api(discover.api);denied=clinic.denied_hosts(api);locks=HostLocks();deadline=time.monotonic()+25*60
    denied.update(live.host(r['facility']['website']) for r in recs.values() if STOP.search(r['result']['reason']))
    denied.update(live.host(t['url']) for r in recs.values() for t in r.get('transport_trace',[]) if t.get('status') in (401,403,429))
    discover.UA='MediscopePilot/1.6'
    def task(fid,rs):
        old=recs[fid];f=old['facility']
        def skip(reason):return [dict(facility_id=fid,name=f['name'],website=f['website'],review_url=r['review_url'],result=reason,verified_vacancy=False,auto_publish=False) for r in rs],0
        with locks.get(f['website']):
            if fid in SKIP or live.host(f['website']) in denied:return skip('prior_policy_stop_no_retry')
            if time.monotonic()>=deadline-30:return skip('time_budget_unattempted')
            if old.get('identity_strength')!='name_contact' or STOP.search(old['result']['reason']):return skip('prior_identity_or_policy_review')
            try:
                now=api('facilities',{'select':'facility_id,facility_type,name,address,website,website_url_valid,phone,prefecture','facility_id':'eq.'+fid})
                if len(now)!=1 or blind_meta(now[0])!=f or not now[0]['website_url_valid']:return skip('master_changed_review')
                for r in rs:
                    if r['website']!=f['website']:return skip('plan_master_drift')
                    chain=json.loads(r['proposed_chain'])
                    pages={p['url']:p for p in old['pages']}
                    if not chain or chain[0] not in pages or pages[chain[0]].get('stage')!='root':return skip('plan_root_drift')
                    for src,u in zip(chain,chain[1:]):
                        if src not in pages or not any(e.get('from_url')==src and e.get('url')==u for e in pages[src].get('observed_links',[])):return skip('plan_edge_drift')
                t=Transport(api,denied,f['website'],deadline)
                return follow(now[0],rs,t,out)
            except Exception as e:return skip('followup_error:'+type(e).__name__)
    result=[];requests=0
    with ThreadPoolExecutor(max_workers=8) as pool:
        for future in as_completed([pool.submit(task,fid,rs) for fid,rs in grouped.items()]):
            rs,n=future.result();result.extend(rs);requests+=n
            (out/'results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    require(len(result)==len(rows),'incomplete results')
    fields=list(dict.fromkeys(k for r in result for k in r)) or ['facility_id','review_url','result']
    write(out/'results.csv',result,fields)
    hits=[r for r in result if r['result'] in ('doctor_body_review','fresh_link_and_document_review')]
    write(out/'fresh_review_urls.csv',hits,fields)
    s=dict(facilities=len(grouped),targets=len(rows),requests=requests,fresh_review_urls=len(hits),doctor_body_urls=sum(r['result']=='doctor_body_review' for r in hits),result_counts=dict(collections.Counter(r['result'] for r in result)),published=False,ai_calls=0)
    (out/'summary.json').write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(s,ensure_ascii=False))
if __name__=='__main__':main()
